# -*- coding: utf-8 -*-
"""struct_read.py 가 읽은 구조(기초·기둥·코핑·버림콘크리트)를 .3dm 으로 만든다 — 값은 전부 구조읽기.json 에서 가져오며 코드에 교량 값을 쓰지 않는다(2026-11-11).
좌표: x = 교각 중심선 기준 가로(교각 축) 방향, y = 평면도 위쪽, z = EL(mm). 정면도 높이 = EL 기준점(가장 낮은 EL 글자 = 기초 아래) + 도면 높이 + 절단 보정(기둥 위쪽).
코핑 = 정면도 윤곽을 y 방향(평면도 폭)으로 압출한 뒤 평면도 사교(전단)를 적용: x' = u - shear_k * y.
사용: python struct_model.py <구조읽기.json> <출력.3dm> [교각 이름]"""
import json
import math
import sys
from pathlib import Path

import rhino3dm as R


def prism(pts_xz, y0, y1):
    """XZ 평면 다각형 -> y0..y1 로 압출한 닫힌 브렙. rhino3dm Extrusion 은 곡선 평면 법선 방향으로 나가므로 감는 방향(부호 있는 면적)에 따라 시작 y 를 정한다
    (x-z 에서 반시계 = -Y 쪽, 시계 = +Y 쪽)."""
    area = sum(pts_xz[i][0] * pts_xz[(i + 1) % len(pts_xz)][1] - pts_xz[(i + 1) % len(pts_xz)][0] * pts_xz[i][1] for i in range(len(pts_xz)))
    ys = y1 if area > 0 else y0
    pl = R.Polyline(len(pts_xz) + 1)
    for x, z in pts_xz:
        pl.Add(x, ys, z)
    pl.Add(pts_xz[0][0], ys, pts_xz[0][1])
    crv = R.PolylineCurve(pl)
    ext = R.Extrusion.Create(crv, y1 - y0, True)
    return ext


def to_brep(ext):
    b = ext.ToBrep(True) if hasattr(ext, "ToBrep") else ext
    return b


