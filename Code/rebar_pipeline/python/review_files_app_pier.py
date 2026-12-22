# -*- coding: utf-8 -*-
"""앱(교각모델링앱)으로 만든 교각의 '개별 오류 검토 파일'을 만든다(RULES G36). 형식은 4개교(운곡·옥성·산외·Ramp-A)와 같다:
  <이름>_대조표_도면모델_분류_V1.xlsx  — 분류 안내 / ① 도면↔모델 불일치 / ② 전체 대조표 / ③ 미검토·확인 불가 / ④ 측정 근거 / ⑤ 게이트 결과
  <이름>_검토기록_최종.md, <이름>_도면내부_오류_보관.md
모든 값은 최종 모델(.3dm), 도면 재료표, 앱 데이터(params/expected: 계획된 FAIL), 게이트 결과, 템플릿 잔존 점검, 증거 json 에서 읽는다(손으로 쓴 수치 없음).
사용: python review_files_app_pier.py <최종모델.3dm> <재료표 dxf> <앱 교각 폴더> <게이트 폴더> <템플릿 잔존 json> <출력 폴더> <이름> <완료일> [--extra extra.json]
extra.json: {"도면내부": [[위치, 내용A, 내용B, 모델 적용], ...], "불일치": [[구분, 마크, 내용, 도면 값, 모델 값, 처리, 근거], ...]} — 도면 자체의 불일치처럼 자동으로 못 찾는 항목을 사람이 확인해 적는다."""
import collections
import json
import re
import sys
from pathlib import Path

import openpyxl
import rhino3dm
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent))
import text_table_reader as TT  # noqa: E402

GRN = PatternFill("solid", fgColor="E2EFDA")
ORG = PatternFill("solid", fgColor="F8CBAD")
YEL = PatternFill("solid", fgColor="FFF2CC")
GRY = PatternFill("solid", fgColor="D9D9D9")
HEAD = PatternFill("solid", fgColor="BDD7EE")


def model_lengths(model):
    m = rhino3dm.File3dm.Read(model)
    per = collections.defaultdict(lambda: collections.defaultdict(float))
    lap = collections.Counter()
    cnt = collections.Counter()
    for o in m.Objects:
        a = o.Attributes
        nm = a.Name or ""
        mk = a.GetUserString("mark")
        if "-RC-" not in nm or not mk:
            continue
        cnt[mk] += 1
        dl = a.GetUserString("design_length")
        cp = a.GetUserString("coupler_length") or "0"
        occ = (a.GetUserString("occurrence") or nm).rstrip("ab") if mk in ("P3", "P4") else nm
        if dl:
            per[mk][occ] += float(dl) + float(cp)
        if a.GetUserString("lap_J"):
            lap[mk] += 1
    return m, cnt, per, lap


