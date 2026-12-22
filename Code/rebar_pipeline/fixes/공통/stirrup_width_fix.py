# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 수직 스터럽 한 쌍(바닥 조각 + 뚜껑 조각 '-s2')의 폭 a 를 도면 값으로 맞춘다.
# 바닥 조각의 첫·끝 꼭짓점(윗변 양 끝)으로 폭 방향 u·중심 C 를 잡고, 두 조각의 모든 모서리점을 폭 방향으로만 (a_new/a_old) 배 한다.
# 모서리점은 호를 이웃 직선의 교점으로 되돌려 얻고, 같은 반지름으로 다시 둥글려 같은 지름의 파이프로 교체한다.
# 호출: TARGET({마크: 도면 a(mm)}), DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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


def_dummy = None
res = []
done = 0
fail = {}
rep = {}
for name in sorted(curves.keys()):
    if name.endswith("-s2"):
        continue
    parts = name.split("-")
    mk = parts[2]
    if mk not in TARGET:
        continue
    lid = curves.get(name + "-s2")
    if lid is None:
        continue
    bot = curves[name]
    if bot.Attributes.GetUserString("width_fix"):
        continue
    bb = breps.get(name.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    lb = breps.get(name.replace(ROOT + "-RC-", ROOT + "-R-", 1) + "-s2")
    if bb is None or lb is None:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    # 각 조각의 모서리 폴리라인
    pieces = [bot, lid]
    polys = []
    radii = []
    okp = True
    for po in pieces:
        segs = po.Geometry.DuplicateSegments()
        n = len(segs)
        lines = []
        rad = 0.0
        for s in segs:
            if isinstance(s, rg.LineCurve):
                lines.append(s.Line)
            else:
                ok, a = s.TryGetArc()
                if a.Radius > rad:
                    rad = a.Radius
        if len(lines) < 2:
            okp = False
            break
        pts = [lines[0].From]
        for i in range(len(lines) - 1):
            l1 = lines[i]
            l2 = lines[i + 1]
            okx, ta, tb = rg.Intersect.Intersection.LineLine(l1, l2)
            if not okx:
                okp = False
                break
            pts.append(l1.PointAt(ta))
        if not okp:
            break
        pts.append(lines[len(lines) - 1].To)
        polys.append(pts)
        radii.append(rad)
    if not okp:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    # 폭 방향·중심은 바닥 조각의 첫·끝 꼭짓점(윗변 양 끝)에서
    pa = polys[0][0]
    pbb = polys[0][len(polys[0]) - 1]
    a_old = pa.DistanceTo(pbb)
    if a_old < 100.0:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    u = pbb - pa
    u.Unitize()
    cen = rg.Point3d((pa.X + pbb.X) / 2.0, (pa.Y + pbb.Y) / 2.0, (pa.Z + pbb.Z) / 2.0)
    k = TARGET[mk] / a_old - 1.0
    newc = []
    newp = []
    for idx in range(2):
        pts2 = []
        for p in polys[idx]:
            sdist = (p - cen) * u
            pts2.append(p + u * (sdist * k))
        pl = rg.PolylineCurve(pts2)
        nc = rg.Curve.CreateFilletCornersCurve(pl, radii[idx], tol, atol)
        if nc is None:
            okp = False
            break
        po = pieces[idx]
        pb = (bb, lb)[idx]
        vol = rg.VolumeMassProperties.Compute(pb.Geometry).Volume
        rr = math.sqrt(vol / (math.pi * po.Geometry.GetLength()))
        pp = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
        if not pp or len(pp) == 0 or not pp[0].IsValid:
            okp = False
            break
        newc.append(nc)
        newp.append(pp[0])
    if not okp:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    if DRY:
        rep[mk] = rep.get(mk, [0, round(a_old, 1), round(TARGET[mk], 1)])
        rep[mk][0] += 1
        done += 1
        continue
    r1 = d.Objects.Replace(bot.Id, newc[0], True)
    r2 = d.Objects.Replace(bb.Id, newp[0], True)
    r3 = d.Objects.Replace(lid.Id, newc[1], True)
    r4 = d.Objects.Replace(lb.Id, newp[1], True)
    if not (r1 and r2 and r3 and r4):
        fail["REPLACE_FAIL"] = fail.get("REPLACE_FAIL", 0) + 1
        continue
    for oid in (bot.Id, lid.Id):
        o2 = d.Objects.FindId(oid)
        a2 = o2.Attributes
        a2.SetUserString("width_fix", "폭 a %.0f -> %.0f (도면 값) 2026-10-29" % (a_old, TARGET[mk]))
        o2.CommitChanges()
    rep[mk] = rep.get(mk, [0, round(a_old, 1), round(TARGET[mk], 1)])
    rep[mk][0] += 1
    done += 1
res.append("pairs %d fail %s rep %s" % (done, str(fail), str(rep)))
