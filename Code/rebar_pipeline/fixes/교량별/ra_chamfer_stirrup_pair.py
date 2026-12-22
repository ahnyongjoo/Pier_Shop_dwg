# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. Ramp-A교 코핑 수직 스터럽 C8·C10·C12(모따기형 오각, 닫힌 루프)를 도면 상세대로 만든다:
# 바닥 조각 = 긴 다리(b) + 바닥 + 모따기 + 짧은 다리, 뚜껑 조각 = 윗변 + 긴 다리 위쪽 CLEG(겹침). 뚜껑은 이름 뒤에 -s2.
# 호출: CLEG, DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
    if n.endswith("-s2"):
        continue
    if n.startswith(ROOT + "-RC-C8-") or n.startswith(ROOT + "-RC-C10-") or n.startswith(ROOT + "-RC-C12-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-C8-") or n.startswith(ROOT + "-R-C10-") or n.startswith(ROOT + "-R-C12-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    crv = cobj.Geometry
    if bobj is None or not crv.IsClosed:
        continue
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    oldlen = crv.GetLength()
    rr = math.sqrt(vol / (math.pi * oldlen))
    segs = crv.DuplicateSegments()
    lines = []
    rad = 42.9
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
        res.append("NO SEAM TOP " + name)
        continue
    m = len(sides)
    corners = []
    for i in range(m):
        okx, ta, tb = rg.Intersect.Intersection.LineLine(sides[i], sides[(i + 1) % m])
        corners.append(sides[i].PointAt(ta))
    # side0 = top edge (corners[m-1] -> corners[0]); legs = side1 (top at corners[0]) and side m-1 (top at corners[m-1])
    z0 = corners[0].Z
    for p in corners:
        if p.Z < z0:
            z0 = p.Z
    if abs(corners[1].Z - z0) < 1.0:
        tb = corners[0]
        tother = corners[m - 1]
        legdir = corners[1] - corners[0]
    else:
        tb = corners[m - 1]
        tother = corners[0]
        legdir = corners[m - 2] - corners[m - 1]
    legdir.Unitize()
    pc = tb + legdir * CLEG
    pa = []
    for p in corners:
        pa.append(p)
    plb = rg.PolylineCurve(pa)
    if tb.DistanceTo(corners[0]) < 0.01:
        plid = rg.PolylineCurve([pc, tb, tother])
    else:
        plid = rg.PolylineCurve([pc, tb, tother])
    cb = rg.Curve.CreateFilletCornersCurve(plb, rad, tol, atol)
    ct = rg.Curve.CreateFilletCornersCurve(plid, rad, tol, atol)
    if cb is None or ct is None:
        res.append("FILLET FAIL " + name)
        continue
    ppb = rg.Brep.CreatePipe(cb, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    ppt = rg.Brep.CreatePipe(ct, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not ppb or not ppt:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, m, round(oldlen), round(cb.GetLength()), round(ct.GetLength()), round(plb.GetLength() + plid.GetLength()), cobj.Attributes.GetUserString("design_length"), round(rr, 2), round(rad, 1), round(corners[1].Z - z0))))
        break
    battr = bobj.Attributes.Duplicate()
    battr.Name = bname + "-s2"
    cattr = cobj.Attributes.Duplicate()
    cattr.Name = name + "-s2"
    d.Objects.Replace(cobj.Id, cb)
    d.Objects.Replace(bobj.Id, ppb[0])
    o2 = d.Objects.FindId(cobj.Id)
    a2 = o2.Attributes
    a2.SetUserString("design_length", "%.3f" % plb.GetLength())
    a2.SetUserString("piece", "1/2 bottom bar_id=" + name)
    a2.SetUserString("lap_J", "c=%d (도면 오각 모따기형, 한 다리 겹침) 2026-10-28" % CLEG)
    o2.CommitChanges()
    cattr.SetUserString("design_length", "%.3f" % plid.GetLength())
    cattr.SetUserString("piece", "2/2 lid bar_id=" + name)
    cattr.SetUserString("lap_J", "c=%d (도면 오각 모따기형, 한 다리 겹침) 2026-10-28" % CLEG)
    d.Objects.AddCurve(ct, cattr)
    d.Objects.AddBrep(ppt[0], battr)
    done += 1
res.append("replaced %d" % done)
