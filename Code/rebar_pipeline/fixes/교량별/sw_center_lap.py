# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 닫힌 아닌 단일 철근(JBY의 마크)을 가운데 평평한 구간에서 J만큼 겹치는
# 좌·우 두 조각으로 나눈다(좌·우 이름). 우 조각은 철근 지름만큼 안쪽(평평한 구간이 최상단이면 -z, 최하단이면 +z)으로 띄운다.
# 호출: JBY(마크→J), DRY 를 먼저 정의하고 이 코드를 실행.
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
res = []
curves = {}
breps = {}
for o in d.Objects:
    n = o.Name or ""
    if n.endswith(u"\uc88c") or n.endswith(u"\uc6b0"):
        continue
    mk = n.split("-")[2] if (n.startswith(ROOT + "-RC-") or n.startswith(ROOT + "-R-")) else ""
    if mk in JBY and n.startswith(ROOT + "-RC-"):
        curves[n] = o
    elif mk in JBY and n.startswith(ROOT + "-R-"):
        breps[n] = o
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bname = name.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    bobj = breps.get(bname)
    if bobj is None:
        res.append("no brep " + name)
        continue
    JLAP = JBY[name.split("-")[2]]
    crv = cobj.Geometry
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * crv.GetLength()))
    dd = 2.0 * rr
    segs = crv.DuplicateSegments()
    fi = -1
    best = 0.0
    for i in range(len(segs)):
        s = segs[i]
        if isinstance(s, rg.LineCurve):
            l = s.Line
            if abs(l.From.Z - l.To.Z) < 0.01 and l.Length > best:
                best = l.Length
                fi = i
    if fi < 0 or best < JLAP + 200:
        res.append("NO FLAT %s %.0f" % (name, best))
        continue
    fl = segs[fi].Line
    mid = 0.5 * best
    pa = fl.PointAt((mid + JLAP / 2.0) / best)
    pb = fl.PointAt((mid - JLAP / 2.0) / best)
    la = []
    for i in range(fi):
        la.append(segs[i])
    la.append(rg.LineCurve(fl.From, pa))
    lb = [rg.LineCurve(pb, fl.To)]
    for i in range(fi + 1, len(segs)):
        lb.append(segs[i])
    ja = rg.Curve.JoinCurves(la, tol * 10)
    jb = rg.Curve.JoinCurves(lb, tol * 10)
    if ja is None or jb is None or len(ja) != 1 or len(jb) != 1:
        res.append("JOIN FAIL " + name)
        continue
    ca = ja[0]
    cb = jb[0]
    zb = crv.GetBoundingBox(True)
    sign = 1.0
    if abs(fl.From.Z - zb.Max.Z) < 1.0:
        sign = -1.0
    cb.Translate(rg.Vector3d(0, 0, sign * dd))
    ppa = rg.Brep.CreatePipe(ca, rr, False, rg.PipeCapMode.Flat, True, tol, d.ModelAngleToleranceRadians)
    ppb = rg.Brep.CreatePipe(cb, rr, False, rg.PipeCapMode.Flat, True, tol, d.ModelAngleToleranceRadians)
    if not ppa or not ppb:
        res.append("PIPE FAIL " + name)
        continue
    if DRY:
        res.append(str((name, round(crv.GetLength()), round(ca.GetLength()), round(cb.GetLength()), round(ca.GetLength() + cb.GetLength()), cobj.Attributes.GetUserString("design_length"), round(rr, 2), round(best))))
        break
    battr = bobj.Attributes.Duplicate()
    battr.Name = bname + u"-\uc6b0"
    cattr = cobj.Attributes.Duplicate()
    cattr.Name = name + u"-\uc6b0"
    d.Objects.Replace(cobj.Id, ca)
    d.Objects.Replace(bobj.Id, ppa[0])
    o2 = d.Objects.FindId(cobj.Id)
    a = o2.Attributes
    a.Name = name + u"-\uc88c"
    a.SetUserString("design_length", "%.3f" % ca.GetLength())
    a.SetUserString("lap_J", "J=%d (도면 재료표 J, 가운데 겹침) 2026-10-28" % JLAP)
    o2.CommitChanges()
    o3 = d.Objects.FindId(bobj.Id)
    a3 = o3.Attributes
    a3.Name = bname + u"-\uc88c"
    o3.CommitChanges()
    cattr.SetUserString("design_length", "%.3f" % cb.GetLength())
    cattr.SetUserString("lap_J", "J=%d (도면 재료표 J, 가운데 겹침) 2026-10-28" % JLAP)
    d.Objects.AddCurve(cb, cattr)
    d.Objects.AddBrep(ppb[0], battr)
    done += 1
res.append("replaced %d" % done)
