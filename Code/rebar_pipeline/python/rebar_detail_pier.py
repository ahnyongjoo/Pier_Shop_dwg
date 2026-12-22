# -*- coding: utf-8 -*-
"""교각 전체 시공상세도(기둥·말뚝) — 정면도 + 철근이 바뀌는 높이마다의 평면 단면(2026-11-16, 사용자 요청: 기둥은 철근이 변화되는 부분의 단면을 여러 높이로).
모델(3dm)의 철근을 읽어 ① 높이에 따라 철근 구성(마크 집합)이 바뀌는 구간을 찾고 ② 정면도에 구간 경계·치수·단면 절단 표시를, ③ 구간마다 그 높이의 평면 단면(콘크리트 원, 주철근 점, 띠철근·타이·저부철근 선, 마크 풍선, 치수)을 그린다.
정면도는 1:200, 단면은 1:30(결과 dxf 두 개). 교량·마크 이름은 코드에 없다.
사용: python rebar_detail_pier.py <모델.3dm> <기둥 번호(1부터)> <샘플(도곽 포함).dxf> <출력 접두어> [--frame 도곽.dxf --std 기준.dxf --pier 이름]"""
import math
import sys
from pathlib import Path

import ezdxf
import rhino3dm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rebar_detail_drawing as D  # noqa: E402

LAY = D.LAY
STYLE = D.STYLE


def _pts(c):
    out = []

    def one(g):
        if hasattr(g, "SegmentCount") and g.SegmentCount > 0:
            for i in range(g.SegmentCount):
                one(g.SegmentCurve(i))
            return
        n = type(g).__name__
        if n == "PolylineCurve":
            for i in range(g.PointCount):
                q = g.Point(i)
                out.append((q.X, q.Y, q.Z))
        elif n == "LineCurve":
            out.append((g.PointAtStart.X, g.PointAtStart.Y, g.PointAtStart.Z))
            out.append((g.PointAtEnd.X, g.PointAtEnd.Y, g.PointAtEnd.Z))
        else:
            d = g.Domain
            for k in range(25):
                q = g.PointAt(d.T0 + (d.T1 - d.T0) * k / 24.0)
                out.append((q.X, q.Y, q.Z))
    one(c)
    res = []
    for q in out:
        if not res or math.dist(res[-1], q) > 1e-6:
            res.append(q)
    return res


def read_bars(model, column):
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    bars = []
    for o in m.Objects:
        a = o.Attributes
        if not lay.get(a.LayerIndex, "").endswith("철근::중심선"):
            continue
        mk = a.GetUserString("mark") or ""
        if mk.startswith("CPL") or a.GetUserString("member") != "기둥":
            continue
        if str(a.GetUserString("column")) != str(column):
            continue
        pts = _pts(o.Geometry)
        if len(pts) >= 2:
            bars.append((mk, a.GetUserString("dia") or "", pts))
    return bars


def is_vertical(pts):
    zs = [p[2] for p in pts]
    return max(zs) - min(zs) > 600.0


def segments(bars, zmin, zmax, step=100.0, win=250.0):
    """높이에 따라 '그 높이 둘레(±win)에 있는 마크 집합'이 바뀌는 구간 [(z0, z1, 마크 집합)]."""
    segs = []
    z = zmin
    while z <= zmax + 1:
        s = set()
        for mk, dia, pts in bars:
            zs = [p[2] for p in pts]
            if is_vertical(pts):
                if min(zs) - 1 <= z <= max(zs) + 1:
                    s.add(mk)
            elif abs(sum(zs) / len(zs) - z) <= win:
                s.add(mk)
        s = frozenset(s)
        if segs and segs[-1][2] == s:
            segs[-1][1] = z
        else:
            segs.append([z, z, s])
        z += step
    return [tuple(x) for x in segs]


