# -*- coding: utf-8 -*-
"""띠철근·고리의 겹침 J: 도면에 J 가 없으면 엑셀(한계상태 철근 정착장 및 이음장.xlsx) 계산값을 쓴다(RULES L6, RULES G31).
우선순위: ① 도면 재료표 J 칸·형상 j 값(있으면 그대로) ② 없으면 설계 방법에 맞는 계산값 — anchor_len.lap_by_method / lap_length.
  - 설계 방법: 도면 '설계 방법' 표기를 읽는다. 표기가 없으면 프로젝트 기준(운곡교 = 한계상태설계법, 이음 비율 50%)을 쓰고 결과에 '표기 없음'을 남긴다.
  - fck: 도면 재료 주기의 부위별 값 — 기초부(말뚝·기초) / 기둥·코핑부. fy: 철근 재료표 머리글 (SD400)·(SD500) 에 맞춰 마크의 강종(H = SD400, S = SD500)으로.
  - 배근 간격: 마크별 실제 배근 간격(모델 간격)으로 α2 를 계산(HANDOFF 기준). 상부 철근(아래에 콘크리트 300 mm 초과) 여부는 호출하는 쪽이 정한다.
사용: python j_rule.py <재료표 dxf> [<일반 주기 dxf>]   -> 마크별 J 표 출력(+ --json 경로)"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import anchor_len as AL
import text_table_reader as TT
import ezdxf

DEFAULT_METHOD = "한계상태"


def read_notes(msp_or_path):
    """일반 주기에서 콘크리트 fck(부위별)·철근 fy(부위별)·설계 방법을 읽는다. 반환 {'fck': {'기초부': 27, '기둥·코핑부': 40}, 'fy': {...}, 'method': str|None}"""
    msp = ezdxf.readfile(msp_or_path).modelspace() if isinstance(msp_or_path, str) else msp_or_path
    txt = []
    for e in msp:
        if e.dxftype() == "TEXT":
            txt.append(re.sub(r"\[A-Za-z]\d*;", "", e.dxf.text).strip())
        elif e.dxftype() == "MTEXT":
            txt.append(re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", e.text.replace("\\P", " ")).strip())
    fck, fy, method = {}, {}, None
    body = []
    for t in txt:
        mb = re.search(r"구체\s*fck\s*=\s*(\d+)\s*MPa", t)
        if mb:
            body.append(float(mb.group(1)))
        m = re.search(r"fck\s*=\s*(\d+)\s*MPa\s*\(([^)]*)\)", t)
        if m:
            fck[m.group(2).strip()] = float(m.group(1))
        m = re.search(r"fy\s*=\s*(\d+)\s*MPa\s*\(([^)]*)\)", t)
        if m:
            fy[m.group(2).strip()] = float(m.group(1))
        if "한계상태" in t.replace(" ", "") and "설계" in t:
            method = "한계상태"
        elif "강도설계" in t.replace(" ", ""):
            method = "강도설계"
    res = {"fck": fck, "fy": fy, "method": method, "fck_body": sorted(set(body))}
    alt = os.environ.get("STRUCT_DXF")                   # 형상을 읽는 일반도가 따로 있으면(구조도·배근도 분리 세트) 시트에 강도·설계법 주기가 없을 때 일반도에서 읽는다
    if isinstance(msp_or_path, str) and alt and os.path.abspath(alt) != os.path.abspath(msp_or_path) and not res["fck_body"]:
        try:
            r2 = read_notes(alt)
            for k_, v_ in r2["fck"].items():
                res["fck"].setdefault(k_, v_)
            for k_, v_ in r2["fy"].items():
                res["fy"].setdefault(k_, v_)
            res["fck_body"] = r2["fck_body"]
            res["method"] = res["method"] or r2["method"]
        except Exception:
            pass
    return res


def read_marks_grade(table_dxf):
    """재료표 도면의 블록 제목 (SD400)·(SD500) 에서 마크별 항복강도 fy: 마크 글자의 x 보다 왼쪽에 있는 가장 가까운 제목의 강종. 못 읽으면 빈 dict(글자 H/S 로 가정하고 가정으로 기록)."""
    msp = ezdxf.readfile(table_dxf).modelspace()
    heads, marks = [], []
    for e in msp:
        if e.dxftype() != "TEXT":
            continue
        s = e.dxf.text.strip()
        m = re.fullmatch(r"\(SD(\d{3})\)", s)
        if m:
            heads.append((e.dxf.insert.x, float(m.group(1))))
        elif e.dxf.layer == "CS-TABL-TEX2" and re.fullmatch(r"[A-Z]{1,2}\d{1,2}(-\d)?", s):
            marks.append((s, e.dxf.insert.x))
    out = {}
    for mk, x in marks:
        left = [h for h in heads if h[0] <= x]
        if left:
            out[mk] = max(left, key=lambda h: h[0])[1]
    return out


def steel_fy(dia_text):
    """마크 직경 글자 H19 / S32 → 강종 fy: 재료표 머리글(SD400)·(SD500) 에 맞춰 H = 400, S = 500 (운곡교 재료표 형식). 다른 도면은 머리글 읽기로 바꿔야 함."""
    return 400.0 if dia_text.startswith("H") else 500.0


def j_for(dia_text, fck, spacing, top, method=None, ratio=0.5, fy=None):
    """한 마크의 겹침 J (mm). 한계상태 = lap_length(이음 비율 ratio, cover 100, 배근 간격 spacing, 호칭→KS 공칭지름), 강도설계 = B급 이음."""
    dia = int(dia_text[1:])
    fy = fy or steel_fy(dia_text)
    method = method or DEFAULT_METHOD
    if "한계상태" in method:
        return AL.lap_length(dia, fck, fy, ratio, cover=AL.EXCEL_COVER, spacing=spacing, top=top, exact=True)
    return AL.lap_length_strength_B(dia, fck, fy)


LEGEND_CACHE = {}
ZONE_KEY = {"기초": "기초부", "코핑": "코핑", "기둥·말뚝": "기둥"}     # 부재 -> 도면 재료 주기의 fck 부위 이름에 들어가는 글자


def run(table_dxf, notes_dxf=None, spacing=None, member_len=None):
    """J 가 필요한 마크 = 형식 해석표에서 lap 인 링·루프(마크 번호를 쓰지 않는다, RULES G41). 도면 J 칸에 값이 있으면 그 값, 비어 있으면 엑셀 계산값.
    spacing: {마크: 배근 간격(mm)} (앱 params 에서 읽은 것, 없으면 엑셀 기본 150). member_len: 부재 대표 길이(주철근 판정용)."""
    import rebar_roles as RR
    rows = TT.read_tables(table_dxf)
    rl = RR.roles(rows, member_len or {})
    byid = {r["mark"]: r for r in rows}
    notes = read_notes(notes_dxf or table_dxf)
    method = notes["method"]
    fymap = read_marks_grade(table_dxf)          # 재료표 블록 제목 (SD400)/(SD500) — 마크 글자(H/S)로 추정하지 않는다
    out = []
    assumed_fck = set()
    for mk, v in rl.items():
        if not (v["lap"] and v["role"] in ("ring", "loop")):
            continue
        r = byid[mk]
        zone = ZONE_KEY.get(v["member"], v["member"])
        cand = [x for k, x in notes["fck"].items() if zone[:2] in k]
        if not cand and len(notes.get("fck_body") or []) == 1:             # 부위별 fck 가 없고 '구체 fck' 하나만 있으면 구체 전체(기초·코핑·기둥)에 같은 값 — 가정으로 기록(레벨링 콘크리트 값은 제외)
            cand = [notes["fck_body"][0]]
            assumed_fck.add(mk)
        if not cand:
            out.append({"mark": mk, "J": None, "why": "도면 fck(%s)를 못 읽음 — 멈춤" % zone})
            continue
        fck = cand[0]
        # 형상 스케치의 겹침(j) 표시 수 = 한 철근의 겹침 자리 수. 표 길이에서 형상 치수 합을 뺀 값이 있으면 그것이 J(총) — 자리 수로 나눈 것이 자리당 J.
        laps, j_derived = 1, None
        try:
            import shape_builder as SB
            import shape_legend as SL
            sb = SB.build(LEGEND_CACHE.setdefault(table_dxf, SL.legend(table_dxf))[r["type"]], r)
            if sb.get("ok"):
                laps = max(1, len(sb["lap"]))
                extra = TT.dim_mm(r["length"]) - sb["length"]
                if extra > 1.0:
                    j_derived = round(extra / laps)
        except Exception:
            pass
        from_excel = v.get("j_source") == "excel"                               # 형식 정의가 'J 는 엑셀로' 로 지정(예: 형식 X, 사용자 2026-11-09) — c 치수·표 길이 역산을 J 로 쓰지 않는다
        if from_excel:
            j_derived = None
        drawing_J = r["dims"].get("J")
        if drawing_J not in (None, "", "-"):
            out.append({"mark": mk, "J": TT.dim_mm(drawing_J), "source": "도면 J 칸", "fck": fck, "laps": laps})
            continue
        if not from_excel and v.get("lap_dim") and r["dims"].get(v["lap_dim"].upper()):           # 형식 정의가 겹침을 도면 치수로 준 경우(예: 형식 X 한 곳당 겹침 = 2 x c)
            Jd = v["lap_dim_n"] * TT.dim_mm(r["dims"][v["lap_dim"].upper()])
            entry = {"mark": mk, "J": Jd, "source": "도면 치수 %s x %d (겹침)" % (v["lap_dim"], v["lap_dim_n"]), "fck": fck, "laps": laps}
            # 재료표 길이 우선(사용자 2026-11-05: 도면↔도면은 재료표 길이): 표 L 에서 역산한 J 가 도면 치수 값과 다르면 표 L 쪽을 쓰고 불일치를 기록(설계자 체크).
            try:
                import shape_builder as SB2
                import shape_legend as SL2
                sb2 = SB2.build(LEGEND_CACHE.setdefault(table_dxf, SL2.legend(table_dxf))[r["type"]], r)
                if sb2.get("ok"):
                    shape_sum = sb2["length"] - v["lap_dim_n"] * laps * TT.dim_mm(r["dims"][v["lap_dim"].upper()])      # 겹침 꼬리(c)를 뺀 형상 치수 합
                    j_from_L = round((TT.dim_mm(r["length"]) - shape_sum) / laps)
                    if abs(j_from_L - Jd) > 1.0:
                        entry.update(J=j_from_L, J_도면치수=Jd, 표_불일치=True, source="재료표 길이 역산(표 L 이 도면 치수 %s×%d 와 다름 — 표 L 우선)" % (v["lap_dim"], v["lap_dim_n"]))
            except Exception:
                pass
            out.append(entry)
            continue
        if j_derived:                                                          # 도면(재료표 길이)에서 J 가 정해지면 그 값
            out.append({"mark": mk, "J": j_derived, "source": "재료표 길이 역산(L − 형상 치수 합)/겹침 자리 %d" % laps, "fck": fck, "laps": laps})
            continue
        sp = (spacing or {}).get(mk, AL.EXCEL_SPACING)
        fy = fymap.get(mk)
        fy_src = "재료표 블록 제목 (SD%d)" % fy if fy else "글자(H=400·S=500)로 가정 — 표 제목을 못 읽음"
        fy = fy or steel_fy(r["dia"])
        note_fy = [x for k, x in notes["fy"].items() if zone[:2] in k]                 # 일반 주기의 부위별 fy (예: 기둥·기초부 500, 코핑부 400)
        # 방침 '불확실한 설계값'(사용자 2026-11-06): fy 가 도면끼리 다르거나 설계법 표기가 없으면 가능한 경우를 모두 계산해 큰 값(안전측)을 쓴다.
        fys = sorted({fy} | ({note_fy[0]} if note_fy else set()))
        meths = [method] if method else ["한계상태설계법", "강도설계법"]
        cands = {(m_, f_): j_for(r["dia"], fck, sp, v["top_bar"], m_, fy=f_) for m_ in meths for f_ in fys}
        J = max(cands.values())
        j_cands = {"%s fy=%d" % (k[0][:4], k[1]): val for k, val in cands.items()}
        out.append({"mark": mk, "dia": r["dia"], "member": v["member"], "fck": fck, "fy": fy, "fy_출처": fy_src, "fy_일반주기": note_fy[0] if note_fy else None,
                    "fy_주기_상이": bool(note_fy and note_fy[0] != fy), "spacing": sp, "top": v["top_bar"], "ratio": 0.5,
                    "method": method or DEFAULT_METHOD, "설계법_가정": method is None, "J_후보": j_cands, "J": J, "laps": laps, "source": "엑셀 계산(lap_length)" if method is None or "한계" in method else "강도설계 B급 이음(1.3·l_d)",
                    "why": "형식 %s(%s) 도면 J 칸 비어 있음" % (r["type"], v["role"])})
    for o_ in out:
        if o_.get("mark") in assumed_fck:
            o_["fck_가정"] = "도면에 부위별 fck 없음 — '구체 fck = %g MPa' 를 기초·코핑·기둥에 모두 적용(가정)" % o_.get("fck", 0)
    return out, notes


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res, notes = run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None)
    print("도면 주기:", notes)
    for x in res:
        print(x)
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
