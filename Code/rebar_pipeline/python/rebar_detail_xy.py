# -*- coding: utf-8 -*-
"""시공상세도 — 철근이 수평(X-Y) 평면에 놓인 경우(링·가로 고리, 예: 운곡교 C13).
뷰: 정면도(높이별 철근 위치, 선) / 평면도 A-A(고리 모양) / 철근 상세(서로 다른 모양의 조각) / 재료표.
사용: python rebar_detail_xy.py <model.3dm> <mark> <sample.dxf> <table.dxf> <out.dxf> [--scale 50] [--frame ..] [--std ..] [--z 평면도 절단 높이]
"""
import sys, math, json, argparse
import ezdxf
import rebar_detail_drawing as R
from rebar_detail_drawing import STYLE, LAY, STD, Sheet
from rebar_detail_yz import read_pieces, pts_of, extent_of


def x_range_at_z(poly, z):
    xs = []
    n = len(poly)
    for i in range(n):
        (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % n]
        if (z1 - z) * (z2 - z) < 0:
            xs.append(x1 + (z - z1) / (z2 - z1) * (x2 - x1))
        elif abs(z1 - z) < 1e-9 and abs(z2 - z) < 1e-9:
            xs += [x1, x2]
    if len(xs) < 2:
        xs = [x for x, zz in poly if abs(zz - z) < 1e-6] or [min(p[0] for p in poly), max(p[0] for p in poly)]
    return min(xs), max(xs)


def chain_dims(sh, vals, mk, along, off):
    pass


