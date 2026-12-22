# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 평면에서 휘어 3차원이 된 곡선 철근(다리발 직선 - 큰 호 - 둥글림 - 직선 - 둥글림 - 큰 호 - 다리발 직선)의
# 다리발과 큰 호가 만나는 꺾임에 굽힘 반지름 RMIN 둥글림을 직접 넣는다. 호출 전 NAMES(철근 이름 목록), RMIN, DRY 정의.
import math
import Rhino
import Rhino.Geometry as rg
d = Rhino.RhinoDoc.ActiveDoc
# 객체 이름 머리(ROOT): 호출 쪽에서 ROOT 를 정의하지 않았으면 문서에서 '<머리>-RC-' 이름이 가장 많은 머리를 쓴다(예: P1, P1완도_모델방).
try:
    ROOT
except NameError:
    ROOT = None
if not ROOT:
    _es = Rhino.DocObjects.ObjectEnumeratorSettings()
    _es.HiddenObjects = True
    _es.LockedObjects = True
    _cnt = {}
    for _o in Rhino.RhinoDoc.ActiveDoc.Objects.GetObjectList(_es):
        _n = _o.Name or ""
        _i = _n.find("-RC-")
        if _i > 0:
            _cnt[_n[:_i]] = _cnt.get(_n[:_i], 0) + 1
    ROOT = "P1"
    _best = 0
    for _k in _cnt:
        if _cnt[_k] > _best:
            _best = _cnt[_k]
            ROOT = _k
tol = d.ModelAbsoluteTolerance
atol = d.ModelAngleToleranceRadians
es = Rhino.DocObjects.ObjectEnumeratorSettings()
es.HiddenObjects = True
es.NormalObjects = True
cur = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n in NAMES or n.replace(ROOT + "-R-", ROOT + "-RC-", 1) in NAMES:
        cur[n] = o
res = []
for nm in NAMES:
    o = cur.get(nm)
    bo = cur.get(nm.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    if o is None or bo is None:
        res.append("missing " + nm)
        continue
    segs = o.Geometry.DuplicateSegments()
    if len(segs) != 7:
        res.append("segs %d %s" % (len(segs), nm))
        continue
    leg0 = segs[0]
    arc1 = segs[1]
    arc5 = segs[5]
    leg6 = segs[6]
    # 첫 꺾임
    joint = leg0.PointAtEnd
    u1 = leg0.TangentAtEnd
    w1 = arc1.TangentAtStart
    u1.Unitize()
    w1.Unitize()
    th = rg.Vector3d.VectorAngle(u1, w1)
    t = RMIN * math.tan(th / 2.0)
    T1 = joint - u1 * t
    ok, tt = arc1.LengthParameter(t)
    T2 = arc1.PointAt(tt)
    fil1 = rg.ArcCurve(rg.Arc(T1, u1, T2))
    newleg0 = rg.LineCurve(leg0.PointAtStart, T1)
    newarc1 = arc1.Trim(tt, arc1.Domain.T1)
    # 마지막 꺾임
    joint2 = leg6.PointAtStart
    u2 = leg6.TangentAtStart
    w2 = arc5.TangentAtEnd
    u2.Unitize()
    w2.Unitize()
    th2 = rg.Vector3d.VectorAngle(w2, u2)
    t2 = RMIN * math.tan(th2 / 2.0)
    T2b = joint2 + u2 * t2
    ok2, tt2 = arc5.LengthParameter(arc5.GetLength() - t2)
    T1b = arc5.PointAt(tt2)
    tg = arc5.TangentAt(tt2)
    tg.Unitize()
    fil2 = rg.ArcCurve(rg.Arc(T1b, tg, T2b))
    newarc5 = arc5.Trim(arc5.Domain.T0, tt2)
    newleg6 = rg.LineCurve(T2b, leg6.PointAtEnd)
    parts = [newleg0, fil1, newarc1, segs[2], segs[3], segs[4], newarc5, fil2, newleg6]
    jc = rg.Curve.JoinCurves(parts, 0.5)
    if jc is None or len(jc) != 1:
        res.append("join fail " + nm)
        continue
    nc = jc[0]
    l0 = o.Geometry.GetLength()
    l1 = nc.GetLength()
    cp = None
    for o3 in d.Objects.GetObjectList(es):
        if (o3.Name or "") == ROOT + "-CP":
            cp = o3.Geometry
    mn = 1e9
    for i in range(3001):
        p = nc.PointAt(nc.Domain.ParameterAt(i / 3000.0))
        dist = p.DistanceTo(cp.ClosestPoint(p))
        if not cp.IsPointInside(p, 1.0, True):
            dist = -dist
        if dist < mn:
            mn = dist
    res.append("%s th %.1f/%.1f len %.1f -> %.1f (%+.1f) mincover %.2f segs %d" % (nm, math.degrees(th), math.degrees(th2), l0, l1, l1 - l0, mn, len(nc.DuplicateSegments())))
    if DRY:
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * l0))
    pp = None
    for fit in (True, False):
        for tl in (tol * 5.0, tol, 0.5):
            if pp is None or len(pp) == 0 or not pp[0].IsValid:
                pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, fit, tl, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        res.append("pipe fail " + nm)
        continue
    r1 = d.Objects.Replace(o.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        res.append("replace fail " + nm)
