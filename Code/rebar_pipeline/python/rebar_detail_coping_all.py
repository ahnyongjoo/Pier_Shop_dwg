# -*- coding: utf-8 -*-
"""코핑 전체 시공상세도(2026-11-16, 사용자 요청: 기초·코핑부는 정면도·평면도·단면도로) — 마크 하나씩이 아니라 코핑 철근 전부를 한 세트로.
모델(3dm)의 코핑 철근을 읽어 ① 정면도(코핑 윤곽 + 모든 마크의 입면 투영 + 마크 풍선) ② 평면도(코핑 평면 + 모든 철근의 평면 투영 + 길이·폭 치수) 를 1:100 한 장에, ③ 철근 구성이 바뀌는 위치마다 단면(콘크리트 사각형 + 그 위치에서 잘린 철근 점·마크 풍선 + 치수)을 1:40 으로 그린다.
교량·마크 이름은 코드에 없다. 사용: python rebar_detail_coping_all.py <모델.3dm> <샘플.dxf> <출력 접두어> [--pier 이름 --frame 도곽 --std 기준]"""
import math
import sys
from pathlib import Path

import rhino3dm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rebar_detail_drawing as D  # noqa: E402
import rebar_detail_pier as RP  # noqa: E402

LAY = D.LAY
STYLE = D.STYLE


def read_coping(model):
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    cop, bars = None, []
    for o in m.Objects:
        a = o.Attributes
        L = lay.get(a.LayerIndex, "")
        if L.endswith("::코핑") and cop is None and type(o.Geometry).__name__ == "Brep":
            cop = o.Geometry
        if L.endswith("철근::중심선"):
            mk = a.GetUserString("mark") or ""
            if mk.startswith("CPL") or a.GetUserString("member") != "코핑":
                continue
            pts = RP._pts(o.Geometry)
            if len(pts) >= 2:
                bars.append((mk, a.GetUserString("dia") or "", pts))
    return cop, bars


def cross_plane(pts, u):
    """꺾은선이 x=u 평면을 지나는 점들의 (y, z)."""
    out = []
    for a, b in zip(pts, pts[1:]):
        if (a[0] - u) * (b[0] - u) < 0:
            t = (u - a[0]) / (b[0] - a[0])
            out.append((a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])))
    return out


GROUPS = [("철근_주철근(길이방향)", 6), ("철근_수직전단철근", 3), ("철근_수평전단철근", 2), ("철근_기타", 1)]