def build(js, out, name="교각"):
    st = js["structure"]
    cl = js["evidence"]["교각 중심선 x(정면도)"]
    yb = js["evidence"]["기초 아래 y / 위 y(도면)"][0]
    yt = js["evidence"]["기초 아래 y / 위 y(도면)"][1]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    ytop_col = st["columns"][0]["y_top_drawn"]
    zmap = lambda yd: el0 + (yd - yb) + (brk if yd >= ytop_col - 0.5 else 0.0)
    m = R.File3dm()
    m.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    pid = R.Layer(); pid.Name = name; pid.Color = (0, 0, 0, 255)
    m.Layers.Add(pid)
    lay = {}
    for nm, col in (("버림콘크리트", (160, 160, 160, 255)), ("기초", (120, 140, 200, 255)), ("기둥", (200, 120, 90, 255)), ("코핑", (200, 180, 90, 255)), ("받침 콘크리트", (190, 190, 175, 255))):
        l = R.Layer(); l.Name = nm; l.Color = col
        l.ParentLayerId = m.Layers[0].Id
        lay[nm] = m.Layers.Add(l)
    # 가장 마지막 Add 의 반환은 인덱스 — ParentLayerId 를 위해 부모 Id 사용
    def add(brep, nm, layer, extra=None):
        a = R.ObjectAttributes()
        a.LayerIndex = lay[layer]
        a.Name = nm
        a.SetUserString("part", layer)
        for k, v in (extra or {}).items():
            a.SetUserString(k, str(v))
        m.Objects.AddBrep(brep, a)
    info = []
    # 버림콘크리트·기초: 각 기둥 중심 아래
    ft = st["footing"]
    lean = st.get("lean_concrete")
    z_fb, z_ft = el0, zmap(yt)
    for i, sp in enumerate(ft["x_spans"], 1):
        cx = (sp[0] + sp[1]) / 2.0 - cl
        sx, sy = ft["width"][i - 1], ft.get("size_y_plan") or ft["width"][i - 1]
        add(to_brep(prism([(cx - sx / 2, z_fb), (cx + sx / 2, z_fb), (cx + sx / 2, z_ft), (cx - sx / 2, z_ft)], -sy / 2, sy / 2)), "%s-기초%d" % (name, i), "기초", dict(thickness=z_ft - z_fb, size_x=sx, size_y=sy, center_x=cx))
        info.append(("기초%d" % i, cx, sx, sy, z_fb, z_ft))
        if lean and lean.get("size_x_plan"):
            lx, ly = lean["size_x_plan"], lean["size_y_plan"]
            add(to_brep(prism([(cx - lx / 2, z_fb - lean["thickness"]), (cx + lx / 2, z_fb - lean["thickness"]), (cx + lx / 2, z_fb), (cx - lx / 2, z_fb)], -ly / 2, ly / 2)), "%s-버림%d" % (name, i), "버림콘크리트", dict(thickness=lean["thickness"], size_x=lx, size_y=ly))
    # 기둥: 원형(정면도 선폭 = 지름, 평면도 원과 같음), 높이 = 치수(절단 표시 구간 포함)
    for i, c in enumerate(st["columns"], 1):
        cx = c["center_x"] - cl
        z0 = z_ft
        h = c["height_dim"]
        circ = R.Circle(R.Point3d(cx, 0, z0), c["diameter_drawn"] / 2.0)
        cyl = R.Cylinder(circ, h)
        add(cyl.ToBrep(True, True), "%s-기둥%d" % (name, i), "기둥", dict(diameter=c["diameter_drawn"], height=h, center_x=cx))
        info.append(("기둥%d" % i, cx, c["diameter_drawn"], h, z0, z0 + h))
    # 코핑: 윤곽(위 계단 + 끝 수직 + 아래 사슬) -> 다각형 -> 압출 -> 전단
    pr = st["coping_profile_drawn"]
    cp = st["coping_plan"]
    top = pr["top"]
    pts = []
    for k, (x1, x2, yy) in enumerate(top):
        if k == 0:
            pts.append((x1, yy))
        else:
            pts.append((x1, top[k - 1][2]))            # 계단 턱(수직 연결)
            pts.append((x1, yy))
        pts.append((x2, yy))
    xr = pr["x_right"]
    arcs = pr.get("arcs") or []

    def arc_to(p_from, p_to):
        """끝 수직선 아래 점 → 아랫면 시작점을 잇는 도면 호(있으면 표본점, 없으면 직선)"""
        for q in arcs:
            for pp in (q["pts"], q["pts"][::-1]):
                if abs(pp[0][0] - p_from[0]) < 1.5 and abs(pp[0][1] - p_from[1]) < 1.5 and abs(pp[-1][0] - p_to[0]) < 1.5 and abs(pp[-1][1] - p_to[1]) < 1.5:
                    return [tuple(v) for v in pp[1:-1]]
        return []
    pts.append((xr, pr["end_right"][0][0]))                # 오른쪽 끝 아래
    soff = list(pr["soffit"])
    if soff:
        xs_, ys_ = soff[-1][2], soff[-1][3]
        pts.extend(arc_to(pts[-1], (xs_, ys_)))
    for x1, y1, x2, y2 in reversed(soff):
        if abs(pts[-1][0] - x2) > 0.5 or abs(pts[-1][1] - y2) > 0.5:
            pts.append((x2, y2))
        pts.append((x1, y1))
    if soff and pr.get("end_left"):                       # 왼쪽 끝: 아랫면 시작점 → 호 → 끝 수직선 아래 점 → (위로) 윗면 시작점
        xl = pr["x_left"]
        yl = pr["end_left"][0][0]
        pts.extend(arc_to(pts[-1], (xl, yl)))
        pts.append((xl, yl))
    # 중복점 제거
    clean = []
    for p in pts:
        if not clean or abs(clean[-1][0] - p[0]) > 0.5 or abs(clean[-1][1] - p[1]) > 0.5:
            clean.append(p)
    if abs(clean[0][0] - clean[-1][0]) < 0.5 and abs(clean[0][1] - clean[-1][1]) < 0.5:
        clean.pop()
    poly = [(x - cl, zmap(yy)) for x, yy in clean]
    w = cp["width"]
    ext = prism(poly, -w / 2.0, w / 2.0)
    brep = to_brep(ext)
    k = cp["shear_k"]
    xf = R.Transform(1.0)
    xf.M01 = -k                                              # x' = x - k*y
    brep.Transform(xf)
    add(brep, "%s-코핑" % name, "코핑", dict(width=w, shear_k=k, length=cp["length_top"]))
    info.append(("코핑", 0, cp["length_top"], w, min(p[1] for p in poly), max(p[1] for p in poly)))
    # 받침 콘크리트(받침대): seat_pedestal.py 가 도면에서 읽어 넣은 구조 — 방향 e1(긴 변 C3)·e2(짧은 변 C6), 아랫면 z_base(코핑 윗면)·윗면 z_top
    for i, pd in enumerate(st.get("bearing_pedestals", []), 1):
        pl = R.Polyline(5)
        for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)):
            pl.Add(pd["cx"] + sa * pd["C3"] / 2.0 * pd["e1"][0] + sb * pd["C6"] / 2.0 * pd["e2"][0], pd["cy"] + sa * pd["C3"] / 2.0 * pd["e1"][1] + sb * pd["C6"] / 2.0 * pd["e2"][1], pd["z_base"])
        ext = R.Extrusion.Create(R.PolylineCurve(pl), pd["z_top"] - pd["z_base"], True)
        add(to_brep(ext), "%s-받침대%d" % (name, i), "받침 콘크리트", dict(bearings=",".join(str(n) for n in pd["nos"]), C3=pd["C3"], C6=pd["C6"], z_base=pd["z_base"], z_top=pd["z_top"]))
    m.Write(str(out), 7)
    return info, poly


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    js = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if js.get("issues"):
        print("이슈가 있어 멈춤:", js["issues"])
        sys.exit(1)
    info, poly = build(js, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "교각")
    for r in info:
        print(r)
    print("코핑 윤곽점", len(poly))
