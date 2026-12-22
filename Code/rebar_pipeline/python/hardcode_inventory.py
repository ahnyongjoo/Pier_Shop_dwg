# -*- coding: utf-8 -*-
"""하드코딩 현황 전수 조사 -> 엑셀 (사용자 요청 2026-11-06: 4개교 철근 수정하면서 코드 속 하드코딩이 얼마나 되는지 엑셀표로).
Code/ 아래 모든 .py 를 ast 로 읽어 문자열·숫자 리터럴을 센다(주석·docstring 제외). 종류:
  1 마크 번호      'C12'·'B9'·'P3-1' 처럼 특정 철근 마크를 코드에 박은 문자열
  2 교량 이름      운곡·옥성·산외·Ramp·새재·대호지·광주·완도·울산 이 들어간 문자열(교량 전용 코드라는 표시)
  3 절대 경로      'D:\\...' 처럼 컴퓨터·폴더가 박힌 문자열
  4 치수형 숫자    100 이상 숫자 리터럴(좌표·길이·높이 후보, 흔한 값 제외)
영역: 생산경로(run_all 이 쓰는 코드) / 4개교 철근 수정·검토 도구 / 교량별 판독 코드 / 앱 기타 / 기타.
사용: python hardcode_inventory.py <출력 xlsx>"""
import ast
import collections
import json
import re
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

HERE = Path(__file__).resolve().parent
CODE = HERE.parent.parent
MARK = re.compile(r"^[CBPSU][A-Z]?\d{1,2}(-\d)?$")
BRIDGE = re.compile(r"운곡|옥성|산외|Ramp|램프|새재|대호지|광주|완도|울산|ungok|okseong|sanoe|daehoji", re.I)
PATH = re.compile(r"^[A-Za-z]:[\\/]")
COMMON = {100, 180, 200, 250, 255, 360, 500, 1000, 1024, 2000, 4000}   # 흔히 쓰는 값(각도·색·크기·간격)은 치수 후보에서 뺀다
SKIP_DIR = {"backup", "_휴지통", "__pycache__", "node_modules", ".git", "worktrees", "_이전"}

CORE = [("교각모델링앱/engine/rhino", None), ("교각모델링앱/engine", None), ("교각모델링앱/tools/new_pier_from_drawings.py", None),
        ("교각모델링앱/tools/coping_marks_from_table.py", None), ("교각모델링앱/tools/run_all.py", None), ("교각모델링앱/tools/rhino_", None), ("rebar_pipeline/python", None)]
FIX = ("검토수정/", "review_pipeline/", "tools/", "교각모델링/", "pier-program/", "rhino_mcp/")


def area(rel):
    name = rel.split("/")[-1]
    for c, _ in CORE:
        if rel.startswith(c):
            # rules_registry GEN 기준선(data/hardcode_baseline.json)과 같은 제외 기준을 쓴다
            if name in ("rules_registry.py", "rule_cases.py", "issues.py") or "audit" in name or "review" in name or name.startswith(("make_", "daehoji", "migrate", "verify", "check_")):
                return "기타(일회용·검토 문서 생성)"
            return "생산경로(run_all)"
    if any(rel.startswith(f) for f in FIX):
        return "4개교 철근 수정·검토 도구"
    if "판독" in rel.split("/")[0]:
        return "교량별 판독 코드"
    if rel.startswith("교각모델링앱/"):
        return "앱 기타(웹·테스트·보조)"
    return "기타"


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


def docstring_nodes(tree):
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.body:
            b = node.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                ids.add(id(b.value))
    return ids


