# -*- coding: utf-8 -*-
# 교각 구조 데이터(JSON) -> 3dm 파일(말뚝·기둥·코핑 콘크리트 + 선택한 교각의 코핑 철근). rhino_mcp execute_code(IronPython 2.7).
# 열린 문서를 건드리지 않고 새 File3dm 에 만들어 OUT_3DM 에 쓴다. 호출 전에 정의:
#   PIERS_JSON, OUT_3DM, REBAR_3DM(코핑 철근 3dm, 없으면 None), REBAR_PIERS(철근을 놓을 교각 이름 목록),
#   STD_JSON(data/layer_standard.json), META_JSON(data/build_meta.json: 콘크리트 fck·도면, 교각별 코핑 재료표 정보)
# 기본 설정은 4개교 샘플(운곡·옥성·산외·Ramp-A) 공통 표준(RULES L1~L8):
#   층 <교각>::말뚝/기둥/코핑(표준 색), 콘크리트 이름 <교각>-PL<nn>/-CL<nn>/-CP + 속성 id, role, fck, source_views
#   코핑 철근 <교각>::철근::코핑::<마크>, 중심선 <교각>::철근::중심선, 파이프 ColorFromObject(직경별 색), 속성 10종
import io
import json
import math
import re
import Rhino
import Rhino.Geometry as rg
import System
import System.Drawing as sd

data = json.load(io.open(PIERS_JSON, encoding="utf-8"))
STD = json.load(io.open(STD_JSON, encoding="utf-8"))
META = json.load(io.open(META_JSON, encoding="utf-8"))
f3 = Rhino.FileIO.File3dm()
f3.Settings.ModelUnitSystem = Rhino.UnitSystem.Millimeters
f3.Settings.ModelAbsoluteTolerance = 0.001

layer_index = {}
layer_id = {}


def U(s):
    return s  # json 을 io.open(encoding="utf-8") 로 읽어 키가 유니코드이므로 그대로 조회


def rgb(a):
    return sd.Color.FromArgb(a[0], a[1], a[2])


def add_layer(path, color, f3=f3, layer_index=layer_index, layer_id=layer_id):
    if path in layer_index:
        return layer_index[path]
    parent = None
    name = path
    if "::" in path:
        parent, name = path.rsplit("::", 1)
        add_layer(parent, sd.Color.FromArgb(60, 60, 60))
    l = Rhino.DocObjects.Layer()
    l.Id = System.Guid.NewGuid()  # 새 Layer 는 Id 가 비어 있어 상위 층 연결이 끊김(RULES L5)
    l.Name = name
    l.Color = color
    if parent is not None:
        l.ParentLayerId = layer_id[parent]
    layer_id[path] = l.Id
    f3.AllLayers.Add(l)
    layer_index[path] = f3.AllLayers.Count - 1
    return layer_index[path]


for k, v in (("add_layer", add_layer), ("rg", rg), ("Rhino", Rhino), ("math", math), ("System", System), ("sd", sd),
             ("U", U), ("STD", STD), ("META", META), ("re", re), ("layer_id", layer_id), ("layer_index", layer_index), ("f3", f3), ("rgb", rgb)):
    globals()[k] = v

prof = data["coping"]["profile_s_z"]
width = data["coping"]["width"]


def coping_brep(prof=prof, width=width):
    pts = []
    for p in prof:
        pts.append(rg.Point3d(p[0], 0.0, p[1]))
    pts.append(rg.Point3d(prof[0][0], 0.0, prof[0][1]))
    crv = rg.Polyline(pts).ToPolylineCurve()
    ext = rg.Extrusion.Create(crv, width, True)
    return ext.ToBrep()


def dia_color(label):
    n = re.sub(r"\D", "", label)
    c = STD["dia_colors"].get(n)
    return rgb(c) if c else sd.Color.FromArgb(120, 120, 120)


globals()['dia_color'] = dia_color

rebar_src = None
if REBAR_3DM is not None:
    rebar_src = Rhino.FileIO.File3dm.Read(REBAR_3DM)
    rb_layers = {}
    for L in rebar_src.AllLayers:
        rb_layers[L.Index] = (L.FullPath, L.Color)

