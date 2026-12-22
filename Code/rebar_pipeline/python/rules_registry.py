# -*- coding: utf-8 -*-
"""규칙 등록부 — 사용자가 정한 규칙을 문서(md)나 기억이 아니라 '실행되는 검사'로 둔다 (사용자 지시 2026-11-05: "md 파일로 하면 기억의 한계가 있어서 코드화로 다 바꾸고 싶다").
- 규칙 하나 = 번호·제목·출처(누가 언제)·검사 함수. run_all.py 가 매 실행마다 모든 규칙을 돌려 PASS/FAIL/INFO/미구현 을 낸다.
- 새 규칙을 받으면 여기에 한 항목(검사 함수 포함)을 추가한다. 검사로 만들 수 없는 규칙은 status 'TODO' 로 두어 목록에 남긴다(조용히 빠지지 않는다).
- RULES_코드목록.md 는 이 파일에서 자동 생성한다(손으로 고치지 않는다): python rules_registry.py --md <출력>.
검사 함수 입력 ctx: dict(model, table_dxf, dxf1, member_len, gates_dir, expected, jv, work) — 반환 (상태, 상세).  상태: PASS / FAIL / INFO / TODO"""
import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

RULES = []


def rule(rid, title, source, kind="model"):
    def deco(fn):
        RULES.append(dict(id=rid, title=title, source=source, kind=kind, fn=fn))
        return fn
    return deco


def todo(rid, title, source, why):
    RULES.append(dict(id=rid, title=title, source=source, kind="todo", fn=lambda ctx, w=why: ("TODO", w)))


def _models(ctx):
    import rhino3dm
    m = rhino3dm.File3dm.Read(str(ctx["model"]))
    lay = {l.Index: l.FullPath for l in m.Layers}
    return m, lay


@rule("G39", "굽힘 반지름은 공통사항 표(직경별), 호 없는 각진 꺾임 없음(선·호 모든 조합)", "사용자 2026-11-05")
def r_bend(ctx):
    import bend_radius_audit as BA
    a = BA.audit(ctx["model"])
    short = sum(v["short"] for v in a.values())
    sharp = sum(v["sharp"] for v in a.values())
    marks = sorted({m for v in a.values() for m in v["marks"]})
    return ("PASS" if not short and not sharp else "FAIL", "기준 미달 호 %d, 각진 꺾임 %d %s" % (short, sharp, marks if marks else ""))


@rule("G40", "피복은 주철근 중심 기준 100 mm 이상(전단·갈고리는 주철근에 걸림)", "사용자 2026-11-05")
def r_cover(ctx):
    import cover_check as CC
    r = CC.run(ctx["gates_dir"], ctx["table_dxf"], ctx["dxf1"], 100.0, ctx.get("member_len"))
    bad = [x["마크"] for x in r["주철근"] if x["판정"] != "충족"]
    return ("PASS" if not bad else "FAIL", "주철근 %d개 마크 점검, 미달 %s" % (len(r["주철근"]), bad))


@rule("G44-45", "형상 길이는 재료표 L(꺾임 모서리 기준)과 같아야 하고, 다르면 승인·보류 사유가 있어야 한다", "사용자 2026-11-05")
def r_length(ctx):
    import length_audit as LA
    res = LA.audit(ctx["model"], ctx["table_dxf"], 1.5, ctx.get("expected"), ctx.get("jv"))
    bad = [x["mark"] for x in res if x["판정"] in ("길이 다름", "본수 다름", "모델에 없음")]
    return ("PASS" if not bad else "FAIL", "일치 %d/%d, 설명 안 되는 마크 %s" % (sum(1 for x in res if x["판정"] == "일치"), len(res), bad))


@rule("G38", "전단철근(스터럽·수평 루프)은 닫힌 사각형이 아니라 ㄷ·ㄴ 조각 또는 겹침 J", "사용자 2026-11-05")
def r_open_shear(ctx):
    import rebar_roles as RR
    import text_table_reader as TT
    rl = RR.roles(TT.read_tables(ctx["table_dxf"]), ctx.get("member_len") or {})
    shear = {mk for mk, v in rl.items() if v["role"] in ("stirrup", "loop")}
    m, lay = _models(ctx)
    closed = set()
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("mark") in shear:
            try:
                if o.Geometry.IsClosed:
                    closed.add(a.GetUserString("mark"))
            except Exception:
                pass
    return ("PASS" if not closed else "FAIL", "전단철근 마크 %s 중 닫힌 곡선 %s" % (sorted(shear), sorted(closed)))


