# -*- coding: utf-8 -*-
"""코핑 나머지 철근(광주방향 P1 재료표, 순서대로): C7·C8(VII) -> C9~C11(IV) -> C12~C14(X) -> C15(III).
모든 값은 복원 DXF(정면도·평면도·단면)와 재료표에서 읽는다. 읽지 못하면 멈춘다(추정 금지).
점 형식: [s, w, z]  s = 정면도 왼쪽 끝 기준 가로, w = 코핑 폭 방향(단면 점), z = 정면도 윤곽 아래 기준 높이 (coping_top 과 같다).
사용: python coping_rest.py <도면1 복원.dxf> <도면3 복원.dxf>"""
import collections
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import coping_general as G
import text_table_reader as TT

TOL = 3.0


def _setup(p1):
    msp = CR.load(p1)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    xc = (fx0 + fx1) / 2.0
    ents = CR.rebar_entities(msp)
    hits = CR.balloon_hits_text(msp, ents)
    sect = [c for c in CR.conc_components(msp) if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000
            and not (fx0 - 50 <= c["bbox"][0] and c["bbox"][2] <= fx1 + 50 and fy0 - 50 <= c["bbox"][1])]
    dots = [(e.dxf.center.x, e.dxf.center.y) for e in msp
            if e.dxftype() == "CIRCLE" and 10 <= e.dxf.radius <= 30 and e.dxf.layer.startswith("CS-RBAR")]
    return dict(views=views, msp=msp, fv=fv, fx0=fx0, fy0=fy0, fx1=fx1, fy1=fy1, xc=xc, ents=ents, hits=hits, sect=sect, dots=dots)


def _row_select(ctx, mk, n, z_front):
    """단면 점 줄 중 높이가 z_front 와 같은 줄에서, 풍선이 가리킨 점과 같은 번갈이(순서 번호 나머지) 점들의 w 목록."""
    for sc in sorted(ctx["sect"], key=lambda c: c["bbox"][1], reverse=True):
        sb = sc["bbox"]
        own = [(g[0][0], g[0][1]) for m_, hidx, pos in ctx["hits"] if m_ == mk for k in hidx
               for kind, g in [ctx["ents"][k]] if kind == "CIRCLE" and 10 <= g[0][2] <= 30
               and sb[0] <= g[0][0] <= sb[2] and sb[1] <= g[0][1] <= sb[3]]
        if not own:
            continue
        if abs(round(own[0][1] - sb[1]) - z_front) > 8:
            continue
        rx = sorted({round(x - sb[0], 1) for x, y in ctx["dots"] if sb[0] <= x <= sb[2] and abs(y - own[0][1]) < 3.0})
        k_ = len(rx) // n if n and len(rx) % n == 0 else 0
        idx = sorted({min(range(len(rx)), key=lambda t: abs(rx[t] - (p[0] - sb[0]))) for p in own})
        if k_ >= 1 and len({t % k_ for t in idx}) == 1:
            sel = [rx[t] for t in range(len(rx)) if t % k_ == idx[0] % k_]
            if len(sel) == n:
                return sel, k_
    return None, 0


