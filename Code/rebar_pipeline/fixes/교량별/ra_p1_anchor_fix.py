# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. Ramp-A 기둥 주철근 P1(수직 직선)의 바닥을 '기둥 끝 - 정착장' 으로 맞춘다. 호출 전 ZBOT(새 바닥 z = 기둥 끝 - 정착장, anchor_len.py 로 계산), ANCH_NOTE(속성에 남길 문구), DRY 정의.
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
objs = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-P1-") or n.startswith(ROOT + "-R-P1-"):
        parts = n.split("-")
        if len(parts) == 4 and parts[3].isdigit() and len(parts[3]) == 2:
            objs[n] = o
res = []
done = 0
dl = 0.0
for n in sorted(objs.keys()):
    if not n.startswith(ROOT + "-RC-"):
        continue
    o = objs[n]
    bo = objs.get(n.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    g = o.Geometry
    if bo is None or not isinstance(g, rg.LineCurve):
        res.append("skip " + n)
        continue
    a = g.PointAtStart
    b = g.PointAtEnd
    lo = a if a.Z < b.Z else b
    hi = b if a.Z < b.Z else a
    nl = rg.LineCurve(rg.Point3d(lo.X, lo.Y, ZBOT), hi)
    dl += g.GetLength() - nl.GetLength()
    if DRY:
        done += 1
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * g.GetLength()))
    pp = None
    for fit in (True, False):
        for tl in (tol * 5.0, tol, 0.5):
            if pp is None or len(pp) == 0 or not pp[0].IsValid:
                pp = rg.Brep.CreatePipe(nl, rr, False, rg.PipeCapMode.Flat, fit, tl, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        res.append("pipe fail " + n)
        continue
    r1 = d.Objects.Replace(o.Id, nl, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        res.append("replace fail " + n)
        continue
    o2 = d.Objects.FindId(o.Id)
    o2.Attributes.SetUserString("anchor_fix", ANCH_NOTE)
    o2.CommitChanges()
    done += 1
res.insert(0, "bars %d total shorter %.0f (avg %.0f)" % (done, dl, dl / max(1, done)))
