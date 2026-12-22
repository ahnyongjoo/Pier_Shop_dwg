# -*- coding: utf-8 -*-
# 기둥·말뚝 철근 JSON -> 기존 교각 3dm 에 중심선 곡선 + 파이프로 추가해 OUT_3DM 에 저장. rhino_mcp execute_code(IronPython 2.7).
# 호출 전에 정의: BARS_JSON, SRC_3DM, OUT_3DM, STD_JSON(data/layer_standard.json)
# 기본 설정은 4개교 샘플(운곡·옥성·산외·Ramp-A) 공통 표준(RULES L1~L8, layer_standard.json):
#   층 <교각>::철근::<기둥|말뚝|코핑>::<마크>, <교각>::철근::중심선 / 층 색 표준 / 파이프 = ColorFromObject(직경별 색) / 중심선 = ColorFromLayer
#   이름: 파이프 <교각>-R-<마크>-<좌우><번호>, 중심선 <교각>-RC-<마크>-<좌우><번호>
#   속성 10종: id, mark, dia, shape, occurrence, host, anchor_hosts, design_length, coupler_length, src
#   부위(L4): 철근 중심 z >= 지반고 -> 기둥, 그 밖 -> 말뚝. 지반고를 가로지르는 연속 주철근 P1·P2 는 기둥.
import io
import json
import re
import Rhino
import Rhino.Geometry as rg
import System.Drawing as sd

data = json.load(io.open(BARS_JSON, encoding="utf-8"))
STD = json.load(io.open(STD_JSON, encoding="utf-8"))
f3 = Rhino.FileIO.File3dm.Read(SRC_3DM)
lay = {}
for L in f3.AllLayers:
    lay[L.FullPath] = L.Index


def U(s):
    return s  # json 을 io.open(encoding="utf-8") 로 읽어 키가 유니코드이므로 그대로 조회


def rgb(a):
    return sd.Color.FromArgb(a[0], a[1], a[2])


def get_layer(path, color, f3=f3, lay=lay):
    if path in lay:
        return lay[path]
    parent = path.rsplit("::", 1)[0] if "::" in path else None
    l = Rhino.DocObjects.Layer()
    l.Name = path.rsplit("::", 1)[-1]
    l.Color = color
    if parent is not None:
        if parent not in lay:
            get_layer(parent, sd.Color.FromArgb(60, 60, 60))
        for L in f3.AllLayers:
            if L.FullPath == parent:
                l.ParentLayerId = L.Id
    f3.AllLayers.Add(l)
    lay[path] = f3.AllLayers.Count - 1
    return lay[path]


globals()['get_layer'] = get_layer
globals()['U'] = U
globals()['STD'] = STD
globals()['rgb'] = rgb
globals()['re'] = re
globals()['json'] = json
globals()['sd'] = sd
globals()['Rhino'] = Rhino
globals()['rg'] = rg
globals()['f3'] = f3
globals()['lay'] = lay

SHAPE_DESC = {"P1": "straight", "P2": "straight", "P3": "hoop-closed", "P3-1": "hoop-closed", "P3-2": "hoop-lap-pair",
              "P4": "bar-legs-up", "P5": "tie-hook-90/135", "P6": "U-hairpin"}


def dia_color(label):
    n = re.sub(r"\D", "", label)
    c = STD["dia_colors"].get(n)
    return rgb(c) if c else sd.Color.FromArgb(120, 120, 120)


