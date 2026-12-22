# -*- coding: utf-8 -*-
"""코핑 단면도(B-B·D-D 등)의 '풍선 + 지시선 부채꼴'에서 마크별 철근 단면점의 높이를 읽는다(2026-11-12, 곡천교에서 정리한 일반 규칙. 교량·마크 값은 코드에 없다).

규칙
 1. 풍선(CSBNUM1-ST: RB_NO, RB_DIA 에 '@' 가 있는 것)의 높이에서 시작·끝나는 치수층(CS-DIML) 지시선들 = 이 마크의 단면점을 가리킴(착지점이 풍선 왼쪽이든 오른쪽이든).
    지시선 끝점 → 가장 가까운 단면 점(CSBSEC1)에 붙임. 풍선·지시선은 같은 단면도(윤곽) 안에서 묶임.
 2. 단면 윤곽 = 점들을 가로로 덮는 긴 가로선(CS-CONC-MAJR) 중 점 바로 아래·위 선. 단면 높이 H = 윗선 − 아랫선.
 3. 단면이 지나는 자리(u): 정면도 코핑 윤곽에서 (윗면 − 아랫면) = H 인 u 들이 후보. 후보가 좁으면(≤2500) 확정.
    후보가 여러 곳이면, 확정된 단면 둘 이상에서 같은 도면 높이로 나오는 마크(길이 방향 수평 철근)를 기준으로,
    그 마크들이 같은 높이가 되는 u 를 고른다.
반환: ({뷰 x0: dict(H, bottom_y, u(확정 or None), marks={마크: [단면 아래선 기준 높이...]})}, {기준 마크: 도면 높이 목록})
도면 높이(y) = 정면도 아랫면 y(u) + 상대 높이 → 호출부가 zmap 으로 모델 z 로 바꿈."""
import sys

import ezdxf


def _balloons(msp):
    out = []
    for e in msp:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM"):
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            if a.get("RB_NO") and "@" in (a.get("RB_DIA") or ""):
                anc = [(e.dxf.insert[0], e.dxf.insert[1])]
                for v in e.virtual_entities():                 # 풍선 받침선의 두 끝 = 지시선이 붙는 점
                    if v.dxftype() == "LINE":
                        anc += [(v.dxf.start[0], v.dxf.start[1]), (v.dxf.end[0], v.dxf.end[1])]
                out.append((a["RB_NO"], e.dxf.insert[0], e.dxf.insert[1], anc))
    return out