@rule("G37", "띠철근 링에는 커플러를 생성한다(이음 틈 + 커플러 몸체). 커플러가 하나도 없으면 FAIL", "사용자 2026-11-05 → 2026-12-08 변경(무시 폐기)")
def r_coupler_circle(ctx):
    import rebar_roles as RR
    import text_table_reader as TT
    rl = RR.roles(TT.read_tables(ctx["table_dxf"]), ctx.get("member_len") or {})
    rings = {mk for mk, v in rl.items() if v["role"] == "ring" and not v["lap"]}
    m, lay = _models(ctx)
    n_ring = {}
    n_cpl = {}
    for o in m.Objects:
        a = o.Attributes
        if "중심선" not in lay.get(a.LayerIndex, ""):
            continue
        mk = a.GetUserString("mark")
        if mk in rings:
            n_ring[mk] = n_ring.get(mk, 0) + 1
        elif mk.endswith("-C") and mk[:-2] in rings:                      # 링 이음 커플러 몸체(pile_column_rebar.add_cpl: mark = 링마크 + '-C')
            n_cpl[mk[:-2]] = n_cpl.get(mk[:-2], 0) + 1
    tot_r, tot_c = sum(n_ring.values()), sum(n_cpl.values())
    return ("PASS" if (tot_c > 0 or tot_r == 0) else "FAIL", "링 %d개, 커플러 몸체 %d개(마크별 %s) — 개수는 도면 ‘띠철근 커플러 개수’와 생성기 점검 json 의 ring_couplers 로 비교" % (tot_r, tot_c, n_cpl))


@rule("G43", "B9형 갈고리철근은 주철근에 감아 건다(걸린 철근을 지나는 층 중 가장 굵은 것)", "사용자 2026-11-05")
def r_hooks(ctx):
    m, lay = _models(ctx)
    n = miss = 0
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and (a.GetUserString("hook_top_host") or a.GetUserString("hook_bot_host")):
            n += 1
            if not a.GetUserString("hook_top_host") or not a.GetUserString("hook_bot_host"):
                miss += 1
    return ("PASS" if n and not miss else ("INFO" if not n else "FAIL"), "걸림 기록이 있는 갈고리철근 %d개, 기록 누락 %d" % (n, miss))


@rule("GATE", "앱 게이트 G1~G5에 계획되지 않은 FAIL 이 없다", "앱 기본 규칙")
def r_gates(ctx):
    txt = ""
    f = Path(ctx["work"]) / "게이트출력.txt"
    if f.exists():
        txt = f.read_text(encoding="utf-8")
    un = [int(x) for x in re.findall(r"unplanned (\d+)", txt)]
    return ("PASS" if un and all(v == 0 for v in un) else "FAIL", "게이트 %d개, 계획되지 않은 FAIL %s" % (len(un), un))


@rule("G48-2", "간섭(철근 중심선 거리 < 지름 평균)을 검사한다(회피는 별도 규칙 정의 후)", "사용자 2026-11-05")
def r_interf(ctx):
    f = Path(ctx["work"]) / "간섭검사.json"
    if not f.exists():
        return ("TODO", "간섭검사.json 없음")
    j = json.loads(f.read_text(encoding="utf-8"))
    return ("INFO", "철근 %d개, 간섭 %d쌍(조정 전·후 비교용)" % (j["bars"], j["pairs"]))


@rule("G47", "철근은 재료표 형상 스케치와 치수에서 직접 만든다(고정 모양 코드 대체 중)", "사용자 2026-11-05")
def r_shape(ctx):
    import shape_builder as SB
    r = SB.check_all(ctx["table_dxf"])
    ok = sum(1 for x in r if x["판정"] == "형상=표 L")
    return ("INFO", "형상+치수로 표 L 재현 %d/%d, 못 만드는 형식 %d" % (ok, len(r), sum(1 for x in r if x["판정"] == "미지원")))


