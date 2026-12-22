# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 닫힌 평면 루프(수평, z 일정)를 가장 긴 변 가운데에서 J만큼 겹치는 한 본으로 만든다.
# 겹침 끝 쪽 변은 안쪽으로 철근 지름만큼 띄운다. 굽힘 반지름은 기존 호에서 읽는다.
# 호출: JBY(마크→J), DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
res = []
curves = {}
breps = {}
for o in d.Objects:
    n = o.Name or ""
    mk = ""
    if n.startswith(ROOT + "-RC-") or n.startswith(ROOT + "-R-"):
        mk = n.split("-")[2] if n.startswith(ROOT + "-RC-") else n.split("-")[2]
    if mk in JBY:
        if n.startswith(ROOT + "-RC-"):
            curves[n] = o
        else:
            breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    crv = cobj.Geometry
    if bobj is None or not crv.IsClosed or cobj.Attributes.GetUserString("lap_J"):
        continue
    mk = name.split("-")[2]
    J = JBY[mk]
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    oldlen = crv.GetLength()
    rr = math.sqrt(vol / (math.pi * oldlen))
    dd = 2.0 * rr
    segs = crv.DuplicateSegments()
    lines = []
    rad = 0.0
    for s in segs:
        if isinstance(s, rg.LineCurve):
            lines.append(s.Line)
        else:
            ok, a = s.TryGetArc()
            rad = a.Radius
    n = len(lines)
    d0 = lines[0].Direction
    d0.Unitize()
    dl = lines[n - 1].Direction
    dl.Unitize()
    sides = []
    if abs(rg.Vector3d.Multiply(d0, dl) - 1.0) < 1e-4:
        sides.append(rg.Line(lines[n - 1].From, lines[0].To))
        for i in range(1, n - 1):
            sides.append(lines[i])
    else:
        for i in range(n):
            sides.append(lines[i])
    m = len(sides)
    corners = []
    for i in range(m):
        a1 = sides[i]
        a2 = sides[(i + 1) % m]
        okx, ta, tb = rg.Intersect.Intersection.LineLine(a1, a2)
        corners.append(a1.PointAt(ta))
    # side i runs from corners[i-1] to corners[i]
    k = 0
    best = 0.0
    for i in range(m):
        p0 = corners[(i - 1) % m]
        p1 = corners[i]
        L = p0.DistanceTo(p1)
        if L > best + 1.0:
            best = L
            k = i
    ps = corners[(k - 1) % m]
    pe = corners[k]
    dirk = pe - ps
    dirk.Unitize()
    cx = 0.0
    cy = 0.0
    cz = 0.0
    for p in corners:
        cx += p.X
        cy += p.Y
        cz += p.Z
    cen = rg.Point3d(cx / m, cy / m, cz / m)
    mid = rg.Point3d((ps.X + pe.X) / 2.0, (ps.Y + pe.Y) / 2.0, (ps.Z + pe.Z) / 2.0)
    nrm = rg.Vector3d.CrossProduct(dirk, rg.Vector3d(0, 0, 1))
    nrm.Unitize()
    if rg.Vector3d.Multiply(nrm, cen - mid) < 0:
        nrm = -nrm
    off = rg.Line(ps + nrm * dd, pe + nrm * dd)
    prev = sides[(k - 1) % m]
    okx, ta, tb = rg.Intersect.Intersection.LineLine(prev, off)
    last_corner = prev.PointAt(ta)
    s0 = mid - dirk * (J / 2.0)
    e0 = mid + dirk * (J / 2.0) + nrm * dd
    pts = [s0]
    for j in range(m):
        pts.append(corners[(k + j) % m])
    pts = pts[:m]
    pts.append(last_corner)
    pts.append(e0)
    pl = rg.PolylineCurve(pts)
    nc = rg.Curve.CreateFilletCornersCurve(pl, rad, tol, atol)
    if nc is None:
        res.append("FILLET FAIL " + name)
        continue
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pipes or len(pipes) == 0:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, m, round(oldlen), round(nc.GetLength()), round(pl.GetLength()), cobj.Attributes.GetUserString("design_length"), round(rr, 2), round(rad, 1), round(best))))
        break
    d.Objects.Replace(cobj.Id, nc)
    d.Objects.Replace(bobj.Id, pipes[0])
    o2 = d.Objects.FindId(cobj.Id)
    a2 = o2.Attributes
    a2.SetUserString("design_length", "%.3f" % pl.GetLength())
    a2.SetUserString("lap_J", "j=%d 겹침 1곳(가장 긴 변 가운데, 도면 j 중 한 곳만 반영) 2026-10-28" % J)
    o2.CommitChanges()
    done += 1
res.append("replaced %d" % done)
