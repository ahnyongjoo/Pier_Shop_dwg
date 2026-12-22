# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 철근 중심선의 굽힘(직선-호-직선)이 KDS 24 14 21 표 4.5-1 의 최소 중심선 반지름보다
# 작으면 기준 반지름으로 다시 만든다: D16 이하 1.5·db, D19 이상 2.25·db (db = 공칭 지름). 파이프도 같은 반지름으로 교체한다.
# 접선 길이 t = R·tan(θ/2)만큼 이웃 직선을 줄이고 호는 (시작점, 시작 접선, 끝점)으로 다시 만든다. 호 옆에 호가 있거나
# 직선이 짧아 줄일 수 없으면 건드리지 않고 목록에 남긴다.
# 숨김·잠금 상태의 객체도 교체한다(Replace ignoreModes=True) 하고, 교체 실패는 skipped 의 REPLACE_FAIL 로 센다.
# 호출: MARKS(마크 목록, 빈 목록이면 전체), DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
NOM = {13: 12.7, 16: 15.9, 19: 19.1, 22: 22.2, 25: 25.4, 29: 28.6, 32: 31.8, 35: 34.9}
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
res = []
fixed = 0
arcs_fixed = 0
skipped = {}
bad = 0
for name in sorted(curves.keys()):
    parts = name.split("-")
    mk = parts[2]
    if len(parts) > 4 and parts[3].isdigit():
        mk = mk + "-" + parts[3]
    if len(MARKS) > 0 and mk not in MARKS:
        continue
    cobj = curves[name]
    dia = cobj.Attributes.GetUserString("dia") or ""
    digits = ""
    for ch in dia:
        if ch.isdigit():
            digits += ch
    if not digits:
        continue
    num = int(digits)
    db = NOM.get(num, 0.0)
    if db == 0.0:
        continue
    rmin = 1.5 * db if num <= 16 else 2.25 * db
    segs = cobj.Geometry.DuplicateSegments()
    n = len(segs)
    need = []
    for i in range(n):
        s = segs[i]
        if isinstance(s, rg.LineCurve):
            continue
        ok, a = s.TryGetArc()
        if ok and a.Radius < rmin - 0.01:
            need.append(i)
    if len(need) == 0:
        continue
    bobj = breps.get(name.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    if bobj is None:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    starts = {}
    ends = {}
    newarc = {}
    ok_all = True
    for i in need:
        if i == 0 or i == n - 1 or not isinstance(segs[i - 1], rg.LineCurve) or not isinstance(segs[i + 1], rg.LineCurve):
            ok_all = False
            break
        l1 = segs[i - 1].Line
        l2 = segs[i + 1].Line
        u1 = l1.Direction
        u1.Unitize()
        u2 = l2.Direction
        u2.Unitize()
        okx, ta, tb = rg.Intersect.Intersection.LineLine(l1, l2)
        if not okx:
            ok_all = False
            break
        c = l1.PointAt(ta)
        theta = rg.Vector3d.VectorAngle(u1, u2)
        t = rmin * math.tan(theta / 2.0)
        t1 = c - u1 * t
        t2 = c + u2 * t
        starts[i + 1] = t2
        ends[i - 1] = t1
        newarc[i] = rg.Arc(t1, u1, t2)
    if not ok_all:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    parts_new = []
    for i in range(n):
        s = segs[i]
        if isinstance(s, rg.LineCurve):
            p0 = starts.get(i, s.Line.From)
            p1 = ends.get(i, s.Line.To)
            if p0.DistanceTo(p1) < 1.0:
                ok_all = False
                break
            parts_new.append(rg.LineCurve(p0, p1))
        elif i in newarc:
            parts_new.append(rg.ArcCurve(newarc[i]))
        else:
            parts_new.append(s)
    if not ok_all:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    joined = rg.Curve.JoinCurves(parts_new, tol * 10)
    if joined is None or len(joined) != 1:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    nc = joined[0]
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * cobj.Geometry.GetLength()))
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pipes or len(pipes) == 0 or not pipes[0].IsValid:
        skipped[mk] = skipped.get(mk, 0) + 1
        continue
    if DRY:
        fixed += 1
        arcs_fixed += len(need)
        continue
    r1 = d.Objects.Replace(cobj.Id, nc, True)
    r2 = d.Objects.Replace(bobj.Id, pipes[0], True)
    if not (r1 and r2):
        skipped["REPLACE_FAIL"] = skipped.get("REPLACE_FAIL", 0) + 1
        continue
    o2 = d.Objects.FindId(cobj.Id)
    a2 = o2.Attributes
    a2.SetUserString("bend_R", "KDS 24 14 21 최소 중심선 R %.2f 적용 2026-10-29" % rmin)
    o2.CommitChanges()
    fixed += 1
    arcs_fixed += len(need)
res.append("curves %d arcs %d skipped %s" % (fixed, arcs_fixed, str(skipped)))
