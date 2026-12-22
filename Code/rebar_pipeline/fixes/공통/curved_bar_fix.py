# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 하부 곡선 철근(짧은 직선 조각으로 이어진 폴리라인)을
# (1) 꼭짓점 중 콘크리트에서 TARGET 이내인 점(곡선·바닥 구간)을 콘크리트 선에서 정확히 TARGET 만큼 안쪽으로 맞추고
# (2) 모든 꺾임에 KDS 최소 굽힘 반지름 RMIN(중심선)을 넣어 같은 지름의 파이프로 교체한다. 다리발 쪽(콘크리트에서 TARGET*1.1 이상 떨어진 꼭짓점)은 건드리지 않는다.
# 호출: MARKS, TARGET, RMIN, DRY 를 먼저 정의. (함수·중첩 def·컴프리헨션 사용 안 함)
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
cp = None
curves = {}
breps = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n == ROOT + "-CP":
        cp = o.Geometry
    elif n.startswith(ROOT + "-RC-") and n.split("-")[2] in MARKS:
        curves[n] = o
    elif n.startswith(ROOT + "-R-") and n.split("-")[2] in MARKS:
        breps[n] = o
res = []
tot0 = 0.0
tot1 = 0.0
cnt = 0
for n in sorted(curves.keys()):
    o = curves[n]
    bo = breps.get(n.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    segs = o.Geometry.DuplicateSegments()
    if bo is None or len(segs) < 3:
        continue
    isline = True
    for s in segs:
        if not isinstance(s, rg.LineCurve):
            isline = False
    if not isline:
        res.append("skip(arc) " + n)
        continue
    pts = [segs[0].PointAtStart]
    for s in segs:
        pts.append(s.PointAtEnd)
    base = []
    for q0 in pts:
        base.append(rg.Point3d(q0.X, q0.Y, q0.Z))
    tt = TARGET
    nc = None
    moved = 0
    mn = -1e9
    for itn in range(12):
        pts = []
        for q0 in base:
            pts.append(rg.Point3d(q0.X, q0.Y, q0.Z))
        moved = 0
        for i in range(len(pts)):
            p = pts[i]
            q = cp.ClosestPoint(p)
            dist = p.DistanceTo(q)
            if not cp.IsPointInside(p, 1.0, True):
                continue
            if dist < TARGET * 1.1:
                v = p - q
                v.Unitize()
                pts[i] = q + v * tt
                moved += 1
        # 굽힘 접선 길이가 이웃 직선보다 길어 둥글림이 안 들어가는 곳: 짧은 직선 한쪽 끝 꼭짓점(꺾임이 작은 쪽)을 없앤다
        for it2 in range(300):
            nn = len(pts)
            tt2 = []
            for i in range(nn):
                tv = 0.0
                if 0 < i < nn - 1:
                    u = pts[i] - pts[i - 1]
                    w = pts[i + 1] - pts[i]
                    u.Unitize()
                    w.Unitize()
                    ang = rg.Vector3d.VectorAngle(u, w)
                    if math.degrees(ang) > 0.5:
                        tv = RMIN * math.tan(ang / 2.0)
                tt2.append(tv)
            rem = -1
            for k in range(nn - 1):
                lk = pts[k].DistanceTo(pts[k + 1])
                if lk < tt2[k] + tt2[k + 1] + 0.3:
                    cand = []
                    if 0 < k < nn - 1:
                        cand.append(k)
                    if 0 < k + 1 < nn - 1:
                        cand.append(k + 1)
                    if len(cand) == 0:
                        continue
                    best = cand[0]
                    for c0 in cand:
                        if tt2[c0] < tt2[best]:
                            best = c0
                    rem = best
                    break
            if rem < 0:
                break
            pts.pop(rem)
        nc = rg.Curve.CreateFilletCornersCurve(rg.PolylineCurve(pts), RMIN, tol, atol)
        if nc is None:
            break
        mn = 1e9
        for i in range(3001):
            p = nc.PointAt(nc.Domain.ParameterAt(i / 3000.0))
            dist = p.DistanceTo(cp.ClosestPoint(p))
            if not cp.IsPointInside(p, 1.0, True):
                dist = -dist
            if dist < mn:
                mn = dist
        if mn >= TARGET - 0.02:
            break
        tt += TARGET - mn + 0.05
    if nc is None:
        res.append("fillet fail " + n)
        continue
    l0 = o.Geometry.GetLength()
    l1 = nc.GetLength()
    tot0 += l0
    tot1 += l1
    cnt += 1
    res.append("%s moved %d len %.1f -> %.1f (%+.1f) mincover %.2f" % (n, moved, l0, l1, l1 - l0, mn))
    if DRY:
        continue
    vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * l0))
    pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        res.append("pipe fail " + n)
        continue
    r1 = d.Objects.Replace(o.Id, nc, True)
    r2 = d.Objects.Replace(bo.Id, pp[0], True)
    if not (r1 and r2):
        res.append("replace fail " + n)
        continue
    o2 = d.Objects.FindId(o.Id)
    o2.Attributes.SetUserString("bend_fix", "곡선 꼭짓점 피복 %.0f 맞춤, 굽힘 R=%.1f 2026-10-29" % (TARGET, RMIN))
    o2.CommitChanges()
res.insert(0, "bars %d total len %.0f -> %.0f (%+.1f)" % (cnt, tot0, tot1, tot1 - tot0))
