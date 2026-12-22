# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 옥성교 C15·C17(수평 135° 갈고리 철근)의 갈고리를 대호지교 C20·C22·C24 방식으로
# 가까운 측면(바깥쪽) 방향으로 뒤집는다. 직선부 y를 기준 평면으로 거울 복사(원본 대체). 중심선·파이프를 같이 처리한다.
# 호출: DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
import Rhino
import Rhino.Geometry as rg
d = Rhino.RhinoDoc.ActiveDoc
es = Rhino.DocObjects.ObjectEnumeratorSettings()
es.HiddenObjects = True
es.NormalObjects = True
curves = {}
breps = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith("P1-RC-C15-") or n.startswith("P1-RC-C17-"):
        curves[n] = o
    elif n.startswith("P1-R-C15-") or n.startswith("P1-R-C17-"):
        breps[n] = o
res = []
done = 0
for name in sorted(curves.keys()):
    cobj = curves[name]
    bobj = breps.get(name.replace("P1-RC-", "P1-R-", 1))
    if bobj is None:
        res.append("no brep " + name)
        continue
    if cobj.Attributes.GetUserString("hook_dir"):
        continue
    crv = cobj.Geometry
    best = 0.0
    ym = 0.0
    for s in crv.DuplicateSegments():
        if isinstance(s, rg.LineCurve):
            if s.Line.Length > best:
                best = s.Line.Length
                ym = s.Line.From.Y
    bb = crv.GetBoundingBox(True)
    inward = (abs(bb.Min.Y - ym) > 1.0) if ym > 0 else (abs(bb.Max.Y - ym) > 1.0)
    if not inward:
        res.append("already outward " + name)
        continue
    if DRY:
        res.append(str((name, ym, round(bb.Min.Y), round(bb.Max.Y))))
        break
    xf = rg.Transform.Mirror(rg.Plane(rg.Point3d(0, ym, 0), rg.Vector3d(0, 1, 0)))
    nid = d.Objects.Transform(cobj.Id, xf, True)
    nid2 = d.Objects.Transform(bobj.Id, xf, True)
    o2 = d.Objects.FindId(nid)
    a = o2.Attributes
    a.SetUserString("hook_dir", "outward (대호지교 C24 방식, 가까운 측면 쪽) 2026-10-28")
    o2.CommitChanges()
    done += 1
res.append("flipped %d" % done)
