# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 주철근의 끝 쪽 피복을 TARGET(기본 100)으로 맞춘다.
# 방침(사용자): 피복 유지, 다리발은 도면 값 그대로, 그 사이(가장 긴) 구간만 줄인다. 각 끝(tip)에서 '다리발 + 굽힘' 묶음 전체를
# 가장 긴 직선의 방향으로 s 만큼 안쪽으로 당긴다(묶음의 길이·각도는 그대로, 가장 긴 직선만 s 만큼 짧아진다). s 는 끝 피복이 TARGET 이 될 때까지 STEP 씩 늘린다.
# 겹침 조각(좌·우)은 중앙 쪽 끝(겹침 위치)을 건드리지 않는다. 같은 반지름으로 다시 둥글려 같은 지름의 파이프로 교체한다.
# 호출: MARKS(마크 목록), TARGET, STEP, MAXS, DRY, REDO(이미 처리한 철근도 다시 계산하려면 True) 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
    elif n.startswith(ROOT + "-RC-"):
        curves[n] = o
    elif n.startswith(ROOT + "-R-"):
        breps[n] = o
sufs = [u"-s2", u"-좌", u"-우", u"-바닥", u"-뚜껑"]
groups = {}
for name in curves.keys():
    mk = name.split("-")[2]
    if mk not in MARKS:
        continue
    base = name
    for sfx in sufs:
        if base.endswith(sfx):
            base = base[:-len(sfx)]
            break
    groups.setdefault(base, []).append(name)
