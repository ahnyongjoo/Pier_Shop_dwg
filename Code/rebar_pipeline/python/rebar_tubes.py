# -*- coding: utf-8 -*-
"""라이노 없이 철근 중심선(3dm) -> 튜브 메쉬 -> OBJ(+MTL) / 웹 뷰어용 색인 json. 콘크리트는 구조읽기 json 으로 메쉬를 만든다.
 - 중심선: 직선·폴리라인은 제어점, 호(NURBS)는 40 분할 샘플링
 - 튜브: 회전 최소 프레임으로 지름(dia 속성 숫자) 원을 훑어 만든 메쉬(양 끝 막음)
 - OBJ: 그룹 g <루트>/<부재>/<마크> (콘크리트는 <루트>/콘크리트/<부분>) 로 나눠 라이노·뷰어에서 껐다켰다 가능, usemtl = 직경별·부분별 색
 - 색인 json: 객체별 마크·발생·부재·직경·길이·정점 범위 (뷰어에서 클릭 -> 시공상세도 연결용)
사용: python rebar_tubes.py <교각 폴더(구조읽기.json·전체중심선.3dm)> <출력 폴더> [--name 이름] [--sides 10] [--no-concrete] [--e0 m --n0 m (받침좌표.json 으로 좌표 이동)]
출력: <이름>.obj, <이름>.mtl, <이름>_index.json"""
import json
import math
import os
import sys

import rhino3dm as R

PALETTE = {"S22": (0.90, 0.31, 0.31), "S25": (0.31, 0.47, 0.90), "S29": (0.24, 0.67, 0.78), "H22": (0.31, 0.78, 0.47), "H19": (0.78, 0.31, 0.78), "H25": (0.94, 0.67, 0.24)}
DEFAULT = (0.8, 0.8, 0.8)


def dia_color(dia):
    """직경 표기(예 'S25', 'H19')의 색. 표에 있는 직경은 고정 색, 그 밖의 직경은 숫자·강종 문자로 같은 색이 나오게 계산(직경 문자열을 코드에 늘어놓지 않음)."""
    if dia in PALETTE:
        return PALETTE[dia]
    n = int("".join(c for c in str(dia) if c.isdigit()) or 0)
    k = sum(ord(c) for c in str(dia) if not c.isdigit())
    return (((n * 37 + k * 11) % 160 + 60) / 255.0, ((n * 91 + k * 7) % 160 + 60) / 255.0, ((n * 53 + k * 13) % 160 + 60) / 255.0)
CONC = {"기초": (0.47, 0.55, 0.78), "기둥": (0.78, 0.47, 0.35), "코핑": (0.78, 0.70, 0.35), "버림콘크리트": (0.63, 0.63, 0.63), "받침 콘크리트": (0.72, 0.72, 0.62), "커플러": (1.0, 1.0, 1.0)}


ARC_N = 40


def sample(crv):
    """중심선 -> 점 목록. PolyCurve 는 구간별: 직선은 끝점만, 호(NURBS)는 ARC_N 분할(꺾임이 잘리지 않게)."""
    pts = []

    def add(p):
        q = (p.X, p.Y, p.Z)
        if not pts or math.dist(q, pts[-1]) > 1e-6:
            pts.append(q)

    def one(c):
        if hasattr(c, "SegmentCount") and c.SegmentCount > 0:
            for i in range(c.SegmentCount):
                one(c.SegmentCurve(i))
            return
        dm = c.Domain
        if type(c).__name__ == "PolylineCurve":                  # 꺾은선: 모든 점(이전에는 처음·끝 두 점만 써서 반원·갈고리·저부철근이 직선으로 보였다 — 2026-11-16)
            for i in range(c.PointCount):
                add(c.Point(i))
            return
        if type(c).__name__ == "LineCurve" or (getattr(c, "Degree", 0) == 1 and not hasattr(c, "Points")):
            add(c.PointAtStart)
            add(c.PointAtEnd)
        elif getattr(c, "Degree", None) == 1 and hasattr(c, "Points"):
            for i in range(c.Points.Count):
                add(c.Points[i].Location)
        else:
            # 호·원: 꺾인 각도에 비례해 분할(각 5.6° 마다 한 점, 6~96 분할). 고정 12 분할이면 띠철근 원이 12각형으로 보였다.
            n = ARC_N
            try:
                t0, t1 = c.TangentAt(dm.T0), c.TangentAt(dm.T1)
                dot = max(-1.0, min(1.0, t0.X * t1.X + t0.Y * t1.Y + t0.Z * t1.Z))
                ang = math.acos(dot)
                if c.IsClosed:
                    ang = 2 * math.pi
                else:                                          # 반원 이상은 시작·끝 접선만으로 각을 못 재므로 중간 접선으로 보강
                    tm = c.TangentAt((dm.T0 + dm.T1) / 2.0)
                    d1 = math.acos(max(-1.0, min(1.0, t0.X * tm.X + t0.Y * tm.Y + t0.Z * tm.Z)))
                    ang = max(ang, 2 * d1)
                n = int(max(6, min(96, math.ceil(ang / (math.pi / 32.0)))))
            except Exception:
                pass
            for i in range(n + 1):
                add(c.PointAt(dm.T0 + (dm.T1 - dm.T0) * i / n))
    one(crv)
    return pts


