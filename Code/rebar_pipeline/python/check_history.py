# -*- coding: utf-8 -*-
"""점검 결과를 날짜별로 쌓아 비교하는 엑셀(2026-11-18 사용자 요청: 날짜별로 쌓아서 비교).
보관본: <프로젝트>/이력/<날짜_시각>_작업전/점검/ (run_bridge 가 모델을 다시 만들기 직전에 지금 점검 폴더를 복사해 둔 것), 현재 = <프로젝트>/점검/.
비교 내용: ① 길이 대조(마크별 재료표 길이 vs 모델 평균 길이 차, 본수) ② 간섭(마크 쌍별 최대 관통) ③ 굽힘 반지름(직경별 짧은·날카로운 개수).
사용: python check_history.py <프로젝트 폴더> <출력.xlsx>"""
import glob
import json
import os
import re
import sys
import time

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

sys.stdout.reconfigure(encoding="utf-8")


def _load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def snapshots(proj):
    """[(라벨, 점검 폴더)] 오래된 것 → 현재."""
    out = []
    for d in sorted(glob.glob(os.path.join(proj, "이력", "*_작업전"))):
        q = os.path.join(d, "점검")
        if os.path.isdir(q):
            m = re.match(r"(\d{8})_(\d{2})(\d{2})(\d{2})", os.path.basename(d))
            lab = "%s-%s-%s %s:%s" % (m.group(1)[:4], m.group(1)[4:6], m.group(1)[6:], m.group(2), m.group(3)) if m else os.path.basename(d)
            out.append((lab + " (이전)", q))
    cur = os.path.join(proj, "점검")
    if os.path.isdir(cur):
        out.append((time.strftime("%Y-%m-%d %H:%M") + " (현재)", cur))
    return out


def collect(q):
    """점검 폴더 하나 → ({(교각폴더, 마크): (본수 표/모델, 길이차 mm, 판정)}, {(교각폴더, 마크쌍): (개수, 최대관통 mm)}, {(교각폴더, 직경): (짧음, 날카로움)})"""
    ln, itf, bend = {}, {}, {}
    for sub in sorted(glob.glob(os.path.join(q, "표*"))):
        name = os.path.basename(sub)
        d = _load(os.path.join(sub, "길이대조.json")) or []
        for r in d:
            ln[(name, r.get("mark"))] = ("%s/%s" % (r.get("n_table"), r.get("n_model")), r.get("dev_mean"), r.get("판정"))
        b = _load(os.path.join(sub, "간섭.json")) or {}
        for r in b.get("by_marks", []) or []:
            itf[(name, r.get("marks"))] = (r.get("n"), r.get("worst"))
        g = _load(os.path.join(sub, "굽힘반지름.json")) or {}
        for dia, v in g.items():
            if isinstance(v, dict):
                bend[(name, dia)] = (v.get("short", 0), v.get("sharp", 0))
    return ln, itf, bend


def status(vals):
    """연속한 값 목록(오래된 → 현재) → 신규/해결/변화/유지."""
    cur, prev = vals[-1], vals[-2] if len(vals) > 1 else None
    if prev is None:
        return "비교 대상 없음"
    if cur is None and prev is None:
        return "-"
    if prev is None:
        return "신규"
    if cur is None:
        return "해결(사라짐)"
    return "유지" if cur == prev else "변화"


def build(proj, out):
    snaps = snapshots(proj)
    if not snaps:
        raise SystemExit("점검 결과가 없습니다")
    data = [(lab,) + collect(q) for lab, q in snaps]
    wb = openpyxl.Workbook()
    H = PatternFill("solid", fgColor="2F6B45")
    col = {"신규": "F8D7DA", "해결(사라짐)": "D4EDDA", "변화": "FFF3CD", "유지": "FFFFFF", "비교 대상 없음": "E2E3E5"}

    def head(ws, row):
        ws.append(row)
        for c in ws[ws.max_row]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = H
            c.alignment = Alignment(wrap_text=True, vertical="center")

    # 요약
    ws = wb.active
    ws.title = "날짜별 요약"
    ws.append(["점검 결과 날짜별 비교 — 프로젝트 %s, 보관본 %d개 + 현재" % (os.path.basename(proj.rstrip("\\/")), len(snaps) - 1)])
    ws["A1"].font = Font(bold=True, size=12)
    head(ws, ["시점", "길이 대조 마크 수", "길이 불일치(판정≠일치) 수", "간섭 마크쌍 수", "간섭 최대 관통(mm)", "굽힘 문제(짧음+날카로움) 수"])
    for lab, ln, itf, bend in data:
        bad = sum(1 for v in ln.values() if v[2] != "일치")
        worst = max([v[1] or 0 for v in itf.values()] or [0])
        bp = sum((v[0] or 0) + (v[1] or 0) for v in bend.values())
        ws.append([lab, len(ln), bad, len(itf), round(worst, 1), bp])
    # 길이 대조 변화
    w2 = wb.create_sheet("길이대조 변화")
    head(w2, ["교각 폴더", "마크"] + ["%s 본수(표/모델)·길이차·판정" % d[0] for d in data] + ["변화(직전 → 현재)"])
    keys = sorted({k for d in data for k in d[1]}, key=lambda k: (k[0], int(re.sub(r"\D", "", str(k[1])) or 0), str(k[1])))
    for k in keys:
        vals = [d[1].get(k) for d in data]
        st = status(vals)
        w2.append([k[0], k[1]] + [("%s · %+.0f mm · %s" % (v[0], v[1] or 0, v[2])) if v else "—" for v in vals] + [st])
        w2.cell(w2.max_row, w2.max_column).fill = PatternFill("solid", fgColor=col.get(st, "FFFFFF"))
    # 간섭 변화
    w3 = wb.create_sheet("간섭 변화")
    head(w3, ["교각 폴더", "마크 쌍"] + ["%s 개수·최대관통" % d[0] for d in data] + ["변화(직전 → 현재)"])
    keys = sorted({k for d in data for k in d[2]})
    for k in keys:
        vals = [d[2].get(k) for d in data]
        st = status(vals)
        w3.append([k[0], k[1]] + [("%s · %s mm" % (v[0], v[1])) if v else "—" for v in vals] + [st])
        w3.cell(w3.max_row, w3.max_column).fill = PatternFill("solid", fgColor=col.get(st, "FFFFFF"))
    # 굽힘
    w4 = wb.create_sheet("굽힘반지름 변화")
    head(w4, ["교각 폴더", "직경"] + ["%s 짧음·날카로움" % d[0] for d in data] + ["변화(직전 → 현재)"])
    keys = sorted({k for d in data for k in d[3]})
    for k in keys:
        vals = [d[3].get(k) for d in data]
        st = status(vals)
        w4.append([k[0], k[1]] + [("%s · %s" % v) if v else "—" for v in vals] + [st])
    for w in (ws, w2, w3, w4):
        for c in range(1, w.max_column + 1):
            w.column_dimensions[openpyxl.utils.get_column_letter(c)].width = 34 if c > 2 else 18
        for r in w.iter_rows(min_row=2):
            for c in r:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(out)
    return out, len(data)


if __name__ == "__main__":
    print(build(sys.argv[1], sys.argv[2]))
