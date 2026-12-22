# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 수직 스터럽의 상·하단을 도면 철근선에 맞춘다(스터럽 높이를 줄인다).
# 한 철근(바닥·뚜껑 또는 좌·우 조각 전체)의 z 범위 중앙보다 위 꼭짓점은 DZ_TOP 만큼 내리고, 아래 꼭짓점은 DZ_BOT 만큼 올린다.
# 모서리점은 호를 이웃 직선의 교점으로 되돌려 얻고(곡선 맨 앞·뒤의 호는 끝 접선과 이웃 직선의 교점), 같은 반지름으로 다시 둥글려
# 같은 지름의 파이프로 교체한다. 일직선인 이웃 직선은 하나로 합쳐 교점 계산이 평행으로 실패하지 않게 한다.
# 호출: DZ({마크: (위, 아래)}), DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
    if n.startswith(ROOT + "-RC-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-"):
        breps[n] = o
sufs = [u"-s2", u"-좌", u"-우", u"-바닥", u"-뚜껑"]
groups = {}
for name in curves.keys():
    mk = name.split("-")[2]
    if mk not in DZ:
        continue
    base = name
    for sfx in sufs:
        if base.endswith(sfx):
            base = base[:-len(sfx)]
            break
    groups.setdefault(base, []).append(name)
done = 0
fail = {}
rep = {}
for base in sorted(groups.keys()):
    names = groups[base]
    mk = base.split("-")[2]
    dtop, dbot = DZ[mk]
    first = curves[names[0]]
    if first.Attributes.GetUserString("height_fix"):
        continue
    zmax = -1e18
    zmin = 1e18
    for nm in names:
        bb = curves[nm].Geometry.GetBoundingBox(True)
        zmax = max(zmax, bb.Max.Z)
        zmin = min(zmin, bb.Min.Z)
    zmid = (zmax + zmin) / 2.0
    newc = {}
    newp = {}
    okg = True
    for nm in names:
        co = curves[nm]
        crv = co.Geometry
        bo = breps.get(nm.replace(ROOT + "-RC-", ROOT + "-R-", 1))
        if bo is None:
            okg = False
            break
        segs = crv.DuplicateSegments()
        n = len(segs)
        items = []
        rad = 0.0
        for s in segs:
            if isinstance(s, rg.LineCurve):
                items.append(("L", s.Line))
            else:
                ok, a = s.TryGetArc()
                if a.Radius > rad:
                    rad = a.Radius
                items.append(("A", s))
        # 일직선인 연속 직선 합치기
        merged = []
        for it in items:
            if it[0] == "L" and len(merged) > 0 and merged[len(merged) - 1][0] == "L":
                pl = merged[len(merged) - 1][1]
                d1 = pl.Direction
                d1.Unitize()
                d2 = it[1].Direction
                d2.Unitize()
                if rg.Vector3d.Multiply(d1, d2) > 0.99999 and pl.To.DistanceTo(it[1].From) < 0.5:
                    merged[len(merged) - 1] = ("L", rg.Line(pl.From, it[1].To))
                    continue
            merged.append(it)
        # 모서리 폴리라인
        pts = []
        m = len(merged)
        for i in range(m):
            it = merged[i]
            if it[0] == "L":
                if i == 0 or merged[i - 1][0] == "L":
                    pts.append(it[1].From)
                    if i > 0 and merged[i - 1][0] == "L":
                        pass
                if i == m - 1:
                    pts.append(it[1].To)
            else:
                # 호: 이웃 직선과의 교점
                prevl = merged[i - 1][1] if (i > 0 and merged[i - 1][0] == "L") else None
                nextl = merged[i + 1][1] if (i < m - 1 and merged[i + 1][0] == "L") else None
                if prevl is not None and nextl is not None:
                    okx, ta, tb = rg.Intersect.Intersection.LineLine(prevl, nextl)
                    if not okx:
                        okg = False
                        break
                    pts.append(prevl.PointAt(ta))
                elif nextl is None and prevl is not None:
                    e0 = crv.PointAtEnd
                    te = crv.TangentAtEnd
                    te.Unitize()
                    okx, ta, tb = rg.Intersect.Intersection.LineLine(prevl, rg.Line(e0 - te * 1000.0, e0))
                    if not okx:
                        okg = False
                        break
                    pts.append(prevl.PointAt(ta))
                    pts.append(e0 + te * 0.0)
                elif prevl is None and nextl is not None:
                    s0 = crv.PointAtStart
                    ts = crv.TangentAtStart
                    ts.Unitize()
                    okx, ta, tb = rg.Intersect.Intersection.LineLine(rg.Line(s0, s0 + ts * 1000.0), nextl)
                    if not okx:
                        okg = False
                        break
                    pts.append(s0)
                    pts.append(rg.Line(s0, s0 + ts * 1000.0).PointAt(ta))
                else:
                    okg = False
                    break
        if not okg:
            break
        # 같은 점이 연속으로 들어갔으면 하나로
        clean = []
        for p in pts:
            if len(clean) == 0 or clean[len(clean) - 1].DistanceTo(p) > 0.5:
                clean.append(p)
        mapped = []
        for p in clean:
            if p.Z > zmid:
                mapped.append(rg.Point3d(p.X, p.Y, p.Z - dtop))
            else:
                mapped.append(rg.Point3d(p.X, p.Y, p.Z + dbot))
        if len(mapped) < 3:
            okg = False
            break
        nc = rg.Curve.CreateFilletCornersCurve(rg.PolylineCurve(mapped), rad, tol, atol)
        if nc is None:
            okg = False
            break
        vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
        rr = math.sqrt(vol / (math.pi * crv.GetLength()))
        pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
        if not pp or len(pp) == 0 or not pp[0].IsValid:
            okg = False
            break
        newc[nm] = nc
        newp[nm] = (bo, pp[0])
    if not okg:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    if DRY:
        done += 1
        rep[mk] = rep.get(mk, 0) + 1
        continue
    allok = True
    for nm in names:
        r1 = d.Objects.Replace(curves[nm].Id, newc[nm], True)
        r2 = d.Objects.Replace(newp[nm][0].Id, newp[nm][1], True)
        if not (r1 and r2):
            allok = False
        o2 = d.Objects.FindId(curves[nm].Id)
        a2 = o2.Attributes
        a2.SetUserString("height_fix", "상 -%.1f 하 +%.1f (도면 철근선) 2026-10-29" % (dtop, dbot))
        o2.CommitChanges()
    if not allok:
        fail["REPLACE_FAIL"] = fail.get("REPLACE_FAIL", 0) + 1
        continue
    done += 1
    rep[mk] = rep.get(mk, 0) + 1
res = ["bars %d fail %s rep %s" % (done, str(fail), str(rep))]