def _norm(v):
    l = math.sqrt(sum(a * a for a in v)) or 1.0
    return tuple(a / l for a in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def tube(pts, radius, sides=10):
    """점 목록 -> (정점, 면). 회전 최소 프레임."""
    if len(pts) < 2:
        return [], []
    tang = []
    for i in range(len(pts)):
        a = pts[i - 1] if i > 0 else pts[i]
        b = pts[i + 1] if i < len(pts) - 1 else pts[i]
        tang.append(_norm(tuple(b[k] - a[k] for k in range(3))))
    t0 = tang[0]
    ref = (1.0, 0.0, 0.0) if abs(t0[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _norm(_cross(t0, ref))
    verts, faces = [], []
    for i, p in enumerate(pts):
        if i > 0:
            u = _norm(tuple(u[k] - _dot(u, tang[i]) * tang[i][k] for k in range(3)))
        v = _cross(tang[i], u)
        for s in range(sides):
            a = 2 * math.pi * s / sides
            verts.append(tuple(p[k] + radius * (math.cos(a) * u[k] + math.sin(a) * v[k]) for k in range(3)))
    for i in range(len(pts) - 1):
        for s in range(sides):
            a, b = i * sides + s, i * sides + (s + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    c0, c1 = len(verts), len(verts) + 1
    verts.append(pts[0])
    verts.append(pts[-1])
    o = (len(pts) - 1) * sides
    for s in range(sides):
        faces.append((c0, (s + 1) % sides, s))
        faces.append((c1, o + s, o + (s + 1) % sides))
    return verts, faces


def _tri_ear(poly):
    """단순 다각형(2D) 귀 자르기 삼각분할 -> 인덱스 삼각형(반시계)"""
    n = len(poly)
    idx = list(range(n))
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    if area < 0:
        idx.reverse()

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-9 and cross(b, c, p) >= -1e-9 and cross(c, a, p) >= -1e-9
    tris, guard = [], 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if cross(a, b, c) <= 1e-9:
                continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def prism_mesh(poly_xz, y0, y1, k=0.0):
    """x–z 다각형을 y0..y1 로 압출(전단 x' = x - k*y)한 메쉬"""
    n = len(poly_xz)
    verts = [(x - k * y0, y0, z) for x, z in poly_xz] + [(x - k * y1, y1, z) for x, z in poly_xz]
    faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    for t in _tri_ear(poly_xz):
        faces.append((t[2], t[1], t[0]))
        faces.append((n + t[0], n + t[1], n + t[2]))
    return verts, faces


def cylinder_mesh(cx, cy, z0, z1, r, sides=48):
    verts = [(cx + r * math.cos(2 * math.pi * i / sides), cy + r * math.sin(2 * math.pi * i / sides), z) for z in (z0, z1) for i in range(sides)]
    faces = [(i, (i + 1) % sides, sides + (i + 1) % sides, sides + i) for i in range(sides)]
    faces.append(tuple(reversed(range(sides))))
    faces.append(tuple(range(sides, 2 * sides)))
    return verts, faces


def concrete_items(js, name):
    """구조읽기 json -> 콘크리트 메쉬(국부 좌표). struct_model.build 가 돌려주는 윤곽·치수를 쓴다."""
    import tempfile
    import struct_model as SM
    st = js["structure"]
    info, poly = SM.build(js, os.path.join(tempfile.gettempdir(), "_sm_tmp.3dm"), name)
    items = []
    cp = st["coping_plan"]
    lean = st.get("lean_concrete")
    for r in info:
        if r[0].startswith("기초"):
            _, cx, sx, sy, zb, zt = r
            v, f = prism_mesh([(cx - sx / 2, zb), (cx + sx / 2, zb), (cx + sx / 2, zt), (cx - sx / 2, zt)], -sy / 2, sy / 2)
            items.append(dict(part="기초", name=name + "-" + r[0], verts=v, faces=f))
            if lean and lean.get("size_x_plan"):
                lx, ly, th = lean["size_x_plan"], lean["size_y_plan"], lean["thickness"]
                v, f = prism_mesh([(cx - lx / 2, zb - th), (cx + lx / 2, zb - th), (cx + lx / 2, zb), (cx - lx / 2, zb)], -ly / 2, ly / 2)
                items.append(dict(part="버림콘크리트", name=name + "-버림" + r[0][2:], verts=v, faces=f))
        elif r[0].startswith("기둥"):
            _, cx, dia, h, z0, z1 = r
            v, f = cylinder_mesh(cx, 0.0, z0, z1, dia / 2.0)
            items.append(dict(part="기둥", name=name + "-" + r[0], verts=v, faces=f))
    v, f = prism_mesh(poly, -cp["width"] / 2.0, cp["width"] / 2.0, cp["shear_k"])
    items.append(dict(part="코핑", name=name + "-코핑", verts=v, faces=f))
    for i, pd in enumerate(st.get("bearing_pedestals", []), 1):                          # 받침 콘크리트(받침대)
        c = [(pd["cx"] + sa * pd["C3"] / 2.0 * pd["e1"][0] + sb * pd["C6"] / 2.0 * pd["e2"][0], pd["cy"] + sa * pd["C3"] / 2.0 * pd["e1"][1] + sb * pd["C6"] / 2.0 * pd["e2"][1]) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        v = [(x, y, pd["z_base"]) for x, y in c] + [(x, y, pd["z_top"]) for x, y in c]
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        items.append(dict(part="받침 콘크리트", name="%s-받침대%d" % (name, i), verts=v, faces=f))
    return items


def place(verts, xf):
    """xf = (각도 rad, tx, ty): 회전 후 이동(mm)"""
    c, s_ = math.cos(xf[0]), math.sin(xf[0])
    tz = xf[3] if len(xf) > 3 else 0.0                       # 선택: 높이 이동(도면에 EL 이 없는 교각을 이웃 교각 사이 값으로 놓을 때)
    return [(c * x - s_ * y + xf[1], s_ * x + c * y + xf[2], z + tz) for x, y, z in verts]


def rebar_items(src, sides=10):
    m = R.File3dm.Read(src)
    lay = {l.Index: l.FullPath for l in m.Layers}
    out = []
    for o in m.Objects:
        a = o.Attributes
        if not lay[a.LayerIndex].endswith("철근::중심선"):
            continue
        if (a.GetUserString("mark") or "").startswith("CPL"):
            continue                                                 # 커플러는 상세도 외곽선 회전체(coupler_items)로 따로 그림
        dia = a.GetUserString("dia") or ""
        d = float("".join(c for c in dia if c.isdigit()) or 0)
        try:
            pts = sample(o.Geometry)
        except Exception:
            continue
        v, f = tube(pts, d / 2.0, sides)
        if not v:
            continue
        length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        out.append(dict(kind="rebar", mark=a.GetUserString("mark"), occurrence=a.GetUserString("occurrence"), member=a.GetUserString("member") or "", dia=dia, length=round(length, 1), name=a.Name, verts=v, faces=f, pts=pts, id=a.GetUserString("id") or a.Name))
    return out


def write_obj(blocks, outdir, name):
    """blocks = [(루트 이름, 철근 항목들, 콘크리트 항목들, xf 또는 None)] -> .obj/.mtl/_index.json"""
    os.makedirs(outdir, exist_ok=True)
    objp, mtlp, idxp = [os.path.join(outdir, name + e) for e in (".obj", ".mtl", "_index.json")]
    mats, index, nv = {}, [], 0
    with open(objp, "w", encoding="utf-8") as f:
        f.write("mtllib %s\n" % os.path.basename(mtlp))
        for root, rebars, concs, xf in blocks:
            for it in concs + rebars:
                v = place(it["verts"], xf) if xf else it["verts"]
                if it.get("kind") == "rebar":
                    grp = "%s/%s/%s" % (root, it["member"], it["mark"])
                    mat, col = it["dia"] or "rebar", dia_color(it["dia"])
                else:
                    grp = "%s/콘크리트/%s" % (root, it["part"])
                    mat, col = "콘크리트_" + it["part"], CONC.get(it["part"], DEFAULT)
                mats[mat] = col
                f.write("g %s\no %s\nusemtl %s\n" % (grp, it["name"] or grp, mat))
                for p in v:
                    f.write("v %.3f %.3f %.3f\n" % p)
                for fc in it["faces"]:
                    f.write("f " + " ".join(str(nv + i + 1) for i in fc) + "\n")
                meta = {k: x for k, x in it.items() if k not in ("verts", "faces", "pts")}
                meta.update(group=grp, root=root, first_vertex=nv + 1, vertices=len(v))
                index.append(meta)
                nv += len(v)
    with open(mtlp, "w", encoding="utf-8") as f:
        for k, c in mats.items():
            f.write("newmtl %s\nKd %.3f %.3f %.3f\nKa 0.2 0.2 0.2\nd 1.0\n\n" % (k, *c))
    json.dump(index, open(idxp, "w", encoding="utf-8"), ensure_ascii=False)
    return objp, len(index), nv


def write_viewer_json(blocks, path):
    """웹 뷰어용 compact json: 철근은 중심선 점만(뷰어가 튜브를 만든다), 콘크리트는 메쉬. 좌표는 모델 중심 기준 m."""
    allp = []
    for root, rb, cc, xf in blocks:
        for it in rb:
            allp += place(it["pts"][:1], xf) if xf else it["pts"][:1]
    cx = sum(p[0] for p in allp) / len(allp)
    cy = sum(p[1] for p in allp) / len(allp)
    cz = min(p[2] for p in allp)
    f3 = lambda pts: [round(v, 3) for p in pts for v in ((p[0] - cx) / 1000.0, (p[2] - cz) / 1000.0, -(p[1] - cy) / 1000.0)]   # three.js: y 위, z 앞
    import time as _t
    out = dict(origin_mm=[cx, cy, cz], roots=[], rebars=[], concrete=[], generated=_t.strftime("%Y-%m-%d %H:%M:%S"))
    try:                                                                    # 철근 직경별 색(data/rebar_color_by_dia.json) — 뷰어는 이 표만 쓴다
        import rebar_colors as _RC
        out["dia_colors"] = _RC.all_hex()
    except Exception:
        pass
    for root, rb, cc, xf in blocks:
        out["roots"].append(root)
        for it in rb:
            pts = place(it["pts"], xf) if xf else it["pts"]
            d = float("".join(c for c in it["dia"] if c.isdigit()) or 0)
            out["rebars"].append(dict(r=root, id=it["id"], m=it["mark"], o=it["occurrence"], mem=it["member"], dia=it["dia"], d=d, len=it["length"], p=f3(pts)))
        for it in cc:
            if it["part"] == "커플러":
                continue                                                    # 뷰어가 상세도 외형으로 직접 만든다(배치를 바로 바꾸려고)
            v = place(it["verts"], xf) if xf else it["verts"]
            tris = []
            for fc in it["faces"]:
                for k in range(1, len(fc) - 1):
                    tris += [fc[0], fc[k], fc[k + 1]]
            out["concrete"].append(dict(r=root, part=it["part"], v=f3(v), f=tris))
    cps = []
    for root, rb, cc, xf in blocks:
        cj = COUPLERS.get(root)
        if not cj:
            continue
        out.setdefault("coupler_profile", cj.get("profile") or [])
        out["coupler_mode"] = cj.get("mode", "mid")
        out["coupler_zigzag_m"] = float(cj.get("zigzag_mm", 600.0)) / 1000.0
        for c in cj["couplers"]:
            pc = place([(c["x"], c["y"], c["z"])], xf)[0] if xf else (c["x"], c["y"], c["z"])
            cps.append(dict(r=root, m=c["mark"], o=c["occ"], a=c["a"], b=c["b"], x=round((pc[0] - cx) / 1000.0, 3), z=round(-(pc[1] - cy) / 1000.0, 3), yc=round((pc[2] - cz) / 1000.0, 3), L=round(c["L"] / 1000.0, 4), D=round(c["D"] / 1000.0, 4), par=c["par"]))
    if cps:
        out["couplers"] = cps
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return path, len(out["rebars"]), os.path.getsize(path)


COUPLERS = {}      # 루트 이름 → 커플러.json 내용(뷰어가 철근 조각 위치를 바로 바꿀 때 씀)


def coupler_items(pier_dir, name, sides=20):
    """커플러.json(column_rebar 가 씀) → 상세도 외곽선(길이 t, 반지름 비율 ρ)을 직경별 L·D 로 늘린 회전체 메쉬."""
    p = os.path.join(pier_dir, "커플러.json")
    if not os.path.exists(p):
        return []
    j = json.load(open(p, encoding="utf-8"))
    prof = j.get("profile") or [(0.0, 1.0), (1.0, 1.0)]
    items = []
    for i, c in enumerate(j["couplers"], 1):
        verts, faces = [], []
        for t, rho in prof:
            z = c["z"] - c["L"] / 2.0 + t * c["L"]
            r = max(rho, 0.02) * c["D"] / 2.0
            for s_ in range(sides):
                a = 2 * math.pi * s_ / sides
                verts.append((c["x"] + r * math.cos(a), c["y"] + r * math.sin(a), z))
        n = len(prof)
        for k in range(n - 1):
            for s_ in range(sides):
                a_, b_ = k * sides + s_, k * sides + (s_ + 1) % sides
                faces.append((a_, b_, b_ + sides, a_ + sides))
        verts.append((c["x"], c["y"], c["z"] - c["L"] / 2.0))
        verts.append((c["x"], c["y"], c["z"] + c["L"] / 2.0))
        c0, c1 = len(verts) - 2, len(verts) - 1
        o = (n - 1) * sides
        for s_ in range(sides):
            faces.append((c0, (s_ + 1) % sides, s_))
            faces.append((c1, o + s_, o + (s_ + 1) % sides))
        items.append(dict(part="커플러", name="%s-커플러%d" % (name, i), verts=verts, faces=faces))
    return items


def pier_block(pier_dir, root, sides=10, concrete=True, e0=None, n0=None):
    js = json.load(open(os.path.join(pier_dir, "구조읽기.json"), encoding="utf-8"))
    rb = rebar_items(os.path.join(pier_dir, "전체중심선.3dm"), sides)
    cc = concrete_items(js, root) if concrete else []
    cc = cc + coupler_items(pier_dir, root)
    cp_ = os.path.join(pier_dir, "커플러.json")
    COUPLERS[root] = json.load(open(cp_, encoding="utf-8")) if os.path.exists(cp_) else None
    xf = None
    bj = os.path.join(pier_dir, "받침좌표.json")
    if e0 is not None and os.path.exists(bj):
        import place_pier_world as PW
        ce, cn, ux, uy = PW.solve(json.load(open(bj, encoding="utf-8")))
        xf = (math.atan2(uy, ux), (ce - e0) * 1000.0, (cn - n0) * 1000.0)
    pj = os.path.join(pier_dir, "말뚝좌표.json")
    if xf is None and e0 is not None and os.path.exists(pj):
        # 받침 좌표표가 없는 교량: 말뚝좌표 표의 좌·우 기둥 중심 → 교각 중심(두 기둥의 가운데)과 축 방향(좌 → 우). 한국 좌표 X=북·Y=동, 모델 x(좌→우) = 축 방향
        q = json.load(open(pj, encoding="utf-8"))
        (xl, yl), (xr, yr) = q["left"], q["right"]
        ce, cn = (yl + yr) / 2.0, (xl + xr) / 2.0
        xf = (math.atan2(xr - xl, yr - yl), (ce - e0) * 1000.0, (cn - n0) * 1000.0)
    return (root, rb, cc, xf)


def export_pier(pier_dir, outdir, name, sides=10, concrete=True, e0=None, n0=None):
    """교각 폴더 하나 -> OBJ. e0·n0 가 있으면 받침 좌표로 이동한 좌표."""
    return write_obj([pier_block(pier_dir, name, sides, concrete, e0, n0)], outdir, name)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    nm = a[a.index("--name") + 1] if "--name" in a else os.path.basename(a[0].rstrip("/\\"))
    sd = int(a[a.index("--sides") + 1]) if "--sides" in a else 10
    e0 = float(a[a.index("--e0") + 1]) if "--e0" in a else None
    n0 = float(a[a.index("--n0") + 1]) if "--n0" in a else None
    print(export_pier(a[0], a[1], nm, sd, "--no-concrete" not in a, e0, n0))