def build_xy(model, mark, sample, table, out, scale, zsec, std_dxf=None, frame_dxf=None):
    S = scale
    cop, st, dia_s = read_pieces(model, mark, "z")
    dia = float("".join(c for c in dia_s if c.isdigit()))
    poly, ylo, yhi = R.coping_xz(cop)
    zs_st = sorted(st)
    zc = zsec if zsec is not None else zs_st[len(zs_st) // 2]
    if zc not in st:
        raise SystemExit("평면도 절단 높이 z=%g 에 철근이 없음(있는 높이: %s)" % (zc, zs_st))
    hoops = st[zc]
    ks = sorted(hoops)
    seg_of = {k: {s: R.bar_segments(c, (0, 1)) for s, c in hoops[k].items()} for k in ks}
    doc = ezdxf.readfile(str(sample))
    msp = doc.modelspace()
    msp.delete_all_entities()
    R.prepare_doc(doc, S, std_dxf)
    if frame_dxf:
        R.import_frame(doc, frame_dxf)
    E = R.a1_scale(S)
    sh = Sheet(msp, E)
    sh.cur_dia = dia
    sh.dimstyle = "HS_%04d(E)" % round(E)
    ap_ = STD["치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)"]
    sh.off1 = (ap_["dimfxl"] + ap_["dimexo"]) * E
    sh.pitch = STD["치수 스타일"][STYLE["치수 스타일 틀"]]["dimdli"] * E
    u = E / S
    off1p, tit = sh.off1 / S, 14.0 * u
    kmid = ks[len(ks) // 2]
    xlo_c, xhi_c = x_range_at_z(poly, zc)
    allp = sorted(seg_of[kmid])
    ext_s = {s: pts_of(seg_of[kmid][s]) for s in allp}
    try:
        import rebar_icons as _RI
        sh.mark_icons[mark] = [_RI.pick(_RI.from_bar_segments(seg_of[kmid][s_])) for s_ in allp]
    except Exception:
        pass
    shown, sig = [], set()
    for s in allp:                                             # 서로 다른 모양(너비·높이 구분)만 상세에 그린다
        w = max(p[0] for p in ext_s[s]) - min(p[0] for p in ext_s[s])
        h = max(p[1] for p in ext_s[s]) - min(p[1] for p in ext_s[s])
        key = (int(w // 3000), int(h // 500))
        if key not in sig:
            sig.add(key); shown.append(s)
    wdt = {s: max(p[0] for p in ext_s[s]) - min(p[0] for p in ext_s[s]) for s in shown}
    hgt = {s: max(p[1] for p in ext_s[s]) - min(p[1] for p in ext_s[s]) for s in shown}
    gapm = 10 * sh.off1
    Wb = (sum(wdt.values()) + gapm * (len(shown) - 1)) / S
    Hb = max(hgt.values()) / S
    xs0 = [p[0] for p in poly]; zs0 = [p[1] for p in poly]
    Wc, Hc = (max(xs0) - min(xs0)) / S, (max(zs0) - min(zs0)) / S
    Wp, Hp = (xhi_c - xlo_c) / S, (yhi - ylo) / S
    G = STD["재료표 격자(용지 mm = 1:100 모델 mm / 100)"]
    Wt = G["전체 너비"]
    sizes = {"정면도": (Wc / 2, Wc / 2 + off1p * 2 + 10 * u, Hc / 2 + off1p + tit + 24 * u, Hc / 2 + 10 * u),
             "단면도": (Wp / 2 + 6 * u, Wp / 2 + off1p * 2 + 12 * u, Hp / 2 + 3 * off1p + tit + 4 * u, Hp / 2 + 10 * u),
             "철근 상세": (Wb / 2 + off1p + 8 * u, Wb / 2 + off1p + 8 * u, Hb / 2 + 2 * off1p + tit + 4 * u, Hb / 2 + 2 * off1p + 16 * u),
             "재료표": (0.0, Wt * u, 22.0 * u, (G["머리글 높이"] + 2 * G["행 높이"] + 2) * u)}
    plan, nsheet = R.plan_layout(sizes)
    P = {k: [v[1] + v[0] * (STYLE["용지 크기(용지 mm)"][0] + STYLE["도곽 사이 간격(용지 mm)"]), v[2]] for k, v in plan.items()}
    blk = STYLE["도곽 블록 이름"]
    for k_ in range(nsheet):
        att = {kk: "" for kk in STYLE["도곽에 비울 속성"]}
        att.update(TD_DNAME_MAIN=STYLE["제목 문구"].format(mark=mark), SCALE=STYLE["도곽 배율 문구"].format(S=S))
        if nsheet > 1:
            att["TD_DWGNO"] = "(%d/%d)" % (k_ + 1, nsheet)
        ox_ = k_ * (STYLE["용지 크기(용지 mm)"][0] + STYLE["도곽 사이 간격(용지 mm)"]) * S
        ref = msp.add_blockref(blk, (ox_, 0), dxfattribs={"layer": "도각", "xscale": S, "yscale": S, "zscale": S})
        ref.add_auto_attribs(att)
    th = sh.th["치수"]

    # 1) 정면도(X-Z): 코핑 둘레 + 높이별 고리(수평선)
    cx, cz = (min(xs0) + max(xs0)) / 2, (min(zs0) + max(zs0)) / 2
    ox, oz = P["정면도"][0] * S - cx, P["정면도"][1] * S - cz
    T = lambda p: (p[0] + ox, p[1] + oz)
    sh.pline([T(p) for p in poly], LAY["콘크리트"], close=True)
    xr, segx = {}, {}
    for z in zs_st:
        iv = []                                                  # 이 높이의 철근들이 실제로 덮는 x 구간(겹치면 합침) — 가운데가 빈 두 그룹(좌·우)은 따로 그린다(사용자 2026-11-17: 정면도에서 C20 이 가운데까지 이어져 구조물 밖으로 나가 보임)
        for k in st[z]:
            for c in st[z][k].values():
                bb = c.GetBoundingBox(); iv.append([bb.Min.X, bb.Max.X])
        iv.sort()
        mg = []
        for a_, b_ in iv:
            if mg and a_ <= mg[-1][1] + 1.0:
                mg[-1][1] = max(mg[-1][1], b_)
            else:
                mg.append([a_, b_])
        xr[z] = (min(a for a, _ in mg), max(b for _, b in mg))
        segx[z] = [tuple(v) for v in mg]
        for (xa_, xb_) in mg:
            sh.line(T((xa_, z)), T((xb_, z)), LAY["중심선"])
            for sg_ in (1, -1):                                    # 철근 두께: 양쪽 외곽선 + 끝 마감선
                sh.line(T((xa_, z + sg_ * dia / 2)), T((xb_, z + sg_ * dia / 2)), LAY["철근"])
            for xx in (xa_, xb_):
                sh.line(T((xx, z - dia / 2)), T((xx, z + dia / 2)), LAY["철근"])
    xdim = T((max(xs0), 0))[0] + sh.off1
    gaps = [zs_st[i + 1] - zs_st[i] for i in range(len(zs_st) - 1)]
    i = 0
    while i < len(gaps):
        j = i
        while j + 1 < len(gaps) and abs(gaps[j + 1] - gaps[i]) < 0.5:
            j += 1
        n_ = j - i + 1
        za, zb_ = zs_st[i], zs_st[j + 1]
        sh.dim(T((max(xs0), za)), T((max(xs0), zb_)), (xdim, T((0, za))[1]), angle=90,
               text=("%d@%s=%s" % (n_, "{:,}".format(round(gaps[i])), "{:,}".format(round(zb_ - za)))) if n_ > 1 else None)
        i = j + 1
    sh.dim(T((max(xs0), min(zs0))), T((max(xs0), zs_st[0])), (xdim, T((0, min(zs0)))[1]), angle=90)
    sh.dim(T((max(xs0), zs_st[-1])), T((max(xs0), max(zs0))), (xdim, T((0, zs_st[-1]))[1]), angle=90)
    sh.dim(T((max(xs0), min(zs0))), T((max(xs0), max(zs0))), (xdim + sh.pitch, T((0, min(zs0)))[1]), angle=90)
    zm = zs_st[len(zs_st) // 2]
    xm_ = (segx[zm][0][0] + segx[zm][0][1]) / 2.0                 # 지시선은 철근이 실제로 있는 첫 구간 가운데(좌우 그룹 사이 빈 곳이 아니라 철근 위)
    sh.tick_leader([T((xm_, z_)) for z_ in zs_st], mark, dia_s, below=True)
    y_cut = T((0, zc))[1]
    x_a, x_b = T((min(xs0), 0))[0] - 4.0 * E, xdim + sh.pitch + 4.0 * E
    # 긴 절단선은 그리지 않고 양 끝 단면 기호(두 개)만 남긴다(사용자 2026-11-17)
    k_ = E / 100.0
    r1 = msp.add_blockref("CZSECMU-ARW1", (x_b, y_cut), dxfattribs={"layer": LAY["절단선"], "xscale": -k_, "yscale": k_, "zscale": k_, "rotation": -90})
    r1.add_auto_attribs({"BLSECM": "A", "BLSECS": "-"})
    r4 = msp.add_blockref("CZSECMU-ARW4", (x_a, y_cut), dxfattribs={"layer": LAY["절단선"], "xscale": k_, "yscale": k_, "zscale": k_})
    r4.add_auto_attribs({"SMKH": "A", "SMKV": ""})
    sh.text("정 면 도  (%s 철근 위치)" % mark, (min(xs0) + ox, T((0, max(zs0)))[1] + sh.off1 + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")

    # 2) 평면도(X-Y, z=zc)
    sx, sz = P["단면도"][0] * S, P["단면도"][1] * S
    cxm, cym = (xlo_c + xhi_c) / 2, (ylo + yhi) / 2
    q = lambda x, y: (sx + (x - cxm), sz + (y - cym))
    sh.pline([q(xlo_c, ylo), q(xhi_c, ylo), q(xhi_c, yhi), q(xlo_c, yhi)], LAY["콘크리트"], close=True)
    for k in ks:
        for s_ in sorted(seg_of[k]):
            sh.bar_segs(seg_of[k][s_], dia, lambda p: q(p[0], p[1]))
    yl = {k: min(extent_of(c)[0] for c in hoops[k].values()) for k in ks}
    yr = {k: max(extent_of(c)[1] for c in hoops[k].values()) for k in ks}
    # 양 끝 갈고리가 달린 직선 철근(폭이 길이에 비해 아주 좁고 한 조각)은 갈고리까지 포함한 외곽이 아니라 철근 중심(직선부의 y)으로 위치를 잰다 — 갈고리 끝이 아니라 철근 중심 위치를 알려주는 치수만(사용자 2026-11-17)
    for k_ in ks:
        if len(hoops[k_]) == 1:
            c_ = next(iter(hoops[k_].values()))
            bb_ = c_.GetBoundingBox()
            if (yr[k_] - yl[k_]) < 0.2 * (bb_.Max.X - bb_.Min.X):
                try:
                    d_ = c_.Domain
                    ym_ = c_.PointAt((d_.T0 + d_.T1) / 2.0).Y
                    yl[k_] = yr[k_] = ym_
                except Exception:
                    pass
    xmin = min(c.GetBoundingBox().Min.X for k in ks for c in hoops[k].values())
    xmax = max(c.GetBoundingBox().Max.X for k in ks for c in hoops[k].values())
    ordered = sorted(ks, key=lambda k: yl[k])
    xd = q(xhi_c, 0)[0] + sh.off1
    chain = sorted({ylo, yhi, *[yl[k] for k in ordered], *[yr[k] for k in ordered]})        # 모든 고리 가장자리를 오름차순으로(겹침 구간도 치수로)
    for a_, b_, tx_ in R.chain_runs(chain):
        sh.dim(q(xhi_c, a_), q(xhi_c, b_), (xd, q(xhi_c, a_)[1]), angle=90, text=tx_)
    sh.dim(q(xhi_c, ylo), q(xhi_c, yhi), (xd + sh.pitch, q(xhi_c, ylo)[1]), angle=90)
    by = q(0, yhi)[1] + sh.off1
    for a_, b_ in ((xlo_c, xmin), (xmin, xmax), (xmax, xhi_c)):
        if b_ - a_ > 1e-6:
            sh.dim(q(a_, yhi), q(b_, yhi), (q(a_, yhi)[0], by), angle=0)
    sh.dim(q(xlo_c, yhi), q(xhi_c, yhi), (q(xlo_c, yhi)[0], by + sh.pitch), angle=0)
    sh.text("평 면 도 (A-A)", (sx - (xhi_c - xlo_c) / 2, by + sh.pitch + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
    sh.tick_leader([q(xmin + 3 * E, (yl[k] if (yr[k] - yl[k]) > 3.0 * dia else (yl[k] + yr[k]) / 2.0)) for k in ordered], mark, dia_s, below=True)       # 폭이 있는 고리는 지시선이 철근 선(아래 변)에 닿게

    # 3) 철근 상세: 서로 다른 모양의 조각
    dx, dz = P["철근 상세"][0] * S, P["철근 상세"][1] * S
    xcur = dx - (sum(wdt.values()) + gapm * (len(shown) - 1)) / 2
    top_z = dz + max(hgt.values()) / 2
    info = {}
    for s_ in shown:
        segs = seg_of[kmid][s_]
        pts = ext_s[s_]
        pcx, pcz = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2, (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
        cxp = xcur + wdt[s_] / 2
        D = lambda p, pcx=pcx, pcz=pcz, cxp=cxp: (p[0] - pcx + cxp, p[1] - pcz + dz)
        sh.bar_segs(segs, dia, D)
        arcl = [sh.arc_dim(sg, D, dia, flip=False, label=True) for sg in segs if sg["type"] == "arc"]
        cen = D((pcx, pcz))
        lens = []
        for sg in segs:
            if sg["type"] != "line":
                continue
            va, vb = D(sg["p0"]), D(sg["p1"])
            ln = math.hypot(vb[0] - va[0], vb[1] - va[1])
            ang = math.degrees(math.atan2(vb[1] - va[1], vb[0] - va[0]))
            nx, nz_ = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
            mx, mz = (va[0] + vb[0]) / 2, (va[1] + vb[1]) / 2
            sgn = 1 if (mx - cen[0]) * nx + (mz - cen[1]) * nz_ >= 0 else -1
            sh.dim(va, vb, (mx + sgn * nx * sh.off1, mz + sgn * nz_ * sh.off1), angle=ang, text="{:,}".format(round(ln)))
            lens.append(round(ln, 1))
        info[s_] = (lens, [round(v) for v in arcl])
        xcur += wdt[s_] + gapm
    sh.text("상 세  (%s 철근 %s)" % (mark, dia_s), (dx - Wb * S / 2, top_z + sh.off1 + 22.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
    plen = {s_: sum(math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1]) if g["type"] == "line" else g["r"] * math.radians(R.arc_sweep(g)) for g in seg_of[kmid][s_]) for s_ in allp}
    tot = sum(plen.values())
    ytxt = dz - max(hgt.values()) / 2 - 2 * sh.off1 - 6.0 * E
    R.draw_table(sh, table, mark, dia_s, P, E, S)
    R.save_slim(doc, out)
    return dict(높이수=len(zs_st), 높이=zs_st, 고리수=len(ks), 평면도_z=zc, 조각별_길이={k: round(v, 1) for k, v in plen.items()}, 합=round(tot, 1), 상세_조각=shown, 직선_호=info, 시트수=nsheet)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    for n in ("model", "mark", "sample", "table", "out"):
        ap.add_argument(n)
    ap.add_argument("--scale", type=int, default=STYLE["배율 기본"])
    ap.add_argument("--frame", default=None)
    ap.add_argument("--std", default=None)
    ap.add_argument("--z", type=float, default=None)
    a = ap.parse_args()
    R.OPT["thick"], R.OPT["balloon"] = False, True
    print(json.dumps(build_xy(a.model, a.mark, a.sample, a.table, a.out, a.scale, None if a.z is None else int(a.z), a.std, a.frame), ensure_ascii=False, indent=1))