def read(dxf, thick, soffit_y, tol_h=15.0, tol_z=12.0):
    """thick(u) = 정면도 윗면 − 아랫면, soffit_y(u) = 정면도 아랫면 y(도면)."""
    d = ezdxf.readfile(dxf)
    msp = d.modelspace()
    lines = [(e.dxf.start[0], e.dxf.start[1], e.dxf.end[0], e.dxf.end[1]) for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML"]
    dots = [(e.dxf.insert[0], e.dxf.insert[1]) for e in msp if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1"]
    conc = [(e.dxf.start[0], e.dxf.start[1], e.dxf.end[0], e.dxf.end[1]) for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-CONC-MAJR"]
    hconc = [(min(a, c), max(a, c), b) for a, b, c, dd in conc if abs(b - dd) < 0.5 and abs(a - c) > 1500]
    views = {}
    graph = {}
    for a, b, c, dd in lines:
        graph.setdefault((round(a), round(b)), []).append((c, dd))
        graph.setdefault((round(c), round(dd)), []).append((a, b))
    for mk, bx, by, anc in _balloons(msp):
        tg = []
        for a, b, c, dd in lines:
            for (px, py), (qx, qy) in (((a, b), (c, dd)), ((c, dd), (a, b))):
                if abs(py - by) < 5 and abs(px - bx) < 3500 and abs(qy - py) > 5:
                    tg.append((qx, qy))
        if not tg and dots:
            # 지시선이 여러 선으로 이어진 풍선(받침선 끝 → 수직선 → 부채꼴 꼭짓점 → 각 점): 이어진 선을 따라가 점에 닿는 끝을 모은다(점에 닿으면 멈춤)
            seen_, stack_ = set(), [(round(x_), round(y_)) for x_, y_ in anc]
            while stack_:
                nd = stack_.pop()
                if nd in seen_:
                    continue
                seen_.add(nd)
                for (ex_, ey_) in graph.get(nd, []):
                    hit_ = any((ex_ - px_) ** 2 + (ey_ - py_) ** 2 < 80 ** 2 for px_, py_ in dots)
                    if hit_:
                        tg.append((ex_, ey_))
                    else:
                        stack_.append((round(ex_), round(ey_)))
        if not tg:
            continue
        snapped = []
        for tx, ty in tg:
            near = min(dots, key=lambda p: (p[0] - tx) ** 2 + (p[1] - ty) ** 2) if dots else None
            snapped.append(near if near and (near[0] - tx) ** 2 + (near[1] - ty) ** 2 < 80 ** 2 else (tx, ty))
        xs, ys = [p[0] for p in snapped], [p[1] for p in snapped]
        cover = [h for h in hconc if h[0] - 200 <= min(xs) and max(xs) <= h[1] + 200 and abs(h[2] - by) < 4000]
        below = [h for h in cover if h[2] <= min(ys) + 1]
        above = [h for h in cover if h[2] >= max(ys) - 1]
        if not below or not above:
            continue
        lo = max(below, key=lambda h: h[2])
        hi = min(above, key=lambda h: h[2])
        key = (round(lo[0]), round(lo[2]))
        v = views.setdefault(key, dict(H=hi[2] - lo[2], bottom_y=lo[2], top_y=hi[2], x0=lo[0], x1=lo[1], marks={}))
        v["marks"][mk] = sorted(round(p[1] - lo[2], 1) for p in snapped)
        v.setdefault("pts", {})[mk] = sorted((round(p[0] - (lo[0] + lo[1]) / 2.0, 1), round(p[1] - lo[2], 1)) for p in snapped)      # (단면 중심 기준 가로 위치 = 폭 방향 y, 아랫선 기준 높이)
    us_all = list(range(-9000, 9001, 50))
    for v in views.values():
        v["cand"] = [u for u in us_all if abs(thick(u) - v["H"]) <= tol_h]
        v["u"] = None
        if v["cand"] and max(v["cand"]) - min(v["cand"]) <= 2500 and all(b - a <= 100 for a, b in zip(v["cand"], v["cand"][1:])):
            v["u"] = (min(v["cand"]) + max(v["cand"])) / 2.0
    fixed = [v for v in views.values() if v["u"] is not None]
    ref = {}
    for v in fixed:
        for mk, rel in v["marks"].items():
            ref.setdefault(mk, []).append(tuple(round(soffit_y(v["u"]) + r, 0) for r in rel))
    ref = {mk: zs[0] for mk, zs in ref.items() if len(zs) >= 2 and all(len(z) == len(zs[0]) and all(abs(a - b) <= tol_z for a, b in zip(zs[0], z)) for z in zs[1:])}
    used = [v["u"] for v in views.values() if v["u"] is not None]
    for v in views.values():
        if v["u"] is not None:
            continue
        # 기준 마크(길이 방향 수평 철근)가 이 단면에서 같은 도면 높이가 되는 u 를 전 구간에서 찾는다(윤곽 높이 H 는 줄여 그린 경우가 있어 후보로만 씀)
        ok = [u for u in us_all if any(mk in v["marks"] and len(v["marks"][mk]) == len(z) and all(abs(soffit_y(u) + r - zz) <= tol_z for r, zz in zip(v["marks"][mk], z)) for mk, z in ref.items())]
        runs, cur = [], []
        for u in ok:
            if cur and u - cur[-1] > 100:
                runs.append(cur)
                cur = []
            cur.append(u)
        if cur:
            runs.append(cur)
        runs = [r_ for r_ in runs if not any(min(r_) - 1000 <= f <= max(r_) + 1000 for f in used)]      # 이미 다른 단면이 차지한 자리는 제외
        if len(runs) == 1:
            v["u"], v["u_by"] = (min(runs[0]) + max(runs[0])) / 2.0, "기준 마크 높이 일치 + 다른 단면이 쓴 자리 제외"
            used.append(v["u"])
    return views, ref


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import json
    S = json.loads(open(sys.argv[2], encoding="utf-8").read())
    pr = S["structure"]["coping_profile_drawn"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]

    def top(u):
        xd = u + cl
        return next((yy for a, b, yy in pr["top"] if a - 1 <= xd <= b + 1), pr["top"][-1][2])

    def sof(u):
        xd = u + cl
        return next((y1 + (0 if x2 == x1 else (xd - x1) / (x2 - x1)) * (y2 - y1) for x1, y1, x2, y2 in pr["soffit"] if x1 - 1 <= xd <= x2 + 1), pr["soffit"][0][1])
    views, ref = read(sys.argv[1], lambda u: top(u) - sof(u), sof)
    print("기준(수평 긴 철근):", {k: list(v) for k, v in ref.items()})
    for k, v in sorted(views.items()):
        print("view", k, "H", round(v["H"]), "u", v["u"], v.get("u_by"), {m: [round(x) for x in r] for m, r in v["marks"].items()})
