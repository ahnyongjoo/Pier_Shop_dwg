# -*- coding: utf-8 -*-
"""시공상세도 — 철근이 단면(Y-Z) 평면에 놓인 경우(스터럽·띠철근 등, 예: 운곡교 C9)
뷰: 정면도(X-Z, 철근은 선으로 보임·위치 치수) / 단면도 A-A (Y-Z, 철근 모양 그대로) / 철근 상세(조각별 직선·호 치수) / 재료표.
모든 규칙(글자·치수·도곽·재료표)은 rebar_detail_drawing 의 것을 그대로 쓴다. 이 파일은 평면만 다르다.
사용: python rebar_detail_yz.py <model.3dm> <mark> <sample.dxf> <table.dxf> <out.dxf> [--scale 50] [--frame ..] [--std ..] [--x 정면도 절단 위치]
"""
import sys, math, json, argparse, collections
from pathlib import Path
import ezdxf
import rebar_detail_drawing as R
from rebar_detail_drawing import STYLE, LAY, STD, Sheet, paper

YZ = (1, 2)
LCW = [16, 22, 22, 24, 34, 34]       # 길이 변화표 열 너비(A1 환산 용지 mm): 위치·본체 다리·뚜껑 다리·철근 전체 높이·고리 길이(폭 작은 쪽)·고리 길이(폭 큰 쪽)


def read_pieces(model, mark, axis="x"):
    """철근을 (x 위치, 고리 번호) 별로 묶고 조각(본체·뚜껑 등)을 모은다. 이름 규칙: <마크>-x<위치>k<번호>[-s<조각>]"""
    import re
    cop, bars = R.read_model(model, mark)
    st = collections.defaultdict(dict)
    unnamed = []
    for name, crv, dia_s in bars:
        m = re.search(r"-%s(-?\d+)[k-](\d+)(?:-s(\d+))?$" % axis, name)
        if not m:
            unnamed.append((crv, dia_s))                          # 이름 규칙이 다른 모델 -> 아래에서 도형 위치로 묶는다
            continue
        x, k, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
        st[x].setdefault(k, {})[s] = crv
    if unnamed and not st:
        ai = {"x": 0, "y": 1, "z": 2}[axis]
        cs = []                                                   # (축 위치, 조각 bbox 의 나머지 두 축 범위, 곡선)
        for crv, dia_s in unnamed:
            bb = crv.GetBoundingBox()
            lo, hi = (bb.Min.X, bb.Min.Y, bb.Min.Z), (bb.Max.X, bb.Max.Y, bb.Max.Z)
            o = [i for i in range(3) if i != ai]
            cs.append(((lo[ai] + hi[ai]) / 2.0, [(lo[i], hi[i]) for i in o], crv))
        cs.sort(key=lambda c: c[0])
        grp = []                                                  # 같은 축 위치(허용 1 mm)끼리 한 자리
        for c in cs:
            if grp and abs(grp[-1][0][0] - c[0]) <= 1.0:
                grp[-1].append(c)
            else:
                grp.append([c])
        for g in grp:
            x = int(round(g[0][0]))
            hoops = []                                            # 자리 안에서 bbox 가 겹치는 조각끼리 한 고리(⊔+ㄷ 처럼 이어 겹치는 조각)
            for c in g:
                hit = [h for h in hoops if any(all(a[0] <= b[1] + 1.0 and b[0] <= a[1] + 1.0 for a, b in zip(c[1], q[1])) for q in h)]
                if hit:
                    hit[0].append(c)
                    for extra in hit[1:]:
                        hit[0].extend(extra); hoops.remove(extra)
                else:
                    hoops.append([c])
            hoops.sort(key=lambda h: min(q[1][0][0] for q in h))
            for k, h in enumerate(hoops, 1):
                for sidx, c in enumerate(sorted(h, key=lambda q: (q[1][0][0], q[1][1][0])), 1):
                    st[x].setdefault(k, {})[sidx] = c[2]
    return cop, st, dia_s


