# -*- coding: utf-8 -*-
"""시공상세도 자동 선택 — 철근이 놓인 평면을 모델 형상에서 읽어 알맞은 생성기를 부른다(마크 번호·교량 이름을 코드에 쓰지 않음, 2026-11-09).
  조각마다 bbox 의 가장 얇은 축(두께 <= 직경×2.5)이 Y 이면 입면(XZ) 철근 -> rebar_detail_drawing.py, X 이면 단면(YZ) 고리 -> rebar_detail_yz.py, Z 이면 수평(XY) 고리 -> rebar_detail_xy.py.
  얇은 축이 없거나 둘 이상(기둥 세로근 등)이면 지원 밖으로 보고하고 멈춘다.
사용: python rebar_detail_auto.py <model.3dm> <mark> <sample.dxf> <table.dxf> <out.dxf> [생성기 옵션 --frame --std --scale --x --z ...]"""
import math
import os
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rebar_detail_drawing as R  # noqa: E402


def plane_of(model, mark):
    """조각마다 얇은 축(두께 <= 직경×2.5)이 하나뿐이면 그 축에 한 표. 직선 조각(얇은 축 둘)은 표에서 제외. 가장 많이 받은 축 = 철근 평면."""
    cop, bars = R.read_model(model, mark)
    votes = {0: 0, 1: 0, 2: 0, 3: 0}
    ext = {0: [], 1: [], 2: []}
    dia = 0.0
    for name, crv, dia_s in bars:
        bb = crv.GetBoundingBox()
        e = (bb.Max.X - bb.Min.X, bb.Max.Y - bb.Min.Y, bb.Max.Z - bb.Min.Z)
        dia = float("".join(c for c in dia_s if c.isdigit()) or 0)
        for i in range(3):
            ext[i].append(e[i])
        th = [i for i in range(3) if e[i] <= max(2.5 * dia, 1.0)]
        if len(th) == 1:
            votes[th[0]] += 1
        elif th == [1, 2]:                                         # 길이 방향(X)으로 곧은 직선 철근: 얇은 축이 둘 → 입면(XZ)에 그린다(2026-11-16)
            votes[3] = votes.get(3, 0) + 1
    med = {i: statistics.median(v) for i, v in ext.items()}
    best = max(votes[i] for i in (0, 1, 2))
    thin = [i for i in (0, 1, 2) if votes[i] == best and best > 0]
    if best == 0 and votes.get(3, 0) > 0:
        thin = [1]
    return thin, med, dia


