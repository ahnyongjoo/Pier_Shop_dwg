# -*- coding: utf-8 -*-
"""외부 모델 파일(.3dm 라이노 · .obj · .ifc · .rvt 안내) → 뷰어 JSON(meshes·lines). 라이노·클로드 없이 동작.
출력 좌표: 미터, three.js 좌표(x, 높이 z→y, −y→z). 구조: {roots:[이름], meshes:[{r,m,name,v,f,color}], lines:[{r,m,name,p,color}]}
- .obj : 그룹(g)별 메쉬. 크기가 1,000 을 넘으면 mm 로 보고 m 로 환산.
- .3dm : 메쉬는 그대로, 곡선은 선(중심선), Brep·Extrusion 은 저장된 렌더 메쉬가 있으면 메쉬(없으면 경계상자). 모델 단위를 m 로 환산, 층 이름 = 그룹.
- .ifc : ifcopenshell 로 모든 제품의 형상을 삼각형으로(철근·보·기둥·슬래브 …), IFC 단위를 m 로 환산, 제품 종류 = 그룹.
- .rvt : Revit 파일은 비공개 형식이라 코드로 직접 읽을 수 없다 → IFC 로 내보내 올리도록 안내(ValueError)."""
import math
import os
import re


def _t(x, y, z):
    return (x, z, -y)


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, c))) for c in rgb[:3])


def _pack(verts, scale):
    out = []
    for x, y, z in verts:
        out += [round(v * scale, 4) for v in _t(x, y, z)]
    return out


def from_obj(path, stem):
    verts, groups, cur = [], {}, "기본"
    mats = {}
    mtl = None
    raw = open(path, "rb").read()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("cp949", errors="replace")                 # 한글 윈도우에서 저장한 OBJ
    lines = txt.splitlines()
    for ln in lines:
        if ln.startswith("mtllib"):
            mtl = os.path.join(os.path.dirname(path), ln.split(None, 1)[1].strip())
    if mtl and os.path.exists(mtl):
        name = None
        for ln in open(mtl, encoding="utf-8", errors="replace"):
            t = ln.split()
            if t and t[0] == "newmtl":
                name = t[1]
            elif t and t[0] == "Kd" and name:
                mats[name] = [float(x) * 255 for x in t[1:4]]
    curmat = None
    for ln in lines:
        t = ln.split()
        if not t:
            continue
        if t[0] == "v":
            verts.append((float(t[1]), float(t[2]), float(t[3])))
        elif t[0] in ("g", "o"):
            cur = " ".join(t[1:]) or "기본"
        elif t[0] == "usemtl":
            curmat = t[1]
        elif t[0] == "f":
            idx = [int(x.split("/")[0]) for x in t[1:]]
            idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
            g = groups.setdefault(cur, {"f": [], "mat": curmat})
            for k in range(1, len(idx) - 1):
                g["f"].append((idx[0], idx[k], idx[k + 1]))
    if not verts:
        raise ValueError("OBJ 에 정점이 없습니다")
    span = max(max(v[i] for v in verts) - min(v[i] for v in verts) for i in range(3))
    scale = 0.001 if span > 1000 else 1.0
    meshes = []
    for name, g in groups.items():
        used = sorted({i for tri in g["f"] for i in tri})
        remap = {o: n for n, o in enumerate(used)}
        meshes.append(dict(r=stem, m="가져온 모델", name=name, v=_pack([verts[i] for i in used], scale), f=[remap[i] for tri in g["f"] for i in tri], color=_hex(mats.get(g["mat"], [150, 170, 190]))))
    return dict(roots=[stem], meshes=meshes, lines=[], note="OBJ %d 정점, 그룹 %d (단위 %s)" % (len(verts), len(meshes), "mm→m" if scale != 1 else "m"))