def pick_height(bars, z0, z1):
    zh = sorted(sum(p[2] for p in pts) / len(pts) for mk, dia, pts in bars
                if not is_vertical(pts) and z0 - 1 <= sum(p[2] for p in pts) / len(pts) <= z1 + 1)
    return zh[len(zh) // 2] if zh else (z0 + z1) / 2.0


def make_doc(sample, S, std, frame, title, nsheet):
    doc = ezdxf.readfile(str(sample))
    msp = doc.modelspace()
    msp.delete_all_entities()
    D.prepare_doc(doc, S, std)
    if frame:
        D.import_frame(doc, frame)
    E = D.a1_scale(S)
    sh = D.Sheet(msp, E)
    sh.dimstyle = "HS_%04d(E)" % round(E)
    ap_ = D.STD["치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)"]
    sh.off1 = (ap_["dimfxl"] + ap_["dimexo"]) * E
    sh.pitch = D.STD["치수 스타일"][STYLE["치수 스타일 틀"]]["dimdli"] * E
    blk = STYLE["도곽 블록 이름"]
    for k in range(nsheet):
        att = {kk: "" for kk in STYLE["도곽에 비울 속성"]}
        att.update(TD_DNAME_MAIN=title, SCALE=STYLE["도곽 배율 문구"].format(S=S))
        if nsheet > 1:
            att["TD_DWGNO"] = "(%d/%d)" % (k + 1, nsheet)
        ox = k * (STYLE["용지 크기(용지 mm)"][0] + STYLE["도곽 사이 간격(용지 mm)"]) * S
        ref = msp.add_blockref(blk, (ox, 0), dxfattribs={"layer": "도각", "xscale": S, "yscale": S, "zscale": S})
        ref.add_auto_attribs(att)
    return doc, msp, sh, E


def dia_num(s):
    return float("".join(ch for ch in s if ch.isdigit()) or 25)


def build(model, column, sample, out_prefix, std=None, frame=None, pier="", max_sec=8):
    bars = read_bars(model, column)
    if not bars:
        raise SystemExit("기둥 %s 철근을 모델에서 못 찾음" % column)
    allp = [p for _, _, pts in bars for p in pts]
    cx = sum(p[0] for p in allp) / len(allp)
    zmin = min(p[2] for p in allp)
    zmax = max(p[2] for p in allp)
    segs = segments(bars, zmin, zmax)
    while len(segs) > max_sec:                                   # 가장 짧은 구간을 이웃에 합쳐 구간 수를 줄인다
        i = min(range(len(segs)), key=lambda q: segs[q][1] - segs[q][0])
        j = i - 1 if i > 0 else i + 1
        a, b = sorted((i, j))
        segs[a:b + 1] = [(segs[a][0], segs[b][1], segs[a][2] | segs[b][2])]
    R_conc = 1500.0
    # ---------------- 정면도 (1:100, 높이가 한 장에 안 들어가면 위에서부터 여러 장으로 나눈다)
    S1 = 100
    A = STYLE["배치 가능 영역(용지 mm)"]
    avail = (A["y1"] - A["y0"] - 40) * S1                          # 한 장에 그릴 수 있는 높이(mm)
    nfront = max(1, int(math.ceil((zmax - zmin) / avail)))
    doc, msp, sh, E = make_doc(sample, S1, std, frame, "%s 기둥·말뚝 철근 정면도" % pier, nfront)
    pw = STYLE["용지 크기(용지 mm)"][0]
    gapw = STYLE["도곽 사이 간격(용지 mm)"]
    vx = sorted({round(pts[0][0] - cx, 0) for mk, dia, pts in bars if is_vertical(pts)})
    ring_all = sorted({round(sum(p_[2] for p_ in pts) / len(pts), 0) for mk, dia, pts in bars
                       if not is_vertical(pts) and len(pts) > 6 and math.dist(pts[0], pts[-1]) < 1.0})
    for k in range(nfront):
        zb_ = zmax - k * avail                                       # 위에서부터
        za_ = max(zmin, zb_ - avail)
        ox = k * (pw + gapw) * S1 + (A["x0"] + A["x1"]) / 2.0 * S1 - cx
        oz = (A["y0"] + 14) * S1 - za_
        T = lambda x, z, ox=ox, oz=oz: (x + ox, z + oz)
        xr = T(cx + R_conc, 0)[0]
        xl = T(cx - R_conc, 0)[0]
        sh.pline([T(cx - R_conc, za_), T(cx + R_conc, za_), T(cx + R_conc, zb_), T(cx - R_conc, zb_)], LAY["콘크리트"], close=True)
        _vd = [dia_num(dia_) for mk_, dia_, pts_ in bars if is_vertical(pts_)]
        sh.cur_dia = _vd[0] if _vd else None                          # 철근 직경별 색
        for xv in (vx[0], vx[-1]) if vx else ():                      # 주철근: 바깥 두 줄(굵기는 단면도에서)
            sh.line(T(cx + xv, za_), T(cx + xv, zb_), LAY["철근"])
        for mk, dia, pts in bars:
            if not is_vertical(pts):
                xs = [p[0] for p in pts]
                zz = sum(p[2] for p in pts) / len(pts)
                if za_ - 1 <= zz <= zb_ + 1 and max(xs) - min(xs) > 600.0:
                    sh.line(T(min(xs), zz), T(max(xs), zz), LAY["중심선"])
        if zb_ < zmax - 1:
            sh.text("(위에서 이어짐)", (xl, T(0, zb_)[1] + 3 * E), sh.th["일반"], align="MIDDLE_LEFT")
        if za_ > zmin + 1:
            sh.text("(아래로 이어짐)", (xl, T(0, za_)[1] - 3 * E), sh.th["일반"], align="MIDDLE_LEFT")
        for i, (z0, z1, s_) in enumerate(segs):
            if z1 < za_ or z0 > zb_:
                continue
            nm = chr(65 + i)
            zh = pick_height(bars, z0, z1)
            if za_ <= zh <= zb_:
                yc_ = T(0, zh)[1]                                    # 단면 끊기 표기: 가는 절단선 + 양 끝 굵은 선 + 보는 방향(아래) 화살표 + 단면 기호
                x0c_, x1c_ = xl - 8 * E, xr + 8 * E
                # 가운데 연결선은 그리지 않고 양 끝 기호만(사용자 2026-11-17)
                for xe_, sgn_ in ((x0c_, 1.0), (x1c_, -1.0)):
                    sh.m.add_line((xe_, yc_), (xe_ + sgn_ * 6 * E, yc_), dxfattribs={"layer": LAY["절단선"], "lineweight": 70})
                    sh.m.add_solid([(xe_, yc_ - 0.5 * E), (xe_ + sgn_ * 3.0 * E, yc_ - 0.5 * E), (xe_ + sgn_ * 1.5 * E, yc_ - 5.0 * E), (xe_ + sgn_ * 1.5 * E, yc_ - 5.0 * E)], dxfattribs={"layer": LAY["절단선"]})
                    sh.text(nm, (xe_ + sgn_ * 3.0 * E, yc_ + 3.5 * E), sh.th["일반"], layer=LAY["절단선"])
                sh.text("단면 %s-%s" % (nm, nm), (x1c_ + 2 * E, yc_), sh.th["일반"], align="MIDDLE_LEFT")
            a0, a1 = max(z0, za_), min(z1, zb_)
            sh.dim(T(cx + R_conc, a0), T(cx + R_conc, a1), (xr + 16 * E, T(0, a0)[1]), angle=90)
            sh.text("%s: %s" % (nm, ", ".join(sorted(s_, key=lambda t: (len(t), t)))), (xr + 34 * E, T(0, (a0 + a1) / 2.0)[1]), sh.th["일반"], align="MIDDLE_LEFT")
        sh.dim(T(cx - R_conc, za_), T(cx - R_conc, zb_), (xl - 14 * E, T(0, za_)[1]), angle=90)
        rz = [z_ for z_ in ring_all if za_ - 1 <= z_ <= zb_ + 1]
        runs = []
        for zr in rz:
            if runs and len(runs[-1]) > 1 and abs((zr - runs[-1][-1]) - (runs[-1][-1] - runs[-1][-2])) <= 2.0:
                runs[-1].append(zr)
            elif runs and len(runs[-1]) == 1:
                runs[-1].append(zr)
            else:
                runs.append([zr])
        for r_ in runs:                                              # 같은 간격이 이어지는 띠철근 구간마다 n@간격=합
            if len(r_) >= 3:
                gap = round((r_[-1] - r_[0]) / (len(r_) - 1))
                sh.dim(T(cx - R_conc, r_[0]), T(cx - R_conc, r_[-1]), (xl - 30 * E, T(0, r_[0])[1]), angle=90, text="%d@%s=%s" % (len(r_) - 1, "{:,}".format(gap), "{:,}".format(round(r_[-1] - r_[0]))))
        sh.text("EL %.3f" % (zb_ / 1000.0), (xl - 14 * E, T(0, zb_)[1] + 4 * E), sh.th["일반"], align="MIDDLE_LEFT")
        sh.text("EL %.3f" % (za_ / 1000.0), (xl - 14 * E, T(0, za_)[1] - 4 * E), sh.th["일반"], align="MIDDLE_LEFT")
        sh.text("정 면 도  (%s 기둥·말뚝 철근, %d/%d — 구성이 바뀌는 높이마다 단면 A~%s)" % (pier, k + 1, nfront, chr(65 + len(segs) - 1)), (k * (pw + gapw) * S1 + A["x0"] * S1 + 5 * E, A["y1"] * S1 - 8 * E), sh.th["제목"], align="MIDDLE_LEFT")
    out1 = out_prefix + "_정면도.dxf"
    D.save_slim(doc, out1)
    # ---------------- 평면 단면들 (1:30)
    S2 = 30
    per_sheet = 6
    nsh = (len(segs) + per_sheet - 1) // per_sheet
    doc2, msp2, sh2, E2 = make_doc(sample, S2, std, frame, "%s 기둥·말뚝 철근 단면" % pier, max(1, nsh))
    pw = STYLE["용지 크기(용지 mm)"][0]
    cols_ = 3
    for i, (z0, z1, s) in enumerate(segs):
        k, j = divmod(i, per_sheet)
        r_, c_ = divmod(j, cols_)
        cxp = (k * (pw + STYLE["도곽 사이 간격(용지 mm)"]) + A["x0"] + (A["x1"] - A["x0"]) * (c_ + 0.5) / cols_) * S2
        cyp = (A["y1"] - (A["y1"] - A["y0"]) * (r_ + 0.55) / 2.0) * S2
        zh = pick_height(bars, z0, z1)
        sh2.m.add_circle((cxp, cyp), R_conc, dxfattribs={"layer": LAY["콘크리트"]})
        P = lambda x, y: (cxp + (x - cx), cyp + y)
        marks_here = {}
        for mk, dia, pts in bars:
            zs = [p[2] for p in pts]
            if is_vertical(pts):
                if min(zs) - 1 <= zh <= max(zs) + 1:
                    q = pts[0]
                    sh2.m.add_circle(P(q[0], q[1]), dia_num(dia) / 2.0, dxfattribs=D.cattr(LAY["철근 단면"], dia_num(dia)))
                    marks_here.setdefault(mk, (dia, P(q[0], q[1])))
            elif abs(sum(zs) / len(zs) - zh) <= 120.0:
                D.draw_thick(sh2, [(q[0], q[1]) for q in pts], dia_num(dia), lambda q: P(q[0], q[1]), center=False)      # 직경 반영
                m_ = pts[len(pts) // 2]
                marks_here.setdefault(mk, (dia, P(m_[0], m_[1])))
        for n_, (mk, (dia, tgt)) in enumerate(sorted(marks_here.items())):
            try:
                sh2.balloon(tgt, mk, dia, below=(n_ % 2 == 1))
            except Exception:
                pass
        yb = cyp - R_conc - 3 * E2
        sh2.dim((cxp - R_conc, yb), (cxp + R_conc, yb), (cxp - R_conc, yb - sh2.off1), angle=0, text="Ø3,000")
        cnt_ = {}
        for mk, dia, pts in bars:
            zs = [p[2] for p in pts]
            if is_vertical(pts):
                if min(zs) - 1 <= zh <= max(zs) + 1:
                    cnt_[mk] = cnt_.get(mk, 0) + 1
            elif abs(sum(zs) / len(zs) - zh) <= 120.0:
                cnt_[mk] = cnt_.get(mk, 0) + 1
        sh2.text("단 면 %s-%s  (EL %.3f ~ %.3f)" % (chr(65 + i), chr(65 + i), z0 / 1000.0, z1 / 1000.0), (cxp - R_conc, cyp + R_conc + 8 * E2), sh2.th["제목"], align="MIDDLE_LEFT")
        sh2.text("  ".join("%s %dEA" % (m_, n_) for m_, n_ in sorted(cnt_.items(), key=lambda t: (len(t[0]), t[0]))), (cxp - R_conc, cyp - R_conc - 3 * E2 - sh2.off1 - 6 * E2), sh2.th["일반"], align="MIDDLE_LEFT")
    out2 = out_prefix + "_단면.dxf"
    D.save_slim(doc2, out2)
    return dict(정면도=out1, 단면=out2, 구간=[(round(a), round(b), sorted(c)) for a, b, c in segs])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("column")
    ap.add_argument("sample")
    ap.add_argument("out")
    ap.add_argument("--std")
    ap.add_argument("--frame")
    ap.add_argument("--pier", default="")
    a = ap.parse_args()
    print(json.dumps(build(a.model, a.column, a.sample, a.out, a.std, a.frame, a.pier), ensure_ascii=False, indent=1))
