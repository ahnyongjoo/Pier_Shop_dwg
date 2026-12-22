# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 하부 곡선 철근(곡선을 짧은 직선 조각으로 이은 폴리라인 + 굽힘 둥글림)을
# 곡선 구간은 꼭짓점 세 점을 지나는 호 하나로, 꺾임은 KDS 반지름 RMIN 둥글림으로 다시 만들어 같은 지름 파이프로 교체한다.
# 호출 전 MARKS, RMIN, DRY 정의. 곡선 구간 = 꺾임 각이 0.3°~8° 인 꼭짓점이 이어진 구간. (함수·중첩 def·컴프리헨션 사용 안 함)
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
cp = None
curves = {}
breps = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n == ROOT + "-CP":
        cp = o.Geometry
    elif n.startswith(ROOT + "-RC-") and n.split("-")[2] in MARKS:
        curves[n] = o
    elif n.startswith(ROOT + "-R-") and n.split("-")[2] in MARKS:
        breps[n] = o
res = []
tot0 = 0.0
tot1 = 0.0
done = 0
for n in sorted(curves.keys()):
    o = curves[n]
    bo = breps.get(n.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    segs = o.Geometry.DuplicateSegments()
    lines = []
    for s in segs:
        if isinstance(s, rg.LineCurve):
            lines.append(s.Line)
    if bo is None or len(lines) < 5:
        res.append("skip " + n)
        continue
    pts = [lines[0].From]
    for i in range(len(lines) - 1):
        ok, ta, tb = rg.Intersect.Intersection.LineLine(lines[i], lines[i + 1])
        if ok:
            pts.append(lines[i].PointAt(ta))
        else:
            pts.append(lines[i].To)
    pts.append(lines[-1].To)
    npt = len(pts)
    ang = [0.0]
    for i in range(1, npt - 1):
        u = pts[i] - pts[i - 1]
        v = pts[i + 1] - pts[i]
        u.Unitize()
        v.Unitize()
        ang.append(math.degrees(rg.Vector3d.VectorAngle(u, v)))
    ang.append(0.0)
    # 곡선 구간 찾기: 꼭짓점 각이 0.3~8 인 연속 구간
    runs = []
    i = 1
    while i < npt - 1:
        if 0.3 <= ang[i] <= 8.0:
            j = i
            while j + 1 < npt - 1 and 0.3 <= ang[j + 1] <= 8.0:
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    if len(runs) != 2:
        res.append("runs %d %s" % (len(runs), n))
        continue
    parts = []
    k = 0
    while k < npt - 1:
        inrun = None
        for r in runs:
            if r[0] - 1 == k:
                inrun = r
        if inrun is not None:
            a = pts[inrun[0] - 1]
            b = pts[(inrun[0] + inrun[1]) // 2]
            c = pts[inrun[1] + 1]
            parts.append(rg.ArcCurve(rg.Arc(a, b, c)))
            k = inrun[1] + 1
        else:
            parts.append(rg.LineCurve(pts[k], pts[k + 1]))
            k += 1
    jc = rg.Curve.JoinCurves(parts, 0.5)
    if jc is None or len(jc) != 1:
        res.append("join fail " + n)
        continue
    nc = rg.Curve.CreateFilletCornersCurve(jc[0], RMIN, tol, atol)
    if nc is None:
        res.append("fillet fail " + n)
        continue
    mn = 1e9
    for i in range(3001):
        p = nc.PointAt(nc.Domain.ParameterAt(i / 3000.0))
        dist = p.DistanceTo(cp.ClosestPoint(p))
        if not cp.IsPointInside(p, 1.0, True):
            dist = -dist
        if dist < mn:
            mn = dist
    l0 = o.Geometry.GetLength()
    l1 = nc.GetLength()
    tot0 += l0
    tot1 += l1
    nseg = len(nc.DuplicateSegments())
    res.append("%s segs %d -> %d len %.1f -> %.1f (%+.2f) mincover %.2f" % (n, len(segs), nseg, l0, l1, l1 - l0, mn))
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
        res.append("pipe fail " + n)
        continue
    r1 = d.Objects.Replace(o.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        res.append("replace fail " + n)
        continue
    o2 = d.Objects.FindId(o.Id)
    o2.Attributes.SetUserString("arc_fix", "곡선 구간 호로 재작성, 꺾임 굽힘 R=%.1f 2026-10-29" % RMIN)
    o2.CommitChanges()
    done += 1
res.insert(0, "done %d total %.0f -> %.0f (%+.1f)" % (done, tot0, tot1, tot1 - tot0))
