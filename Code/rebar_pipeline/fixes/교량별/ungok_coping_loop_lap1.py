# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡교 C12·C13(형식 X) 수평 폐합 철근을 겹침 한 곳(긴 변 가운데) 한 개 철근으로 만든다.
# 수정13의 2조각(-s2)을 합쳐서 하나의 열린 루프(끝이 J만큼 겹침)로 바꾼다. -s2 객체는 삭제한다.
# 호출: JLAP, DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
    if n.startswith(ROOT + "-RC-C12-") or n.startswith(ROOT + "-RC-C13-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-C12-") or n.startswith(ROOT + "-R-C13-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    if name.endswith("-s2"):
        continue
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    c2 = curves.get(name + "-s2")
    b2 = breps.get(bname + "-s2")
    if bobj is None or c2 is None or b2 is None:
        res.append("missing pair " + name)
        continue
    crv = cobj.Geometry
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * crv.GetLength()))
    dd = 2.0 * rr
    bb = crv.GetBoundingBox(True)
    bb.Union(c2.Geometry.GetBoundingBox(True))
    x0 = bb.Min.X
    x1 = bb.Max.X
    y0 = bb.Min.Y
    y1 = bb.Max.Y
    z = crv.PointAtStart.Z
    xc = (x0 + x1) / 2.0
    h = JLAP / 2.0
    pts = [rg.Point3d(xc - h, y0, z), rg.Point3d(x1, y0, z), rg.Point3d(x1, y1, z), rg.Point3d(x0, y1, z),
           rg.Point3d(x0, y0 + dd, z), rg.Point3d(xc + h, y0 + dd, z)]
    pl = rg.PolylineCurve(pts)
    nc = rg.Curve.CreateFilletCornersCurve(pl, 57.0, tol, atol)
    if nc is None:
        res.append("FILLET FAIL " + name)
        continue
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pipes or len(pipes) == 0:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(nc.GetLength()), round(pl.GetLength()), round(x0), round(x1), round(y0), round(y1), round(rr, 2))))
        break
    d.Objects.Delete(c2.Id, True)
    d.Objects.Delete(b2.Id, True)
    d.Objects.Replace(cobj.Id, nc)
    d.Objects.Replace(bobj.Id, pipes[0])
    o2 = d.Objects.FindId(cobj.Id)
    a = o2.Attributes
    a.SetUserString("design_length", "%.3f" % pl.GetLength())
    a.SetUserString("piece", "1/1 single lap")
    a.SetUserString("lap_J", "J=%d 겹침 1곳(긴 변 가운데) (한계상태 50%% 이음 상부, fck40 fy400) 2026-10-28" % JLAP)
    o2.CommitChanges()
    done += 1
res.append("replaced %d" % done)
