# -*- coding: utf-8 -*-
"""코핑 가로(폭 방향) 상부·중간 철근(형식 III, 정면도에 원 점으로만 보이는 것: 운곡교 광주 C15) 생성(RULES G29).
  - 길이 방향 위치·높이: 정면도(대칭축에서 잘린 반쪽)의 철근 원 점 (s, z). 한 점에 반지름 13.5·27 원이 겹쳐 있어 중복 제거.
  - 같은 줄에서 높이 간격이 일정한 점 5개 이상이 한 s 에 서 있으면 다른 마크의 열로 보고 제외(로그에 남김).
  - 반쪽 연장: 가운데 축(윤곽 가운데)에서 먼 점은 축 기준 거울 복사, 축 가까이(30 mm 이내) 점은 한 번만.
  - 폭 방향: 표 A 를 단면 폭 가운데 대칭(옆 피복 = (단면 폭 - A)/2), 다리 = 아래로 표 B, 양끝.
  - 개수: 만든 본수를 표 n 과 비교해 다르면 '도면 ≠ 표'로 로그(도면 대로 만들고 멈추지 않음; 표 길이 오류 기록 방침과 같음).
사용: coping_all.py 가 호출."""
import collections
import math
import sys

HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import shape_legend as SL
import text_table_reader as TT
import coping_general as G


def build(p1, p3, skip_marks=()):
    msp = CR.load(p1)
    fv = CR.read_views(msp)[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    fx0r, fy0r = round(fx0), round(fy0)
    xc = (fx0 + fx1) / 2.0 - fx0r
    poly = G.front_profile(fv)
    comps = CR.conc_components(msp)
    sec = [c for c in comps if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000
           and not (fx0 - 50 <= c["bbox"][0] and c["bbox"][2] <= fx1 + 50 and fy0 - 50 <= c["bbox"][1])]
    width = max(c["bbox"][2] - c["bbox"][0] for c in sec)
    lg = SL.legend(p3)
    rows = TT.read_tables(p3)
    ents = CR.rebar_entities(msp)
    hits = CR.balloon_hits_text(msp, ents)
    dots = collections.defaultdict(set)
    for e in msp:
        if e.dxftype() == "CIRCLE" and e.dxf.layer.startswith("CS-RBAR") and e.dxf.radius < 30 \
                and fx0 <= e.dxf.center.x <= fx1 and fy0 <= e.dxf.center.y <= fy1:
            dots[round(e.dxf.center.x - fx0r)].add(round(e.dxf.center.y - fy0r))
    bars, log, bad = [], [], {}
    for r in rows:
        f = lg.get(r["type"], {}).get("formula")
        if f != {"a": 1, "b": 2} or r["mark"] in skip_marks:
            continue
        mk = r["mark"]
        if any(m_ == mk and h for m_, h, p in hits):
            continue     # 정면도 선으로 만든 마크(coping_top)는 제외
        A, B = TT.dim_mm(r["dims"]["A"]), TT.dim_mm(r["dims"]["B"])
        if abs(width - A - 200) > 60 and abs(width - A) > 400:
            continue     # 폭 방향 철근이 아님(길이가 단면 폭과 안 맞음)
        dia = float(r["dia"][1:])
        # 한 s 에 높이 간격이 일정한 점 5개 이상 -> 다른 마크 열
        excl = []
        for s, zs in dots.items():
            zz = sorted(zs)
            if len(zz) >= 5:
                d = {zz[i + 1] - zz[i] for i in range(len(zz) - 1)}
                if len(d) == 1:
                    excl.append(s)
        pts_all = sorted((s, z) for s, zs in dots.items() if s not in excl for z in zs if s >= xc - 30)
        side_c = (width - A) / 2.0
        n_made = 0
        for s, z in pts_all:
            ss = [s] if abs(s - xc) <= 30 else [s, 2 * xc - s]
            for sv in ss:
                lo, hi = G.span_at(poly, float(sv))
                if z - B < lo:
                    log.append("%s: s=%d z=%d 다리 끝 %d 가 코핑 윤곽 아래(%d)보다 낮음" % (mk, sv, z, z - B, lo))
                P = [[sv, side_c, z - B], [sv, side_c, z], [sv, side_c + A, z], [sv, side_c + A, z - B]]
                bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, n_made), "role": "bar", "pts": P,
                                                                   "radius": round(G.bend_radius(dia), 2)}], "note": "정면도 점 s=%d z=%d" % (s, z)})
                n_made += 1
        msg = "%s(%s): 정면도 점 %d개(제외 열 s=%s) -> 거울 연장 %d본 (표 n=%d)" % (mk, r["type"], len(pts_all), excl, n_made, r["n"])
        if n_made != r["n"]:
            msg += " ★도면 ≠ 표: 표 %d 와 %d 차이 — 도면대로 만들고 기록" % (r["n"], n_made - r["n"])
        log.append(msg)
    return bars, log, bad