def c7_c8(ctx, rows):
    """형식 VII(a, b·r1, c, d·r2, e): 정면도 철근 선 = 가운데 축에서 c/2 수평 + 호를 꺾은 선으로 그린 곡선, 끝에서 위로 a.
    정면도는 반쪽이라 반대쪽은 가운데 축 대칭(복사본이 아니라 같은 철근의 나머지 절반)."""
    bars, log, bad = [], [], {}
    fx0r, fy0r = round(ctx["fx0"]), round(ctx["fy0"])
    xc = ctx["xc"]
    lines = [g[0] for kind, g in ctx["ents"] if kind == "LINE"]
    segs = [tuple(l) for l in lines if ctx["fx0"] - 5 <= min(l[0], l[2]) and max(l[0], l[2]) <= ctx["fx1"] + 5
            and ctx["fy0"] - 5 <= min(l[1], l[3]) and max(l[1], l[3]) <= ctx["fy1"] + 5]
    for r in rows:
        if r["type"] != "VII":
            continue
        mk = r["mark"]
        a = TT.dim_mm(r["dims"]["A"])
        c = TT.dim_mm(r["dims"]["C"])
        e = TT.dim_mm(r["dims"]["E"])
        L_tab = TT.dim_mm(r["length"])
        dia = float(r["dia"][1:])
        if abs(a - e) > 1e-6:
            bad[mk] = "a ≠ e — 멈춤"
            continue
        # 가운데 축에서 시작하는 수평 선(길이 = c/2) 찾기
        start = [l for l in segs if abs(l[1] - l[3]) < 0.5 and abs(min(l[0], l[2]) - xc) < TOL and abs(abs(l[2] - l[0]) - c / 2) < 2 * TOL]
        if len(start) != 1:
            bad[mk] = "가운데 축에서 c/2 수평 선 후보 %d개 — 멈춤" % len(start)
            continue
        s0 = start[0]
        pt = (max(s0[0], s0[2]), s0[1])
        chain = [(min(s0[0], s0[2]), s0[1]), pt]
        used = {s0}
        while True:
            nxt = [l for l in segs if l not in used and abs(l[0] - l[2]) > 1 and abs(l[1] - l[3]) > 1
                   and (math.dist((l[0], l[1]), pt) < TOL or math.dist((l[2], l[3]), pt) < TOL)]
            if not nxt or 2 * sum(math.dist(chain[i], chain[i + 1]) for i in range(len(chain) - 1)) + 2 * a >= L_tab - 3.0:
                break   # 표 길이에 도달하면 끝(그 뒤에 이어진 다른 선은 다른 철근)
            if len(nxt) > 1:
                bad[mk] = "곡선 사슬이 갈라짐 — 멈춤"
                break
            l = nxt[0]
            used.add(l)
            pt = (l[2], l[3]) if math.dist((l[0], l[1]), pt) < TOL else (l[0], l[1])
            chain.append(pt)
        if mk in bad:
            continue
        half = sum(math.dist(chain[i], chain[i + 1]) for i in range(len(chain) - 1))
        total = 2 * half + 2 * a
        if abs(total - L_tab) > 3.0:
            bad[mk] = "그린 선 길이 %.1f ≠ 표 길이 %.1f — 멈춤" % (total, L_tab)
            continue
        right = [(x, y) for x, y in chain]
        end = right[-1]
        right.append((end[0], end[1] + a))
        left = [(2 * xc - x, y) for x, y in reversed(right)]
        pts_xy = left + right[1:]
        z = round(chain[0][1] - fy0r)
        sel, k_ = _row_select(ctx, mk, r["n"], z)
        if sel is None:
            bad[mk] = "높이 %d 단면 점 줄에서 %d개 못 고름 — 멈춤" % (z, r["n"])
            continue
        for i, w in enumerate(sel):
            P = [[round(x - fx0r, 2), w, round(y - fy0r, 2)] for x, y in pts_xy]
            bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P,
                                                               "radius": round(G.bend_radius(dia), 2)}], "note": "정면도 z=%d" % z})
        log.append("%s(VII): 가운데 c=%d 수평 + 곡선 %d 구간 + 끝 위로 a=%d, 그린 길이 %.1f (표 %.1f), 단면 점 %d개(번갈이 %d)"
                   % (mk, c, len(chain) - 2, a, total, L_tab, len(sel), k_))
    return bars, log, bad