def pts_of(segs):
    P = []
    for s in segs:
        P += [s["p0"], s["p1"]]
        if s["type"] == "arc":
            P += [(s["c"][0] + s["r"], s["c"][1]), (s["c"][0] - s["r"], s["c"][1]), (s["c"][0], s["c"][1] + s["r"]), (s["c"][0], s["c"][1] - s["r"])]
    return P


def extent_of(curve):
    bb = curve.GetBoundingBox()
    return bb.Min.Y, bb.Max.Y, bb.Min.Z, bb.Max.Z


def _len_of(segs):
    return sum(math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1]) if g["type"] == "line" else g["r"] * math.radians(R.arc_sweep(g)) for g in segs)


def draw_len_table(sh, st, xs_st, pos, E, S, mark, dia_s):
    """길이가 위치마다 달라지는 값 표(위치별 본체 다리·뚜껑 다리·철근 전체 높이·고리 중심선 길이). 값은 모델 중심선에서 읽음."""
    G = STD["재료표 격자(용지 mm = 1:100 모델 mm / 100)"]
    cw = [w * E for w in LCW]
    hh, rh = G["머리글 높이"] * E, G["행 높이"] * E
    th = sh.th["일반"]
    tx, ty = pos[0] * S, pos[1] * S
    rows = []
    for x in xs_st:
        ks = sorted(st[x])
        per = {k: {s_: R.bar_segments(c, YZ) for s_, c in st[x][k].items()} for k in ks}
        kk = ks[len(ks) // 2]
        legs = []
        for s_ in sorted(per[kk]):
            ln = [math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1]) for g in per[kk][s_] if g["type"] == "line"]
            legs.append(max(ln))
        zlo = min(extent_of(c)[2] for k in ks for c in st[x][k].values()); zhi = max(extent_of(c)[3] for k in ks for c in st[x][k].values())
        wid = {k: max(extent_of(c)[1] for c in st[x][k].values()) - min(extent_of(c)[0] for c in st[x][k].values()) for k in ks}
        kmin, kmax = min(ks, key=lambda k: wid[k]), max(ks, key=lambda k: wid[k])
        L = lambda k: sum(_len_of(sg) for sg in per[k].values())
        rows.append([x, legs[0], legs[-1] if len(legs) > 1 else 0, zhi - zlo, L(kmin), L(kmax)])
    head = ["위치 X", "본체 다리", "뚜껑 다리", "철근 높이", "길이(폭 %s)" % "{:,}".format(round(min(wid.values()))), "길이(폭 %s)" % "{:,}".format(round(max(wid.values())))]
    xs_ = [tx]
    for w in cw:
        xs_.append(xs_[-1] + w)
    ys_ = [ty, ty - hh] + [ty - hh - (i + 1) * rh for i in range(len(rows))]
    sh.text("길 이 변 화 표 (%s %s, 단위 mm)" % (mark, dia_s), (xs_[0], ty + 2.2 * th), sh.th["제목"], layer=LAY["표 글자"], align="MIDDLE_LEFT")
    for i, nm in enumerate(head):
        sh.fit_text(nm, ((xs_[i] + xs_[i + 1]) / 2, ty - hh / 2), cw[i], th, layer=LAY["표 글자"])
    for r_i, row in enumerate(rows):
        yc = (ys_[r_i + 1] + ys_[r_i + 2]) / 2
        for i, v in enumerate(row):
            sh.fit_text("{:,}".format(round(v)), ((xs_[i] + xs_[i + 1]) / 2, yc), cw[i], th, layer=LAY["표 글자"])
    for yy in ys_:
        sh.line((xs_[0], yy), (xs_[-1], yy), LAY["표 선"])
    for xx in xs_:
        sh.line((xx, ys_[0]), (xx, ys_[-1]), LAY["표 선"])
    return rows