def group_of(pts):
    """마크 이름 없이 형상으로 구분: 수직 단면(YZ)에 놓인 고리·상자 = 수직전단철근, 높이가 거의 일정한 가로 철근 = 수평전단철근, 길이 방향 입면 철근 = 주철근."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    dx, dy, dz = max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)
    if dx < 700.0 and dz > 300.0:
        return 1
    if dz < 150.0 and dx > 1500.0:
        return 2
    if dx > 1500.0:
        return 0
    return 3


LABELS = {0: "주철근", 1: "수직전단철근", 2: "수평전단철근", 3: "기타 철근"}


def build(model, sample, out_prefix, std=None, frame=None, pier=""):
    """철근 종류(주철근·수직전단철근·수평전단철근·기타)별로 정면도·평면도·단면을 따로 만든다 — 한 장에 다 그리면 번호가 겹쳐 읽을 수 없다(사용자 2026-11-17)."""
    cop, bars = read_coping(model)
    if cop is None or not bars:
        raise SystemExit("코핑 콘크리트 또는 코핑 철근을 모델에서 못 찾음")
    gall = [group_of(pts) for _, _, pts in bars]
    res = {}
    for gi in sorted(set(gall)):
        nm = LABELS[gi]
        r = build_group(cop, [b for b, g in zip(bars, gall) if g == gi], sample, "%s_%s" % (out_prefix, nm), std, frame, pier, nm)
        res[nm] = r
    return res


def build_group(cop, bars, sample, out_prefix, std=None, frame=None, pier="", label="철근"):
    poly, ylo, yhi = D.coping_xz(cop)
    xs = [p[0] for p in poly]
    zs = [p[1] for p in poly]
    x0, x1 = min(xs), max(xs)
    A = STYLE["배치 가능 영역(용지 mm)"]
    # ---------------- 정면도 + 평면도 (1:100)
    S1 = 100
    doc, msp, sh, E = make_doc(sample, S1, std, frame, "%s 코핑 %s 정면도·평면도" % (pier, label))
    for nm_, col_ in GROUPS:
        if nm_ not in doc.layers:
            doc.layers.add(nm_, color=col_)
    grp = [group_of(pts) for _, _, pts in bars]
    cxm = (x0 + x1) / 2.0
    ox = (A["x0"] + A["x1"]) / 2.0 * S1 - cxm
    top_front = (A["y1"] - 30) * S1
    oz = top_front - max(zs)
    T = lambda x, z: (x + ox, z + oz)
    sh.pline([T(*p) for p in poly], LAY["콘크리트"], close=True)
    first = {}
    for (mk, dia, pts), gi in zip(bars, grp):
        D.draw_thick(sh, [(q[0], q[2]) for q in pts], RP.dia_num(dia), lambda q_: T(q_[0], q_[1]), center=False, layer=GROUPS[gi][0])           # 철근 직경을 반영해 그린다
        first.setdefault(mk, (dia, pts))
    marks = sorted(first, key=lambda s_: (s_[0], int("".join(c for c in s_ if c.isdigit()) or 0)))
    for n, mk in enumerate(marks):
        dia, pts = first[mk]
        mid = pts[len(pts) // 2]
        try:
            sh.balloon(T(mid[0], mid[2]), mk, dia, below=(n % 2 == 1))
        except Exception:
            pass
    ztop = T(0, max(zs))[1]
    sh.dim(T(x0, max(zs)), T(x1, max(zs)), (T(x0, 0)[0], ztop + sh.off1 + 2 * E), angle=0)
    sh.text("정 면 도  (%s 코핑 %s)" % (pier, label), (T(x0, 0)[0], ztop + sh.off1 + 14 * E), sh.th["제목"], align="MIDDLE_LEFT")
    # 평면도
    allv = [D._pt(v.Location) for v in cop.Vertices]
    ymn, ymx = min(v[1] for v in allv), max(v[1] for v in allv)
    pcy = (ymn + ymx) / 2.0
    py_top = T(0, min(zs))[1] - 40 * E
    Tp = lambda x, y: (x + ox, py_top - (ymx - y))
    xs_all = [v[0] for v in allv]
    sh.pline([Tp(min(xs_all), ymn), Tp(max(xs_all), ymn), Tp(max(xs_all), ymx), Tp(min(xs_all), ymx)], LAY["콘크리트"], close=True)
    for (mk, dia, pts), gi in zip(bars, grp):
        D.draw_thick(sh, [(q[0], q[1]) for q in pts], RP.dia_num(dia), lambda q_: Tp(q_[0], q_[1]), center=False, layer=GROUPS[gi][0])
    sh.dim(Tp(min(xs_all), ymx), Tp(max(xs_all), ymx), (Tp(min(xs_all), ymx)[0], Tp(0, ymx)[1] + sh.off1), angle=0)
    sh.dim(Tp(min(xs_all), ymn), Tp(min(xs_all), ymx), (Tp(min(xs_all), ymn)[0] - sh.off1, Tp(0, ymn)[1]), angle=90)
    sh.text("평 면 도  (%s 코핑 %s)" % (pier, label), (Tp(min(xs_all), ymx)[0], Tp(0, ymx)[1] + sh.off1 + 14 * E), sh.th["제목"], align="MIDDLE_LEFT")
    cnt = [sum(1 for g_ in grp if g_ == i_) for i_ in range(len(GROUPS))]
    lx_, ly_ = T(x0, 0)[0], Tp(0, ymn)[1] - 14 * E
    for i_, (nm_, col_) in enumerate(GROUPS):
        if cnt[i_]:
            sh.m.add_line((lx_, ly_ - i_ * 6 * E), (lx_ + 12 * E, ly_ - i_ * 6 * E), dxfattribs={"layer": nm_})
            sh.text("%s  %d개" % (nm_.replace("철근_", ""), cnt[i_]), (lx_ + 15 * E, ly_ - i_ * 6 * E), sh.th["일반"], align="MIDDLE_LEFT")
    out1 = out_prefix + "_정면도_평면도.dxf"
    D.save_slim(doc, out1)
    # ---------------- 단면 (1:40): 철근 구성이 바뀌는 위치마다
    sig = []
    u = x0 + 50
    while u < x1:
        s = set()
        for mk, dia, pts in bars:
            if cross_plane(pts, u):
                s.add(mk)
        s = frozenset(s)
        if sig and sig[-1][2] == s:
            sig[-1][1] = u
        else:
            sig.append([u, u, s])
        u += 100.0
    sig = [tuple(x) for x in sig if x[1] - x[0] >= 300.0] or [tuple(x) for x in sig]
    while len(sig) > 6:
        i = min(range(len(sig)), key=lambda q: sig[q][1] - sig[q][0])
        j = i - 1 if i > 0 else i + 1
        a, b = sorted((i, j))
        sig[a:b + 1] = [(sig[a][0], sig[b][1], sig[a][2] | sig[b][2])]
    S2 = 40
    per = 6
    nsh = (len(sig) + per - 1) // per
    doc2, msp2, sh2, E2 = make_doc(sample, S2, std, frame, "%s 코핑 %s 단면" % (pier, label), max(1, nsh))
    pw = STYLE["용지 크기(용지 mm)"][0]
    for i, (a, b, s) in enumerate(sig):
        k, j = divmod(i, per)
        r_, c_ = divmod(j, 3)
        cxp = (k * (pw + STYLE["도곽 사이 간격(용지 mm)"]) + A["x0"] + (A["x1"] - A["x0"]) * (c_ + 0.5) / 3) * S2
        cyp = (A["y1"] - (A["y1"] - A["y0"]) * (r_ + 0.55) / 2.0) * S2
        um = (a + b) / 2.0
        zb, zt = D.top_bottom_at(poly, um)
        Pp = lambda y, z: (cxp + (y - pcy), cyp + (z - (zb + zt) / 2.0))
        sh2.pline([Pp(ymn, zb), Pp(ymx, zb), Pp(ymx, zt), Pp(ymn, zt)], LAY["콘크리트"], close=True)
        shown, dots = {}, {}
        for mk, dia, pts in bars:
            for y, z in cross_plane(pts, um):
                sh2.m.add_circle(Pp(y, z), RP.dia_num(dia) / 2.0, dxfattribs=D.cattr(LAY["철근 단면"], RP.dia_num(dia)))
                shown.setdefault(mk, (dia, Pp(y, z)))
                dots.setdefault(mk, []).append(Pp(y, z))
        for n_, (mk, (dia, tgt)) in enumerate(sorted(shown.items())):
            try:
                b_, f_ = D.fan_pick(dots[mk])
                sh2.balloon(b_, mk, dia, below=(n_ % 2 == 1), fan=f_)
            except Exception:
                pass
        yb = Pp(0, zb)[1] - 3 * E2
        sh2.dim((Pp(ymn, zb)[0], yb), (Pp(ymx, zb)[0], yb), (Pp(ymn, zb)[0], yb - sh2.off1), angle=0)
        sh2.dim(Pp(ymx, zb), Pp(ymx, zt), (Pp(ymx, zb)[0] + sh2.off1, Pp(ymx, zb)[1]), angle=90)
        sh2.text("단 면 %s-%s  (위치 %.0f ~ %.0f)" % (chr(65 + i), chr(65 + i), a, b), (Pp(ymn, zt)[0], Pp(0, zt)[1] + 8 * E2), sh2.th["제목"], align="MIDDLE_LEFT")
    out2 = out_prefix + "_단면.dxf"
    D.save_slim(doc2, out2)
    return dict(정면도_평면도=out1, 단면=out2, 마크=marks, 단면구간=[(round(a), round(b), len(s)) for a, b, s in sig])


def make_doc(sample, S, std, frame, title, nsheet=1):
    return RP.make_doc(sample, S, std, frame, title, nsheet)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("sample")
    ap.add_argument("out")
    ap.add_argument("--std")
    ap.add_argument("--frame")
    ap.add_argument("--pier", default="")
    a = ap.parse_args()
    print(json.dumps(build(a.model, a.sample, a.out, a.std, a.frame, a.pier), ensure_ascii=False, indent=1))
