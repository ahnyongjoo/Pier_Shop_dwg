# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 산외교 B8 링(좌·우 두 조각, 겹침 570)의 크기를 재료표 A(x 방향)·B(y 방향)로 맞춘다.
# 겹침 구간(|x| < 1000)은 그대로 두고 바깥 꼭짓점만 이동: |x| > 1000 → ±AX/2, |y| > 1000 → ±BY/2. 같은 반지름으로 다시 둥글려 파이프를 교체한다.
# 호출: AX, BY, DRY 를 먼저 정의하고 이 코드를 실행. A=x 방향·B=y 방향은 가정(도면에 방향 표기 없음).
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
curves = {}
breps = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-B8-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-B8-"):
        breps[n] = o
done = 0
fail = 0
chg = {}
for name in sorted(curves.keys()):
    co = curves[name]
    if co.Attributes.GetUserString("size_fix"):
        continue
    bo = breps.get(name.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    if bo is None:
        fail += 1
        continue
    segs = co.Geometry.DuplicateSegments()
    lines = []
    rad = 0.0
    for s in segs:
        if isinstance(s, rg.LineCurve):
            lines.append(s.Line)
        else:
            ok, a = s.TryGetArc()
            if a.Radius > rad:
                rad = a.Radius
    if len(lines) != 3:
        fail += 1
        continue
    pts = [lines[0].From]
    okx = True
    for i in range(2):
        ok2, ta, tb = rg.Intersect.Intersection.LineLine(lines[i], lines[i + 1])
        if not ok2:
            okx = False
            break
        pts.append(lines[i].PointAt(ta))
    if not okx:
        fail += 1
        continue
    pts.append(lines[2].To)
    new = []
    for p in pts:
        x = p.X
        y = p.Y
        if abs(x) > 1000.0:
            x = AX / 2.0 if x > 0 else -AX / 2.0
        if abs(y) > 1000.0:
            y = BY / 2.0 if y > 0 else -BY / 2.0
        new.append(rg.Point3d(x, y, p.Z))
    nc = rg.Curve.CreateFilletCornersCurve(rg.PolylineCurve(new), rad, tol, atol)
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * co.Geometry.GetLength()))
    pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol) if nc is not None else None
    if pp is None or len(pp) == 0 or not pp[0].IsValid:
        fail += 1
        continue
    ext = (round(max(p.X for p in pts) - min(p.X for p in pts)), round(max(p.Y for p in pts) - min(p.Y for p in pts)))
    chg[ext] = chg.get(ext, 0) + 1
    if DRY:
        done += 1
        continue
    r1 = d.Objects.Replace(co.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        fail += 1
        continue
    o2 = d.Objects.FindId(co.Id)
    a2 = o2.Attributes
    a2.SetUserString("size_fix", "A %d(x) B %d(y) 재료표 값, 방향은 가정 2026-10-29" % (AX, BY))
    o2.CommitChanges()
    done += 1
res = ["pieces %d fail %d before-extents %s" % (done, fail, str(chg))]
