# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. kds_bend_fix.py 가 건너뛴 특수 굽힘을 KDS 최소 중심선 반지름으로 다시 만든다.
#  - 호 사이에 5 mm 이하의 짧은 직선이 끼어 한 모서리를 이루는 경우(예: 16° 호 + 1 mm 직선 + 74° 호): 하나의 굽힘으로 묶는다.
#  - 곡선의 맨 앞·뒤에 호가 있는 경우: 끝 접선과 이웃 직선의 교점을 기준으로 다시 만든다(끝점이 수 mm 이동할 수 있다).
# 호출: MARKS(빈 목록이면 전체), DRY 를 먼저 정의하고 이 코드를 실행. (함수·중첩 def·컴프리헨션 사용 안 함)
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
fail = {}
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
    crv = cobj.Geometry
    segs = crv.DuplicateSegments()
    n = len(segs)
    # 긴 직선(5 mm 초과)의 인덱스
    longs = []
    for i in range(n):
        s = segs[i]
        if isinstance(s, rg.LineCurve) and s.Line.Length > 5.0:
            longs.append(i)
    if len(longs) < 1:
        continue
    # 굽힘 묶음: 긴 직선 사이(또는 맨 앞·뒤)의 호·짧은 직선
    runs = []
    if longs[0] > 0:
        runs.append((-1, longs[0], 0, longs[0] - 1))
    for k in range(len(longs) - 1):
        a = longs[k]
        b = longs[k + 1]
        if b - a > 1:
            runs.append((a, b, a + 1, b - 1))
    if longs[-1] < n - 1:
        runs.append((longs[-1], -1, longs[-1] + 1, n - 1))
    todo = []
    for r in runs:
        weak = False
        for i in range(r[2], r[3] + 1):
            s = segs[i]
            if not isinstance(s, rg.LineCurve):
                ok, a = s.TryGetArc()
                if ok and a.Radius < rmin - 0.01:
                    weak = True
        if weak:
            todo.append(r)
    if len(todo) == 0:
        continue
    bobj = breps.get(name.replace(ROOT + "-RC-", ROOT + "-R-", 1))
    if bobj is None:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    # 새 구간 만들기
    line_start = {}
    line_end = {}
    new_bend = {}
    new_first = None
    ok_all = True
    for r in todo:
        ia = r[0]
        ib = r[1]
        if ia >= 0 and ib >= 0:
            l1 = segs[ia].Line
            l2 = segs[ib].Line
            u1 = l1.Direction
            u1.Unitize()
            u2 = l2.Direction
            u2.Unitize()
            okx, ta, tb = rg.Intersect.Intersection.LineLine(l1, l2)
            if not okx:
                ok_all = False
                break
            c = l1.PointAt(ta)
            th = rg.Vector3d.VectorAngle(u1, u2)
            t = rmin * math.tan(th / 2.0)
            t1 = c - u1 * t
            t2 = c + u2 * t
            line_end[ia] = t1
            line_start[ib] = t2
            new_bend[r[2]] = rg.ArcCurve(rg.Arc(t1, u1, t2))
        elif ia < 0:
            # 맨 앞 묶음: 곡선 시작점의 접선과 다음 긴 직선의 교점
            l2 = segs[ib].Line
            u2 = l2.Direction
            u2.Unitize()
            s0 = crv.PointAtStart
            ts = crv.TangentAtStart
            ts.Unitize()
            okx, ta, tb = rg.Intersect.Intersection.LineLine(rg.Line(s0, s0 + ts * 1000.0), l2)
            if not okx:
                ok_all = False
                break
            c = rg.Line(s0, s0 + ts * 1000.0).PointAt(ta)
            th = rg.Vector3d.VectorAngle(ts, u2)
            t = rmin * math.tan(th / 2.0)
            t1 = c - ts * t
            t2 = c + u2 * t
            line_start[ib] = t2
            new_bend[r[2]] = rg.ArcCurve(rg.Arc(t1, ts, t2))
        else:
            # 맨 뒤 묶음: 이전 긴 직선과 곡선 끝점 접선의 교점
            l1 = segs[ia].Line
            u1 = l1.Direction
            u1.Unitize()
            e0 = crv.PointAtEnd
            te = crv.TangentAtEnd
            te.Unitize()
            okx, ta, tb = rg.Intersect.Intersection.LineLine(l1, rg.Line(e0 - te * 1000.0, e0))
            if not okx:
                ok_all = False
                break
            c = l1.PointAt(ta)
            th = rg.Vector3d.VectorAngle(u1, te)
            t = rmin * math.tan(th / 2.0)
            t1 = c - u1 * t
            t2 = c + te * t
            line_end[ia] = t1
            new_bend[r[2]] = rg.ArcCurve(rg.Arc(t1, u1, t2))
    if not ok_all:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    skip_idx = {}
    for r in todo:
        for i in range(r[2] + 1, r[3] + 1):
            skip_idx[i] = 1
    parts_new = []
    for i in range(n):
        if i in skip_idx:
            continue
        s = segs[i]
        if i in new_bend:
            parts_new.append(new_bend[i])
        elif isinstance(s, rg.LineCurve):
            p0 = line_start.get(i, s.Line.From)
            p1 = line_end.get(i, s.Line.To)
            if p0.DistanceTo(p1) < 1.0:
                ok_all = False
                break
            parts_new.append(rg.LineCurve(p0, p1))
        else:
            parts_new.append(s)
    if not ok_all:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    joined = rg.Curve.JoinCurves(parts_new, tol * 10)
    if joined is None or len(joined) != 1:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    nc = joined[0]
    vol = rg.VolumeMassProperties.Compute(bobj.Geometry).Volume
    rr = math.sqrt(vol / (math.pi * crv.GetLength()))
    pipes = rg.Brep.CreatePipe(nc, rr, False, rg.PipeCapMode.Flat, True, tol, atol)
    if not pipes or len(pipes) == 0 or not pipes[0].IsValid:
        fail[mk] = fail.get(mk, 0) + 1
        continue
    if DRY:
        res.append((name.encode("unicode_escape"), round(crv.GetLength(), 1), round(nc.GetLength(), 1)))
        fixed += 1
        continue
    r1 = d.Objects.Replace(cobj.Id, nc, True)
    r2 = d.Objects.Replace(bobj.Id, pipes[0], True)
    if not (r1 and r2):
        fail["REPLACE_FAIL"] = fail.get("REPLACE_FAIL", 0) + 1
        continue
    o2 = d.Objects.FindId(cobj.Id)
    a2 = o2.Attributes
    a2.SetUserString("bend_R", "KDS 24 14 21 최소 중심선 R %.2f 적용(끝·복합 굽힘) 2026-10-29" % rmin)
    o2.CommitChanges()
    fixed += 1
res.append("curves %d fail %s" % (fixed, str(fail)))
