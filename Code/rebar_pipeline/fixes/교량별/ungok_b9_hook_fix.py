# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 운곡 B9(H16) 갈고리를 도면 재료표(b 96 = 90° 갈고리 연장 6db, c 64 = 180° 갈고리 연장 4db)대로 맞춘다.
# 첫 직선(90° 갈고리 연장)을 96 으로, 마지막 직선(180° 갈고리 연장)을 64 로. 호출 전 EXT90, EXT180, DRY 정의.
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
cur = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-B9-") or n.startswith(ROOT + "-R-B9-"):
        cur[n] = o
res = []
done = 0
fail = 0
l0t = 0.0
l1t = 0.0
for n in sorted(cur.keys()):
    if not n.startswith(ROOT + "-RC-"):
        continue
    o = cur[n]
    bo = cur.get(n.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    g = o.Geometry
    segs = g.DuplicateSegments()
    if bo is None or len(segs) != 5 or not isinstance(segs[0], rg.LineCurve) or not isinstance(segs[4], rg.LineCurve):
        fail += 1
        continue
    s0 = segs[0].Line
    s4 = segs[4].Line
    u0 = s0.Direction
    u0.Unitize()
    u4 = s4.Direction
    u4.Unitize()
    new0 = rg.Line(s0.To - u0 * EXT90, s0.To)
    new4 = rg.Line(s4.From, s4.From + u4 * EXT180)
    # 선 방향: s0 는 From(자유 끝) → To(굽힘 시작), s4 는 From(호 끝) → To(자유 끝)
    parts = [rg.LineCurve(new0), segs[1], segs[2], segs[3], rg.LineCurve(new4)]
    jc = rg.Curve.JoinCurves(parts, 0.5)
    if jc is None or len(jc) != 1:
        fail += 1
        continue
    nc = jc[0]
    l0 = g.GetLength()
    l1 = nc.GetLength()
    l0t += l0
    l1t += l1
    if DRY:
        done += 1
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * l0))
    pp = None
    for fit in (True, False):
        for tl in (tol * 5.0, tol, 0.5):
            if pp is None or len(pp) == 0 or not pp[0].IsValid:
                pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, fit, tl, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        fail += 1
        continue
    r1 = d.Objects.Replace(o.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        fail += 1
        continue
    o2 = d.Objects.FindId(o.Id)
    o2.Attributes.SetUserString("hook_fix", "갈고리 연장 90°=%d 180°=%d (재료표 b·c) 2026-10-29" % (EXT90, EXT180))
    o2.CommitChanges()
    done += 1
res.append("done %d fail %d total len %.0f -> %.0f (avg %+.2f)" % (done, fail, l0t, l1t, (l1t - l0t) / max(1, done)))