res = []
done = 0
skipped = {}
rep = {}
for base in sorted(groups.keys()):
    names = sorted(groups[base])
    mk = base.split("-")[2]
    first = curves[names[0]]
    if first.Attributes.GetUserString("cover_fix") and not REDO:
        continue
    # 1) 조각별 꼭짓점·반지름
    pdata = []
    okg = True
    for nm in names:
        crv = curves[nm].Geometry
        segs = crv.DuplicateSegments()
        if len(segs) == 0:
            segs = [crv]
        rad = 0.0
        items = []
        for s in segs:
            if isinstance(s, rg.LineCurve):
                items.append(("L", s.Line))
            else:
                ok, a = s.TryGetArc()
                if not ok:
                    okg = False
                    break
                if a.Radius > rad:
                    rad = a.Radius
                items.append(("A", None))
        if not okg or len(items) < 2 or items[0][0] != "L" or items[len(items) - 1][0] != "L":
            okg = False
            break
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
        pts = [merged[0][1].From]
        m = len(merged)
        for i in range(1, m - 1):
            if merged[i][0] == "A":
                l1 = merged[i - 1][1]
                l2 = merged[i + 1][1]
                okx, ta, tb = rg.Intersect.Intersection.LineLine(l1, l2)
                if not okx:
                    okg = False
                    break
                pts.append(l1.PointAt(ta))
            elif merged[i - 1][0] == "L":
                pts.append(merged[i][1].From)
        if not okg:
            break
        pts.append(merged[m - 1][1].To)
        pdata.append((nm, pts, rad))
    bobjs = []
    for nm in names:
        bobjs.append(breps.get(nm.replace(ROOT + "-RC-", ROOT + "-R-", 1)))
    if not okg or None in bobjs or cp is None:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    # 2) 끝(tip) 정하기: 한 조각이면 양끝, 여러 조각이면 그룹 중심에서 먼 쪽 끝
    xs = []
    for p in pdata:
        for q in p[1]:
            xs.append(q)
    cx = 0.0
    cy = 0.0
    for q in xs:
        cx += q.X
        cy += q.Y
    cx /= len(xs)
    cy /= len(xs)
    tips = []
    for pi in range(len(pdata)):
        pts = pdata[pi][1]
        if len(pdata) == 1:
            tips.append((pi, 0))
            tips.append((pi, 1))
        else:
            d0 = math.hypot(pts[0].X - cx, pts[0].Y - cy)
            d1 = math.hypot(pts[-1].X - cx, pts[-1].Y - cy)
            tips.append((pi, 0 if d0 >= d1 else 1))
    tipend = {}
    for t in tips:
        tipend[t[0]] = t[1]
    s = {}
    last_cov = {}
    stall = {}
    for t in tips:
        s[t] = 0.0
        last_cov[t] = -1e9
        stall[t] = 0
    final_cover = {}
    final_newp = []
    final_newc = []
    final_worst = -1e9
    for it in range(400):
        newp = []
        for pi in range(len(pdata)):
            pts = []
            for q in pdata[pi][1]:
                pts.append(rg.Point3d(q.X, q.Y, q.Z))
            n = len(pts)
            # 가장 긴 직선
            mi = 0
            best = -1.0
            for i in range(n - 1):
                L = pts[i].DistanceTo(pts[i + 1])
                if L > best:
                    best = L
                    mi = i
            for end in (0, 1):
                if (pi, end) not in s or s[(pi, end)] <= 0.0:
                    continue
                sv = s[(pi, end)]
                if n > 12:
                    # 곡선을 잘게 쪼갠 폴리라인: 다리발 바로 다음 조각 방향으로 다리발만 이동
                    mi = 1 if end == 0 else n - 3
                if end == 0:
                    u = pts[mi + 1] - pts[mi]
                    u.Unitize()
                    for k in range(0, mi + 1):
                        pts[k] = pts[k] + u * sv
                else:
                    u = pts[mi] - pts[mi + 1]
                    u.Unitize()
                    for k in range(mi + 1, n):
                        pts[k] = pts[k] + u * sv
            newp.append(pts)
        # 피복 계산: 각 끝 쪽 절반의 최소 거리
        cover = {}
        bad = False
        for t in tips:
            cover[t] = 1e9
        newc = []
        for pi in range(len(pdata)):
            pl = rg.PolylineCurve(newp[pi])
            nc = pl if pdata[pi][2] <= 0.0 else rg.Curve.CreateFilletCornersCurve(pl, pdata[pi][2], tol, atol)
            if nc is None:
                bad = True
                break
            newc.append(nc)
            for si in range(81):
                fr = si / 80.0
                p = nc.PointAt(nc.Domain.ParameterAt(fr))
                dist = p.DistanceTo(cp.ClosestPoint(p))
                if not cp.IsPointInside(p, 1.0, True):
                    dist = -dist
                if len(pdata) == 1:
                    tkey = (pi, 0) if fr < 0.5 else (pi, 1)
                else:
                    tkey = (pi, tipend[pi])
                if dist < cover[tkey]:
                    cover[tkey] = dist
        if bad:
            okg = False
            break
        final_cover = cover
        final_newp = newp
        final_newc = newc
        grow = False
        for t in tips:
            if cover[t] - last_cov[t] < 0.05:
                stall[t] += 1
            else:
                stall[t] = 0
            last_cov[t] = cover[t]
            if cover[t] < TARGET - 0.3 and s[t] < MAXS and stall[t] < 4:
                s[t] += STEP
                grow = True
        if not grow:
            break
    if not okg:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    shifted = 0.0
    need = False
    for t in tips:
        if final_cover[t] < TARGET - 0.3:
            need = True
    if need:
        cur = []
        for pts in final_newp:
            cc = []
            for q in pts:
                cc.append(rg.Point3d(q.X, q.Y, q.Z))
            cur.append(cc)
        for it2 in range(80):
            worst = 1e9
            wvec = None
            curc = []
            for pi in range(len(pdata)):
                nc2 = rg.PolylineCurve(cur[pi]) if pdata[pi][2] <= 0.0 else rg.Curve.CreateFilletCornersCurve(rg.PolylineCurve(cur[pi]), pdata[pi][2], tol, atol)
                curc.append(nc2)
                for si in range(121):
                    p = nc2.PointAt(nc2.Domain.ParameterAt(si / 120.0))
                    qq = cp.ClosestPoint(p)
                    dist = p.DistanceTo(qq)
                    inside = cp.IsPointInside(p, 1.0, True)
                    if not inside:
                        dist = -dist
                    if dist < worst:
                        worst = dist
                        wvec = (p - qq) if inside else (qq - p)
            final_newc = curc
            if worst >= TARGET - 0.3 or wvec is None or wvec.Length < 1e-6:
                final_worst = worst
                break
            wvec.Unitize()
            sh = min(30.0, TARGET - worst + 0.3)
            shifted += sh
            for pts in cur:
                for k in range(len(pts)):
                    pts[k] = pts[k] + wvec * sh
            final_worst = worst
        newc = final_newc
        for t in tips:
            final_cover[t] = max(final_cover[t], final_worst if final_worst > -1e8 else 0.0)
    smax = 0.0
    cmin = 1e9
    for t in tips:
        smax = max(smax, s[t])
        cmin = min(cmin, final_cover[t])
    e = rep.setdefault(mk, [0, 0.0, 1e9, 0, 0.0])
    e[0] += 1
    e[1] = max(e[1], smax)
    e[2] = min(e[2], cmin)
    e[4] = max(e[4], shifted)
    if smax <= 0.0 and shifted <= 0.0:
        continue
    e[3] += 1
    if DRY:
        done += 1
        continue
    allok = True
    for pi in range(len(pdata)):
        nm = pdata[pi][0]
        bo = bobjs[pi]
        vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
        rr = math.sqrt(vol / (math.pi * curves[nm].Geometry.GetLength()))
        pp = rg.Brep.CreatePipe(newc[pi], rr, False, rg.PipeCapMode.Flat, True, tol, atol)
        if not pp or len(pp) == 0 or not pp[0].IsValid:
            allok = False
            break
        r1 = d.Objects.Replace(curves[nm].Id, newc[pi], True)
        r2 = d.Objects.Replace(bo.Id, pp[0], True)
        if not (r1 and r2):
            allok = False
            break
        o2 = d.Objects.FindId(curves[nm].Id)
        a2 = o2.Attributes
        a2.SetUserString("cover_fix", "끝 피복 %.1f 맞춤, 사이 구간 단축 %.0f (다리발 유지) 2026-10-29" % (cmin, s[tips[0]] + 0.0))
        o2.CommitChanges()
    if not allok:
        skipped["FAIL"] = skipped.get("FAIL", 0) + 1
        continue
    done += 1
out = []
for mk in sorted(rep.keys()):
    v = rep[mk]
    out.append("%s: 본 %d, 조정 %d, 최대 당김 %.0f, 평행이동 최대 %.1f, 최종 최소 피복 %.1f" % (mk, v[0], v[3], v[1], v[4], v[2]))
res = ["adjusted %d skipped %s" % (done, str(skipped))] + out
