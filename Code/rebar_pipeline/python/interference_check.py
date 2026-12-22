# -*- coding: utf-8 -*-
"""철근 간섭 검사(RULES G48 2단계): 철근 중심선끼리 거리가 (두 지름의 합)/2 보다 작으면 철근 몸체가 서로 관통한다 = 간섭.
- 중심선을 STEP(10 mm)마다 점으로 찍고 KD 트리로 가까운 점 쌍을 찾는다(점 간격 오차 ≤ ~1.2 mm).
- 같은 철근의 조각(-s2 …, L32a/L32b)끼리는 설계상 겹치므로 제외한다. 접촉(거리 ≈ (d1+d2)/2)은 간섭이 아니다: 관통 깊이 = (d1+d2)/2 − 거리 가 TOL(1.5 mm) 초과일 때만.
출력: 마크 쌍별 간섭 개수·최대 관통 깊이·대표 위치 (json).
사용: python interference_check.py <모델.3dm> [--json 출력] [--tol 1.5] [--step 10]"""
import collections
import json
import re
import sys
from pathlib import Path

import numpy as np
import rhino3dm
from scipy.spatial import cKDTree


def _segments(g):
    try:
        n = g.SegmentCount
        return [g.SegmentCurve(i) for i in range(n)]
    except Exception:
        return [g]


def _sample(g, step):
    out = []
    for sg in _segments(g):
        d = sg.Domain
        try:
            L = sg.GetLength()
        except Exception:
            a, b = sg.PointAtStart, sg.PointAtEnd
            L = ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2 + (a.Z - b.Z) ** 2) ** 0.5
        k = max(2, int(L / step) + 1)
        for i in range(k + 1):
            p = sg.PointAt(d.T0 + (d.T1 - d.T0) * i / k)
            out.append((p.X, p.Y, p.Z))
    return out


def group_id(mark, occ):
    occ = occ or ""
    occ = occ.rsplit("-s", 1)[0] if "-s" in occ[-4:] else occ
    occ = re.sub(r"(?<=\d)[a-z]$", "", occ)
    return mark + "|" + occ


def run(model, tol=1.5, step=10.0):
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    pts, owner, bars = [], [], []
    for o in m.Objects:
        a = o.Attributes
        if "중심선" not in lay.get(a.LayerIndex, ""):
            continue
        if (a.GetUserString("mark") or "").startswith("CPL"):
            continue                                            # 커플러는 철근 끝을 감싸는 부품이라 철근과 겹침 점검에서 제외
        mk, dia = a.GetUserString("mark"), a.GetUserString("dia")
        if not mk or not dia:
            continue
        d = float("".join(c for c in dia if c.isdigit()))
        P = _sample(o.Geometry, step)
        gi = len(bars)
        bars.append(dict(mark=mk, d=d, g=group_id(mk, a.GetUserString("occurrence") or a.Name), occ=a.GetUserString("occurrence") or a.Name))
        pts.extend(P)
        owner.extend([gi] * len(P))
    pts = np.array(pts)
    owner = np.array(owner)
    dmax = max(b["d"] for b in bars)
    tree = cKDTree(pts)
    pairs = tree.query_pairs(r=dmax + tol, output_type="ndarray")
    res = {}
    for i, j in pairs:
        oi, oj = owner[i], owner[j]
        if oi == oj:
            continue
        bi, bj = bars[oi], bars[oj]
        if bi["g"] == bj["g"]:
            continue
        dist = float(np.linalg.norm(pts[i] - pts[j]))
        pen = (bi["d"] + bj["d"]) / 2.0 - dist
        if pen <= tol:
            continue
        key = (oi, oj) if oi < oj else (oj, oi)
        if key not in res or pen > res[key][0]:
            res[key] = (pen, pts[i].tolist())
    by = collections.defaultdict(lambda: dict(n=0, worst=0.0, at=None, ex=None))
    for (oi, oj), (pen, at) in res.items():
        k = tuple(sorted((bars[oi]["mark"], bars[oj]["mark"])))
        e = by[k]
        e["n"] += 1
        if pen > e["worst"]:
            e.update(worst=round(pen, 1), at=[round(v) for v in at], ex="%s ↔ %s" % (bars[oi]["occ"], bars[oj]["occ"]))
    return dict(bars=len(bars), points=int(len(pts)), pairs=len(res), by_marks=[dict(marks="/".join(k), **v) for k, v in sorted(by.items(), key=lambda kv: -kv[1]["n"])])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv
    tol = float(a[a.index("--tol") + 1]) if "--tol" in a else 1.5
    step = float(a[a.index("--step") + 1]) if "--step" in a else 10.0
    r = run(a[1], tol, step)
    print("철근 %d개, 점 %d개, 간섭 쌍 %d" % (r["bars"], r["points"], r["pairs"]))
    for x in r["by_marks"][:40]:
        print("  %-12s %5d쌍  최대 관통 %5.1f mm  예 %s 위치 %s" % (x["marks"], x["n"], x["worst"], x["ex"], x["at"]))
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
