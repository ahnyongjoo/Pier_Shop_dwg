# -*- coding: utf-8 -*-
"""확인 요청 이미지 + 목록 (사용자 방침 2026-11-05 — 코드화):
  값의 우선순위 = (1) 도면 (2) 도면에 없을 때만 규칙·설계지침·엑셀 이음장·정착장 (3) 그래도 없으면 멈추고 확인. 추정·가정으로 채우지 않는다.
  - 도면 <-> 모델이 다르면 -> 사용자 확인(이미지: 도면 호출선 주변 + 모델 철근 모양)
  - 도면 <-> 도면이 다르면 -> 사용자 확인(이미지: 재료표 행 + 형상 스케치)
  - 가정(템플릿 값이 그대로 남은 묶음) -> 목록으로 올려 확인
확인된 것은 data/decisions/<이름>.json 에 사용자 결정으로 저장되어 다시 묻지 않는다(결정이 없으면 '미확인' = 규칙 점검 FAIL).
사용: python issue_images.py <작업 폴더> <교각 이름> <기록 이름> <출력 폴더>"""
import json
import sys
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Arc, Circle

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
DEC_DIR = HERE.parent / "data" / "decisions"


def load_decisions(rec):
    f = DEC_DIR / (rec + ".json")
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _draw(ax, msp, box, hi=None):
    xa, xb, ya, yb = box
    for e in msp:
        t = e.dxftype()
        try:
            if t == "LINE":
                a, b = e.dxf.start, e.dxf.end
                if (xa <= a.x <= xb and ya <= a.y <= yb) or (xa <= b.x <= xb and ya <= b.y <= yb):
                    ax.plot([a.x, b.x], [a.y, b.y], "red" if "RBAR" in e.dxf.layer else ("0.55" if "CONC" in e.dxf.layer else "tab:blue"), lw=0.9)
            elif t == "CIRCLE":
                c = e.dxf.center
                if xa <= c.x <= xb and ya <= c.y <= yb:
                    ax.add_patch(Circle((c.x, c.y), e.dxf.radius, fill=("RBAR" in e.dxf.layer), fc="magenta", ec="magenta", lw=0.7))
            elif t == "ARC":
                c = e.dxf.center
                if xa <= c.x <= xb and ya <= c.y <= yb and e.dxf.radius < 3000:
                    ax.add_patch(Arc((c.x, c.y), 2 * e.dxf.radius, 2 * e.dxf.radius, theta1=e.dxf.start_angle, theta2=e.dxf.end_angle, ec="gray", lw=0.7))
            elif t == "TEXT":
                q = e.dxf.insert
                if xa <= q.x <= xb and ya <= q.y <= yb:
                    on = e.dxf.text.strip() == hi
                    ax.text(q.x, q.y, e.dxf.text, fontsize=7, color=("green" if on else "k"), weight=("bold" if on else "normal"))
        except Exception:
            pass
    ax.set_xlim(xa, xb)
    ax.set_ylim(ya, yb)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])


def _find_text(dxfs, text):
    """도면(DXF)들에서 TEXT == text 위치 목록 [(파일, x, y)]."""
    out = []
    for p in dxfs:
        msp = ezdxf.readfile(str(p)).modelspace()
        for e in msp:
            if e.dxftype() == "TEXT" and e.dxf.text.strip() == text:
                out.append((p, e.dxf.insert.x, e.dxf.insert.y))
    return out


