try:
    RMIN
except NameError:
    RMIN = 64.4
try:
    DRY
except NameError:
    DRY = True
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
cur = {}
brp = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n == ROOT + "-CP":
        cp = o.Geometry
    elif n.startswith(ROOT + "-RC-C7-") or n.startswith(ROOT + "-RC-C8-"):
        cur[n] = o
    elif n.startswith(ROOT + "-R-C7-") or n.startswith(ROOT + "-R-C8-"):
        brp[n] = o
res = []
tot0 = 0.0
tot1 = 0.0
done = 0
for n in sorted(cur.keys()):
    o = cur[n]
    bo = brp.get(n.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    g = o.Geometry
    nc = rg.Curve.CreateFilletCornersCurve(g, RMIN, tol, atol)
    if nc is None:
        res.append("fail " + n)
        continue
    nsg = len(nc.DuplicateSegments())
    mn = 1e9
    for i in range(3001):
        p = nc.PointAt(nc.Domain.ParameterAt(i / 3000.0))
        dist = p.DistanceTo(cp.ClosestPoint(p))
        if not cp.IsPointInside(p, 1.0, True):
            dist = -dist
        if dist < mn:
            mn = dist
    l0 = g.GetLength()
    l1 = nc.GetLength()
    tot0 += l0
    tot1 += l1
    res.append("%s segs %d len %.1f -> %.1f (%+.2f) mincover %.2f" % (n, nsg, l0, l1, l1 - l0, mn))
    if DRY or bo is None:
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * l0))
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
    o2.Attributes.SetUserString("bend_fix", "다리발-호 꺾임 굽힘 R=%.1f 2026-10-29" % RMIN)
    o2.CommitChanges()
    done += 1
res.insert(0, "done %d total %.0f -> %.0f (%+.1f)" % (done, tot0, tot1, tot1 - tot0))