def scan_file(f):
    src = f.read_text(encoding="utf-8", errors="replace")
    rows = []
    try:
        tree = ast.parse(src)
    except Exception:
        # 파이썬 2(IronPython) 문법 등 ast 실패 -> 줄 단위로 따옴표 문자열만 센다
        for i, line in enumerate(src.splitlines(), 1):
            for m in re.finditer(r"""(["'])([^"'\n]{1,60})\1""", line):
                s = m.group(2)
                if MARK.match(s):
                    rows.append((i, "마크 번호", s))
                elif PATH.match(s):
                    rows.append((i, "절대 경로", s))
                elif BRIDGE.search(s):
                    rows.append((i, "교량 이름", s[:40]))
        return src.count("\n") + 1, rows, False
    doc = docstring_nodes(tree) | check_code_nodes(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and id(node) not in doc:
            v = node.value
            ln = getattr(node, "lineno", 0)
            if isinstance(v, str):
                if MARK.match(v):
                    rows.append((ln, "마크 번호", v))
                elif PATH.match(v):
                    rows.append((ln, "절대 경로", v[:60]))
                elif BRIDGE.search(v) and len(v) <= 80:
                    rows.append((ln, "교량 이름", v[:40]))
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) >= 100 and abs(v) not in COMMON:
                rows.append((ln, "치수형 숫자", repr(v)))
    return src.count("\n") + 1, rows, True


def collect():
    files = []
    for f in sorted(CODE.rglob("*.py")):
        parts = set(f.relative_to(CODE).parts)
        if parts & SKIP_DIR:
            continue
        rel = f.relative_to(CODE).as_posix()
        lines, rows, ok = scan_file(f)
        cnt = collections.Counter(k for _, k, _ in rows)
        files.append(dict(rel=rel, area=area(rel), lines=lines, ok=ok, m=cnt["마크 번호"], b=cnt["교량 이름"], p=cnt["절대 경로"], n=cnt["치수형 숫자"], rows=rows))
    return files


PLAN = [
    ("마크 번호", "코드에 'C12'·'B9' 같은 마크를 박는 대신, 재료표 형식 + data/shape_roles.json 의 역할(주철근·전단철근·루프·링·갈고리)과 걸림 관계(rebar_roles.py)로 판정", "일부 진행(rebar_roles, j_rule, cover_check, coping_marks_from_table)"),
    ("교량 이름", "교량 이름은 입력 인자(작업 폴더·기록 이름)로만 받고 코드에는 쓰지 않는다. 교량 전용 코드는 일반화 대상 또는 일회용으로 분리", "미진행"),
    ("절대 경로", "경로는 설정 파일·명령 인자로 받는다(run_all.py 는 인자 방식). 고정 경로 제거", "run_all 은 완료, 옛 도구 미진행"),
    ("치수형 숫자", "좌표·길이·높이는 도면(DXF)·재료표·일반도에서 읽고, 규칙값은 data/*.json 으로 옮긴다(굽힘 반지름·기초 규칙값은 완료)", "일부 진행(bend_radius_kds.json, footing_rules.json)"),
]


