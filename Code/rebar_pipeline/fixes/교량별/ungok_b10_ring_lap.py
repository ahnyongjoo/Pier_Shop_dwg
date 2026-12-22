# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡교 B10 링(XIII)에 겹침 J를 만든다.
# 닫힌 사각 링의 이음을 아래변(y 최소)에 두고 끝을 J만큼 겹쳐 안쪽으로 철근 지름만큼 띄운다.
# 호출: JLAP, DRY 를 먼저 정의하고 이 코드를 실행. (모듈 변수는 함수에서 안 보이므로 함수를 쓰지 않는다.)
import math
import Rhino
import Rhino.Geometry as rg
d = Rhino.RhinoDoc.ActiveDoc
tol = d.ModelAbsoluteTolerance
atol = d.ModelAngleToleranceRadians
res = []
curves = {}
breps = {}
for o in d.Objects:
    n = o.Name or ""
    if n.startswith("P1-RC-B10-"):
        curves[n] = o
    elif n.startswith("P1-R-B10-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bobj = breps.get(name.replace("P1-RC-", "P1-R-", 1))
    if bobj is None:
        res.append("no brep " + name)
        continue
    crv = cobj.Geometry
    oldlen = crv.GetLength()
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * oldlen))
    bb = crv.GetBoundingBox(True)
    z = crv.PointAtStart.Z
    x0 = bb.Min.X
    x1 = bb.Max.X
    y0 = bb.Min.Y
    y1 = bb.Max.Y
    dd = 2.0 * rr
    r = 42.9
    pts = [rg.Point3d(-JLAP / 2.0, y0, z), rg.Point3d(x1, y0, z), rg.Point3d(x1, y1, z), rg.Point3d(x0, y1, z),
           rg.Point3d(x0, y0 + dd, z), rg.Point3d(JLAP / 2.0, y0 + dd, z)]
    pl = rg.PolylineCurve(pts)
    nc = rg.Curve.CreateFilletCornersCurve(pl, r, tol, atol)
    if nc is None:
        res.append("FILLET FAIL " + name)
        continue
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pipes or len(pipes) == 0:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(oldlen, 1), round(nc.GetLength(), 1), round(rr, 2), round(x0), round(x1), round(y0), round(y1))))
        break
    d.Objects.Replace(cobj.Id, nc)
    d.Objects.Replace(bobj.Id, pipes[0])
    o2 = d.Objects.FindId(cobj.Id)
    a = o2.Attributes
    a.SetUserString("design_length", "%.3f" % (pl.GetLength()))
    a.SetUserString("leg_resize", "ring lap J=%d (한계상태 50%% 이음 상부, fck27 fy500) 2026-10-28" % JLAP)
    o2.CommitChanges()
    done += 1
res.append("replaced %d" % done)