def c12_c14(ctx, rows):
    """형식 X 마크(C12~C14)를 도면에 그려진 선 그대로: 정면도에 가운데 축에서 시작하는 수평 철근 선 = 그 높이의 긴 철근(길이 = 2 x 그려진 반쪽),
    높이는 250 간격으로 아래에서 위로 마크 순서대로 (개수 n / 3 단 — 마크 n = 단 수 x 폭 방향 3 줄), 폭 방향 위치 = 단면 B-B 점 줄의 번갈이(홀수 번째) 3개.
    표 A 범위(최소~최대)에 그려진 길이가 들어가는지 확인. 끝 갈고리 c·가로 b 는 정면도·단면에 선으로 그려져 있지 않아 만들지 않는다(보고)."""
    bars, log, bad = [], [], {}
    fx0r, fy0r = round(ctx["fx0"]), round(ctx["fy0"])
    xc = ctx["xc"]
    lv = {}
    for kind, g in ctx["ents"]:
        if kind != "LINE":
            continue
        l = g[0]
        if abs(l[1] - l[3]) < 0.5 and abs(min(l[0], l[2]) - xc) < TOL and ctx["fy0"] <= l[1] <= ctx["fy1"] + 5000:
            lv[round(l[1] - fy0r)] = max(l[0], l[2]) - xc
    xs = [r for r in rows if r["type"] == "X"]
    xs.sort(key=lambda r: int(r["mark"][1:]))
    levels = sorted(z for z in lv if z >= 300 and z <= 2400 and (z - 350) % 250 == 0)   # 250 간격 단(1154 같은 다른 선 제외)
    pos = 0
    sb = ctx["views"][CR.VIEW["section_ref"]]["bbox"] if CR.VIEW["section_ref"] in ctx["views"] else None
    if sb is None:
        return bars, log, {"X": "단면 B-B 뷰 이름 없음 — 멈춤"}
    for r in xs:
        mk, n, dia = r["mark"], r["n"], float(r["dia"][1:])
        if n % 3:
            bad[mk] = "개수 %d 가 3 의 배수 아님 — 멈춤" % n
            continue
        mine = levels[pos:pos + n // 3]
        pos += n // 3
        if len(mine) != n // 3:
            bad[mk] = "정면도 수평선 높이 부족 — 멈춤"
            continue
        a_lo, a_hi = sorted(TT.dim_mm(t) for t in r["dims"]["A"].replace("~", " ").split()) if "~" in r["dims"]["A"] else (TT.dim_mm(r["dims"]["A"]),) * 2
        for z in mine:
            a_draw = 2 * lv[z]
            if not (a_lo - 150 <= a_draw <= a_hi + 150):
                bad[mk] = "높이 %d 그려진 길이 %.0f 가 표 A 범위 %.0f~%.0f 밖 — 멈춤" % (z, a_draw, a_lo, a_hi)
                break
            ws = sorted({round(x - sb[0], 1) for x, y in ctx["dots"] if sb[0] <= x <= sb[2] and abs(y - sb[1] - z) < 3.0})
            if len(ws) != 6:
                bad[mk] = "높이 %d 단면 B-B 점 %d열(6열 아님) — 멈춤" % (z, len(ws))
                break
            for t in (1, 3, 5):
                i = len(bars)
                P = [[round(xc - fx0r - lv[z], 2), ws[t], z], [round(xc - fx0r + lv[z], 2), ws[t], z]]
                bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P,
                                                                   "radius": round(G.bend_radius(dia), 2)}], "note": "정면도 z=%d" % z})
        if mk in bad:
            continue
        log.append("%s(X): 높이 %s, 그려진 길이 %s, 폭 방향 3줄 = %d본 (표 %d)" % (mk, mine, [round(2 * lv[z]) for z in mine], len(mine) * 3, n))
    return bars, log, bad


def _span(profile, s):
    """정면도 윤곽 다각형을 세로선 s 로 자른 (아래 z, 위 z)."""
    zs = []
    n = len(profile)
    for i in range(n):
        (x0, z0), (x1, z1) = profile[i], profile[(i + 1) % n]
        if x0 == x1:
            continue
        if min(x0, x1) <= s <= max(x0, x1):
            zs.append(z0 + (z1 - z0) * (s - x0) / (x1 - x0))
    return min(zs), max(zs)


