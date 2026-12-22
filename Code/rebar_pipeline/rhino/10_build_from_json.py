# -*- coding: utf-8 -*-
# 철근 데이터(JSON) -> Rhino 파이프 모델. rhino_mcp execute_code(IronPython 2.7) 용. f-string·타입힌트 없음.
# 호출 전에 정의: JSON_PATH(철근 JSON), PREFIX(객체 이름 접두어, 예 "DH"), MARKS(None 이면 전부, 아니면 마크 목록), DO_COPING(True/False)
# 조각마다 중심선 곡선(<PREFIX>-RC-<id>) 과 파이프(<PREFIX>-R-<id>)를 만든다. 층: <PREFIX>-철근::<마크>. 굽힘은 CreateFilletCornersCurve.
import json
import math
import Rhino
import Rhino.Geometry as rg
import System.Drawing as sd

d = Rhino.RhinoDoc.ActiveDoc
tol = d.ModelAbsoluteTolerance
atol = d.ModelAngleToleranceRadians
data = json.load(open(JSON_PATH))

# 직경별 색 (README: H16 파랑, H19 보라, H22 이상 자주)
def color_of(dia):
    if dia < 17.0:
        return sd.Color.FromArgb(0, 70, 255)
    if dia < 20.0:
        return sd.Color.FromArgb(180, 80, 230)
    return sd.Color.FromArgb(104, 0, 25)

def get_layer(name, parent, color, doc=d):
    full = parent + "::" + name if parent else name
    idx = doc.Layers.FindByFullPath(full, -1)
    if idx >= 0:
        return idx
    pidx = -1
    if parent:
        pidx = doc.Layers.FindByFullPath(parent, -1)
        if pidx < 0:
            pl = Rhino.DocObjects.Layer()
            pl.Name = parent
            pidx = doc.Layers.Add(pl)
    l = Rhino.DocObjects.Layer()
    l.Name = name
    if pidx >= 0:
        l.ParentLayerId = doc.Layers[pidx].Id
    l.Color = color
    return doc.Layers.Add(l)

globals()['get_layer'] = get_layer
globals()['color_of'] = color_of
globals()['rg'] = rg
globals()['sd'] = sd
globals()['math'] = math
globals()['Rhino'] = Rhino

def make_piece(pc, dia, tol=tol, atol=atol):
    pts = []
    for p in pc["pts"]:
        pts.append(rg.Point3d(p[0], p[1], p[2]))
    pl = rg.Polyline(pts)
    crv = pl.ToPolylineCurve()
    R = pc["radius"]
    if R > 0 and len(pts) > 2:
        f = rg.Curve.CreateFilletCornersCurve(crv, R, tol, atol)
        if f is not None:
            crv = f
    pipe = None
    for fit in (False, True):
        pp = rg.Brep.CreatePipe(crv, dia / 2.0, False, rg.PipeCapMode.Flat, fit, tol, atol)
        if pp is not None and len(pp) > 0 and pp[0].IsValid:
            pipe = pp[0]
            break
    return crv, pipe

globals()['make_piece'] = make_piece

res = []
n_ok = 0
n_fail = 0
lay_parent = PREFIX + "-철근"
for b in data["bars"]:
    mk = b["mark"]
    if MARKS is not None and mk not in MARKS:
        continue
    lidx = get_layer(mk, lay_parent, color_of(b["dia"]))
    for pc in b["pieces"]:
        crv, pipe = make_piece(pc, b["dia"])
        att = Rhino.DocObjects.ObjectAttributes()
        att.LayerIndex = lidx
        att.Name = PREFIX + "-RC-" + pc["id"]
        att.SetUserString("mark", mk)
        att.SetUserString("dia", "%.1f" % b["dia"])
        d.Objects.AddCurve(crv, att)
        if pipe is None:
            n_fail += 1
            res.append("pipe fail " + pc["id"])
            continue
        att2 = Rhino.DocObjects.ObjectAttributes()
        att2.LayerIndex = lidx
        att2.Name = PREFIX + "-R-" + pc["id"]
        att2.SetUserString("mark", mk)
        d.Objects.AddBrep(pipe, att2)
        n_ok += 1

if DO_COPING:
    prof = data["coping"]["profile_s_z"]
    wd = data["coping"]["width"]
    pts = []
    for p in prof:
        pts.append(rg.Point3d(p[0], 0.0, p[1]))
    pts.append(rg.Point3d(prof[0][0], 0.0, prof[0][1]))
    crv = rg.Polyline(pts).ToPolylineCurve()
    ext = rg.Extrusion.Create(crv, wd, True)
    br = ext.ToBrep() if ext is not None else None
    if br is None:
        sf = rg.Surface.CreateExtrusion(crv, rg.Vector3d(0, wd, 0))
        br = sf.ToBrep().CapPlanarHoles(tol)
    cl = get_layer("코핑", PREFIX + "-구조체", sd.Color.FromArgb(200, 170, 80))
    att = Rhino.DocObjects.ObjectAttributes()
    att.LayerIndex = cl
    att.Name = PREFIX + "-CP"
    d.Objects.AddBrep(br, att)
    res.append("coping added, solid=%s" % br.IsSolid)

d.Views.Redraw()
result = "pipes ok=%d fail=%d | %s" % (n_ok, n_fail, "; ".join(res[:6]))
