# -*- coding: utf-8 -*-
"""교각 모델(국부 좌표: x = 교각축, y = 평면 위, z = EL mm)을 받침 좌표표(교량받침배치도)의 실제 좌표로 옮긴다.
 - 입력: 받침 좌표 json(받침 X(북)·Y(동)·EL, 전/후 줄) — 도면에서 읽은 값. 코드에 교량·교각 값을 쓰지 않는다.
 - 위치 = 받침 전체 평균(전·후 줄 대칭), 방향 = 받침 줄 방향(1→6). 높이는 이미 EL 이므로 그대로(받침 교좌면 EL 과 대조만).
 - 한국 좌표계: X = 북(N), Y = 동(E). 모델 평면 = (E, N). 큰 좌표 때문에 (E0, N0) 를 뺀 '현장 원점' 좌표로 저장하고 파일 메모·사용자 문자열에 원점을 기록한다.
사용: python place_pier_world.py <받침좌표.json> <입력.3dm> <출력.3dm> [--e0 m --n0 m]"""
import json
import math
import sys

import rhino3dm as R


def solve(js):
    rows = js["rows"]                                                     # [{side, no, X, Y, EL}]
    front = sorted([r for r in rows if r["side"] == "전"], key=lambda r: r["no"])
    back = sorted([r for r in rows if r["side"] == "후"], key=lambda r: r["no"])
    pts = [(r["Y"], r["X"], r["EL"]) for r in rows]                       # (E, N, EL)
    ce = sum(p[0] for p in pts) / len(pts)
    cn = sum(p[1] for p in pts) / len(pts)
    lines_ = [g for g in (front, back) if len(g) >= 2]                    # 받침 줄이 하나뿐인 교각(표 하나)도 그 줄의 방향(첫 번호 → 마지막 번호)을 쓴다
    if not lines_:
        lines_ = [sorted(rows, key=lambda r: r["no"])]
    de = sum(g[-1]["Y"] - g[0]["Y"] for g in lines_) / len(lines_)
    dn = sum(g[-1]["X"] - g[0]["X"] for g in lines_) / len(lines_)
    ln = math.hypot(de, dn)
    return ce, cn, de / ln, dn / ln


def local(js, ce, cn, ux, uy):
    out = []
    for r in js["rows"]:
        e, n = r["Y"] - ce, r["X"] - cn
        out.append(dict(side=r["side"], no=r["no"], x=(e * ux + n * uy) * 1000.0, y=(-e * uy + n * ux) * 1000.0, EL=r["EL"] * 1000.0))
    return out


def run(jpath, src, dst, e0=None, n0=None):
    js = json.load(open(jpath, encoding="utf-8"))
    ce, cn, ux, uy = solve(js)
    if e0 is None:
        e0 = math.floor(ce / 100.0) * 100.0
    if n0 is None:
        n0 = math.floor(cn / 100.0) * 100.0
    ang = math.atan2(uy, ux)
    c, s = math.cos(ang), math.sin(ang)
    tx, ty = (ce - e0) * 1000.0, (cn - n0) * 1000.0
    xf = R.Transform(1.0)
    xf.M00, xf.M01, xf.M03 = c, -s, tx
    xf.M10, xf.M11, xf.M13 = s, c, ty
    m = R.File3dm.Read(src)
    out = R.File3dm()
    out.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    for l in m.Layers:
        out.Layers.Add(l)
    n_ok = n_fail = 0
    for o in m.Objects:
        g = o.Geometry.Duplicate()
        if g.Transform(xf):
            n_ok += 1
        else:
            n_fail += 1
            continue
        out.Objects.Add(g, o.Attributes)
    # 참조층: 받침 점 + 교각 중심
    ref = R.Layer()
    ref.Name = "참조_받침좌표"
    ref.Color = (255, 0, 0, 255)
    ri = out.Layers.Add(ref)
    for r in js["rows"]:
        a = R.ObjectAttributes()
        a.LayerIndex = ri
        a.Name = "받침 %s %d" % (r["side"], r["no"])
        a.SetUserString("EL_shoe_top_m", str(r["EL"]))
        a.SetUserString("TM_X_N", str(r["X"]))
        a.SetUserString("TM_Y_E", str(r["Y"]))
        out.Objects.AddPoint(R.Point3d((r["Y"] - e0) * 1000.0, (r["X"] - n0) * 1000.0, r["EL"] * 1000.0), a)
    a = R.ObjectAttributes()
    a.LayerIndex = ri
    a.Name = "교각 중심(받침 평균)"
    out.Objects.AddPoint(R.Point3d(tx, ty, 0.0), a)
    out.Strings["현장원점_E0_m(Y좌표)"] = "%.3f" % e0
    out.Strings["현장원점_N0_m(X좌표)"] = "%.3f" % n0
    out.Strings["교각 중심 TM E,N(m)"] = "%.4f, %.4f" % (ce, cn)
    out.Strings["교각축 방향각(동쪽 기준 반시계 도)"] = "%.4f" % math.degrees(ang)
    out.Strings["좌표 규칙"] = "한국 좌표 X=북, Y=동. 모델 x=동(E-E0), y=북(N-N0), z=EL(mm)"
    ok = out.Write(dst, 7)
    return dict(center_E=ce, center_N=cn, angle_deg=math.degrees(ang), e0=e0, n0=n0, tx=tx, ty=ty, ok=ok, objects=n_ok, failed=n_fail, local=local(js, ce, cn, ux, uy))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    e0 = float(sys.argv[sys.argv.index("--e0") + 1]) if "--e0" in sys.argv else None
    n0 = float(sys.argv[sys.argv.index("--n0") + 1]) if "--n0" in sys.argv else None
    res = run(sys.argv[1], sys.argv[2], sys.argv[3], e0, n0)
    print(json.dumps({k: v for k, v in res.items() if k != "local"}, ensure_ascii=False))
    for r in res["local"]:
        print(r["side"], r["no"], round(r["x"]), round(r["y"]), round(r["EL"]))