def stirrups_c9_c11(ctx, rows):
    """형식 IV 박스 C9~C11 — 보이는 대로(사용자 지시): 평면도에 그려진 폭 방향 세로선(길이 2,900)의 x 가 위치.
    C9 = 왼쪽 20@250 구간(첫 선 x+0.. 6,262 부터), C10 = 가운데 6@300 구간(7곳), C11 = 가운데 축 대칭인 오른쪽 20@250 구간.
    한 곳에 3개(표 개수 = 곳 수 x 3), 박스 폭 a 를 폭 방향 2,900 안에 같은 간격으로 겹쳐 놓는다(가정, 보고).
    박스 높이 = 그 x 의 코핑 윤곽 위·아래에서 각 100 안쪽(표 B 범위와 대조해 보고). 박스는 닫힌 직사각형 하나로 그린다(겹침 C 는 그리지 않음)."""
    bars, log, bad = [], [], {}
    fx0r = round(ctx["fx0"])
    xc = ctx["xc"]
    prof = G.front_profile(ctx["fv"])
    pv = ctx["views"][CR.VIEW["plan"]]["bbox"]
    vl = sorted({round(l[0]) for kind, g in ctx["ents"] if kind == "LINE" for l in [g[0]]
                 if abs(l[0] - l[2]) < 0.5 and abs(abs(l[3] - l[1]) - 2900) < 3 and pv[0] <= l[0] <= pv[2] and pv[1] <= min(l[1], l[3]) and max(l[1], l[3]) <= pv[3]})
    if not vl:
        return bars, log, {"C9": "평면도에 길이 2,900 세로선 없음 — 멈춤"}
    left = [x for x in vl if x < xc - 1]
    base = min(x for x in left if x - round(ctx["fx0"]) > 150)       # 끝 선(바깥 덮개)을 뺀 첫 스터럽 선
    groups = {"C9": [base + 250 * k for k in range(20)], "C10": [round(xc) - 900 + 300 * k for k in range(7)]}
    groups["C11"] = [2 * xc - x for x in groups["C9"]]
    byrow = {r["mark"]: r for r in rows}
    for mk in ("C9", "C10", "C11"):
        r = byrow[mk]
        if r["type"] != "IV" or len(groups[mk]) * 3 != r["n"]:
            bad[mk] = "형식 %s, 곳 %d x 3 ≠ 표 개수 %d — 멈춤" % (r["type"], len(groups[mk]), r["n"])
            continue
        a = TT.dim_mm(r["dims"]["A"])
        dia = float(r["dia"][1:])
        step = (2900.0 - a) / 2.0
        Bs = []
        i = 0
        for x in groups[mk]:
            s = x - fx0r
            z0, z1 = _span(prof, s)
            z0 += 100.0
            z1 -= 100.0
            Bs.append(z1 - z0)
            for j in range(3):
                w0 = 100.0 + j * step
                P = [[round(s, 2), w0, round(z0, 2)], [round(s, 2), w0 + a, round(z0, 2)], [round(s, 2), w0 + a, round(z1, 2)],
                     [round(s, 2), w0, round(z1, 2)], [round(s, 2), w0, round(z0, 2)]]
                bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P,
                                                                   "radius": round(G.bend_radius(dia), 2)}], "note": "평면도 선 x=%d" % x})
                i += 1
        log.append("%s(IV): %d곳 x 3 = %d본, 박스 폭 %d, 높이 %.0f~%.0f (표 B %s)" % (mk, len(groups[mk]), i, a, min(Bs), max(Bs), r["dims"]["B"]))
    return bars, log, bad


def c15(ctx, rows):
    """C15(III: 폭 방향 A=2,900 직선 + 양끝 아래 다리 B=350) — 보이는 대로: 표 개수 41 = 가운데 축 대칭 길이 방향 300 간격 41곳,
    높이 = 그 x 의 코핑 윗면 아래 300(윗줄 주철근 아래), 다리는 아래로(가정, 보고)."""
    bars, log, bad = [], [], {}
    fx0r = round(ctx["fx0"])
    xc = ctx["xc"]
    prof = G.front_profile(ctx["fv"])
    for r in rows:
        if r["mark"] != "C15":
            continue
        n = r["n"]
        A, B = TT.dim_mm(r["dims"]["A"]), TT.dim_mm(r["dims"]["B"])
        dia = float(r["dia"][1:])
        if n != 41:
            bad["C15"] = "개수 %d ≠ 41 — 멈춤" % n
            return bars, log, bad
        sc = xc - fx0r
        for i in range(n):
            s = sc + (i - 20) * 300.0
            z = _span(prof, s)[1] - 300.0
            P = [[round(s, 2), 100.0, round(z - B, 2)], [round(s, 2), 100.0, round(z, 2)], [round(s, 2), 100.0 + A, round(z, 2)], [round(s, 2), 100.0 + A, round(z - B, 2)]]
            bars.append({"mark": "C15", "dia": dia, "pieces": [{"id": "C15-%02d" % i, "role": "bar", "pts": P,
                                                                "radius": round(G.bend_radius(dia), 2)}], "note": "보이는 대로"})
        log.append("C15(III): 가운데 축 대칭 300 간격 %d곳, 폭 %d + 다리 %d" % (n, A, B))
    return bars, log, bad