report = []
for pr in data["piers"]:
    nm = pr["name"]
    ux, uy = pr["u"]
    vx, vy = pr["v"]
    XL, YL = pr["left"]
    XR, YR = pr["right"]
    zcl = pr["el_cl"]
    zg = pr["el_ground"]
    zpb = pr["el_pb"]
    R = pr["col_dia"] / 2.0
    add_layer(nm, rgb(STD[U("layers")][U("교각")]))
    lp = add_layer(nm + "::말뚝", rgb(STD[U("layers")][U("말뚝")]))
    lc = add_layer(nm + "::기둥", rgb(STD[U("layers")][U("기둥")]))
    lk = add_layer(nm + "::코핑", rgb(STD[U("layers")][U("코핑")]))
    add_layer(nm + "::철근", rgb(STD[U("layers")][U("철근")]))
    add_layer(nm + "::철근::코핑", rgb(STD[U("layers")][U("철근::코핑")]))
    lcl = add_layer(nm + "::철근::중심선", rgb(STD[U("layers")][U("철근::중심선")]))

    def conc(geom, layer, name, role, fck):
        att = Rhino.DocObjects.ObjectAttributes()
        att.LayerIndex = layer
        att.Name = name
        att.SetUserString("id", name)
        att.SetUserString("role", role)
        att.SetUserString("fck", fck)
        att.SetUserString("source_views", META["source_views"])
        f3.Objects.Add(geom, att)

    globals()['conc'] = conc
    for side, (X, Y), n2 in (("L", (XL, YL), "01"), ("R", (XR, YR), "02")):
        for tag, z0, z1, ly, nn, role, fck in (
                ("말뚝", zpb, zg, lp, nm + "-PL" + n2, "drilled shaft D%d (EL %.3f ~ %.3f)" % (pr["col_dia"], zpb / 1000.0, zg / 1000.0), META["fck_pile"]),
                ("기둥", zg, zcl, lc, nm + "-CL" + n2, "column D%d (EL %.3f ~ %.3f)" % (pr["col_dia"], zg / 1000.0, zcl / 1000.0), META["fck_column_by_pier"][nm])):
            cyl = rg.Cylinder(rg.Circle(rg.Plane(rg.Point3d(X, Y, z0), rg.Vector3d.ZAxis), R), z1 - z0)
            conc(cyl.ToBrep(True, True), ly, nn, role, fck)
    O = rg.Point3d(XL - pr["s_left"] * ux - pr["w_center"] * vx, YL - pr["s_left"] * uy - pr["w_center"] * vy, zcl)
    plane = rg.Plane(O, rg.Vector3d(ux, uy, 0.0), rg.Vector3d(vx, vy, 0.0))
    xf = rg.Transform.PlaneToPlane(rg.Plane.WorldXY, plane)
    cb = coping_brep()
    cb.Transform(xf)
    conc(cb, lk, nm + "-CP", "coping (single shaft pair, 24200 x 3500)", META["fck_coping"])
    nrb = 0
    if rebar_src is not None and nm in REBAR_PIERS:
        cm = META["coping"][nm]
        for o in rebar_src.Objects:
            on = o.Attributes.Name or ""
            if on == "DH-CP":
                continue
            lp_path, lcol = rb_layers[o.Attributes.LayerIndex]
            mk = lp_path.split("::")[-1]
            mt = cm[mk]
            g = o.Geometry.Duplicate()
            g.Transform(xf)
            is_curve = on.startswith("DH-RC-")
            name = nm + ("-RC-" if is_curve else "-R-") + on[len("DH-RC-"):] if is_curve else nm + "-R-" + on[len("DH-R-"):]
            if is_curve:
                li = lcl
            else:
                li = add_layer(nm + "::철근::코핑::" + mk, rgb(STD[U("코핑_마크층")]))
            att = Rhino.DocObjects.ObjectAttributes()
            att.LayerIndex = li
            att.Name = name
            if not is_curve:
                att.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromObject
                att.ObjectColor = dia_color(mt["dia"])
            att.SetUserString("id", name)
            att.SetUserString("mark", mk)
            att.SetUserString("dia", mt["dia"])
            att.SetUserString("shape", mt["shape"])
            att.SetUserString("occurrence", on.split("-", 3)[-1] if on.count("-") >= 3 else on)
            att.SetUserString("host", nm + "-CP")
            att.SetUserString("anchor_hosts", "")
            att.SetUserString("design_length", "%.3f" % mt["L"])
            att.SetUserString("coupler_length", "0.000")
            att.SetUserString("src", mt["src"])
            f3.Objects.Add(g, att)
            nrb += 1
    report.append("%s: 말뚝2 기둥2 코핑1 철근객체 %d" % (nm, nrb))

ok = f3.Write(OUT_3DM, 8)
result = "write=%s objects=%d layers=%d | %s" % (ok, f3.Objects.Count, f3.AllLayers.Count, "; ".join(report))