@rule("G49", "재료표 전수 대조: 형식·열 위치와 무관하게 본수x길이=총길이로 모든 표 행을 읽어 모델 마크별 길이와 비교하고 원인 후보를 분류한다", "사용자 2026-11-06")
def r_table_generic(ctx):
    f = Path(ctx["work"]) / "재료표전수대조.json"
    if not f.exists():
        return ("TODO", "재료표전수대조.json 없음(run_all 3g)")
    j = json.loads(f.read_text(encoding="utf-8"))
    ok = sum(1 for x in j if x["판정"] == "일치")
    bad = [x["mark"] for x in j if x["판정"] != "일치"]
    return ("INFO", "표 행 %d개 중 일치 %d, 확인 필요 %d(%s)" % (len(j), ok, len(bad), ", ".join(bad[:12])))


@rule("G50", "모델에서 도면 만드는 순서(선 뽑기→한 장에 모으기→치수·문자·해치→내보내기)는 data/drawing_workflow.json 이 원본", "사용자 2026-11-04·06")
def r_drawing_workflow(ctx):
    import drawing_workflow as DW
    st = DW.status()
    if st["problems"]:
        return ("FAIL", "; ".join(st["problems"]))
    return ("INFO", "단계 구현 %d/%d (%s)" % (st["done"], st["total"], ", ".join("%d %s=%s" % x for x in st["steps"])))


def check_code_nodes(tree):
    """검사 항목 번호로 쓰인 문자열 리터럴의 id 집합: flag/check/info/row 호출의 첫 인자, check= 키워드·dict 값. 철근 마크가 아니라 검사 번호다."""
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            fn = n.func.id if isinstance(n.func, ast.Name) else (n.func.attr if isinstance(n.func, ast.Attribute) else "")
            if fn in ("flag", "check", "info", "row") and n.args and isinstance(n.args[0], ast.Constant):
                skip.add(id(n.args[0]))
            for kw in n.keywords:
                if kw.arg == "check" and isinstance(kw.value, ast.Constant):
                    skip.add(id(kw.value))
    return skip


def _hardcode_count():
    """생산 경로(run_all 이 쓰는 코드)에서 문자열 리터럴로 쓰인 마크 번호 수. 옛 일회용 스크립트는 제외. docstring·주석은 세지 않는다."""
    import ast
    code = HERE.parent.parent / "교각모델링앱"
    core = [(code / "engine" / "rhino", "*.py"), (code / "engine" / "rhino" / "checks", "*.py"), (code / "engine", "*.py"), (code / "tools", "new_pier_from_drawings.py"),
            (code / "tools", "coping_marks_from_table.py"), (code / "tools", "run_all.py"), (code / "tools", "rhino_*.py"), (HERE, "*.py")]
    skip = {"rules_registry.py", "rule_cases.py", "issues.py"}
    pat = re.compile(r"^[CBPSU][A-Z]?\d{1,2}(-\d)?$")
    per = {}
    for root, glob in core:
        for f in sorted(Path(root).glob(glob)):
            if f.name in skip or "audit" in f.name or "review" in f.name or f.name.startswith(("make_", "daehoji", "migrate", "verify", "check_")):
                continue
            try:
                tree = ast.parse(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            skip_ = check_code_nodes(tree)
            n = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and pat.match(node.value) and id(node) not in skip_)
            if n:
                per[f.relative_to(code.parent).as_posix()] = n
    return per


BASELINE = HERE.parent / "data" / "hardcode_baseline.json"


@rule("GEN", "코드에 특정 교량의 마크 번호(C12·B9·P3 …)를 박지 않는다 — 어떤 도면이 들어와도 같은 코드로 만들어지게 (최종 목표). 이전 기록보다 늘어나면 FAIL", "사용자 2026-11-05 (가장 큰 목표)", kind="code")
def r_hardcode(ctx):
    per = _hardcode_count()
    tot = sum(per.values())
    top = sorted(per.items(), key=lambda kv: -kv[1])[:5]
    base = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else None
    msg = "생산 경로 마크 번호 문자열 %d개 / 파일 %d개 (많은 순: %s)" % (tot, len(per), ", ".join("%s %d" % (k.split("/")[-1], v) for k, v in top))
    if base is None:
        return ("INFO", msg + " — 기준선 없음(--baseline-update 로 기록)")
    if tot > base["total"]:
        return ("FAIL", msg + " — 기준선 %d 보다 늘었다(하드코딩 증가 금지)" % base["total"])
    return ("PASS" if tot == 0 else "INFO", msg + " — 기준선 %d 대비 %+d" % (base["total"], tot - base["total"]))