def from_3dm(path, stem):
    import rhino3dm as R
    import rebar_tubes as RT
    m = R.File3dm.Read(path)
    if m is None:
        raise ValueError("3dm 을 읽지 못했습니다")
    us = str(m.Settings.ModelUnitSystem)
    scale = {"Millimeters": 0.001, "Centimeters": 0.01, "Meters": 1.0, "Inches": 0.0254, "Feet": 0.3048}.get(us.split(".")[-1], 0.001)
    lay = {l.Index: l for l in m.Layers}
    meshes, lines = [], []
    n_box = n_mesh = n_line = 0
    for o in m.Objects:
        g = o.Geometry
        a = o.Attributes
        L = lay.get(a.LayerIndex)
        path_ = (L.FullPath if L else "기본").replace("::", "/")
        parts = path_.split("/")
        mem = parts[0] if len(parts) > 1 else "가져온 모델"
        grp = "/".join(parts[1:]) if len(parts) > 1 else parts[0]
        name = a.Name or grp
        col = _hex(L.Color) if L else "#97a8b8"
        tn = type(g).__name__
        try:
            if tn == "Mesh":
                vs = [(g.Vertices[i].X, g.Vertices[i].Y, g.Vertices[i].Z) for i in range(g.Vertices.Count)]
                fs = []
                for i in range(g.Faces.Count):
                    f = g.Faces[i]
                    fs += [f[0], f[1], f[2]] + ([f[0], f[2], f[3]] if f[2] != f[3] else [])
                meshes.append(dict(r=stem, m=mem, name=grp, v=_pack(vs, scale), f=fs, color=col))
                n_mesh += 1
            elif tn in ("Brep", "Extrusion", "Surface", "SubD"):
                mm = None
                try:
                    mm = g.GetMesh(R.MeshType.Any)
                except Exception:
                    mm = None
                if mm is not None and getattr(mm, "Vertices", None) is not None and mm.Vertices.Count:
                    vs = [(mm.Vertices[i].X, mm.Vertices[i].Y, mm.Vertices[i].Z) for i in range(mm.Vertices.Count)]
                    fs = []
                    for i in range(mm.Faces.Count):
                        f = mm.Faces[i]
                        fs += [f[0], f[1], f[2]] + ([f[0], f[2], f[3]] if f[2] != f[3] else [])
                    meshes.append(dict(r=stem, m=mem, name=grp, v=_pack(vs, scale), f=fs, color=col))
                    n_mesh += 1
                else:
                    b = g.GetBoundingBox()
                    c = [(b.Min.X, b.Min.Y, b.Min.Z), (b.Max.X, b.Min.Y, b.Min.Z), (b.Max.X, b.Max.Y, b.Min.Z), (b.Min.X, b.Max.Y, b.Min.Z), (b.Min.X, b.Min.Y, b.Max.Z), (b.Max.X, b.Min.Y, b.Max.Z), (b.Max.X, b.Max.Y, b.Max.Z), (b.Min.X, b.Max.Y, b.Max.Z)]
                    tri = [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0]
                    meshes.append(dict(r=stem, m=mem, name=grp + " (경계상자)", v=_pack(c, scale), f=tri, color=col))
                    n_box += 1
            elif "Curve" in tn:
                pts = RT.sample(g)
                if len(pts) >= 2:
                    seg = []
                    for i in range(len(pts) - 1):
                        seg += list(_t(*pts[i])) + list(_t(*pts[i + 1]))
                    lines.append(dict(r=stem, m=mem, name=grp, p=[round(v * scale, 4) for v in seg], color=col))
                    n_line += 1
        except Exception:
            continue
    # 같은 층의 선·메쉬는 한 그룹으로 합침(트리가 너무 길어지지 않게)
    def merge(items, kind):
        by = {}
        for it in items:
            k = (it["m"], it["name"])
            if k not in by:
                by[k] = dict(it)
                continue
            if kind == "mesh":
                off = len(by[k]["v"]) // 3
                by[k]["v"] = by[k]["v"] + it["v"]
                by[k]["f"] = by[k]["f"] + [i + off for i in it["f"]]
            else:
                by[k]["p"] = by[k]["p"] + it["p"]
        return list(by.values())
    meshes, lines = merge(meshes, "mesh"), merge(lines, "line")
    return dict(roots=[stem], meshes=meshes, lines=lines, note="3DM 메쉬 %d · 곡선 %d · 경계상자로 대체한 Brep %d (단위 %s → m). Rhino 로 저장하지 않은 3dm 의 Brep 은 렌더 메쉬가 없어 경계상자로 표시됩니다." % (n_mesh, n_line, n_box, us))


def from_ifc(path, stem):
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.unit as U
    f = ifcopenshell.open(path)
    try:
        scale = U.calculate_unit_scale(f)
    except Exception:
        scale = 1.0
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    meshes = []
    it = ifcopenshell.geom.iterator(st, f, 4)
    if not it.initialize():
        raise ValueError("IFC 에서 형상을 찾지 못했습니다")
    seen = 0
    while True:
        sh = it.get()
        prod = f.by_id(sh.id) if hasattr(sh, "id") else None
        geo = sh.geometry
        verts = list(geo.verts)
        faces = list(geo.faces)
        if verts and faces:
            vs = [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts), 3)]
            cls = prod.is_a() if prod else "IfcProduct"
            nm = (getattr(prod, "Name", None) or "") if prod else ""
            col = [150, 170, 190]
            try:
                if geo.materials:
                    d = geo.materials[0].diffuse
                    col = [d.r() * 255, d.g() * 255, d.b() * 255]
            except Exception:
                pass
            meshes.append(dict(r=stem, m=cls, name=(cls + " " + nm).strip() or cls, v=_pack(vs, scale), f=faces, color=_hex(col)))
        seen += 1
        if not it.next():
            break
    # 같은 제품 종류·이름은 합치기(철근 수천 개가 트리를 덮지 않게 종류별 그룹)
    by = {}
    for mm in meshes:
        k = mm["m"]
        if k not in by:
            by[k] = dict(mm, name=k)
            continue
        off = len(by[k]["v"]) // 3
        by[k]["v"] = by[k]["v"] + mm["v"]
        by[k]["f"] = by[k]["f"] + [i + off for i in mm["f"]]
    out = list(by.values())
    return dict(roots=[stem], meshes=out, lines=[], note="IFC 제품 %d개 → 종류 %d 그룹 (단위 환산 %.4g)" % (seen, len(out), scale))


def to_viewer(path):
    ext = os.path.splitext(path)[1].lower()
    stem = os.path.splitext(os.path.basename(path))[0]
    if ext == ".obj":
        return from_obj(path, stem)
    if ext == ".3dm":
        return from_3dm(path, stem)
    if ext == ".ifc":
        return from_ifc(path, stem)
    if ext == ".rvt":
        raise ValueError("Revit(.rvt) 파일은 비공개 형식이라 코드로 직접 읽을 수 없습니다. Revit 에서 [파일 → 내보내기 → IFC] 로 저장한 .ifc 를 올려 주세요.")
    raise ValueError("지원하지 않는 형식입니다(.3dm · .obj · .ifc 가능, .rvt 는 IFC 로 변환)")
