# -*- coding: utf-8 -*-
# 코핑 철근 데이터(JSON) -> 새 File3dm(열린 문서를 건드리지 않음). 11_build_piers.py 가 읽는 입력(층 DH-철근::<마크>, 이름 DH-RC-/DH-R-)을 만든다.
# rhino_mcp execute_code(IronPython 2.7). 호출 전에 정의: JSON_PATH, OUT_3DM
# 중심선 곡선(DH-RC-<id>)과 파이프(DH-R-<id>)를 조각마다 만든다. 굽힘은 CreateFilletCornersCurve.
import io
import json
import math
import Rhino
import Rhino.Geometry as rg
import System
import System.Drawing as sd

data = json.load(io.open(JSON_PATH, encoding="utf-8"))
f3 = Rhino.FileIO.File3dm()
f3.Settings.ModelUnitSystem = Rhino.UnitSystem.Millimeters
f3.Settings.ModelAbsoluteTolerance = 0.001
tol = 0.01
atol = 0.0175
lay_idx = {}
lay_id = {}


def color_of(dia):
    if dia < 17.0:
        return sd.Color.FromArgb(0, 70, 255)
    if dia < 20.0:
        return sd.Color.FromArgb(180, 80, 230)
    return sd.Color.FromArgb(104, 0, 25)


def get_layer(path, color, f3=f3, lay_idx=lay_idx, lay_id=lay_id):
    if path in lay_idx:
        return lay_idx[path]
    parent = path.rsplit("::", 1)[0] if "::" in path else None
    if parent is not None:
        get_layer(parent, color)
    l = Rhino.DocObjects.Layer()
    l.Id = System.Guid.NewGuid()
    l.Name = path.rsplit("::", 1)[-1]
    l.Color = color
    if parent is not None:
        l.ParentLayerId = lay_id[parent]
    lay_id[path] = l.Id
    f3.AllLayers.Add(l)
    lay_idx[path] = f3.AllLayers.Count - 1
    return lay_idx[path]


def make_piece(pc, dia, tol=tol, atol=atol):
    pts = []
    for p in pc["pts"]:
        pts.append(rg.Point3d(p[0], p[1], p[2]))
    crv = rg.Polyline(pts).ToPolylineCurve()
    R = pc["radius"]
    if R > 0 and len(pts) > 2:
        fc = rg.Curve.CreateFilletCornersCurve(crv, R, tol, atol)
        if fc is not None:
            crv = fc
    pipe = None
    for fit in (False, True):
        pp = rg.Brep.CreatePipe(crv, dia / 2.0, False, rg.PipeCapMode.Flat, fit, tol, atol)
        if pp is not None and len(pp) > 0 and pp[0].IsValid:
            pipe = pp[0]
            break
    return crv, pipe


for k, v in (("get_layer", get_layer), ("make_piece", make_piece), ("color_of", color_of), ("rg", rg), ("Rhino", Rhino), ("math", math), ("System", System), ("sd", sd),
             ("lay_idx", lay_idx), ("lay_id", lay_id), ("f3", f3)):
    globals()[k] = v

n_ok = 0
n_fail = 0
for b in data["bars"]:
    mk = b["mark"]
    li = get_layer("DH-철근::" + mk, color_of(b["dia"]))
    for pc in b["pieces"]:
        crv, pipe = make_piece(pc, b["dia"])
        a1 = Rhino.DocObjects.ObjectAttributes()
        a1.LayerIndex = li
        a1.Name = "DH-RC-" + pc["id"]
        a1.SetUserString("mark", mk)
        a1.SetUserString("dia", "%.1f" % b["dia"])
        f3.Objects.Add(crv, a1)
        if pipe is None:
            n_fail += 1
            continue
        a2 = Rhino.DocObjects.ObjectAttributes()
        a2.LayerIndex = li
        a2.Name = "DH-R-" + pc["id"]
        a2.SetUserString("mark", mk)
        f3.Objects.Add(pipe, a2)
        n_ok += 1
ok = f3.Write(OUT_3DM, 8)
result = "write=%s pipes ok=%d fail=%d objects=%d" % (ok, n_ok, n_fail, f3.Objects.Count)
