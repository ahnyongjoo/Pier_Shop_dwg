# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡 S1·S2(대좌 보강 철근)를 도면대로 맞춘다: 대좌 상면에서 50 아래에 S2(위), 그 50 아래에 S1.
# 대좌 상면 = 철근 평면 위치가 속한 대좌(P1-BS) 중 가장 낮은 상면. 철근 전체를 z 로만 평행이동(길이·모양 불변). 호출 전 DRY 정의.
import Rhino
import Rhino.Geometry as rg
d = Rhino.RhinoDoc.ActiveDoc
es = Rhino.DocObjects.ObjectEnumeratorSettings()
es.HiddenObjects = True
es.NormalObjects = True
ped = {}
objs = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith("P1-BS"):
        bb = o.Geometry.GetBoundingBox(True)
        ped[n] = (bb.Min.X, bb.Max.X, bb.Min.Y, bb.Max.Y, bb.Max.Z)
    elif n.startswith("P1-RC-S1-") or n.startswith("P1-RC-S2-") or n.startswith("P1-R-S1-") or n.startswith("P1-R-S2-"):
        objs[n] = o
res = []
moved = 0
stat = {}
for n in sorted(objs.keys()):
    if not n.startswith("P1-RC-"):
        continue
    o = objs[n]
    bo = objs.get(n.replace("P1-RC-", "P1-R-", 1))
    g = o.Geometry
    bb = g.GetBoundingBox(True)
    cx = 0.5 * (bb.Min.X + bb.Max.X)
    cy = 0.5 * (bb.Min.Y + bb.Max.Y)
    tops = []
    for k in ped.keys():
        p = ped[k]
        if p[0] - 200 <= cx <= p[1] + 200 and p[2] - 100 <= cy <= p[3] + 100:
            tops.append(p[4])
    if len(tops) == 0 or bo is None:
        res.append("skip " + n)
        continue
    ptop = min(tops)
    mk = n.split("-")[2]
    target = ptop - 50.0 if mk == "S2" else ptop - 100.0
    hz = None
    for s in g.DuplicateSegments():
        if isinstance(s, rg.LineCurve) and s.Line.Length > 500 and abs(s.Line.From.Z - s.Line.To.Z) < 5:
            hz = s.Line.From.Z
    if hz is None:
        res.append("noflat " + n)
        continue
    dz = target - hz
    key = (mk, round(dz))
    stat[key] = stat.get(key, 0) + 1
    if not DRY:
        xf = rg.Transform.Translation(0, 0, dz)
        d.Objects.Transform(o.Id, xf, True)
        d.Objects.Transform(bo.Id, xf, True)
        o2 = d.Objects.FindId(o.Id)
        o2.Attributes.SetUserString("ped_fix", "대좌 상면 -50 (S2) / -100 (S1) 도면 기준 z %+.0f 2026-10-29" % dz)
        o2.CommitChanges()
    moved += 1
res.insert(0, "bars %d stat %s" % (moved, str(sorted(stat.items()))))
