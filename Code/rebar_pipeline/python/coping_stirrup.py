# -*- coding: utf-8 -*-
"""코핑 스터럽(박스: 바닥 ⊔ + 뚜껑 ㄷ) 일반 생성(RULES G30). 대호지교 G21 build_stirrups 를 복원 DXF·글자 표 기준으로 옮긴 것.
  - 스터럽 형식: 표 길이가 '2A+2B+2C'(표 역산 shape_from_table)로 맞는 형식의 마크 전부(운곡교 광주 형식 IV: C9·C10·C11).
  - 위치(s): 정면도 수직선(길이>1000, 양끝 피복선 제외). 정면도는 가운데 축에서 잘린 반쪽이라 축 기준 거울 연장(축 위 한 줄은 한 번).
  - 박스 열: 단면(B-B)에서 가장 낮은 줄의 짧은 가로선 구간. 마크별 개수 = 표 n / 박스 열 수(나누어떨어져야 함), 위치 순서대로 마크 번호 순 배정, 합 = 위치 수여야 함.
  - 박스 높이: 수직선 구간 + h(스터럽이 주철근을 감싸는 거리 = (스터럽 지름 + 최소 주철근 지름)/2), 윤곽 안 피복 COVER 를 지킴(피복 우선).
  - 폭 끝 피복: 단면 폭 - COVER (대호지교 3,500 상수 제거).
사용: coping_all.py 가 호출."""
import collections
import math
import sys

HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import shape_legend as SL
import shape_from_table as SFT
import text_table_reader as TT
import coping_general as G

COVER = G.COVER


def build(p1, p3, main_dia=None):
    msp = CR.load(p1)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    fx0r, fy0r = round(fx0), round(fy0)
    xc = (fx0 + fx1) / 2.0 - fx0r
    poly = G.front_profile(fv)
    sb = views[CR.VIEW["section_ref"]]["bbox"]
    width = sb[2] - sb[0]
    rows = TT.read_tables(p3)
    sol = SFT.solve(rows)
    types = [t for t, v in sol.items() if v["verdict"] != "없음" and v["verdict"] != "모호" and v["solutions"] == [{"A": 2, "B": 2, "C": 2}]]
    marks = sorted((r for r in rows if r["type"] in types), key=lambda r: int(r["mark"][1:]))
    if not marks:
        return [], ["스터럽 형식(2A+2B+2C) 마크 없음"], {}
    boxes = G.section_boxes(msp, views)
    nb = len(boxes)
    counts = []
    for r in marks:
        if r["n"] % nb:
            raise SystemExit("스터럽 %s 개수 %d 가 박스 열 수 %d 로 나누어지지 않음 — 멈춤" % (r["mark"], r["n"], nb))
        counts.append(r["n"] // nb)
    rb = CR.lines_of(msp, CR.LAYER["rebar"])
    v = {}
    for l in rb:
        if abs(l[0] - l[2]) < 0.5 and abs(l[3] - l[1]) > 1000 and fx0 - 300 <= l[0] <= fx1 + 300 and fy0 - 300 <= min(l[1], l[3]) and max(l[1], l[3]) <= fy1 + 300:
            s = l[0] - fx0r
            if 150 < s < (fx1 - fx0) - 150:
                v[round(s)] = (round(min(l[1], l[3]) - fy0r), round(max(l[1], l[3]) - fy0r))
    stations = []
    for s, (zb, zt) in sorted(v.items()):
        if s >= xc - 5:
            stations.append((s, zb, zt))
            if abs(s - xc) > 5:
                stations.append((round(2 * xc - s), zb, zt))
    stations.sort()
    if len(stations) != sum(counts):
        raise SystemExit("스터럽 위치 %d개(거울 연장 후) ≠ 표 합계 %d (마크 %s %s) — 멈춤" % (len(stations), sum(counts), [r["mark"] for r in marks], counts))
    d_st = float(marks[0]["dia"][1:])
    d_st = G.DIA.get(marks[0]["dia"], d_st)
    md = main_dia or 28.6
    h = (d_st + md) / 2.0
    out, k = [], 0
    for r, c in zip(marks, counts):
        Cleg = TT.dim_mm(r["dims"]["C"])
        for j in range(c):
            s, zb, zt = stations[k]
            k += 1
            lo, hi = G.span_at(poly, float(s))
            for bi, (wa, wb) in enumerate(boxes):
                wa2 = COVER if bi == 0 else wa - h
                wb2 = width - COVER if bi == nb - 1 else wb + h
                ztop = min(float(zt) + h, hi - COVER)
                zbot = max(float(zb) - h, lo + COVER)
                a, b = (float(s), wa2, ztop), (float(s), wb2, ztop)
                R = round(G.bend_radius(d_st), 2)
                bottom = {"id": "%s-s%03d-b%d" % (r["mark"], k, bi), "role": "bottom", "pts": [list(a), [a[0], a[1], zbot], [b[0], b[1], zbot], list(b)], "radius": R}
                lid = {"id": "%s-s%03d-b%d-s2" % (r["mark"], k, bi), "role": "lid", "pts": [[a[0], a[1], a[2] - Cleg], list(a), list(b), [b[0], b[1], b[2] - Cleg]], "radius": R}
                out.append({"mark": r["mark"], "dia": d_st, "pieces": [bottom, lid], "note": "station s=%d box %d" % (s, bi)})
    log = ["스터럽 %s: 위치 %d개(거울 연장) × 박스 열 %d = %d본 (그룹 %s, 형식 %s)" % (",".join(r["mark"] for r in marks), len(stations), nb, len(out), counts, types)]
    return out, log, {"stations": stations}