def seat_s1_s2(ctx, rows):
    """S1·S2(교좌면 보강 철근, 형식 III H19@125, 교각도 '교좌면 보강 철근1 - 전열' · 단면 C-C) — 보이는 대로(사용자 지시):
    받침 하나마다 격자 2,500 x 1,250: S1 = 긴 방향(A=2,400) 8줄(7@125=875), S2 = 짧은 방향(A=1,100) 19줄(18@125=2,250), 양끝 다리 700 아래.
    받침 위치 = 평면도 칸(2,500 폭) 중심 = 가운데 축에서 좌우 2,500·5,000, 앞·뒤 두 줄 = 폭 중심 ±700(가정). 대칭 8곳.
    높이 = 그 곳 코핑 윗면 + 받침 두께 130 - 89(격자 깊이). 표 개수(50·105)와 안 맞음(8곳 x 8 = 64, 8곳 x 19 = 152) -> 보고."""
    bars, log, bad = [], [], {}
    fx0r = round(ctx["fx0"])
    sc = ctx["xc"] - fx0r
    prof = G.front_profile(ctx["fv"])
    by = {r["mark"]: r for r in rows}
    n1 = n2 = 0
    for cx in (-5000.0, -2500.0, 2500.0, 5000.0):
        for cw in (1550.0 - 700.0, 1550.0 + 700.0):
            s0 = sc + cx
            ztop = _span(prof, s0)[1] + 130.0 - 89.0
            for mk, a_, cnt, along in (("S1", 2400.0, 8, "s"), ("S2", 1100.0, 19, "w")):
                r = by[mk]
                B = TT.dim_mm(r["dims"]["B"])
                dia = float(r["dia"][1:])
                for k in range(cnt):
                    off = (k - (cnt - 1) / 2.0) * 125.0
                    if along == "s":
                        P = [[s0 - a_ / 2, cw + off, ztop - B], [s0 - a_ / 2, cw + off, ztop], [s0 + a_ / 2, cw + off, ztop], [s0 + a_ / 2, cw + off, ztop - B]]
                    else:
                        P = [[s0 + off, cw - a_ / 2, ztop - B], [s0 + off, cw - a_ / 2, ztop], [s0 + off, cw + a_ / 2, ztop], [s0 + off, cw + a_ / 2, ztop - B]]
                    i = len([b for b in bars if b["mark"] == mk])
                    bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": [[round(v, 2) for v in q] for q in P],
                                                                       "radius": round(G.bend_radius(dia), 2)}], "note": "보이는 대로"})
    n1 = len([b for b in bars if b["mark"] == "S1"])
    n2 = len([b for b in bars if b["mark"] == "S2"])
    log.append("S1·S2(III): 받침 8곳 x (S1 8줄, S2 19줄) = S1 %d, S2 %d (표 %d, %d)" % (n1, n2, by["S1"]["n"], by["S2"]["n"]))
    return bars, log, bad


def build(p1, p3):
    ctx = _setup(p1)
    rows = TT.read_tables(p3)
    bars, log, bad = [], [], {}
    for fn in (c7_c8, stirrups_c9_c11, c12_c14, c15, seat_s1_s2):
        b, l, d = fn(ctx, rows)
        bars += b
        log += l
        bad.update(d)
    return bars, log, bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    bars, log, bad = build(sys.argv[1], sys.argv[2])
    for l in log:
        print(" ", l)
    for k, v in bad.items():
        print("  못 만듦", k, v)
    print("철근", len(bars), "본")