@rule("CONFIRM", "도면↔도면·도면↔모델 불일치와 가정(템플릿 값)은 이미지와 함께 사용자 확인을 받는다. 확인 안 된 항목이 있으면 FAIL (추정·가정으로 채우지 않는다)", "사용자 2026-11-05")
def r_confirm(ctx):
    f = Path(ctx["work"]) / "확인요청" / "확인요청.json"
    if not f.exists():
        return ("FAIL", "확인요청.json 없음 — issue_images.py 가 실행되지 않음")
    iss = json.loads(f.read_text(encoding="utf-8"))
    un = [i for i in iss if not i.get("decision")]
    by = {}
    for i in un:
        by[i["kind"]] = by.get(i["kind"], 0) + 1
    return ("PASS" if not un else "FAIL", "전체 %d건 중 미확인 %d건 %s — 확인요청.md 와 이미지에서 확인 후 `python issue_images.py --decide <기록> <번호> <결정>`" % (len(iss), len(un), by))


@rule("NOASSUME", "모델 객체의 근거(src)에 추론·가정 표시가 남아 있으면 안 된다(도면 -> 규칙·지침·엑셀 -> 확인 순서)", "사용자 2026-11-05")
def r_noassume(ctx):
    m, lay = _models(ctx)
    n = 0
    marks = {}
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, ""):
            src = a.GetUserString("src") or ""
            if "추론" in src or "가정" in src or "hitl" in src.lower():
                n += 1
                marks[a.GetUserString("mark")] = marks.get(a.GetUserString("mark"), 0) + 1
    return ("PASS" if n == 0 else "FAIL", "추론·가정 표시가 남은 철근 %d개 (마크 %s)" % (n, dict(sorted(marks.items(), key=lambda kv: -kv[1])[:8])))


@rule("REVIEW", "도면 전체를 먼저 검토하고(읽지 않은 철근 요소 0) 도면끼리 비교한 뒤 모델을 만든다", "사용자 2026-11-05")
def r_review(ctx):
    f = Path(ctx["work"]) / "도면검토" / "도면검토.json"
    if not f.exists():
        return ("FAIL", "도면검토.json 없음 — 모델 생성 전에 drawing_review.py 를 실행하지 않았다")
    j = json.loads(f.read_text(encoding="utf-8"))
    rebar = [u for u in j["unread"] if "RBAR" in u["layer"]]
    n_reb = sum(u["count"] for u in rebar)
    n_all = sum(u["count"] for u in j["unread"])
    miss = j.get("marks_missing_in_views", [])
    extra = j.get("marks_not_in_table", [])
    bad = n_reb > 0 or extra
    return ("FAIL" if bad else "PASS", "읽지 않은 철근 요소 %d개(전체 읽지 않은 요소 %d개), 재료표 마크 중 도면 호출선 없음 %s, 도면에만 있는 마크 %s" % (n_reb, n_all, miss, extra))


@rule("DESIGNER", "도면이 수정되지 않았을 수도 있는 항목(도면끼리 다른 값·표기 누락)은 안전측으로 임시 적용하고 설계자 체크 목록에 남긴다 — 설계자 확인 전에는 닫지 않는다", "사용자 2026-11-06")
def r_designer(ctx):
    f = Path(ctx["work"]) / "확인요청" / "확인요청.json"
    if not f.exists():
        return ("TODO", "확인요청.json 없음")
    iss = json.loads(f.read_text(encoding="utf-8"))
    dc = [i for i in iss if i.get("designer_check")]
    return ("INFO", "설계자 체크 대기 %d건 (엑셀 '설계자 체크' 시트): %s" % (len(dc), ", ".join(i["id"] for i in dc[:8]) + (" …" if len(dc) > 8 else "")))


todo("G42-r", "기초 층 높이는 도면 두께·지름·다리 길이로 피복 100 재계산(템플릿 값 금지)", "사용자 2026-11-05", "게이트 G3 layer_z 기대값으로 간접 점검 중 — 독립 검사 미구현")
todo("G46", "이음장 J: 도면에 있으면 도면, 없으면 엑셀 표 계산(더하는 J 는 표 L 에 없음)", "사용자 2026-11-05", "길이 대조(G44-45)에 반영됨 — 도면 J 가 있는 교량은 미검증")
todo("R-REPORT", "보고 방에는 최종 모델과 소요시간만, 이력·증거는 DOC/04_실행", "사용자 2026-11-05", "복사 코드(run_all --report)에 반영됨, 사후 점검 미구현")
todo("G48-1", "1단계 도면 그대로 그린 결과와 2단계 간섭 회피 결과를 따로 보존한다", "사용자 2026-11-05", "미구현(백로그)")


