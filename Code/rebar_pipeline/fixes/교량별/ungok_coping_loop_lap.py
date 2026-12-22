# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡교 C12·C13(형식 X) 닫힌 사각 루프를 철근 중심(긴 변 가운데)에서
# J만큼 겹치는 ㄷ자 2조각으로 바꾼다. 위·아래 두 곳에 겹침이 생긴다. 조각 2는 이름 뒤에 -s2를 붙인다.
# 호출: JLAP, DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def 사용 안 함)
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
    if n.startswith(ROOT + "-RC-C12-") or n.startswith(ROOT + "-RC-C13-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-C12-") or n.startswith(ROOT + "-R-C13-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    if bobj is None:
        res.append("no brep " + name)
        continue
    crv = cobj.Geometry
    if not crv.IsClosed:
        res.append("skip open " + name)
        continue
    oldlen = crv.GetLength()
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * oldlen))
    dd = 2.0 * rr
    bb = crv.GetBoundingBox(True)
    x0 = bb.Min.X
    x1 = bb.Max.X
    y0 = bb.Min.Y
    y1 = bb.Max.Y
    z = crv.PointAtStart.Z
    h = JLAP / 2.0
    pa = [rg.Point3d(h, y1, z), rg.Point3d(x0, y1, z), rg.Point3d(x0, y0, z), rg.Point3d(h, y0, z)]
    pb = [rg.Point3d(-h, y1 - dd, z), rg.Point3d(x1, y1 - dd, z), rg.Point3d(x1, y0 + dd, z), rg.Point3d(-h, y0 + dd, z)]
    pla = rg.PolylineCurve(pa)
    plb = rg.PolylineCurve(pb)
    ca = rg.Curve.CreateFilletCornersCurve(pla, 57.0, tol, atol)
    cb = rg.Curve.CreateFilletCornersCurve(plb, 57.0, tol, atol)
    if ca is None or cb is None:
        res.append("FILLET FAIL " + name)
        continue
    ppa = rg.Brep.CreatePipe(ca, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    ppb = rg.Brep.CreatePipe(cb, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not ppa or not ppb:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(oldlen), round(ca.GetLength()), round(cb.GetLength()), round(rr, 2), round(x0), round(x1), round(y0), round(y1))))
        break
    battr = bobj.Attributes.Duplicate()
    battr.Name = bname + "-s2"
    cattr = cobj.Attributes.Duplicate()
    cattr.Name = name + "-s2"
    d.Objects.Replace(cobj.Id, ca)
    d.Objects.Replace(bobj.Id, ppa[0])
    o2 = d.Objects.FindId(cobj.Id)
    a = o2.Attributes
    a.SetUserString("design_length", "%.3f" % pla.GetLength())
    a.SetUserString("piece", "1/2 bar_id=" + name)
    a.SetUserString("lap_J", "J=%d (한계상태 50%% 이음 상부, fck40 fy400) 2026-10-28" % JLAP)
    o2.CommitChanges()
    cattr.SetUserString("design_length", "%.3f" % plb.GetLength())
    cattr.SetUserString("piece", "2/2 bar_id=" + name)
    cattr.SetUserString("lap_J", "J=%d (한계상태 50%% 이음 상부, fck40 fy400) 2026-10-28" % JLAP)
    d.Objects.AddCurve(cb, cattr)
    d.Objects.AddBrep(ppb[0], battr)
    done += 1
res.append("replaced %d" % done)
