# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. Ramp-A교 코핑 수직 스터럽 C7·C9·C11(형식 사각, 닫힌 루프)를
# 대호지교·운곡교 방식으로 만든다: 바닥 ⊔(다리 = 박스 높이) + 뚜껑 ㄷ(다리 CLEG, 겹침 CLEG). 뚜껑은 이름 뒤에 -s2.
# 사교(비스듬한 평면)라 루프의 수직 다리 두 개에서 위치를 읽는다.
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
    if n.startswith(ROOT + "-RC-C7-") or n.startswith(ROOT + "-RC-C9-") or n.startswith(ROOT + "-RC-C11-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-C7-") or n.startswith(ROOT + "-R-C9-") or n.startswith(ROOT + "-R-C11-"):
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
        continue
    oldlen = crv.GetLength()
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * oldlen))
    bb = crv.GetBoundingBox(True)
    z0 = bb.Min.Z
    z1 = bb.Max.Z
    legs = []
    for s in crv.DuplicateSegments():
        if isinstance(s, rg.LineCurve):
            l = s.Line
            if abs(l.From.X - l.To.X) < 0.01 and abs(l.From.Y - l.To.Y) < 0.01 and l.Length > 100:
                legs.append((l.From.X, l.From.Y))
    if len(legs) != 2:
        res.append("LEGS %d %s" % (len(legs), name))
        continue
    pa = legs[0]
    pb = legs[1]
    pbot = [rg.Point3d(pa[0], pa[1], z1), rg.Point3d(pa[0], pa[1], z0), rg.Point3d(pb[0], pb[1], z0), rg.Point3d(pb[0], pb[1], z1)]
    plid = [rg.Point3d(pa[0], pa[1], z1 - CLEG), rg.Point3d(pa[0], pa[1], z1), rg.Point3d(pb[0], pb[1], z1), rg.Point3d(pb[0], pb[1], z1 - CLEG)]
    plb = rg.PolylineCurve(pbot)
    plt = rg.PolylineCurve(plid)
    cb = rg.Curve.CreateFilletCornersCurve(plb, 57.0, tol, atol)
    ct = rg.Curve.CreateFilletCornersCurve(plt, 57.0, tol, atol)
    if cb is None or ct is None:
        res.append("FILLET FAIL " + name)
        continue
    ppb = rg.Brep.CreatePipe(cb, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    ppt = rg.Brep.CreatePipe(ct, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not ppb or not ppt:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(oldlen), round(cb.GetLength()), round(ct.GetLength()), round(plb.GetLength() + plt.GetLength()), cobj.Attributes.GetUserString("design_length"), round(rr, 2), round(z0), round(z1))))
        break
    battr = bobj.Attributes.Duplicate()
    battr.Name = bname + "-s2"
    cattr = cobj.Attributes.Duplicate()
    cattr.Name = name + "-s2"
    d.Objects.Replace(cobj.Id, cb)
    d.Objects.Replace(bobj.Id, ppb[0])
    o2 = d.Objects.FindId(cobj.Id)
    a = o2.Attributes
    a.SetUserString("design_length", "%.3f" % plb.GetLength())
    a.SetUserString("piece", "1/2 bottom U bar_id=" + name)
    a.SetUserString("lap_J", "c=%d (도면 c, 대호지교 방식 바닥 U+뚜껑 ㄷ) 2026-10-28" % CLEG)
    o2.CommitChanges()
    cattr.SetUserString("design_length", "%.3f" % plt.GetLength())
    cattr.SetUserString("piece", "2/2 lid U bar_id=" + name)
    cattr.SetUserString("lap_J", "c=%d (도면 c, 대호지교 방식 바닥 U+뚜껑 ㄷ) 2026-10-28" % CLEG)
    d.Objects.AddCurve(ct, cattr)
    d.Objects.AddBrep(ppt[0], battr)
    done += 1
res.append("replaced %d" % done)