def write(files, out):
    wb = openpyxl.Workbook()
    H = PatternFill("solid", fgColor="305496")
    HF = Font(bold=True, color="FFFFFF")

    def head(ws, cols, widths):
        ws.append(cols)
        for c in ws[1]:
            c.font = HF
            c.fill = H
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for w, col in zip(widths, "ABCDEFGHIJKLMN"):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"

    tot = collections.Counter()
    by_area = collections.defaultdict(lambda: collections.Counter())
    for f in files:
        by_area[f["area"]]["파일"] += 1
        by_area[f["area"]]["줄"] += f["lines"]
        for k, key in (("m", "마크 번호"), ("b", "교량 이름"), ("p", "절대 경로"), ("n", "치수형 숫자")):
            by_area[f["area"]][key] += f[k]
            tot[key] += f[k]
        if f["m"] + f["b"] + f["p"] + f["n"]:
            by_area[f["area"]]["하드코딩 있는 파일"] += 1
    ws = wb.active
    ws.title = "요약"
    head(ws, ["영역", "파일 수", "하드코딩 있는 파일", "줄 수", "마크 번호", "교량 이름", "절대 경로", "치수형 숫자", "합계", "100줄당"], [34, 9, 14, 10, 11, 11, 11, 12, 10, 9])
    order = ["생산경로(run_all)", "4개교 철근 수정·검토 도구", "교량별 판독 코드", "앱 기타(웹·테스트·보조)", "기타(일회용·검토 문서 생성)", "기타"]
    for a in order:
        c = by_area.get(a)
        if not c:
            continue
        s = c["마크 번호"] + c["교량 이름"] + c["절대 경로"] + c["치수형 숫자"]
        ws.append([a, c["파일"], c["하드코딩 있는 파일"], c["줄"], c["마크 번호"], c["교량 이름"], c["절대 경로"], c["치수형 숫자"], s, round(100.0 * s / max(1, c["줄"]), 1)])
    s_all = sum(tot.values())
    ws.append(["전체", sum(1 for _ in files), sum(1 for f in files if f["m"] + f["b"] + f["p"] + f["n"]), sum(f["lines"] for f in files), tot["마크 번호"], tot["교량 이름"], tot["절대 경로"], tot["치수형 숫자"], s_all,
               round(100.0 * s_all / max(1, sum(f["lines"] for f in files)), 1)])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    base = HERE.parent / "data" / "hardcode_baseline.json"
    r0 = ws.max_row + 2
    ws.cell(r0, 1, "생산경로 마크 번호 기준선(rules_registry GEN)").font = Font(bold=True)
    if base.exists():
        b = json.loads(base.read_text(encoding="utf-8"))
        ws.cell(r0 + 1, 1, "기록 시각 %s — %d개" % (b["date"], b["total"]))
        for i, (t, n) in enumerate(b.get("history", [])):
            ws.cell(r0 + 2 + i, 1, "이력 %s" % t)
            ws.cell(r0 + 2 + i, 2, n)
    ws.cell(r0 + 6, 1, "읽는 법: '마크 번호'는 특정 교량의 철근 번호를 코드에 박은 것(최대 목표는 0). '치수형 숫자'는 좌표·길이 후보라 규칙값·단위 환산도 섞여 있다(과대 계상 가능).").alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=r0 + 6, start_column=1, end_row=r0 + 6, end_column=10)
    ws.row_dimensions[r0 + 6].height = 36

    w2 = wb.create_sheet("파일별")
    head(w2, ["파일", "영역", "줄 수", "마크 번호", "교량 이름", "절대 경로", "치수형 숫자", "합계", "100줄당", "우선순위", "ast 파싱"], [64, 28, 8, 9, 9, 9, 11, 8, 8, 9, 9])
    for f in sorted(files, key=lambda x: -(x["m"] * 3 + x["b"] * 2 + x["p"] * 2 + x["n"])):
        s = f["m"] + f["b"] + f["p"] + f["n"]
        if not s:
            continue
        pri = "상" if (f["area"].startswith("생산") and (f["m"] >= 10)) else ("중" if f["m"] >= 10 or f["area"].startswith("생산") else "하")
        w2.append([f["rel"], f["area"], f["lines"], f["m"], f["b"], f["p"], f["n"], s, round(100.0 * s / max(1, f["lines"]), 1), pri, "정상" if f["ok"] else "문법 실패(줄 단위 집계)"])

    w3 = wb.create_sheet("마크 번호별")
    head(w3, ["마크", "코드에 박힌 횟수", "파일 수", "대표 파일"], [10, 14, 9, 60])
    mc = collections.defaultdict(lambda: [0, collections.Counter()])
    for f in files:
        for ln, k, v in f["rows"]:
            if k == "마크 번호":
                mc[v][0] += 1
                mc[v][1][f["rel"]] += 1
    for mk, (n, fl) in sorted(mc.items(), key=lambda kv: -kv[1][0]):
        w3.append([mk, n, len(fl), fl.most_common(1)[0][0]])

    w4 = wb.create_sheet("교량 전용 코드")
    head(w4, ["파일", "영역", "교량 이름 문자열 수", "예"], [64, 28, 12, 50])
    for f in sorted(files, key=lambda x: -x["b"]):
        if f["b"]:
            ex = next((v for _, k, v in f["rows"] if k == "교량 이름"), "")
            w4.append([f["rel"], f["area"], f["b"], ex])

    w5 = wb.create_sheet("줄이는 방법")
    head(w5, ["종류", "대체 방법(코드화 방향)", "진행 상태"], [14, 100, 40])
    for r in PLAN:
        w5.append(list(r))
        w5.cell(w5.max_row, 2).alignment = Alignment(wrap_text=True)
        w5.row_dimensions[w5.max_row].height = 48

    w6 = wb.create_sheet("상세(상위 파일 줄별)")
    head(w6, ["파일", "줄", "종류", "값"], [64, 8, 12, 40])
    n = 0
    top = sorted(files, key=lambda x: -(x["m"] + x["b"] + x["p"]))[:25]
    for f in top:
        for ln, k, v in f["rows"]:
            if k != "치수형 숫자":
                w6.append([f["rel"], ln, k, v])
                n += 1
                if n >= 4000:
                    break
        if n >= 4000:
            break
    # 4개교 수정 규칙 전환표(data/fix_catalog.json): 우리가 4개교에서 고친 철근·규칙이 지금 일반 코드인지, 교량 전용 후처리인지
    cat = json.loads((HERE.parent / "data" / "fix_catalog.json").read_text(encoding="utf-8"))["항목"]
    byrel = {f["rel"]: f for f in files}
    w7 = wb.create_sheet("4개교 수정 규칙 전환표", 1)
    head(w7, ["번호", "교량", "수정 항목", "대상 마크", "상태", "구현 위치", "구현 파일의 마크 번호 하드코딩 합", "일반화 방법", "다음 작업"], [14, 18, 44, 18, 14, 52, 14, 52, 52])
    fills = {"일반화 완료": "C6E0B4", "일부 일반화": "FFE699", "미전환": "F8CBAD", "취소": "D9D9D9", "미확인": "BDD7EE"}
    for it in cat:
        hc = 0
        impl = []
        for f_ in it["구현"]:
            key = f_.split("(")[0].strip()
            hit = [v for k, v in byrel.items() if k.endswith(key.replace("python/", "").replace("engine/", "").replace("tools/", "")) or k.endswith(key)]
            if hit:
                hc += sum(h["m"] for h in hit[:1])
            impl.append(f_)
        w7.append([it["id"], it["교량"], it["항목"], it["마크"], it["상태"], chr(10).join(impl), hc, it["방법"], it["다음"]])
        r_ = w7.max_row
        w7.cell(r_, 5).fill = PatternFill("solid", fgColor=fills.get(it["상태"], "FFFFFF"))
        for c_ in range(1, 10):
            w7.cell(r_, c_).alignment = Alignment(wrap_text=True, vertical="top")
        w7.row_dimensions[r_].height = 62
    cnt = collections.Counter(i["상태"] for i in cat)
    w7.append([])
    w7.append(["집계", "", "", "", ", ".join("%s %d" % kv for kv in cnt.items())])
    wb.save(str(out))
    return dict(total=tot, by_area={a: dict(c) for a, c in by_area.items()})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    files = collect()
    r = write(files, sys.argv[1])
    print("파일 %d개 스캔, 합계 %s" % (len(files), dict(r["total"])))
    for a, c in r["by_area"].items():
        print("  %-30s 파일 %3d  마크 %4d  교량이름 %4d  경로 %3d  치수 %5d" % (a, c.get("파일", 0), c.get("마크 번호", 0), c.get("교량 이름", 0), c.get("절대 경로", 0), c.get("치수형 숫자", 0)))
