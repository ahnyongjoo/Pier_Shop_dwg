# -*- coding: utf-8 -*-
"""굽힘 반지름 전수 점검(RULES G39): 모델 철근 중심선의 모든 굽힘 호를 직경별로 재서 공통사항 표(data/bend_radius_kds.json, KDS 24 14 21 표 4.5-1)의 최소 중심선 R 과 비교한다.
또 '각진 모서리'(이웃한 두 직선이 호 없이 만나는 꺾임)도 센다. 닫힌 원(띠철근 몸통)과 큰 몸통 호(반지름 > 기준×4)는 굽힘이 아니므로 제외한다.
사용: python bend_radius_audit.py <모델.3dm> [--json 출력]"""
import collections
import json
import math
import sys
from pathlib import Path

import rhino3dm

TABLE = json.loads((Path(__file__).resolve().parent.parent / "data" / "bend_radius_kds.json").read_text(encoding="utf-8"))["by_designation"]


def req(dia):
    return TABLE[str(dia)]["min_center_R"]


def _tan(sg, at_end):
    d = sg.Domain
    h = 1e-4 * (d.T1 - d.T0)
    a = sg.PointAt(d.T1 - h if at_end else d.T0)
    b = sg.PointAt(d.T1 if at_end else d.T0 + h)
    v = (b.X - a.X, b.Y - a.Y, b.Z - a.Z)
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return tuple(x / n for x in v)


def audit(model):
    m = rhino3dm.File3dm.Read(str(model))
    res = collections.defaultdict(lambda: {"min": 1e9, "arcs": 0, "short": 0, "sharp": 0, "bars": 0, "marks": set()})
    for o in m.Objects:
        a = o.Attributes
        mk = a.GetUserString("mark")
        nm = a.Name or ""
        if (mk or "").startswith("CPL"):
            continue
        dia_s = a.GetUserString("dia")
        if "-RC-" not in nm or not mk or not dia_s:
            continue
        dia = int("".join(c for c in dia_s if c.isdigit()))
        if str(dia) not in TABLE:
            continue
        g = o.Geometry
        try:
            n = g.SegmentCount
        except Exception:
            continue
        r = res[dia]
        r["bars"] += 1
        kinds = []
        for i in range(n):
            s = g.SegmentCurve(i)
            arc = None
            try:
                arc = s.TryGetArc()
            except Exception:
                pass
            if arc is not None and arc.Radius > 0 and arc.AngleRadians < math.radians(350):
                R = arc.Radius
                if R <= req(dia) * 4:
                    r["arcs"] += 1
                    r["min"] = min(r["min"], R)
                    if R < req(dia) - 0.01:
                        r["short"] += 1
                        r["marks"].add(mk)
                kinds.append("arc")
            else:
                kinds.append("line")
        for i in range(n - 1):
            # 인접한 두 구간(선·호 어느 조합이든)의 접선이 10° 넘게 꺾이면 굽힘인데 그 사이에 굽힘 호가 없는 것 = 각진 모서리(RULES G39).
            # 예전에는 선-선 조합만 봐서 호와 다리가 만나는 꺾임(코핑 하부 주철근 C7·C8, 약 93°)을 놓쳤다.
            try:
                t1, t2 = _tan(g.SegmentCurve(i), True), _tan(g.SegmentCurve(i + 1), False)
                ang = math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(t1, t2))))))
            except Exception:
                ang = 0
            if ang > 10:
                r["sharp"] += 1
                r["marks"].add(mk)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = audit(sys.argv[1])
    print("직경  KDS 최소 중심선 R   측정 최소 R   굽힘 호 수   기준 미달 호   각진 모서리   (철근 수)")
    for d in sorted(res):
        r = res[d]
        print("D%-3d %14.2f %14s %10d %12d %12d %10d  %s" % (d, req(d), ("%.2f" % r["min"]) if r["arcs"] else "-", r["arcs"], r["short"], r["sharp"], r["bars"],
                                                         ("해당 마크: " + ",".join(sorted(r["marks"]))) if r["marks"] else ""))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps({str(k): {**v, "marks": sorted(v["marks"])} for k, v in res.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
