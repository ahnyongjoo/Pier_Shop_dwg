# -*- coding: utf-8 -*-
"""앱 내보내기·받기 공통 함수: 간섭 list 엑셀(이미지 포함), 사용자 결정 엑셀 읽기(받기)."""
import json
import os
import re
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as XI
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
THIN = Side(style="thin", color="9ec5a6")
BD = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
HF = PatternFill("solid", fgColor="a8dcb5")


def kind(m, n):
    if m[0] == "B":
        return "기초 B"
    if m[0] == "P":
        return "기둥 P"
    if m[0] == "C" and 13 <= n <= 19:
        return "코핑 수직전단철근"
    if m[0] == "S":
        return "받침 보강 S"
    return "코핑 종방향·기타"


def pair_kind(marks):
    a, b = marks.split("/")
    na, nb = int(re.sub(r"\D", "", a) or 0), int(re.sub(r"\D", "", b) or 0)
    ka, kb = kind(a, na), kind(b, nb)
    return ka + " 끼리" if ka == kb else " ↔ ".join(sorted({ka, kb}))


def interference_xlsx(proj, pier_jsons, out, img_dir):
    """pier_jsons: [(교각 이름, 간섭.json 경로)]"""
    os.makedirs(img_dir, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "요약"
    ws0["A1"] = "간섭 list — 철근끼리 겹친 곳 (%s, 교각 %d개)" % (os.path.basename(os.path.normpath(proj)), len(pier_jsons))
    ws0["A1"].font = Font(bold=True, size=14)
    ws0["A2"] = "간섭 = 두 철근 중심선 사이 거리가 두 지름의 절반 합보다 작은 곳. 사용자 방침: 모델링 단계에서는 간섭을 고려하지 않고 도면 위치를 따르며, 이 list 를 보고 다음 단계(간섭 회피 → 시공상세도)에서 처리한다."
    ws0.merge_cells("A2:F2")
    ws0["A2"].alignment = Alignment(wrap_text=True)
    ws0.row_dimensions[2].height = 44
    for i, h in enumerate(["교각", "간섭 쌍 수", "마크 쌍 수", "최대 관통(mm)", "가장 많은 분류", "그 개수"], 1):
        c = ws0.cell(4, i, h)
        c.font = Font(bold=True)
        c.fill = HF
        c.border = BD
    for name, jp in pier_jsons:
        d = json.load(open(jp, encoding="utf-8"))
        cat = {}
        worst = 0.0
        for p in d["by_marks"]:
            k = pair_kind(p["marks"])
            cat[k] = cat.get(k, 0) + p["n"]
            worst = max(worst, p["worst"])
        top = max(cat.items(), key=lambda x: x[1]) if cat else ("-", 0)
        ws0.append([name, d["pairs"], len(d["by_marks"]), round(worst, 1), top[0], top[1]])
        ws = wb.create_sheet(name[:28])
        ws["A1"] = "%s — 마크 쌍별 간섭" % name
        ws["A1"].font = Font(bold=True, size=13)
        for i, h in enumerate(["번호", "마크 쌍", "분류", "간섭 쌍 수", "최대 관통(mm)", "가장 깊은 곳 (x, y, z mm 국부)", "예(두 철근 이름)", "사용자 메모 / 조치 결정"], 1):
            c = ws.cell(3, i, h)
            c.font = Font(bold=True)
            c.fill = HF
            c.border = BD
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        rows = sorted(d["by_marks"], key=lambda p: -p["n"])
        for k, p in enumerate(rows, 1):
            vals = [k, p["marks"], pair_kind(p["marks"]), p["n"], p["worst"], "(%d, %d, %d)" % tuple(p["at"]), p["ex"], ""]
            for j, v in enumerate(vals, 1):
                c = ws.cell(3 + k, j, v)
                c.border = BD
                c.alignment = Alignment(vertical="top", wrap_text=(j in (7, 8)))
        for col, w in zip("ABCDEFGH", [6, 12, 22, 12, 14, 30, 34, 36]):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A4"
        colors = {}
        fig, ax = plt.subplots(figsize=(9, 4.2), facecolor="#f1f8f2")
        ax.set_facecolor("#ffffff")
        for p in rows:
            k = pair_kind(p["marks"])
            colors.setdefault(k, plt.cm.tab10(len(colors) % 10))
            ax.scatter(p["at"][0], p["at"][2], s=10 + p["n"] * 0.15, color=colors[k], alpha=.75)
        for k, c in colors.items():
            ax.scatter([], [], color=c, label=k)
        ax.legend(fontsize=7, loc="upper right")
        ax.set_title("%s 간섭 위치(마크 쌍마다 가장 깊은 1점, 정면 x–z, 점 크기 = 쌍 수)" % name, fontsize=9)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("z = EL (mm)")
        png = os.path.join(img_dir, name + ".png")
        fig.savefig(png, dpi=70, facecolor="#f1f8f2")
        plt.close(fig)
        ws.add_image(XI(png), "J3")
    for col, w in zip("ABCDEF", [14, 12, 12, 14, 26, 10]):
        ws0.column_dimensions[col].width = w
    wb.save(out)
    return out


def read_decisions(xlsx_path):
    """검토 엑셀에서 '사용자 결정' 열을 읽는다. 반환: {sheets:[{name, rows:[{id,item,decision}]}], decided, total}"""
    wb = load_workbook(xlsx_path, data_only=True)
    sheets = []
    total = decided = 0
    for ws in wb:
        hrow = dcol = icol = tcol = None
        for r in range(1, min(ws.max_row, 8) + 1):
            cells = [str(ws.cell(r, c).value or "").strip() for c in range(1, ws.max_column + 1)]
            if sum(1 for v in cells if v) < 3:              # 제목·설명 줄(칸이 적음) 제외, 머리글 줄만
                continue
            for c, v in enumerate(cells, 1):
                if v.startswith("사용자 결정"):
                    hrow, dcol = r, c
                if v == "번호":
                    icol = c
                if v.startswith("항목"):
                    tcol = c
            if dcol:
                break
        if not dcol:
            continue
        icol = icol or 1
        tcol = tcol or 2
        rows = []
        for r in range(hrow + 1, ws.max_row + 1):
            idv = ws.cell(r, icol).value
            if idv in (None, ""):
                continue
            dec = ws.cell(r, dcol).value
            rows.append(dict(id=str(idv), item=str(ws.cell(r, tcol).value or ""), decision=("" if dec is None else str(dec).strip())))
        total += len(rows)
        decided += sum(1 for x in rows if x["decision"])
        sheets.append(dict(name=ws.title, rows=rows))
    return dict(sheets=sheets, decided=decided, total=total, time=time.strftime("%Y-%m-%d %H:%M:%S"))