def plan_cols(sizes, cols):
    """열마다 위에서 아래로 쌓는다(왼쪽 열 → 오른쪽 열). 열이 한 장 높이를 넘으면 같은 열을 다음 장에 이어 쌓는다. 가로로 안 들어가면 '한 장보다 커서'(배율을 키워 다시)."""
    A = R.STYLE["배치 가능 영역(용지 mm)"]
    gap = R.STYLE["뷰 사이 간격(용지 mm)"]
    out, x0, nsh = {}, A["x0"], 1
    for col in cols:
        col = [n for n in col if n in sizes]
        if not col:
            continue
        w = max(sizes[n][0] + sizes[n][1] for n in col)
        if x0 + w > A["x1"] or any(sizes[n][2] + sizes[n][3] > A["y1"] - A["y0"] for n in col):
            raise SystemExit("뷰 %s 가 한 장보다 커서 배치할 수 없음" % ",".join(col))
        sheet, ytop = 0, A["y1"]
        for n in col:
            l, r, up, dn = sizes[n]
            if ytop - (up + dn) < A["y0"]:
                sheet, ytop = sheet + 1, A["y1"]
            out[n] = (sheet, x0 + l, ytop - up)
            ytop -= up + dn + gap
            nsh = max(nsh, sheet + 1)
        x0 += w + gap
    return out, nsh


def hoop_groups(hoops):
    """한 위치의 고리들을 폭이 같은 것끼리 묶는다(왼쪽부터 처음 나온 순서) — 단면 1·2·3 으로 따로 보여 줘 배치가 헷갈리지 않게."""
    ext = {k: extent_of_hoop(hoops[k]) for k in hoops}
    order = sorted(hoops, key=lambda k: ext[k][0])
    groups, keys = [], []
    for k in order:
        w = round((ext[k][1] - ext[k][0]) / 5.0) * 5
        if w in keys:
            groups[keys.index(w)].append(k)
        else:
            keys.append(w)
            groups.append([k])
    return groups


def extent_of_hoop(h):
    es = [extent_of(c) for c in h.values()]
    return min(e[0] for e in es), max(e[1] for e in es)