def flatten_model(model, marks, tmp):
    """어느 축 평면에도 안 놓인 철근(기울어진 평면의 철근 — 경사 코핑 밑면·사각 교대 등): 철근들의 공통 평면을 맞춰(SVD) 그 평면이 수평(XY)이 되도록 회전한 임시 모델을 만든다.
    회전은 강체 변환이라 길이·각도·직경이 그대로이고, 시공상세도는 철근 참모양(진형상)으로 그려진다. 코핑 윤곽 대신 철근을 둘러싼 직사각 상자를 쓴다."""
    import numpy as np
    import rhino3dm
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    keep, P = [], []
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("mark") in marks:
            keep.append(o)
            g = o.Geometry
            bb = g.GetBoundingBox()
            for k in range(0, 41):
                pass
            pts = []
            try:
                for i in range(g.SegmentCount):
                    sg = g.SegmentCurve(i)
                    d = sg.Domain
                    for k in range(5):
                        q = sg.PointAt(d.T0 + (d.T1 - d.T0) * k / 4.0)
                        pts.append((q.X, q.Y, q.Z))
            except Exception:
                for i in range(g.PointCount):
                    q = g.Point(i)
                    pts.append((q.X, q.Y, q.Z))
            P.append(pts)
    if not keep:
        raise SystemExit("철근을 못 찾음")
    # 철근마다 자기 평면의 법선을 구하고(SVD), 모두 같은 방향(3° 이내)이면 그 평균 법선을 수직으로 눕힌다 — 철근들이 서로 다른 높이에 쌓여 있어도 된다
    ns, resid = [], 0.0
    dia = float("".join(ch for ch in keep[0].Attributes.GetUserString("dia") if ch.isdigit()) or 0)
    for pts in P:
        B = np.array(pts)
        cb = B.mean(axis=0)
        _, sv, vt = np.linalg.svd(B - cb)
        nb = vt[2]
        ref_ = ns[0] if ns else (nb if (nb[2] > 1e-6 or (abs(nb[2]) <= 1e-6 and nb[0] >= 0)) else -nb)
        if float(nb @ ref_) < 0:                                # 법선의 부호를 첫 철근에 맞춘다(수직 평면은 부호가 임의)
            nb = -nb
        ns.append(nb)
        resid = max(resid, float(np.abs((B - cb) @ nb).max()))
    n = np.mean(np.array(ns), axis=0)
    n = n / np.linalg.norm(n)
    spread = max(float(np.degrees(np.arccos(max(-1.0, min(1.0, float(nb @ n)))))) for nb in ns)
    c = np.array([q for pts in P for q in pts]).mean(axis=0)
    if resid > max(3.0 * dia, 5.0) or spread > 3.0:
        raise SystemExit("철근 평면이 서로 다름(철근 한 개 안의 평면 편차 최대 %.1f mm, 철근끼리 법선 차이 최대 %.1f°) — 진형상 변환 불가" % (resid, spread))
    center = rhino3dm.Point3d(float(c[0]), float(c[1]), float(c[2]))
    if abs(n[2]) < 0.3:                                         # 수직에 가까운 평면(사교의 비스듬한 스터럽 등): Z 축 둘레로만 돌려 평면을 YZ(법선 X) 또는 XZ(법선 Y)에 맞춘다
        a_n = float(np.arctan2(n[1], n[0]))                       # 법선의 수평 방위
        cand = [-a_n, np.pi / 2 - a_n, np.pi - a_n, -np.pi / 2 - a_n]
        ang = min(((x + np.pi) % (2 * np.pi)) - np.pi for x in cand)
        ang = min((((x + np.pi) % (2 * np.pi)) - np.pi for x in cand), key=abs)
        xf = rhino3dm.Transform.Rotation(float(ang), rhino3dm.Vector3d(0.0, 0.0, 1.0), center)
        ang = abs(ang)
    else:                                                       # 기울어진 평면: 법선이 Z 가 되게 눕힌다
        zaxis = np.array([0.0, 0.0, 1.0])
        ax = np.cross(n, zaxis)
        sn = float(np.linalg.norm(ax))
        ang = float(np.arctan2(sn, float(n @ zaxis)))
        xf = rhino3dm.Transform.Rotation(ang, rhino3dm.Vector3d(float(ax[0]), float(ax[1]), float(ax[2])), center) if sn > 1e-9 else rhino3dm.Transform.Identity()
    out = rhino3dm.File3dm()
    li = out.Layers.Add(rhino3dm.Layer()) if False else None
    ly = rhino3dm.Layer(); ly.Name = "철근::중심선"
    il = out.Layers.Add(ly)
    cl_ = rhino3dm.Layer(); cl_.Name = "구조::코핑"
    ic = out.Layers.Add(cl_)
    allp = []
    for o in keep:
        g = o.Geometry.Duplicate()
        g.Transform(xf)
        at = rhino3dm.ObjectAttributes()
        at.LayerIndex = il
        at.Name = o.Attributes.Name
        for k_ in ("mark", "dia", "member", "column"):
            v_ = o.Attributes.GetUserString(k_)
            if v_:
                at.SetUserString(k_, v_)
        out.Objects.AddCurve(g, at) if hasattr(g, "PointAtStart") else out.Objects.Add(g, at)
        bb = g.GetBoundingBox()
        allp += [(bb.Min.X, bb.Min.Y, bb.Min.Z), (bb.Max.X, bb.Max.Y, bb.Max.Z)]
    mn = [min(q[i] for q in allp) - 120.0 for i in range(3)]
    mx = [max(q[i] for q in allp) + 120.0 for i in range(3)]
    mn[2] = (mn[2] + mx[2]) / 2.0 - 150.0
    mx[2] = mn[2] + 300.0
    bx = rhino3dm.BoundingBox(rhino3dm.Point3d(*mn), rhino3dm.Point3d(*mx))
    brep = rhino3dm.Brep.CreateFromBox(rhino3dm.Box(bx))
    at = rhino3dm.ObjectAttributes()
    at.LayerIndex = ic
    out.Objects.AddBrep(brep, at)
    out.Write(str(tmp), 7)
    return resid, math.degrees(ang)


def main(argv):
    model, mark = argv[0], argv[1]
    thin, med, dia = plane_of(model, mark.split("+")[0])                  # "C2+C3" 처럼 여러 마크를 한 장에: 첫 마크로 평면 판정
    if len(thin) != 1:
        import tempfile
        tmp_ = os.path.join(tempfile.gettempdir(), "flat_%s_%d.3dm" % (mark.replace("+", "_"), os.getpid()))
        try:
            rs_, an_ = flatten_model(model, mark.split("+"), tmp_)
            print("%s: 어느 축 평면에도 안 놓인 철근 — 공통 평면을 수평으로 눕힌 진형상으로 그림(평면에서 최대 %.1f mm, 기울기 %.1f°)" % (mark, rs_, an_))
            argv = [tmp_] + list(argv[1:])
            model = tmp_
            thin, med, dia = plane_of(model, mark.split("+")[0])
        except SystemExit:
            raise
    if len(thin) != 1:
        raise SystemExit("%s: 평면을 하나로 정하지 못함(얇은 축 %s, 조각 크기 중앙값 X %.0f Y %.0f Z %.0f) — 입면·단면·수평 어느 평면 철근도 아님(기둥 세로근·직선 철근 등)" % (mark, thin, med[0], med[1], med[2]))
    gen = {1: "rebar_detail_drawing.py", 0: "rebar_detail_yz.py", 2: "rebar_detail_xy.py"}[thin[0]]
    print("%s: 얇은 축 %s -> %s" % (mark, "XYZ"[thin[0]], gen))
    if "--scale" in argv:
        return subprocess.call([sys.executable, str(HERE / gen)] + argv)
    # 배율을 정하지 않으면 철근이 한 장에 들어가는 가장 큰 배율(작은 숫자)부터 차례로 시도한다(긴 철근은 1:30 으로 한 장에 안 들어감 — 2026-11-16)
    last = 1
    for sc in (30, 40, 50, 60, 80, 100, 120, 150, 200, 250, 300):
        r = subprocess.run([sys.executable, str(HERE / gen)] + argv + ["--scale", str(sc)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            sys.stdout.write(r.stdout)
            print("%s: 배율 1:%d 로 한 장에 배치" % (mark, sc))
            return 0
        last = r.returncode
        msg = (r.stdout + r.stderr)
        if "한 장보다 커서" not in msg:
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            return r.returncode
    print("%s: 1:300 으로도 한 장에 배치할 수 없음" % mark)
    return last


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
