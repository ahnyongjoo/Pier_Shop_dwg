# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡교 P3(형식 VI) 반원 조각의 호를 늘려 겹침 J를 만든다(Ramp-A교 P2 방식).
# 조각 길이 = 재료표 L(design_length) + J. 갈고리(호+직선)는 양 끝에 그대로 두고 주호 각도만 늘린다.
# 호출: JLAP, DRY 를 먼저 정의하고 이 코드를 실행. 선택: REDO=True(이미 겹침이 있는 조각을 다시 만듦, 이때 JLAP=0), HOOKR(갈고리 굽힘 중심선 반지름 지정). (함수·중첩 def·컴프리헨션 사용 안 함)
import math
import Rhino
import Rhino.Geometry as rg
try:
    REDO
except NameError:
    REDO = False
try:
    HOOKR
except NameError:
    HOOKR = 0.0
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
res = []
curves = {}
breps = {}
for o in d.Objects:
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-P3-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-P3-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    if bobj is None:
        res.append("no brep " + name)
        continue
    if cobj.Attributes.GetUserString("lap_J") and not REDO:
        continue
    crv = cobj.Geometry
    oldlen = crv.GetLength()
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * oldlen))
    dl = float(cobj.Attributes.GetUserString("design_length"))
    segs = crv.DuplicateSegments()
    big = None
    hook_angles = []
    hook_radius = 0.0
    straights = []
    hooks_len = 0.0
    for s in segs:
        if isinstance(s, rg.LineCurve):
            straights.append(s.GetLength())
            hooks_len += s.GetLength()
        else:
            ok, a = s.TryGetArc()
            if big is None or a.Radius > big.Radius:
                if big is not None:
                    hook_angles.append(big.Angle)
                    hook_radius = big.Radius
                    hooks_len += big.Radius * big.Angle
                big = a
                bigseg = s
            else:
                hook_angles.append(a.Angle)
                hook_radius = a.Radius
                hooks_len += a.Radius * a.Angle
    if big is None or len(hook_angles) != 2 or len(straights) != 2:
        res.append("FAIL segs " + name + " %d %d" % (len(hook_angles), len(straights)))
        continue
    if HOOKR > 0:
        hook_radius = HOOKR
        hooks_len = 0.0
        for i in range(2):
            hooks_len += hook_radius * hook_angles[i] + straights[i]
    cen = big.Center
    R = big.Radius
    n = big.Plane.Normal
    n.Unitize()
    ps = big.StartPoint
    pe = big.EndPoint
    old_ang = big.Angle
    new_len = dl + JLAP - hooks_len
    new_ang = new_len / R
    delta = new_ang - old_ang
    ux = ps - cen
    ux.Unitize()
    ux.Rotate(-delta / 2.0, n)
    pl = rg.Plane(cen, ux, rg.Vector3d.CrossProduct(n, ux))
    marc = rg.Arc(pl, R, new_ang)
    parts = [rg.ArcCurve(marc)]
    ends = [marc.StartPoint, marc.EndPoint]
    for i in range(2):
        e = ends[i]
        rad = e - cen
        rad.Unitize()
        if i == 0:
            nn = rg.Vector3d(-n.X, -n.Y, -n.Z)
        else:
            nn = n
        xax = rad
        yax = rg.Vector3d.CrossProduct(nn, xax)
        hc = e - xax * hook_radius
        hpl = rg.Plane(hc, xax, yax)
        ha = rg.Arc(hpl, hook_radius, hook_angles[0])
        parts.append(rg.ArcCurve(ha))
        hp = ha.EndPoint
        ht = ha.TangentAt(ha.AngleDomain.Max)
        ht.Unitize()
        parts.append(rg.LineCurve(hp, hp + ht * straights[0]))
    joined = rg.Curve.JoinCurves(parts, tol * 10)
    if joined is None or len(joined) != 1:
        res.append("JOIN FAIL " + name + " %s" % (0 if joined is None else len(joined)))
        continue
    nc = joined[0]
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, d.ModelAngleToleranceRadians)
    if not pipes or len(pipes) == 0:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(oldlen, 1), round(nc.GetLength(), 1), round(dl + JLAP, 1), round(math.degrees(old_ang), 2), round(math.degrees(new_ang), 2), round(rr, 2), nc.IsClosed, round(nc.PointAtStart.DistanceTo(ps), 1), round(nc.PointAtEnd.DistanceTo(pe), 1))))
        break
    d.Objects.Replace(cobj.Id, nc)
    d.Objects.Replace(bobj.Id, pipes[0])
    o2 = d.Objects.FindId(cobj.Id)
    a2 = o2.Attributes
    if not REDO:
        a2.SetUserString("design_length", "%.3f" % (dl + JLAP))
    if REDO:
        a2.SetUserString("bend_R", "KDS 24 14 21 최소 중심선 R %.2f 적용(갈고리) 2026-10-29" % hook_radius)
    else:
        a2.SetUserString("lap_J", "J=%d (한계상태 50%% 이음, fck40 fy500, Ramp-A교 P2 방식: 호 연장) 2026-10-28" % JLAP)
    o2.CommitChanges()
    done += 1
res.append("replaced %d" % done)