def collect(work, name, rec):
    work = Path(work)
    inp = json.loads((work / (name + "_입력요약.json")).read_text(encoding="utf-8"))
    dec = load_decisions(rec)
    issues = []
    import shape_builder as SB
    for x in SB.check_all(inp["재료표_dxf"]):                      # (1) 도면 <-> 도면: 재료표 행과 같은 도면의 형상 스케치가 안 맞음
        if x["판정"] == "형상 길이 ≠ 표 L":
            issues.append(dict(id="도면-도면:" + x["mark"], kind="도면↔도면", mark=x["mark"], type=x["type"],
                               text="재료표 L %s 와 재료표 형상(형식 %s)으로 만든 길이 %s 가 다름" % (x["L표"], x["type"], x["형상길이"])))
    for x in inp.get("J_상세", []):                                    # (1b) 이음장 입력값: 설계법 표기 없음(가정) / 일반 주기 fy 와 표 제목 강종이 다름(도면↔도면)
        if x.get("설계법_가정"):
            issues.append(dict(id="가정:J설계법:" + x["mark"], kind="가정", mark=x["mark"], type="", text="도면에 설계 방법(한계상태·강도설계) 표기가 없어 기본(한계상태)으로 J=%s 계산 — 확인 필요" % x.get("J")))
        if x.get("표_불일치"):
            issues.append(dict(id="도면-도면:표L-겹침:" + x["mark"], kind="도면↔도면", mark=x["mark"], type="",
                               text="%s 철근: 재료표 L 에서 역산한 겹침 J=%s 인데 도면 치수 c 로 계산하면 %s — 재료표 길이를 따라 J=%s 사용" % (x["mark"], x.get("J"), x.get("J_도면치수"), x.get("J"))))
        if x.get("fy_주기_상이"):
            issues.append(dict(id="도면-도면:fy주기:" + x["mark"], kind="도면↔도면", mark=x["mark"], type="",
                               text="%s 철근: 재료표 제목 %s fy=%s 인데 일반 주기는 이 부위 fy=%s — 큰 값(안전측)으로 J=%s (후보 %s)" % (x["mark"], x.get("fy_출처", ""), x.get("fy"), x.get("fy_일반주기"), x.get("J"), x.get("J_후보"))))
    f = work / "길이대조.json"                                       # (2) 도면 <-> 모델: 길이 대조에서 설명(승인·보류)이 없는 마크
    if f.exists():
        for x in json.loads(f.read_text(encoding="utf-8")):
            if x["판정"] in ("길이 다름", "본수 다름", "모델에 없음"):
                issues.append(dict(id="도면-모델:" + x["mark"], kind="도면↔모델", mark=x["mark"], type="",
                                   text="표 L %s / 모델 모서리기준 평균 %s (기준별 평균 차 %s), 본수 표 %s·모델 %s" % (x["L_table"], x.get("L_corner_mean", ""), x.get("기준별_평균차", ""), x["n_table"], x["n_model"])))
    f = work / (name + "_템플릿잔존점검.json")                      # (3) 가정: 템플릿 값이 그대로 남은 묶음
    if f.exists():
        for b in json.loads(f.read_text(encoding="utf-8")):
            if "템플릿 그대로" in b["verdict"]:
                issues.append(dict(id="가정:%s.%s" % (b["file"], b["bundle"]), kind="가정", mark="", type="",
                                   text="%s 묶음 %d개 값 중 %d개가 템플릿 값 그대로(도면에서 확인 안 됨)" % (b["bundle"], b["values"], b["same_as_template"])))
    try:                                                              # (4) 추론·가정 표시가 남은 철근(모델 객체 src): 도면으로 확인되지 않은 값
        import rhino3dm
        m = rhino3dm.File3dm.Read(str(work / (name + "_G5.3dm")))
        lay = {l.Index: l.FullPath for l in m.Layers}
        cnt, ex = {}, {}
        for o in m.Objects:
            a_ = o.Attributes
            if "중심선" in lay.get(a_.LayerIndex, ""):
                src = a_.GetUserString("src") or ""
                if "추론" in src or "가정" in src or "hitl" in src.lower():
                    mk = a_.GetUserString("mark")
                    cnt[mk] = cnt.get(mk, 0) + 1
                    ex.setdefault(mk, src[:80])
        for mk, n in sorted(cnt.items()):
            issues.append(dict(id="추정:" + mk, kind="가정", mark=mk, type="", text="철근 %s %d개의 근거에 추론·가정 표시: %s" % (mk, n, ex[mk])))
    except Exception:
        pass
    pol = json.loads((HERE.parent / "data" / "policies.json").read_text(encoding="utf-8")) if (HERE.parent / "data" / "policies.json").exists() else {}
    for i in issues:
        pk = next((k for k in sorted(pol, key=len, reverse=True) if i["id"].startswith(k)), None) or (i["kind"] if i["kind"] in pol else None)     # 항목 번호 접두어 방침이 종류 방침보다 먼저
        i["decision"] = dec.get(i["id"]) or ({**pol[pk], "근거": "일반 방침(policies.json: %s)" % pk} if pk else None)
        i["designer_check"] = bool(pk and pol[pk].get("설계자체크")) and not (dec.get(i["id"]) or {}).get("설계자 확인")      # 임시 적용 항목은 설계자 확인 기록이 있어야 닫힌다
    return issues, inp