def build_yz(model, mark, sample, table, out, scale, xsec, std_dxf=None, frame_dxf=None):
    S = scale
    cop, st, dia_s = read_pieces(model, mark)
    dia = float("".join(c for c in dia_s if c.isdigit()))
    poly, ylo, yhi = R.coping_xz(cop)
    xs_st = sorted(st)
    xc = xsec if xsec is not None else xs_st[0]
    if xc not in st:
        raise SystemExit("정면도 절단 위치 x=%g 에 철근이 없음(있는 위치: %s…)" % (xc, xs_st[:4]))
    hoops = st[xc]                                            # {고리 번호: {조각 번호: 곡선}}
    ks = sorted(hoops)
    seg_of = {k: {s: R.bar_segments(c, YZ) for s, c in hoops[k].items()} for k in ks}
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
    # 대표 고리(가운데 k) 의 조각 모양
    kmid = ks[len(ks) // 2]
    pieces = sorted(seg_of[kmid])
    try:
        import rebar_icons as _RI
        sh.mark_icons[mark] = [_RI.pick(_RI.from_bar_segments(seg_of[kmid][s_])) for s_ in pieces]
    except Exception:
        pass
    bx = {s: pts_of(seg_of[kmid][s]) for s in pieces}
    wdt = {s: max(p[0] for p in bx[s]) - min(p[0] for p in bx[s]) for s in pieces}
    hgt = {s: max(p[1] for p in bx[s]) - min(p[1] for p in bx[s]) for s in pieces}
    gapm = 10 * sh.off1
    Wb = (sum(wdt.values()) + gapm * (len(pieces) - 1)) / S
    Hb = max(hgt.values()) / S
    xs0 = [p[0] for p in poly]; zs0 = [p[1] for p in poly]
    Wc, Hc = (max(xs0) - min(xs0)) / S, (max(zs0) - min(zs0)) / S
    zb0, zt0 = R.top_bottom_at(poly, xc)
    Hr, Wr = (zt0 - zb0) / S, (yhi - ylo) / S
    G = STD["재료표 격자(용지 mm = 1:100 모델 mm / 100)"]
    Wt = G["전체 너비"]
    sizes = {"정면도": (Wc / 2, Wc / 2, Hc / 2 + off1p + tit + 24 * u, Hc / 2 + 10 * u),
             "단면도": (Wr / 2 + 6 * u, Wr / 2 + off1p + 12 * u, Hr / 2 + 3 * off1p + tit + 4 * u, Hr / 2 + 10 * u),
             "철근 상세": (Wb / 2 + off1p + 8 * u, Wb / 2 + off1p + 8 * u, Hb / 2 + 2 * off1p + tit + 4 * u, Hb / 2 + 2 * off1p + 16 * u),
             "재료표": (0.0, Wt * u, 22.0 * u, (G["머리글 높이"] + 2 * G["행 높이"] + 2) * u),
             }
    # 길이 변화표: 위치가 많으면(예: 110단) 한 장 높이를 넘으므로 한 장에 들어가는 만큼씩 나누어 여러 표로 놓는다(2026-11-17)
    Aav = STYLE["배치 가능 영역(용지 mm)"]
    avail_h = (Aav["y1"] - Aav["y0"] - 40.0 * u)
    per_chunk = max(5, int((avail_h - (G["머리글 높이"] + 4) * u) / (G["행 높이"] * u)))
    chunks = [xs_st[i:i + per_chunk] for i in range(0, len(xs_st), per_chunk)]
    names_len = ["길이표%d" % (i + 1) for i in range(len(chunks))]
    for nm_, ch_ in zip(names_len, chunks):
        sizes[nm_] = (0.0, sum(LCW) * u, 22.0 * u, (G["머리글 높이"] + (len(ch_) + 1) * G["행 높이"] + 2) * u)
    groups = hoop_groups(hoops)
    sec_names = ["단면%d" % (i + 1) for i in range(len(groups))]
    for nm_ in sec_names:
        sizes[nm_] = sizes["단면도"]
    plan, nsheet = plan_cols(sizes, [["정면도"] + sec_names + ["철근 상세"], names_len + ["재료표"]])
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

    # 1) 정면도(X-Z): 코핑 둘레 + 철근 위치(고리는 평면에 놓여 선으로 보임)
    cx, cz = (min(xs0) + max(xs0)) / 2, (min(zs0) + max(zs0)) / 2
    ox, oz = P["정면도"][0] * S - cx, P["정면도"][1] * S - cz
    T = lambda p: (p[0] + ox, p[1] + oz)
    sh.pline([T(p) for p in poly], LAY["콘크리트"], close=True)
    zr = {}
    for x in xs_st:
        zl, zh = [], []
        for k in st[x]:
            for s, c in st[x][k].items():
                _, _, z0, z1 = extent_of(c)
                zl.append(z0); zh.append(z1)
        zr[x] = (min(zl), max(zh))
        sh.line(T((x, zr[x][0])), T((x, zr[x][1])), LAY["중심선"])
        for sg_ in (1, -1):
            sh.line(T((x + sg_ * dia / 2, zr[x][0])), T((x + sg_ * dia / 2, zr[x][1])), LAY["철근"])
        for zz in zr[x]:
            sh.line(T((x - dia / 2, zz)), T((x + dia / 2, zz)), LAY["철근"])
    hts = [zr[x][1] - zr[x][0] for x in xs_st]
    var_h = max(hts) - min(hts) > 1.0                           # 위치마다 높이가 다르면(경사 밑면) 단면도의 스터럽 높이 치수는 숫자 대신 VAR.(위치별 값은 길이 변화표)
    ztop_all = T((0, max(zs0)))[1]
    ybase = ztop_all + sh.off1
    gaps = [xs_st[i + 1] - xs_st[i] for i in range(len(xs_st) - 1)]
    i = 0
    while i < len(gaps):                                       # 같은 간격은 n@간격=합 으로 묶는다
        j = i
        while j + 1 < len(gaps) and abs(gaps[j + 1] - gaps[i]) < 0.5:
            j += 1
        n_ = j - i + 1
        xa, xb = xs_st[i], xs_st[j + 1]
        sh.dim(T((xa, zr[xa][1])), T((xb, zr[xb][1])), (T((xa, 0))[0], ybase), angle=0,
               text=("%d@%s=%s" % (n_, "{:,}".format(round(gaps[i])), "{:,}".format(round(xb - xa)))) if n_ > 1 else None)
        i = j + 1
    sh.dim(T((min(xs0), zr[xs_st[0]][1])), T((xs_st[0], zr[xs_st[0]][1])), (T((min(xs0), 0))[0], ybase), angle=0)
    sh.dim(T((xs_st[-1], zr[xs_st[-1]][1])), T((max(xs0), zr[xs_st[-1]][1])), (T((xs_st[-1], 0))[0], ybase), angle=0)
    sh.dim(T((min(xs0), max(zs0))), T((max(xs0), max(zs0))), (T((min(xs0), 0))[0], ybase + sh.pitch), angle=0)
    # 철근 마킹: 모든 위치의 철근을 한 개씩 지시선(가로선 + 철근마다 사선 표시)으로 표기하고, 번호는 마지막 철근에서 위쪽으로(가려지지 않게)
    z_line = (max(zr[x][0] for x in xs_st) + min(zr[x][1] for x in xs_st)) / 2.0
    lay_l = STYLE["철근 마킹(샘플 W2 형식)"]["지시선 레이어"]
    d_ = 0.9 * sh.th["일반"] * 0.7071
    sh.line(T((xs_st[0], z_line)), T((xs_st[-1], z_line)), lay_l)
    for x in xs_st:
        t_ = T((x, z_line))
        sh.m.add_line((t_[0] - d_, t_[1] - d_), (t_[0] + d_, t_[1] + d_), dxfattribs={"layer": lay_l, "lineweight": 50})
    sh.balloon(T((xs_st[-1], z_line)), mark, dia_s, below=False, ang=0)       # 체크 선 끝에 가로로 바로 풍선(사용자 2026-11-17)
    x_cut = T((xc, 0))[0]
    y_mark = ybase + sh.pitch + 2.0 * E
    y_bot = T((0, min(zs0)))[1] - 4.0 * E
    # 단면 표시의 가운데 연결선은 그리지 않는다 — 양 끝 기호만(사용자 2026-11-17, 모든 시공상세도 공통)
    k_ = E / 100.0
    r1 = msp.add_blockref("CZSECMU-ARW1", (x_cut, y_mark), dxfattribs={"layer": LAY["절단선"], "xscale": -k_, "yscale": k_, "zscale": k_})
    r1.add_auto_attribs({"BLSECM": "A", "BLSECS": "-"})
    r4 = msp.add_blockref("CZSECMU-ARW4", (x_cut, y_bot), dxfattribs={"layer": LAY["절단선"], "xscale": k_, "yscale": k_, "zscale": k_, "rotation": 90})
    r4.add_auto_attribs({"SMKH": "A", "SMKV": ""})
    sh.text("정 면 도  (%s 철근 위치)" % mark, (min(xs0) + ox, y_mark + 12.0 * E), sh.th["제목"], align="MIDDLE_LEFT")

    # 2) 단면도(Y-Z, x=xc): 폭이 같은 고리끼리 단면 1·2·3 으로 따로(위에서 아래로) — 사용자 2026-11-17
    cy_mid = (ylo + yhi) / 2
    zb, zt = zb0, zt0
    ext = {k: [extent_of(c) for c in hoops[k].values()] for k in ks}
    yl = {k: min(e[0] for e in ext[k]) for k in ks}
    yr = {k: max(e[1] for e in ext[k]) for k in ks}
    zlo = min(e[2] for k in ks for e in ext[k]); zhi = max(e[3] for k in ks for e in ext[k])
    ordered = sorted(ks, key=lambda k: yl[k])
    try:
        import rhino3dm
        import rebar_detail_pier as _RP
        _m = rhino3dm.File3dm.Read(str(model))
        _lay = {l_.Index: l_.FullPath for l_ in _m.Layers}
        _mine = set(mark.split("+"))
        _main = []
        for _o in _m.Objects:
            _a = _o.Attributes
            if "중심선" not in _lay.get(_a.LayerIndex, "") or _a.GetUserString("mark") in _mine or (_a.GetUserString("mark") or "").startswith("CPL") or _a.GetUserString("member") != "코핑":
                continue
            _p = _RP._pts(_o.Geometry)
            _d = _RP.dia_num(_a.GetUserString("dia") or "")
            for _u, _v in zip(_p, _p[1:]):
                if (_u[0] - xc) * (_v[0] - xc) < 0 or (_u[0] == xc and _v[0] != xc):
                    _t = (xc - _u[0]) / (_v[0] - _u[0])
                    _main.append((_u[1] + _t * (_v[1] - _u[1]), _u[2] + _t * (_v[2] - _u[2]), _d))
                    break
    except Exception:
        _main = []
    for gi, grp in enumerate(groups):
        sx, sz = P[sec_names[gi]][0] * S, P[sec_names[gi]][1] * S
        q = lambda y, z, sx=sx, sz=sz: (sx + (y - cy_mid), sz + (z - (zb + zt) / 2))
        sh.pline([q(ylo, zb), q(yhi, zb), q(yhi, zt), q(ylo, zt)], LAY["콘크리트"], close=True)
        gy0 = min(yl[k] for k in grp); gy1 = max(yr[k] for k in grp)
        for k in grp:
            for s_ in sorted(seg_of[k]):
                sh.bar_segs(seg_of[k][s_], dia, lambda p, q=q: q(p[0], p[1]))
        for (_yy, _zz, _d) in _main:                              # 이 단면의 고리가 감고 있는 주철근(R 굽힘이 허공에 떠 보이지 않게)
            if gy0 - 1 <= _yy <= gy1 + 1 and zb <= _zz <= zt:
                sh.m.add_circle(q(_yy, _zz), _d / 2.0, dxfattribs=R.cattr(LAY["철근 단면"], _d))
        by = q(0, zt)[1] + sh.off1
        gord = sorted(grp, key=lambda k: yl[k])
        chain = sorted({ylo, yhi, *[yl[k] for k in gord], *[yr[k] for k in gord]})        # 모든 고리 가장자리를 오름차순으로: 겹치는 고리는 겹침 구간 치수(예: 625·1,000·250·1,000·625)로 나온다(사용자 2026-11-17)
        for a_, b_, tx_ in R.chain_runs(chain):
            sh.dim(q(a_, zt), q(b_, zt), (q(a_, zt)[0], by), angle=0, text=tx_)
        sh.dim(q(ylo, zt), q(yhi, zt), (q(ylo, zt)[0], by + sh.pitch), angle=0)
        sh.text("단 면 %d  (A-A, 폭 %s 고리 %d개)" % (gi + 1, "{:,}".format(round((yr[grp[0]] - yl[grp[0]]))), len(grp)), (sx - (yhi - ylo) / 2, by + sh.pitch + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
        sh.dim(q(yhi, zhi), q(yhi, zt), (q(yhi, zt)[0] + sh.off1, q(yhi, zt)[1]), angle=90)
        sh.dim(q(yhi, zb), q(yhi, zlo), (q(yhi, zt)[0] + sh.off1, q(yhi, zb)[1]), angle=90)
        sh.dim(q(yhi, zlo), q(yhi, zhi), (q(yhi, zt)[0] + sh.off1, q(yhi, zlo)[1]), angle=90, text="VAR." if var_h else None)
        xtot = q(yhi, zt)[0] + sh.off1 + sh.pitch
        sh.dim(q(yhi, zb), q(yhi, zt), (xtot, q(yhi, zb)[1]), angle=90)
        sh.balloon(q((yl[gord[0]] + yr[gord[0]]) / 2, zlo), mark, dia_s, below=True, tick=False)

    # 3) 철근 상세: 조각별(본체·뚜껑) 직선·호 치수
    dx, dz = P["철근 상세"][0] * S, P["철근 상세"][1] * S
    names = {1: "본체 (U형)", 2: "뚜껑 (겹침 이음)"}
    xcur = dx - (sum(wdt.values()) + gapm * (len(pieces) - 1)) / 2
    top_z = dz + max(hgt.values()) / 2
    info = {}
    for s in pieces:
        segs = seg_of[kmid][s]
        pts = bx[s]
        pcx, pcz = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2, (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
        cxp = xcur + wdt[s] / 2
        D = lambda p, pcx=pcx, pcz=pcz, cxp=cxp: (p[0] - pcx + cxp, p[1] - pcz + dz)
        sh.bar_segs(segs, dia, D)
        lens, arcl = [], []
        for sg in segs:
            if sg["type"] == "arc":
                arcl.append(sh.arc_dim(sg, D, dia, label=True))
        # 직선 구간 치수: 조각 중심에서 바깥쪽
        cen = D((pcx, pcz))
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
        info[s] = (lens, [round(v) for v in arcl])
        xcur += wdt[s] + gapm
    sh.balloon(D((min(p[0] for p in bx[pieces[-1]]), pcz)), mark, dia_s, below=True) if False else None
    sh.text("상 세  (%s 철근 %s)" % (mark, dia_s), (dx - Wb * S / 2, top_z + sh.off1 + 14.0 * E + 8.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
    tot = 0.0
    for s in pieces:
        for sg in seg_of[kmid][s]:
            tot += math.hypot(sg["p1"][0] - sg["p0"][0], sg["p1"][1] - sg["p0"][1]) if sg["type"] == "line" else sg["r"] * math.radians(R.arc_sweep(sg))
    ytxt = dz - max(hgt.values()) / 2 - 2 * sh.off1 - 6.0 * E

    R.draw_table(sh, table, mark, dia_s, P, E, S)
    for nm_, ch_ in zip(names_len, chunks):
        draw_len_table(sh, st, ch_, P[nm_], E, S, mark, dia_s)
    R.save_slim(doc, out)
    return dict(위치수=len(xs_st), 위치=xs_st[:3] + ["…"] + xs_st[-1:], 간격=sorted(set(gaps)), 고리수=len(ks), 단면_x=xc,
                고리_폭=[(round(yl[k]), round(yr[k])) for k in ordered], 조각_직선_호=info, 중심선_길이합=round(tot, 1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    for n in ("model", "mark", "sample", "table", "out"):
        ap.add_argument(n)
    ap.add_argument("--scale", type=int, default=STYLE["배율 기본"])
    ap.add_argument("--frame", default=None)
    ap.add_argument("--std", default=None)
    ap.add_argument("--x", type=float, default=None)
    ap.add_argument("--no-balloon", action="store_true")
    a = ap.parse_args()
    R.OPT["thick"], R.OPT["balloon"] = False, not a.no_balloon
    print(json.dumps(build_yz(a.model, a.mark, a.sample, a.table, a.out, a.scale, None if a.x is None else int(a.x), a.std, a.frame), ensure_ascii=False, indent=1))