globals()['SHAPE_DESC'] = SHAPE_DESC
globals()['dia_color'] = dia_color
tol = 0.01
atol = 0.0175
n_ok = 0
n_fail = 0
seq = {}
for pr in data["piers"]:
    nm = pr["name"]
    zg = pr["zg"]
    get_layer(nm + "::철근", rgb(STD[U("layers")][U("철근")]))
    get_layer(nm + "::철근::기둥", rgb(STD[U("layers")][U("철근::기둥")]))
    get_layer(nm + "::철근::말뚝", rgb(STD[U("layers")][U("철근::말뚝")]))
    lcl = get_layer(nm + "::철근::중심선", rgb(STD[U("layers")][U("철근::중심선")]))
    for col in pr["cols"]:
        n2 = "01" if col["side"] == "L" else "02"
        for b in col["bars"]:
            mk = b["mark"]
            r = b["dia"] / 2.0
            if b["kind"] == "line":
                crv = rg.LineCurve(rg.Point3d(*b["p0"]), rg.Point3d(*b["p1"]))
                zc = (b["p0"][2] + b["p1"][2]) / 2.0
            elif b["kind"] == "poly":
                pl = rg.Polyline([rg.Point3d(q[0], q[1], q[2]) for q in b["pts"]])
                crv = pl.ToPolylineCurve()
                if b["rad"] > 0:
                    fc = rg.Curve.CreateFilletCornersCurve(crv, b["rad"], tol, atol)
                    if fc is not None:
                        crv = fc
                zs = [q[2] for q in b["pts"]]
                zc = sum(zs) / len(zs)
            elif b["kind"] == "circle":
                crv = rg.ArcCurve(rg.Circle(rg.Plane(rg.Point3d(*b["c"]), rg.Vector3d.ZAxis), b["r"]))
                zc = b["c"][2]
            else:
                c = b["c"]
                pl2 = rg.Plane(rg.Point3d(c[0], c[1], c[2]), rg.Vector3d.ZAxis)
                crv = rg.ArcCurve(rg.Arc(rg.Circle(pl2, b["r"]), rg.Interval(b["a0"], b["a1"])))
                zc = c[2]
            if mk in ("P1", "P2"):
                part = "기둥"
            else:
                part = "기둥" if zc >= zg else "말뚝"
            host = nm + "-CL" + n2 if part == "기둥" else nm + "-PL" + n2
            anchor = nm + "-PL" + n2 + "," + nm + "-CP" if mk in ("P1", "P2") else ""
            if part == "기둥":
                mcol = STD[U("기둥_마크층")].get(mk, [120, 120, 120])
            else:
                mcol = STD[U("말뚝_마크층")]
            li = get_layer(nm + "::철근::" + part + "::" + mk, rgb(mcol))
            key = (nm, col["side"], mk)
            seq[key] = seq.get(key, 0) + 1
            tag = "%s%03d" % (col["side"], seq[key])
            dl = b["dia_label"]

            def attrs(name, layer_index, by_object, color, mk, dl, b, tag, host, anchor, SHAPE_DESC=SHAPE_DESC, Rhino=Rhino):
                a = Rhino.DocObjects.ObjectAttributes()
                a.LayerIndex = layer_index
                a.Name = name
                if by_object:
                    a.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromObject
                    a.ObjectColor = color
                a.SetUserString("id", name)
                a.SetUserString("mark", mk)
                a.SetUserString("dia", dl)
                a.SetUserString("shape", b["shape"] + " " + SHAPE_DESC.get(mk, ""))
                a.SetUserString("occurrence", tag)
                a.SetUserString("host", host)
                a.SetUserString("anchor_hosts", anchor)
                a.SetUserString("design_length", "%.3f" % b["design_length"])
                a.SetUserString("coupler_length", "0.000")
                a.SetUserString("src", b["src"])
                return a

            globals()['attrs'] = attrs
            att = attrs("%s-RC-%s-%s" % (nm, mk, tag), lcl, False, None, mk, dl, b, tag, host, anchor)
            f3.Objects.Add(crv, att)
            pp = rg.Brep.CreatePipe(crv, r, False, rg.PipeCapMode.Flat, False, tol, atol)
            att2 = attrs("%s-R-%s-%s" % (nm, mk, tag), li, True, dia_color(dl), mk, dl, b, tag, host, anchor)
            if pp is not None and len(pp) > 0:
                f3.Objects.Add(pp[0], att2)
                n_ok += 1
            else:
                n_fail += 1
ok = f3.Write(OUT_3DM, 8)
result = "write=%s pipes=%d fail=%d objects=%d" % (ok, n_ok, n_fail, f3.Objects.Count)