@rule("G40-b", "주철근은 중심 피복 유지, 갈고리·띠로 묶는 철근이 아닌 철근은 주철근 안쪽에 둔다(곡천교 결정 D5)", "사용자 2026-11-11")
def r_inside_main(ctx):
    """구조읽기.json(환경변수 STRUCT_JSON)이 있으면 model_quality_audit.cover_audit 로 마크별 중심 피복을 재서, 역할이 bar(주철근 포함·갈고리·띠 제외)인 마크가 피복선 안쪽에 있는지 본다."""
    import os
    sj = os.environ.get("STRUCT_JSON")
    if not sj or not Path(sj).exists():
        return ("TODO", "환경변수 STRUCT_JSON(구조읽기.json) 없음 — 구조 경계가 있어야 피복선을 잴 수 있다")
    import json as _j
    import model_quality_audit as MQ
    import rebar_roles as RR2
    import text_table_reader as TT2
    S = _j.loads(Path(sj).read_text(encoding="utf-8"))
    cov = MQ.cover_audit(S, ctx["model"])
    rows = TT2.read_tables(ctx["table_dxf"]) if ctx.get("table_dxf") else []
    roles = RR2.roles(rows, ctx.get("member_len") or {}) if rows else {}
    bad = []
    for mk, v in cov.items():
        role = roles.get(mk, {}).get("role", "bar")
        if role in ("bar", "main") and v["min"] < 99.0:
            bad.append((mk, v["min"]))
    return ("PASS" if not bad else "FAIL", "역할 bar·main 마크 %d개 점검, 중심 피복 99 mm 미만 %s" % (len(cov), bad[:8]))


def run_all(ctx):
    out = []
    for r in RULES:
        try:
            st, detail = r["fn"](ctx)
        except Exception as e:
            st, detail = "FAIL", "검사 실행 오류: %s" % e
        out.append(dict(id=r["id"], title=r["title"], source=r["source"], status=st, detail=detail))
    return out


def to_md(results=None):
    md = ["# 규칙 코드목록 (자동 생성 — 손으로 고치지 않는다)", "", "`rules_registry.py` 의 등록 규칙 %d개." % len(RULES), "",
          "| 번호 | 규칙 | 출처 | 검사 |", "|---|---|---|---|"]
    for r in RULES:
        md.append("| %s | %s | %s | %s |" % (r["id"], r["title"], r["source"], "코드로 검사" if r["kind"] != "todo" else "TODO(검사 미구현)"))
    if results:
        md += ["", "## 마지막 실행 결과", "", "| 번호 | 상태 | 상세 |", "|---|---|---|"] + ["| %s | %s | %s |" % (x["id"], x["status"], x["detail"]) for x in results]
    return "\n".join(md)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--baseline-update" in sys.argv:
        per = _hardcode_count()
        import time
        BASELINE.write_text(json.dumps(dict(date=time.strftime("%Y-%m-%d %H:%M"), total=sum(per.values()), per_file=per, history=(json.loads(BASELINE.read_text(encoding="utf-8")).get("history", []) if BASELINE.exists() else []) + [[time.strftime("%Y-%m-%d %H:%M"), sum(per.values())]]), ensure_ascii=False, indent=1), encoding="utf-8")
        print("기준선 기록:", sum(per.values()), "개 /", len(per), "파일")
    elif "--md" in sys.argv:
        Path(sys.argv[sys.argv.index("--md") + 1]).write_text(to_md(), encoding="utf-8")
        print("저장:", sys.argv[sys.argv.index("--md") + 1])
    else:
        a = sys.argv
        ctx = dict(model=a[1], table_dxf=a[2], dxf1=a[3], gates_dir=a[4], work=a[5], expected=a[6] if len(a) > 6 else None, member_len=json.loads(a[7]) if len(a) > 7 else {}, jv=json.loads(a[8]) if len(a) > 8 else {})
        for x in run_all(ctx):
            print("%-8s %-5s %s" % (x["id"], x["status"], x["detail"]))
