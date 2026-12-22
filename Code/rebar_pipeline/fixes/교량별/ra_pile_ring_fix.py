# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. Ramp-A 현장타설말뚝 주철근 링을 배근도(교각(4) 단면 H-H·J-J, 외경 2,500, 피복 225)대로 반지름 RMAIN 으로 옮긴다.
# P1-1·P1-2: 수직 직선 철근 → 각 철근을 반지름 방향으로 평행이동(지름·길이 불변). P2-1(감는 철근)·P3-1·P3-2(타이): 주철근 바깥에서 감는 철근에 걸리도록 축(0,0) 기준 XY 로 FHOOP 배 확대 후 같은 반지름 파이프로 교체.
# 호출: RMAIN, RHOOP_OLD, RHOOP_NEW, DRY 를 먼저 정의. (함수·중첩 def·컴프리헨션 사용 안 함)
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
items = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-P") or n.startswith(ROOT + "-R-P"):
        parts = n.split("-")
        sub = "-".join(parts[2:4]) if (len(parts) > 3 and parts[3].isdigit() and len(parts[3]) == 1) else parts[2]
        if sub in ("P1-1", "P1-2", "P2-1", "P3-1", "P3-2"):
            items[n] = (sub, o)
res = []
nmain = 0
nhoop = 0
fh = RHOOP_NEW / RHOOP_OLD
xs = rg.Transform.Scale(rg.Plane.WorldXY, fh, fh, 1.0)
for n in sorted(items.keys()):
    sub, o = items[n]
    g = o.Geometry
    if sub in ("P1-1", "P1-2"):
        c = g.GetBoundingBox(True).Center
        r = math.hypot(c.X, c.Y)
        if r < 1.0:
            res.append("center? " + n)
            continue
        k = (RMAIN - r) / r
        mv = rg.Vector3d(c.X * k, c.Y * k, 0.0)
        if not DRY:
            d.Objects.Transform(o.Id, rg.Transform.Translation(mv), True)
        nmain += 1
    else:
        if n.startswith(ROOT + "-RC-"):
            bn = n.replace(ROOT + "-RC-", ROOT + "-R-", 1)
            if bn not in items:
                res.append("no brep " + n)
                continue
            bo = items[bn][1]
            nc = g.DuplicateCurve()
            nc.Transform(xs)
            if DRY:
                nhoop += 1
                continue
            vol = rg.VolumeMassProperties.Compute(bo.Geometry).Volume
            rr = math.sqrt(vol / (math.pi * g.GetLength()))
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
            o2.Attributes.SetUserString("pile_fix", "말뚝 링 도면(225) 맞춤: 감는 철근 x%.4f 2026-10-29" % fh)
            o2.CommitChanges()
            nhoop += 1
if not DRY:
    for n in sorted(items.keys()):
        sub, o = items[n]
        if sub in ("P1-1", "P1-2"):
            o2 = d.Objects.FindId(o.Id)
            o2.Attributes.SetUserString("pile_fix", "말뚝 주철근 링 반지름 %.1f(피복 225, 도면 배근도) 2026-10-29" % RMAIN)
            o2.CommitChanges()
res.insert(0, "main %d hoop %d" % (nmain, nhoop))
