# -*- coding: utf-8 -*-
"""여러 교량의 재료표 전수 대조를 한 엑셀로. 사용: python table_generic_xlsx.py 작업목록.json 결과.xlsx
작업목록.json = [{"교량": 이름, "모델": 3dm 경로, "dxf": [재료표 dxf 경로...], "J": {마크: J}(선택)}, ...]  — 교량 이름·마크는 코드에 없다."""
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent))
import table_generic as TG

COLS = ["마크", "직경", "형식", "본수(표)", "표 L(mm)", "표 총길이(m)", "표 치수 칸(mm)", "표 자체 일관성", "상세 글자 공식", "모델 조각수", "모델 총길이(m)", "바당 차 모서리(mm)", "바당 차 곡선(mm)", "판정", "원인 후보"]
W = [8, 7, 8, 9, 10, 12, 30, 22, 18, 10, 13, 14, 14, 12, 60]
FILL = {"일치": "C6E0B4", "길이 다름": "F8CBAD", "모델에 없음": "D9D9D9", "표 행 읽기 실패": "FFE699"}
NOTES = ["본수 x 길이 = 총길이 관계로 재료표 행을 읽는다(열 위치·머리글 무관). 한 행에 표가 나란히 두 개면 마크+직경 위치에서 나눈다.",
         "바당 차 = (모델 마크 철근 총길이 - 본수 x 표 L) / 본수. 모서리 기준 = 굽힘 호를 모서리로 환원한 길이(표 길이의 정의), 곡선 기준 = 실제 곡선 길이. 둘 중 작은 쪽이 1.6 mm 이내면 일치.",
         "원인 후보는 규칙으로 붙인 분류이며 확정이 아니다(확인 순서용). 조각 수가 본수의 정수배면 한 철근이 겹침(J) 등으로 나뉜 것.",
         "표 자체 일관성은 표에 치수 칸(A·B·C…)이 있는 도면에서만 의미가 있다. 치수 칸이 없는 표는 비어 있다."]


def run(jobs, out):
    wb = openpyxl.Workbook()
    sm = wb.active
    sm.title = "요약"
    sm.append(["교량", "모델", "표 마크 수", "일치", "길이 다름", "모델에 없음", "표 행 읽기 실패"])
    allrows = {}
    for j in jobs:
        jv = [float(v) for v in (j.get("J") or {}).values() if isinstance(v, (int, float))]
        res = TG.audit(j["모델"], j["dxf"], jv)
        allrows[j["교량"]] = res
        cnt = {k: sum(1 for x in res if x["판정"] == k) for k in FILL}
        sm.append([j["교량"], j["모델"], len(res), cnt["일치"], cnt["길이 다름"], cnt["모델에 없음"], cnt["표 행 읽기 실패"]])
        ws = wb.create_sheet(j["교량"][:30])
        ws.append(COLS)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="305496")
        for x in res:
            ws.append([x["mark"], x["dia"], x["type"], x["n"], x["L_mm"], x["table_total_m"], ", ".join("%g" % v for v in (x.get("표치수") or [])), x.get("표_일관성"), x.get("길이공식"), x.get("조각수"), x.get("모델_총길이_m"), x.get("바당_차_모서리"), x.get("바당_차_곡선"), x["판정"], x.get("원인")])
            ws.cell(ws.max_row, 14).fill = PatternFill("solid", fgColor=FILL.get(x["판정"], "FFFFFF"))
        for i, w in enumerate(W):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
        ws.freeze_panes = "A2"
    for i, w in enumerate([22, 80, 10, 8, 10, 12]):
        sm.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    n = wb.create_sheet("읽는 법")
    for t in NOTES:
        n.append([t])
        n.cell(n.max_row, 1).alignment = Alignment(wrap_text=True)
    n.column_dimensions["A"].width = 140
    wb.save(out)
    return allrows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), sys.argv[2])
    for k, v in r.items():
        print(k, len(v), "일치", sum(1 for x in v if x["판정"] == "일치"))
