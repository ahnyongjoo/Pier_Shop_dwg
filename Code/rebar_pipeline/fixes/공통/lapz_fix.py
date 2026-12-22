# -*- coding: utf-8 -*-
# Rhino(IronPython, execute_code)에서 실행. 코핑 주철근 겹침(좌·우 조각)이 위아래로 어긋나 있으면(z 차이) 우 조각을 좌 조각과
# 같은 선으로 되돌린다. 설계 단계에서는 같은 평면에 겹쳐 두고 시공할 때 앞뒤로 붙인다(사용자 2026-10-29). 호출 전 MARKS, DRY 정의.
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
es = Rhino.DocObjects.ObjectEnumeratorSettings()
es.HiddenObjects = True
es.NormalObjects = True
cur = {}
for o in d.Objects.GetObjectList(es):
    n = o.Name or ""
    if n.startswith(ROOT + "-RC-") or n.startswith(ROOT + "-R-"):
        cur[n] = o
res = []
moved = 0
for n in sorted(cur.keys()):
    if not n.startswith(ROOT + "-RC-") or not n.endswith(u"\uc6b0"):
        continue
    mk = n.split("-")[2]
    if mk not in MARKS:
        continue
    base = n[:-2]
    lf = base + u"-\uc88c"
    bn = n.replace(ROOT + "-RC-", ROOT + "-R-", 1)
    if lf not in cur or bn not in cur:
        continue
    zs = []
    for g in (cur[lf].Geometry, cur[n].Geometry):
        segs = g.DuplicateSegments()
        if len(segs) == 0:
            segs = [g]
        best = 0.0
        zz = None
        for s in segs:
            if isinstance(s, rg.LineCurve) and abs(s.Line.From.Z - s.Line.To.Z) < 0.5 and s.Line.Length > best:
                best = s.Line.Length
                zz = s.Line.From.Z
        zs.append(zz)
    if zs[0] is None or zs[1] is None:
        res.append("noflat " + n)
        continue
    dz = zs[1] - zs[0]
    if abs(dz) < 0.5:
        continue
    if not DRY:
        xf = rg.Transform.Translation(0, 0, -dz)
        d.Objects.Transform(cur[n].Id, xf, True)
        d.Objects.Transform(cur[bn].Id, xf, True)
        a = d.Objects.FindId(cur[n].Id)
        at = a.Attributes
        at.SetUserString("lap_plane", "겹침 같은 평면(z 어긋남 %.1f 되돌림) 2026-10-29" % dz)
        a.CommitChanges()
    moved += 1
res.append("moved %d" % moved)