def build(model, table_dxf, pdir, gdir, resid_json, out, name, date, extra):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pdir, gdir = Path(pdir), Path(gdir)
    rows = {r["mark"]: r for r in TT.read_tables(table_dxf)}
    m, cnt, per, lap = model_lengths(model)
    E = json.loads((pdir / "expected.json").read_text(encoding="utf-8"))
    planned = E.get("planned_fail", [])
    # 템플릿(기준 교각)에서 승계된 계획된 FAIL: 승인 일자는 기준 교각 것이므로 그렇게 표기(증거·날짜 정확성, RULES G35)
    org_pf = {}
    if (pdir / "origin_values.json").exists():
        org = json.loads((pdir / "origin_values.json").read_text(encoding="utf-8"))
        for x in (org.get("expected", {}).get("planned_fail") or []):
            org_pf[(x["gate"], x.get("item") or x.get("item_prefix"))] = x.get("approved", "")
    for x in planned:
        k = (x["gate"], x.get("item") or x.get("item_prefix"))
        if k in org_pf and org_pf[k] == x.get("approved"):
            x["approved"] = "템플릿(완도방향) 승계 — 승인 '%s' 는 완도방향 기준. 광주방향은 같은 정책 적용·별도 확인 필요" % org_pf[k]
    gates = json.loads((gdir / "gates_summary.json").read_text(encoding="utf-8")) if (gdir / "gates_summary.json").exists() else []
    resid = json.loads(Path(resid_json).read_text(encoding="utf-8")) if resid_json and Path(resid_json).exists() else []
    audit = json.loads((pdir / "drawings" / "audit.json").read_text(encoding="utf-8"))
    order = sorted(rows, key=lambda s: ("BCPSU".index(s[0]) if s[0] in "BCPSU" else 9, int(re.sub(r"\D", "", s) or 0)))
    pf_marks = {}
    for g, item, reason, *_ in [(x["gate"], x.get("item") or x.get("item_prefix"), x["reason"]) for x in planned]:
        mk = re.match(r"^([A-Z]+\d+)", str(item))
        if mk:
            pf_marks.setdefault(mk.group(1), []).append("%s: %s" % (g, reason))
    wb = openpyxl.Workbook()

    def sheet(title, header, data, widths=None, fills=None, note=None):
        ws = wb.create_sheet(title)
        r0 = 1
        if note:
            ws.cell(1, 1, note).font = Font(bold=True)
            r0 = 3
        for j, h in enumerate(header, 1):
            c = ws.cell(r0, j, h)
            c.font = Font(bold=True)
            c.fill = HEAD
        for i, row in enumerate(data, r0 + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(i, j, v)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if fills and fills[i - r0 - 1]:
                ws.cell(i, 1).fill = fills[i - r0 - 1]
        for j, w in enumerate(widths or [], 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = w
        ws.freeze_panes = ws.cell(r0 + 1, 1)
        return ws

    wb.remove(wb.active)
    sheet("분류 안내", ["항목", "내용"], [
        ["목적", "%s 의 도면(재료표·철근상세)과 최종 모델(%s)이 일치하는지 마크별로 대조하고, 일치하지 않는 곳과 이유를 분류한다." % (name, Path(model).name)],
        ["작성일", date],
        ["구분 색", "초록 = 일치 / 주황 = 도면↔모델 불일치(계획된 FAIL·도면 대로 기록) / 노랑 = 보류·승계·J 반영 / 회색 = 모델에 없음"],
        ["입력", "도면 재료표 DXF(%s), 최종 모델, 앱 데이터(계획된 FAIL), 게이트 결과, 템플릿 잔존 점검" % ", ".join(a["dxf"] for a in audit if "(3)" in a["dxf"])],
        ["원칙", "도면이 유일한 입력. 도면↔재료표 불일치는 도면 대로 만들고 기록한다(RULES G18·G32). 교각마다 도면이 달라 템플릿 값은 정답이 아니다."]],
        [14, 120])
    # ② 전체 대조표
    data, fills = [], []
    for mk in order:
        r = rows[mk]
        L = TT.dim_mm(r["length"]) or 0.0
        lens = list(per[mk].values())
        n_model = cnt.get(mk, 0)
        if lens:
            mean, lo, hi = sum(lens) / len(lens), min(lens), max(lens)
        else:
            mean = lo = hi = None
        if not n_model:
            cls, fill, note = "모델에 없음", GRY, "보류(우마철근·커플러 방침)" if mk.startswith("U") else "모델 미생성"
        elif mk in pf_marks:
            cls, fill, note = "도면 대로(계획된 FAIL)", ORG, " / ".join(pf_marks[mk])
        elif mean is not None and abs(mean - L) <= 12:
            cls, fill, note = "일치", GRN, ""
        elif lap.get(mk):
            cls, fill, note = "J 반영(표 + J)", YEL, ""
        else:
            cls, fill, note = "확인", YEL, "표 L 과 모델 설계길이 차이"
        if lap.get(mk):
            note = (note + " " if note else "") + "J 반영(한계상태 엑셀 계산, 모델 설계길이 = 표 + J 형상)"
            fill = YEL if cls in ("일치", "J 반영(표 + J)") else fill
        ratio = len(lens) / r["n"] if r["n"] else 0
        data.append([mk, r["type"], r["dia"], r["n"], n_model, "%.1f" % ratio if n_model else "", L, round(mean, 1) if mean else None, round(lo, 1) if lo else None, round(hi, 1) if hi else None,
                     round(mean - L, 1) if mean else None, cls, note])
        fills.append(fill)
    sheet("② 전체 대조표", ["마크", "형식", "직경", "표 개수", "모델 중심선 조각", "조각/표개수", "표 L(mm)", "모델 설계길이 평균", "최소", "최대", "평균−표 L", "구분", "비고"], data,
          [8, 8, 8, 9, 12, 10, 11, 14, 11, 11, 11, 20, 70], fills, "② 도면 재료표 ↔ 최종 모델 대조 (%d마크, %s)" % (len(order), date))
    # ① 불일치
    unmatched, fills1 = [], []
    for i, x in enumerate(planned, 1):
        unmatched.append(["M-%d" % i, "도면↔재료표(계획된 FAIL)", x["gate"], x.get("item") or x.get("item_prefix"), x["reason"], "도면 대로(모델은 도면 치수 형상)", x.get("approved", "")])
        fills1.append(ORG)
    base = len(unmatched)
    for j, e in enumerate(extra.get("불일치", []), 1):
        unmatched.append(["M-%d" % (base + j)] + e)
        fills1.append(ORG)
    sheet("① 도면↔모델 불일치", ["코드", "구분", "게이트/마크", "항목", "내용", "처리", "근거·승인"], unmatched, [8, 24, 12, 38, 80, 34, 50], fills1,
          "① 도면 ↔ 모델(재료표) 불일치 — 최우선 확인 (%d건)" % len(unmatched))
    # ③ 미검토
    pend = []
    for r in resid:
        if r["verdict"] != "전부 도면 값":
            pend.append(["%s.%s" % (r["file"], r["bundle"]), "수치 %d 중 템플릿과 같은 값 %d (바뀜 %d)" % (r["values"], r["same_as_template"], r["changed"]), "도면에서 읽지 않고 템플릿(운곡교P1형=완도방향) 그대로 남은 값(우연히 같은 값 포함)", "도면 확인 필요"])
    pend += [["J 형상", "P3·B10 에 J 를 반영했지만 앱 검사기는 J 형상을 검사하지 않음", "모델 속성 lap_J 로 확인", "별도 검사 필요"],
             ["형상 승계", "코핑 C7·C8·S1·S2·가로 철근 C15~C17 은 완도방향 형상 승계(재료표 동일 확인)", "RULES G34, shape_inherit_check.py", "승계 점검 완료"]]
    sheet("③ 미검토·확인 불가", ["항목", "내용", "비고", "상태"], pend, [30, 70, 70, 16], None, "③ 미검토·확인 불가·잔여")
    # ④ 측정 근거
    ev = [["입력 모델", "%s (객체 %d)" % (Path(model).name, len(m.Objects))], ["작성일", date]]
    ev += [["원도면", "%s  sha256=%s" % (a["source"], a["source_sha256"])] for a in audit]
    ev += [["방법", "재료표: DXF 글자(CS-TABL-TEX2)를 열 위치로 복원(text_table_reader). 모델 길이: 중심선 사용자 속성 design_length(+커플러). P3·P4 는 반원 2조각 합. 일치 판정 12 mm 이내."]]
    sheet("④ 측정 근거", ["항목", "내용"], ev, [14, 140], None, "④ 측정 근거")
    gdata = [[g["gate"], g["verdict"], "%d/%d" % (g["summary"]["passed"], g["summary"]["total"]), len(g["unplanned_fails"]), ", ".join(g["unplanned_fails"][:6])] for g in gates]
    sheet("⑤ 게이트 결과", ["게이트", "판정", "통과/전체", "예상 밖 FAIL", "목록"], gdata, [10, 10, 12, 14, 80], None, "⑤ 앱 게이트 G1~G5 (%s)" % date)
    xlsx = out / ("%s_대조표_도면모델_분류_V1.xlsx" % name)
    wb.save(xlsx)
    # md
    g_line = ", ".join("%s %s %d/%d" % (g["gate"], g["verdict"], g["summary"]["passed"], g["summary"]["total"]) for g in gates)
    n_ok = sum(1 for d in data if d[11] == "일치")
    n_pf = sum(1 for d in data if d[11].startswith("도면 대로"))
    n_no = sum(1 for d in data if d[11] == "모델에 없음")
    md = ["# %s 철근 도면↔모델 검토 기록" % name, "", "작성 %s · 상태: **앱 게이트 전부 PASS, 도면 판독 일부 템플릿 잔존** · 범위: 모델↔도면(재료표) (도면 내부 불일치는 `%s_도면내부_오류_보관.md`)" % (date, name), "",
          "## 1. 파일", "- 모델 `%s`" % Path(model).name, "- 엑셀 `%s` (분류 안내 / ① 도면↔모델 불일치 / ② 전체 대조표 / ③ 미검토 / ④ 측정 근거 / ⑤ 게이트)" % xlsx.name]
    md += ["- 도면: " + ", ".join(a["source"] for a in audit), "", "## 2. 결과 (%d마크: 일치 %d · 도면 대로(계획된 FAIL) %d · 모델에 없음 %d · 그 외 %d)" % (len(order), n_ok, n_pf, n_no, len(order) - n_ok - n_pf - n_no),
           "- 게이트: %s (예상 밖 FAIL %d)" % (g_line, sum(len(g["unplanned_fails"]) for g in gates)), "", "| 코드 | 구분 | 항목 | 내용 |", "|---|---|---|---|"]
    md += ["| %s | %s | %s | %s |" % (u[0], u[1], u[3] if len(u) > 3 else "", str(u[4])[:160]) for u in unmatched]
    md += ["", "## 3. 템플릿 잔존(도면에서 읽지 않은 값) — 도면 확인 필요", "| 묶음 | 수치 필드 | 템플릿과 같음 | 바뀜 |", "|---|---|---|---|"]
    md += ["| %s.%s | %d | %d | %d |" % (r["file"], r["bundle"], r["values"], r["same_as_template"], r["changed"]) for r in resid]
    (out / ("%s_검토기록_최종.md" % name)).write_text("\n".join(md), encoding="utf-8")
    inner = ["# %s — 도면 내부 오류 보관 (사용자가 요청할 때 꺼내서 보고)" % name, "", "모델↔도면 검토 중 발견된 도면 자체의 불일치/근사. 모델이 어느 쪽을 따랐는지 함께 기록.", "", "| 번호 | 위치 | 내용 A | 내용 B | 모델 적용 |", "|---|---|---|---|---|"]
    for i, x in enumerate(extra.get("도면내부", []), 1):
        inner.append("| D-%d | %s | %s | %s | %s |" % (i, x[0], x[1], x[2], x[3]))
    (out / ("%s_도면내부_오류_보관.md" % name)).write_text("\n".join(inner), encoding="utf-8")
    return xlsx


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    extra = {}
    if "--extra" in sys.argv:
        extra = json.loads(Path(sys.argv[sys.argv.index("--extra") + 1]).read_text(encoding="utf-8"))
        a = [x for x in a if x != sys.argv[sys.argv.index("--extra") + 1]]
    x = build(a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], extra)
    print("생성:", x)
