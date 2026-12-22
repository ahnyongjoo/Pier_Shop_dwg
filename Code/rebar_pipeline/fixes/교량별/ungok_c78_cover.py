# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡 C7·C8(다리발 + 큰 호 + 가운데 직선 + 큰 호 + 다리발)의 끝 다리발 피복을 TARGET 으로 맞춘다.
# 다리발 길이는 그대로 두고 다리발을 코핑 안쪽(표면에서 멀어지는 방향)으로 옮기며, 호는 새 시작점·원래 중간점·원래 끝점을 지나는 호로 다시 만든다.
# 호출: TARGET, DRY 정의 후 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
import math
import Rhino
import Rhino.Geometry as rg
d = Rhino.RhinoDoc.ActiveDoc
tol = d.ModelAbsoluteTolerance
atol = d.ModelAngleToleranceRadians
es = Rhino.DocObjects.ObjectEnumeratorSettings()
es.HiddenObjects = True
es.NormalObjects = True
cp = None
cur = {}
brp = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n == "P1-CP":
        cp = o.Geometry
    elif n.startswith("P1-RC-C7-") or n.startswith("P1-RC-C8-"):
        cur[n] = o
    elif n.startswith("P1-R-C7-") or n.startswith("P1-R-C8-"):
        brp[n] = o
res = []
done = 0
for n in sorted(cur.keys()):
    o = cur[n]
    bo = brp.get(n.replace("P1-RC-", "P1-R-", 1))
    segs = o.Geometry.DuplicateSegments()
    if bo is None or len(segs) != 5:
        res.append("skip " + n)
        continue
    shiftv = [None, None]
    parts = [segs[0], segs[1], segs[2], segs[3], segs[4]]
    for side in (0, 1):
        li = 0 if side == 0 else 4
        ai = 1 if side == 0 else 3
        leg = segs[li]
        arc = segs[ai]
        jp = leg.PointAtEnd if side == 0 else leg.PointAtStart
        fp = leg.PointAtStart if side == 0 else leg.PointAtEnd
        m = 1e9
        for i in range(61):
            p = leg.PointAt(leg.Domain.ParameterAt(i / 60.0))
            dist = p.DistanceTo(cp.ClosestPoint(p))
            if not cp.IsPointInside(p, 1.0, True):
                dist = -dist
            if dist < m:
                m = dist
        if m >= TARGET - 0.05:
            continue
        q = cp.ClosestPoint(jp)
        nv = jp - q
        nv.Unitize()
        sh = nv * (TARGET - m + 0.1)
        jn = jp + sh
        fn = fp + sh
        okm, arcr = arc.TryGetArc()
        am = arc.PointAt(arc.Domain.ParameterAt(0.5))
        if side == 0:
            newarc = rg.Arc(jn, am, arc.PointAtEnd)
            parts[0] = rg.LineCurve(fn, jn)
            parts[1] = rg.ArcCurve(newarc)
        else:
            newarc = rg.Arc(arc.PointAtStart, am, jn)
            parts[4] = rg.LineCurve(jn, fn)
            parts[3] = rg.ArcCurve(newarc)
        shiftv[side] = sh.Length
    if shiftv[0] is None and shiftv[1] is None:
        continue
    # 이웃 직선과 끝점 맞추기: 두 번째·네 번째 호가 가운데 직선과 이어지는 점은 그대로
    jc = rg.Curve.JoinCurves(parts, 0.5)
    if jc is None or len(jc) != 1:
        res.append("join fail " + n)
        continue
    nc = jc[0]
    m = 1e9
    for i in range(1201):
        p = nc.PointAt(nc.Domain.ParameterAt(i / 1200.0))
        dist = p.DistanceTo(cp.ClosestPoint(p))
        if not cp.IsPointInside(p, 1.0, True):
            dist = -dist
        if dist < m:
            m = dist
    ol = o.Geometry.GetLength()
    res.append("%s shift %s cover %.2f len %.1f -> %.1f" % (n, str(shiftv), m, ol, nc.GetLength()))
    if DRY:
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * ol))
    pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        res.append("pipe fail " + n)
        continue
    r1 = d.Objects.Replace(o.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        res.append("replace fail " + n)
        continue
    o2 = d.Objects.FindId(o.Id)
    o2.Attributes.SetUserString("cover_fix", "끝 다리발 피복 100 맞춤(다리발 길이 유지) 2026-10-29")
    o2.CommitChanges()
    done += 1
res.insert(0, "done %d" % done)
