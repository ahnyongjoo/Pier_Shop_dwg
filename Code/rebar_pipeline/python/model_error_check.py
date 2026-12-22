# -*- coding: utf-8 -*-
"""재료표·도면 치수 그대로 만든 모델에서 생기는 '도면(재료표) 오류' 후보를 찾는다 — 모델을 고치지 않고 기록만 한다(사용자 2026-11-13: 도면이 기준, 맞지 않으면 오류로 남김).
 1) 수직전단철근(닫힌 상자, 행 'stirrup')이 주철근을 감싸는가: 수직전단철근 상자의 단면(u 일정)에서 주철근 교차점이 상자 안에 있는지
 2) 코핑 철근이 코핑 콘크리트 밖으로 나가는가(받침 콘크리트 안에 놓이는 철근 제외 = row 'seat')
출력: <교각 폴더>/모델_오류점검.json
사용: python model_error_check.py <교각 폴더> <교각 시트 dxf>"""
import collections
import json
import os
import sys

import numpy as np
import rhino3dm as R

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cover_enforce as CE  # noqa: E402
import rebar_tubes as RT  # noqa: E402
import table_generic as TG  # noqa: E402


def run(pier_dir, dxf):
    S = json.load(open(os.path.join(pier_dir, "구조읽기.json"), encoding="utf-8"))
    st = S["structure"]
    k = st["coping_plan"]["shear_k"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    yc = st["columns"][0]["y_top_drawn"]
    zmap = lambda yd: el0 + (yd - yb) + (brk if yd >= yc - 0.5 else 0.0)
    fn = CE.make_cover_fn(S, zmap)
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    main = {m for m, r in rows.items() if m.startswith("C") and r["type"] in ("I", "II", "IV", "VII") and r["n"] <= 20}
    m3 = R.File3dm.Read(os.path.join(pier_dir, "전체중심선.3dm"))
    bars, stir, others = [], collections.defaultdict(list), []
    for o in m3.Objects:
        if o.Attributes.GetUserString("member") != "코핑":
            continue
        mk = o.Attributes.GetUserString("mark")
        row = o.Attributes.GetUserString("row")
        pts = np.array(RT.sample(o.Geometry))
        if row == "stirrup":
            stir[(mk, o.Attributes.GetUserString("occurrence").rsplit("-s", 1)[0])].append(pts)
        else:
            others.append((mk, row, pts, o.Attributes.GetUserString("dia")))
            if mk in main:
                bars.append((mk, pts))

    def cross(b, u0):
        uu = b[:, 0] + k * b[:, 1]
        for i in range(len(b) - 1):
            if (uu[i] - u0) * (uu[i + 1] - u0) <= 0 and abs(uu[i + 1] - uu[i]) > 1e-6:
                t = (u0 - uu[i]) / (uu[i + 1] - uu[i])
                return b[i] + (b[i + 1] - b[i]) * t
        return None

    out = dict(stirrup={}, outside={})
    agg = collections.defaultdict(lambda: dict(sets=0, crossings=0, outside=0, max_mm=0.0, worst=None, worst_n=0))
    for (mk, occ), ps in stir.items():
        P = np.vstack(ps)
        u0 = float(np.mean(P[:, 0] + k * P[:, 1]))
        y0, y1, z0, z1 = float(P[:, 1].min()), float(P[:, 1].max()), float(P[:, 2].min()), float(P[:, 2].max())
        a = agg[mk]
        a["sets"] += 1
        pts_in, n_out, mx = [], 0, 0.0
        for bm, b in bars:
            pt = cross(b, u0)
            if pt is None or not (y0 - 30 <= pt[1] <= y1 + 30 and z0 - 300 <= pt[2] <= z1 + 300):
                continue
            ins = (y0 < pt[1] < y1) and (z0 < pt[2] < z1)
            d = 0.0 if ins else max(y0 - pt[1], pt[1] - y1, z0 - pt[2], pt[2] - z1, 0.0)
            a["crossings"] += 1
            pts_in.append([round(float(pt[1]), 1), round(float(pt[2]), 1), bool(ins), bm])
            if not ins:
                a["outside"] += 1
                n_out += 1
                mx = max(mx, d)
        a["max_mm"] = max(a["max_mm"], mx)
        if n_out > a["worst_n"]:
            a["worst_n"] = n_out
            a["worst"] = dict(set=occ, u=round(u0, 1), box=[round(y0, 1), round(y1, 1), round(z0, 1), round(z1, 1)], pts=pts_in)
    out["stirrup"] = {mk: v for mk, v in agg.items()}
    # 콘크리트 밖
    oo = collections.defaultdict(lambda: dict(n=0, max_mm=0.0, worst=None))
    for mk, row, pts, dia in others:
        if row == "seat":
            continue
        dmin = min(fn(p) for p in pts)
        if dmin < -1.0:
            o_ = oo[mk]
            o_["n"] += 1
            if -dmin > o_["max_mm"]:
                o_["max_mm"] = round(float(-dmin), 1)
                o_["worst"] = [[round(float(p[0] + k * p[1]), 1), round(float(p[2]), 1)] for p in pts[:: max(1, len(pts) // 60)]]
    out["outside"] = dict(oo)
    json.dump(out, open(os.path.join(pier_dir, "모델_오류점검.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(sys.argv[1], sys.argv[2])
    for mk, v in sorted(r["stirrup"].items()):
        print("수직전단철근", mk, "세트", v["sets"], "교차", v["crossings"], "밖", v["outside"], "최대 %.0f mm" % v["max_mm"])
    for mk, v in sorted(r["outside"].items()):
        print("콘크리트 밖", mk, v["n"], "개, 최대 %.0f mm" % v["max_mm"])