def render(issues, inp, work, name, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dxfs = sorted((Path(work) / "앱데이터" / name / "drawings" / "dxf").glob("*.dxf"))
    import shape_legend as SL
    lg = SL.legend(inp["재료표_dxf"])
    import rhino3dm
    model, lay = None, {}
    for i in issues:
        if i["kind"] == "가정":
            continue
        fig, axs = plt.subplots(1, 2, figsize=(15, 6))
        fig.suptitle("[%s] %s — %s" % (i["kind"], i["mark"], i["text"]), fontsize=11)
        try:
            if i["kind"] == "도면↔도면":
                tbl = Path(inp["재료표_dxf"])
                p, x, y = _find_text([tbl], i["mark"])[0]
                msp = ezdxf.readfile(str(p)).modelspace()
                _draw(axs[0], msp, (x - 400, x + 9000, y - 250, y + 250), i["mark"])
                axs[0].set_title("재료표 행(%s)" % i["mark"])
                segs = lg[i["type"]]["segs"]
                xs = [s[0] for s in segs] + [s[2] for s in segs]
                ys = [s[1] for s in segs] + [s[3] for s in segs]
                _draw(axs[1], msp, (min(xs) - 500, max(xs) + 500, min(ys) - 500, max(ys) + 500))
                axs[1].set_title("형식 %s 철근 형상 스케치" % i["type"])
            else:
                hits = _find_text([d for d in dxfs if "(1)" in d.name] or dxfs, i["mark"])
                if hits:
                    p, x, y = hits[0]
                    _draw(axs[0], ezdxf.readfile(str(p)).modelspace(), (x - 1500, x + 3500, y - 1200, y + 1200), i["mark"])
                    axs[0].set_title("도면 호출선 주변(%s)" % p.name[:30])
                if model is None:
                    model = rhino3dm.File3dm.Read(str(Path(work) / (name + "_G5.3dm")))
                    lay = {l.Index: l.FullPath for l in model.Layers}
                for o in model.Objects:
                    a = o.Attributes
                    if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("mark") == i["mark"]:
                        g = o.Geometry
                        try:
                            pts = []
                            for k in range(g.SegmentCount):
                                s = g.SegmentCurve(k)
                                d = s.Domain
                                pts += [s.PointAt(d.T0 + (d.T1 - d.T0) * t / 12) for t in range(13)]
                        except Exception:
                            d = g.Domain
                            pts = [g.PointAt(d.T0 + (d.T1 - d.T0) * t / 60) for t in range(61)]
                        axs[1].plot([q.X for q in pts], [q.Z for q in pts], lw=0.6)
                axs[1].set_title("모델 철근 %s (정면 X-Z)" % i["mark"])
                axs[1].set_aspect("equal")
        except Exception as e:
            axs[0].text(0.05, 0.5, "이미지 생성 실패: %s" % e, transform=axs[0].transAxes)
        fn = out / ("%s_%s.png" % (i["kind"].replace("↔", "-"), i["mark"]))
        fig.tight_layout()
        fig.savefig(fn, dpi=70)
        plt.close(fig)
        i["image"] = fn.name
    return issues


def write_md(issues, out, rec, date):
    unresolved = [i for i in issues if not i.get("decision")]
    md = ["# 확인 요청 — %s (%s)" % (rec, date), "",
          "값의 우선순위: (1) 도면 (2) 규칙·설계지침·엑셀 이음장·정착장 (3) 없으면 멈추고 확인. 아래는 **사용자 확인이 필요한 항목**이다. "
          "결정은 `rebar_pipeline/data/decisions/%s.json` 에 항목 번호를 키로 `결정`·`사용자`·`날짜` 를 적어 남기면 다시 묻지 않는다." % rec, "",
          "미확인 %d건 / 전체 %d건" % (len(unresolved), len(issues)), "", "| 번호 | 구분 | 내용 | 이미지 | 결정 |", "|---|---|---|---|---|"]
    for i in issues:
        md.append("| %s | %s | %s | %s | %s |" % (i["id"], i["kind"], i["text"], i.get("image", "(목록만)"), json.dumps(i["decision"], ensure_ascii=False) if i.get("decision") else "**미확인**"))
    dc = [i for i in issues if i.get("designer_check")]
    md += ["", "## 설계자 체크 대기 (%d건) — 도면이 수정되지 않았을 수도 있어 임시(안전측)로 적용한 항목" % len(dc), "", "| 번호 | 내용 | 임시 적용 |", "|---|---|---|"]
    md += ["| %s | %s | %s |" % (i["id"], i["text"], (i.get("decision") or {}).get("결정", "")[:80]) for i in dc]
    (Path(out) / "확인요청.md").write_text("\n".join(md), encoding="utf-8")
    (Path(out) / "확인요청.json").write_text(json.dumps(issues, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(unresolved), len(issues)


def write_xlsx(issues, out, rec, date, rules=None):
    """확인 요청을 엑셀로: 시트 1 확인요청(이미지 삽입, 결정 입력 칸), 시트 2 규칙점검. 결정 칸에 적은 내용은 data/decisions 로 옮기면 저장된다."""
    import openpyxl
    from openpyxl.drawing.image import Image as XImg
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "확인요청"
    ws.append(["번호", "구분", "마크", "내용", "이미지(도면 ↔ 모델 / 재료표 ↔ 형상)", "결정(여기에 적기)", "상태"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
    for w, col in zip((24, 12, 8, 60, 70, 40, 10), "ABCDEFG"):
        ws.column_dimensions[col].width = w
    r = 2
    for i in issues:
        ws.cell(r, 1, i["id"])
        ws.cell(r, 2, i["kind"])
        ws.cell(r, 3, i.get("mark", ""))
        ws.cell(r, 4, i["text"]).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 6, json.dumps(i["decision"], ensure_ascii=False) if i.get("decision") else "")
        ws.cell(r, 7, "확인됨" if i.get("decision") else "미확인")
        if i.get("image") and (Path(out) / i["image"]).exists():
            img = XImg(str(Path(out) / i["image"]))
            img.width, img.height = 520, 210
            ws.add_image(img, "E%d" % r)
            ws.row_dimensions[r].height = 160
        else:
            ws.row_dimensions[r].height = 36
        r += 1
    ws.freeze_panes = "A2"
    if rules:
        w2 = wb.create_sheet("규칙점검")
        w2.append(["번호", "규칙", "출처", "상태", "상세"])
        for c in w2[1]:
            c.font = Font(bold=True)
        for x in rules:
            w2.append([x["id"], x["title"], x["source"], x["status"], x["detail"]])
        for w, col in zip((10, 70, 18, 8, 80), "ABCDE"):
            w2.column_dimensions[col].width = w
        red = PatternFill("solid", fgColor="F8CBAD")
        for row in w2.iter_rows(min_row=2):
            if row[3].value == "FAIL":
                for c in row:
                    c.fill = red
    w3 = wb.create_sheet("설계자 체크", 1)
    w3.append(["번호", "구분", "마크", "도면 내용·근거", "임시 적용(안전측)", "설계자 의견", "설계자 확인(O/X)"])
    for c in w3[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="C55A11")
    for w, col in zip((26, 12, 8, 70, 60, 40, 14), "ABCDEFG"):
        w3.column_dimensions[col].width = w
    for i in issues:
        if i.get("designer_check"):
            w3.append([i["id"], i["kind"], i.get("mark", ""), i["text"], (i.get("decision") or {}).get("결정", ""), "", ""])
            w3.cell(w3.max_row, 4).alignment = Alignment(wrap_text=True, vertical="top")
            w3.cell(w3.max_row, 5).alignment = Alignment(wrap_text=True, vertical="top")
            w3.row_dimensions[w3.max_row].height = 48
    w3.freeze_panes = "A2"
    f = Path(out) / ("확인요청_%s_%s.xlsx" % (rec, date.replace("-", "")))
    wb.save(str(f))
    return f


def decide(rec, issue_id, decision, who="사용자", date=None):
    """사용자 결정을 저장한다(다시 묻지 않기 위해). 사용: python issue_images.py --decide <기록 이름> <항목 번호> <결정 문장>"""
    import time
    DEC_DIR.mkdir(parents=True, exist_ok=True)
    f = DEC_DIR / (rec + ".json")
    d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    d[issue_id] = {"결정": decision, "사용자": who, "날짜": date or time.strftime("%Y-%m-%d")}
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print("결정 저장:", issue_id, "->", decision)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import time
    if sys.argv[1] == "--decide":
        decide(sys.argv[2], sys.argv[3], sys.argv[4])
        sys.exit(0)
    work, name, rec, out = sys.argv[1:5]
    iss, inp = collect(work, name, rec)
    iss = render(iss, inp, work, name, out)
    rules = None
    rf = Path(work) / "규칙점검.json"
    if rf.exists():
        rules = json.loads(rf.read_text(encoding="utf-8"))
    print("미확인 %d / 전체 %d" % write_md(iss, out, rec, time.strftime("%Y-%m-%d")))
    print("엑셀:", write_xlsx(iss, out, rec, time.strftime("%Y-%m-%d"), rules))
