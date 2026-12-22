# -*- coding: utf-8 -*-
"""모델 철근 한 가닥 → 철근 시공상세도 한 장(dxf). 순서: data/drawing_workflow.json (선 뽑기 → 한 장에 모으기 → 치수·문자 → 내보내기).
값(레이어·글자 높이·배치·도곽 속성)은 data/detail_drawing_style.json, 철근·콘크리트·표 치수는 모델(3dm)·재료표 dxf 에서 읽는다. 마크·교량 이름이 코드에 없다.
사용: python rebar_detail_drawing.py <모델.3dm> <마크> <샘플(도곽 포함).dxf> <재료표.dxf> <결과.dxf> [--scale 30] [--x 단면 위치 mm]
만드는 것: ① 코핑 정면도(철근 위치) ② 단면도(철근 위치·간격·피복 치수) ③ 철근 상세(꺾임 치수·각도) ④ 재료표 한 행(재료표 샘플 위치 그대로 복사)"""
import argparse
import json
import math
import sys
from pathlib import Path

import rebar_colors as RC
import rebar_icons as RI
import ezdxf
import rhino3dm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
STYLE = json.loads((HERE.parent / "data" / "detail_drawing_style.json").read_text(encoding="utf-8"))
LAY = STYLE["레이어"]
STD = json.loads((HERE.parent / "data" / STYLE["기준 파일 json"]).read_text(encoding="utf-8"))
UW = json.loads((HERE.parent / "data" / "rebar_unit_weight.json").read_text(encoding="utf-8"))["kg_per_m"]
FLIP_UP = False     # 호·직선 치수가 위로 가면 반대쪽(아래)으로 (사용자 2026-11-09 C7)
OPT = {"thick": False, "balloon": True}      # 옛 초안 재현용(굵은 선, 마킹 없음). 기본은 현재 형식


# ---------------------------------------------------------------- 모델 읽기
def _pt(p):
    return (p.X, p.Y, p.Z)


def read_model(model, mark):
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    cop, bars = None, []
    for o in m.Objects:
        a = o.Attributes
        L = lay.get(a.LayerIndex, "")
        if L.endswith("::코핑") and cop is None and type(o.Geometry).__name__ == "Brep":
            cop = o.Geometry
        if "중심선" in L and a.GetUserString("mark") == mark:
            bars.append((a.Name, o.Geometry, a.GetUserString("dia")))
    if cop is None or not bars:
        raise SystemExit("코핑 콘크리트 또는 %s 철근을 모델에서 못 찾음" % mark)
    return cop, sorted(bars, key=lambda b: b[0])


def coping_xz(cop):
    """코핑(Y 방향 압출) 입면 다각형: Y 가 가장 큰 쪽 꼭짓점을 순서대로(모델 꼭짓점 순서 = 둘레 순서)."""
    v = [_pt(x.Location) for x in cop.Vertices]
    ymax = max(p[1] for p in v)
    pts = [(p[0], p[2]) for p in v if abs(p[1] - ymax) < 1e-6]
    ymin = min(p[1] for p in v)
    # 꼭짓점 순서가 둘레 순서가 아닌 코핑(끝 호·계단이 있는 형상)은 윤곽이 꼬여 깨져 보인다 → ymax 평면의 모서리(Edge)를 이어 둘레 순서로 만든다(2026-11-16)
    try:
        segs = []
        for e in cop.Edges:
            a_, b_ = _pt(e.PointAtStart), _pt(e.PointAtEnd)
            if abs(a_[1] - ymax) < 1e-6 and abs(b_[1] - ymax) < 1e-6:
                segs.append(((round(a_[0], 3), round(a_[2], 3)), (round(b_[0], 3), round(b_[2], 3))))
        if len(segs) >= 3:
            adj = {}
            for a_, b_ in segs:
                adj.setdefault(a_, []).append(b_)
                adj.setdefault(b_, []).append(a_)
            start = min(adj, key=lambda q: (q[0], q[1]))
            chain, prev, cur = [start], None, start
            for _ in range(len(adj) + 1):
                nxt = [q for q in adj[cur] if q != prev and q not in chain[1:]]
                if not nxt:
                    break
                nx = nxt[0]
                if nx == start:
                    break
                chain.append(nx)
                prev, cur = cur, nx
            if len(chain) >= len(adj) - 1 and len(chain) >= 3:
                pts = chain
    except Exception:
        pass
    return pts, ymin, ymax


def top_bottom_at(poly, x):
    zs = []
    n = len(poly)
    for i in range(n):
        (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % n]
        if (x1 - x) * (x2 - x) < 0 or (abs(x1 - x) < 1e-9 and abs(x2 - x) >= 1e-9 and False):
            t = (x - x1) / (x2 - x1)
            zs.append(z1 + t * (z2 - z1))
        elif abs(x1 - x) < 1e-9 and abs(x2 - x) < 1e-9:
            zs += [z1, z2]
    if len(zs) < 2 or max(zs) - min(zs) < 1e-6:
        # 단면 위치가 코핑 윤곽의 꼭짓점·끝면과 정확히 겹치면 교차점이 하나도 안 잡혀 높이가 0 으로 나왔다(수직전단철근 단면 콘크리트가 선 하나로 그려짐, 2026-11-18).
        # 바로 안쪽(윤곽이 위·아래 두 높이를 갖는 가장 가까운 위치)에서 다시 구한다.
        for eps in (1.0, 5.0, 20.0, 100.0, 400.0):
            for sg in (1.0, -1.0):
                xx = x + sg * eps
                zz = []
                for i in range(n):
                    (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % n]
                    if (x1 - xx) * (x2 - xx) < 0:
                        zz.append(z1 + (xx - x1) / (x2 - x1) * (z2 - z1))
                if len(zz) >= 2 and max(zz) - min(zz) > 1e-6:
                    return min(zz), max(zz)
        zs = [z for (px, z) in poly if abs(px - x) < 1e-6] or [0, 0]
    return min(zs), max(zs)


def _is_arc(s):
    """호 구간인가 — ArcCurve 이거나, 모델에서 호를 NURBS 한 구간으로 담은 것(시작·끝 현에서 가운데 점이 벗어남)."""
    n = type(s).__name__
    if n == "ArcCurve":
        return True
    if n != "NurbsCurve":
        return False
    a, b = s.PointAtStart, s.PointAtEnd
    d = s.Domain
    m = s.PointAt((d.T0 + d.T1) / 2.0)
    ch = math.dist((a.X, a.Y, a.Z), (b.X, b.Y, b.Z))
    if ch < 1e-9:
        return False
    # 가운데 점에서 현까지 거리
    vx, vy, vz = b.X - a.X, b.Y - a.Y, b.Z - a.Z
    wx, wy, wz = m.X - a.X, m.Y - a.Y, m.Z - a.Z
    cx_, cy_, cz_ = vy * wz - vz * wy, vz * wx - vx * wz, vx * wy - vy * wx
    return math.sqrt(cx_ * cx_ + cy_ * cy_ + cz_ * cz_) / ch > 0.5


def chain_runs(chain):
    """치수 사슬 점(오름차순) → [(a, b, 글자)] — 같은 간격이 둘 이상 이어지면 단면도처럼 'n@간격=합' 한 줄로 묶는다(글자 None = 실제 길이)."""
    c = [chain[0]]
    for v in chain[1:]:
        if v - c[-1] > 1e-6:
            c.append(v)
    seg = [c[i + 1] - c[i] for i in range(len(c) - 1)]
    out, i = [], 0
    while i < len(seg):
        j = i
        while j + 1 < len(seg) and abs(seg[j + 1] - seg[i]) < 0.5:
            j += 1
        n_ = j - i + 1
        out.append((c[i], c[j + 1], ("%d@%s=%s" % (n_, "{:,}".format(round(seg[i])), "{:,}".format(round(c[j + 1] - c[i])))) if n_ > 1 else None))
        i = j + 1
    return out


def bar_profile(curve):
    """철근 중심선(PolyCurve)의 입면(x,z) 점열과 직선 구간(곧은 부분) 목록."""
    pts, lines = [], []
    for i in range(curve.SegmentCount):
        s = curve.SegmentCurve(i)
        nm = type(s).__name__
        if _is_arc(s):
            d = s.Domain
            seg = [s.PointAt(d.T0 + (d.T1 - d.T0) * k / 16.0) for k in range(17)]
            pts += [(p.X, p.Z) for p in seg]
        else:
            a, b = s.PointAtStart, s.PointAtEnd
            pts += [(a.X, a.Z), (b.X, b.Z)]
            lines.append(((a.X, a.Z), (b.X, b.Z)))
    out = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) + abs(out[-1][1] - p[1]) > 1e-6:
            out.append(p)
    return out, lines


def bar_segments(curve, ax=(0, 2)):
    """철근 중심선을 입면(x,z)의 직선·호 구간으로: 호는 시작·중간·끝 세 점으로 중심·반지름·시작/끝 각(도, 반시계 기준)·방향을 구한다(하나의 호로 그린다)."""
    out = []
    if type(curve).__name__ == "ArcCurve":                          # 호·원 하나(기둥 띠철근 등): 닫힌 원은 반원 둘로 나눠 같은 호 형식으로 만든다
        d = curve.Domain
        t0, t1 = d.T0, d.T1
        g = lambda P: ((P.X, P.Y, P.Z)[ax[0]], (P.X, P.Y, P.Z)[ax[1]])
        closed = curve.PointAtStart.DistanceTo(curve.PointAtEnd) < 1e-6
        spans = [(t0, (t0 + t1) / 2.0), ((t0 + t1) / 2.0, t1)] if closed else [(t0, t1)]
        for u0, u1 in spans:
            (x1, y1), (x2, y2), (x3, y3) = g(curve.PointAt(u0)), g(curve.PointAt((u0 + u1) / 2.0)), g(curve.PointAt(u1))
            dd = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
            if abs(dd) < 1e-6:
                raise SystemExit("이 철근의 호는 지정한 평면에 놓여 있지 않다")
            ux = ((x1 ** 2 + y1 ** 2) * (y2 - y3) + (x2 ** 2 + y2 ** 2) * (y3 - y1) + (x3 ** 2 + y3 ** 2) * (y1 - y2)) / dd
            uy = ((x1 ** 2 + y1 ** 2) * (x3 - x2) + (x2 ** 2 + y2 ** 2) * (x1 - x3) + (x3 ** 2 + y3 ** 2) * (x2 - x1)) / dd
            ang = lambda px, py: math.degrees(math.atan2(py - uy, px - ux))
            cross = (x2 - x1) * (y3 - y2) - (y2 - y1) * (x3 - x2)
            out.append(dict(type="arc", c=(ux, uy), r=math.hypot(x1 - ux, y1 - uy), p0=(x1, y1), p1=(x3, y3), a0=ang(x1, y1), a1=ang(x3, y3), ccw=cross > 0))
        return out
    if not hasattr(curve, "SegmentCount"):                          # 곧은 철근 하나(폴리라인 곡선)
        pl = [curve.Point(i) for i in range(curve.PointCount)]
        for a, b in zip(pl, pl[1:]):
            out.append(dict(type="line", p0=((a.X, a.Y, a.Z)[ax[0]], (a.X, a.Y, a.Z)[ax[1]]), p1=((b.X, b.Y, b.Z)[ax[0]], (b.X, b.Y, b.Z)[ax[1]])))
        return out
    for i in range(curve.SegmentCount):
        sg = curve.SegmentCurve(i)
        a, b = sg.PointAtStart, sg.PointAtEnd
        if _is_arc(sg):
            d = sg.Domain
            m = sg.PointAt((d.T0 + d.T1) / 2.0)
            g = lambda P: ((P.X, P.Y, P.Z)[ax[0]], (P.X, P.Y, P.Z)[ax[1]])
            (x1, y1), (x2, y2), (x3, y3) = g(a), g(m), g(b)
            dd = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
            if abs(dd) < 1e-6:
                if type(sg).__name__ == "ArcCurve":
                    raise SystemExit("이 철근의 호는 입면(XZ) 평면에 놓여 있지 않다(고리·스터럽·원형 철근 등) — 지금은 입면 평면에 놓인 철근(예: 코핑 주철근 C1·C2·C7)만 지원")
                out.append(dict(type="line", p0=((a.X, a.Y, a.Z)[ax[0]], (a.X, a.Y, a.Z)[ax[1]]), p1=((b.X, b.Y, b.Z)[ax[0]], (b.X, b.Y, b.Z)[ax[1]])))
                continue
            ux = ((x1 ** 2 + y1 ** 2) * (y2 - y3) + (x2 ** 2 + y2 ** 2) * (y3 - y1) + (x3 ** 2 + y3 ** 2) * (y1 - y2)) / dd
            uy = ((x1 ** 2 + y1 ** 2) * (x3 - x2) + (x2 ** 2 + y2 ** 2) * (x1 - x3) + (x3 ** 2 + y3 ** 2) * (x2 - x1)) / dd
            r = math.hypot(x1 - ux, y1 - uy)
            ang = lambda px, py: math.degrees(math.atan2(py - uy, px - ux))
            cross = (x2 - x1) * (y3 - y2) - (y2 - y1) * (x3 - x2)
            out.append(dict(type="arc", c=(ux, uy), r=r, p0=(x1, y1), p1=(x3, y3), a0=ang(x1, y1), a1=ang(x3, y3), ccw=cross > 0))
        else:
            out.append(dict(type="line", p0=((a.X, a.Y, a.Z)[ax[0]], (a.X, a.Y, a.Z)[ax[1]]), p1=((b.X, b.Y, b.Z)[ax[0]], (b.X, b.Y, b.Z)[ax[1]])))
    return out


def arc_sweep(sg):
    """호 구간의 중심각(도, 0~180)."""
    d = (sg["a1"] - sg["a0"]) % 360.0
    if not sg["ccw"]:
        d = 360.0 - d
    return d if d < 360 else 0.0


def z_at(prof, x):
    best = None
    for (x1, z1), (x2, z2) in zip(prof, prof[1:]):
        if (x1 - x) * (x2 - x) <= 0 and x1 != x2:
            best = z1 + (x - x1) / (x2 - x1) * (z2 - z1)
    return best


def line_x(l1, l2):
    (x1, y1), (x2, y2) = l1
    (x3, y3), (x4, y4) = l2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(d) < 1e-9:
        return None
    a = x1 * y2 - y1 * x2
    b = x3 * y4 - y3 * x4
    return ((a * (x3 - x4) - (x1 - x2) * b) / d, (a * (y3 - y4) - (y1 - y2) * b) / d)


def save_slim(doc, out):
    flush_all(doc)
    """저장 전에 도면에서 쓰지 않는 블록(기준 도면에서 딸려 온 큰 블록들)을 빼서 파일을 줄인다. 쓰는 블록 = 모델 공간·도곽의 INSERT 가 가리키는 것(재귀) + 익명(*)·치수 블록."""
    try:
        used = set()
        names = {b.name for b in doc.blocks}
        stack = []
        for lay in [doc.modelspace()]:
            for e in lay:
                if e.dxftype() == "INSERT":
                    stack.append(e.dxf.name)
                elif e.dxftype() == "DIMENSION":
                    g = e.dxf.get("geometry")
                    if g:
                        used.add(g)
        for ds in doc.dimstyles:                                   # 치수 스타일이 화살표로 쓰는 블록
            for key in ("dimblk", "dimblk1", "dimblk2", "dimldrblk"):
                v = ds.dxf.get(key)
                if v:
                    stack.append(v)
        for ln in doc.layouts:                                     # 배치(종이 공간)에 놓인 블록도
            if ln.name != "Model":
                for e in ln:
                    if e.dxftype() == "INSERT":
                        stack.append(e.dxf.name)
        while stack:
            n = stack.pop()
            if n in used or n not in names:
                continue
            used.add(n)
            for e in doc.blocks.get(n):
                if e.dxftype() == "INSERT":
                    stack.append(e.dxf.name)
        for b in list(doc.blocks):
            nm = b.name
            if nm.startswith("*") or nm in used or nm.lower() in ("*model_space", "*paper_space"):
                continue
            try:
                doc.blocks.delete_block(nm, safe=False)
            except Exception:
                pass
    except Exception:
        pass
    doc.saveas(str(out))


# ---------------------------------------------------------------- 철근 직경을 반영한 평면 그리기
def thick_outline(pts, dia):
    """꺾은선(중심선) → 철근 직경(dia)을 반영한 외곽 다각형 점(왼쪽 오프셋 + 오른쪽 오프셋 역순). 점이 둘 이상이어야 한다."""
    from ezdxf.math import Vec2, offset_vertices_2d
    v = [Vec2(q[0], q[1]) for q in pts]
    left = list(offset_vertices_2d(v, offset=dia / 2.0, closed=False))
    right = list(offset_vertices_2d(v, offset=-dia / 2.0, closed=False))
    return [(q.x, q.y) for q in left] + [(q.x, q.y) for q in reversed(right)]


def draw_thick(sh, pts, dia, tf, center=True, layer=None):
    """평면·단면에서 철근을 중심선이 아니라 직경이 반영된 폭으로 그린다(외곽선 + 얇은 중심선)."""
    pts = [q for i_, q in enumerate(pts) if i_ == 0 or math.dist(q[:2], pts[i_ - 1][:2]) > 1e-6]            # 같은 점이 이어지면 오프셋이 0 으로 나눠진다
    if len(pts) < 2:
        return
    sh.cur_dia = dia
    try:
        _draw_thick(sh, pts, dia, tf, center, layer)
    except Exception:
        for a_, b_ in zip(pts, pts[1:]):
            sh.line(tf(a_), tf(b_), LAY["중심선"])


def _ok_outline(poly, pts, dia):
    """오프셋 결과가 원래 꺾은선 둘레(지름 2배 이내)에 있는지 — 급한 되꺾임에서 엉뚱한 점이 나오면 거른다."""
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    lim = 2.0 * dia
    for x, y in poly:
        if x != x or y != y or x < min(xs) - lim or x > max(xs) + lim or y < min(ys) - lim or y > max(ys) + lim:
            return False
    return True


def _draw_thick(sh, pts, dia, tf, center, layer=None):
    lay = layer or LAY["철근"]
    if len(pts) > 3 and math.dist(pts[0][:2], pts[-1][:2]) < 1e-6:        # 닫힌 고리(띠철근 원 등): 바깥·안쪽 두 윤곽
        from ezdxf.math import Vec2, offset_vertices_2d
        v = [Vec2(q[0], q[1]) for q in pts[:-1]]
        for off in (dia / 2.0, -dia / 2.0):
            ring = [(q.x, q.y) for q in offset_vertices_2d(v, offset=off, closed=True)]
            if not _ok_outline(ring, pts, dia):
                raise ValueError("offset")
            sh.pline([tf(q) for q in ring], lay, close=True)
        return
    raw = thick_outline(pts, dia)
    if not _ok_outline(raw, pts, dia):
        raise ValueError("offset")
    poly = [tf(q) for q in raw]
    sh.pline(poly, lay, close=True)
    if center:
        for a_, b_ in zip(pts, pts[1:]):
            sh.line(tf(a_), tf(b_), LAY["중심선"])


# ---------------------------------------------------------------- 그리기 도구

_SHEETS = []                                                   # 저장 때 치수를 만들어야 하는 Sheet 들


def flush_all(doc):
    for sh_ in list(_SHEETS):
        try:
            if sh_.m.doc is doc:
                sh_.flush_dims()
                _SHEETS.remove(sh_)
        except Exception:
            pass


def cattr(layer, dia, **kw):
    """철근 레이어의 객체 속성 + 직경별 색(data/rebar_color_by_dia.json). 철근이 아닌 레이어는 색을 건드리지 않는다."""
    a = {"layer": layer}
    a.update(kw)
    if dia and layer in (LAY["철근"], LAY["철근 단면"], LAY["중심선"]):
        a["color"] = RC.aci_for_dia(dia)
    return a


class Sheet:
    def __init__(self, msp, scale):
        self.m, self.s = msp, scale
        base = 100.0                                               # 기준표 크기는 도곽 1:100 기준(치수 스타일 HS_0100 의 dimtxt 4 → 400)
        self.th = {k: float(STYLE["문자 크기 용도→기준표 숫자"][k]) / base * scale for k in STYLE["문자 크기 용도→기준표 숫자"]}
        self.dimstyle = None
        self.cur_dia = None                                        # 지금 그리는 철근 직경(색 선택용)
        self.mark_icons = {}                                       # 마크 → 철근 형상 칸 블록 이름 목록(번호 풍선 아래에 단다)

    def pline(self, pts, layer, close=False, width=0):
        e = self.m.add_lwpolyline(pts, dxfattribs=cattr(layer, self.cur_dia, const_width=width) if width else cattr(layer, self.cur_dia))
        e.closed = close
        return e

    def line(self, a, b, layer):
        return self.m.add_line(a, b, dxfattribs=cattr(layer, self.cur_dia))

    def fit_text(self, s, p, cell_w, h=None, layer=None, align="MIDDLE_CENTER"):
        """표 칸 안에 들어가게: 글자 폭 비율 0.85 로 쓰고, 보수적 글자 폭(높이의 0.9배/글자)이 칸 폭의 92 % 를 넘으면 글자 높이를 줄인다(CAD 글꼴이 달라도 칸 밖으로 안 나가게)."""
        h = h or self.th["일반"]
        h = min(h, 0.92 * cell_w / (0.9 * max(1, len(str(s)))))
        return self.text(s, p, h, layer=layer, align=align)

    def text(self, s, p, h=None, layer=None, align="MIDDLE_CENTER", rot=0):
        """글자. 왼쪽 맞춤은 TEXT, 가운데·오른쪽 맞춤은 MTEXT(맞춤점 지정) — CAD 에서 TEXT 가운데 맞춤이 왼쪽 시작으로 읽혀 표·캡션이 어긋났기 때문."""
        h = h or self.th["일반"]
        sty = "TB_TEXT(E)" if str(s).isascii() else "TB_TEXT"
        if "LEFT" in align:
            e = self.m.add_text(s, height=h, dxfattribs={"layer": layer or LAY["문자"], "rotation": rot, "style": sty})
            e.set_placement(p, align=ezdxf.enums.TextEntityAlignment[align])
            return e
        att = {"TOP_CENTER": 2, "MIDDLE_CENTER": 5, "BOTTOM_CENTER": 8, "TOP_RIGHT": 3, "MIDDLE_RIGHT": 6, "BOTTOM_RIGHT": 9}[align]
        return self.m.add_mtext(str(s), dxfattribs={"layer": layer or LAY["문자"], "char_height": h, "style": sty, "attachment_point": att, "insert": p, "rotation": rot})

    def dim(self, p1, p2, base, angle=0, text=None, loc=None):
        """선형 치수(저장 직전 flush_dims 에서 한꺼번에 만든다 — 같은 줄의 치수를 모두 알아야 '맨 끝' 을 판단할 수 있다).
        규칙(사용자 2026-11-17, 모든 시공상세도 공통): 글자는 치수선 가운데 중앙. 글자가 구간보다 길면 줄의 맨 끝(처음·마지막) 치수만 선을 연장해 바깥으로 빼고,
        줄 중간의 좁은 치수는 같은 자리에서 위·아래로 번갈아 띄운다. 값은 천 단위 쉼표(1,800)."""
        angle = angle % 180.0
        if angle > 90.0 + 1e-9:
            angle -= 180.0
        th = self.th["치수"]
        length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        label = text if text else "{:,}".format(round(length))
        need = len(label) * th * STYLE["치수 글자 폭 비율(글자 높이 대비)"]
        key = (round(angle, 1), round(base[1] if angle == 0 else base[0]) if angle in (0, 90) else id(base))
        if not hasattr(self, "_dims"):
            self._dims = []
            _SHEETS.append(self)
        self._dims.append(dict(p1=p1, p2=p2, base=base, angle=angle, label=label, need=need, loc=loc, length=length, key=key))

    def flush_dims(self):
        specs, self._dims = getattr(self, "_dims", []), []
        groups = {}
        for sp in specs:
            groups.setdefault(sp["key"], []).append(sp)
        for key, g in groups.items():
            ang = key[0]
            g.sort(key=lambda sp: min(sp["p1"][0], sp["p2"][0]) if ang == 0 else min(sp["p1"][1], sp["p2"][1]))
            for idx, sp in enumerate(g):
                self._emit_dim(sp, idx == 0, idx == len(g) - 1)

    def _emit_dim(self, sp, first, last):
        p1, p2, base, angle, label, need, loc = sp["p1"], sp["p2"], sp["base"], sp["angle"], sp["label"], sp["need"], sp["loc"]
        th = self.th["치수"]
        tw = len(label) * 0.62 * th
        ext = None
        sx = -1.0                                               # 세로 치수 글자는 선의 왼쪽(글자를 90° 돌렸을 때 '선 위쪽')에 둔다 — 가로 치수의 글자가 선 위쪽에 있는 것과 같은 쪽
        if loc is None and sp["length"] < need and angle in (0, 90):
            if first or last:                                   # 줄의 맨 끝: 선을 연장해 바깥으로(처음은 왼쪽/아래, 마지막은 오른쪽/위)
                if angle == 0:
                    xa, xb = min(p1[0], p2[0]), max(p1[0], p2[0])
                    if first:
                        loc = (xa - tw / 2 - 0.8 * th, base[1] + 0.85 * th)
                        ext = ((loc[0] - tw / 2 - 0.3 * th, base[1]), (xa, base[1]))
                    else:
                        loc = (xb + tw / 2 + 0.8 * th, base[1] + 0.85 * th)
                        ext = ((xb, base[1]), (loc[0] + tw / 2 + 0.3 * th, base[1]))
                else:
                    ya, yb = min(p1[1], p2[1]), max(p1[1], p2[1])
                    if first:
                        loc = (base[0] + sx * 0.85 * th, ya - tw / 2 - 0.8 * th)
                        ext = ((base[0], loc[1] - tw / 2 - 0.3 * th), (base[0], ya))
                    else:
                        loc = (base[0] + sx * 0.85 * th, yb + tw / 2 + 0.8 * th)
                        ext = ((base[0], yb), (base[0], loc[1] + tw / 2 + 0.3 * th))
            else:                                               # 줄 중간의 좁은 치수: 자기 구간 가운데에서 선 위쪽으로 한 단(1.3), 이웃 글자와 겹칠 때만 한 단 더(3.0)
                c = (p1[0] + p2[0]) / 2.0 if angle == 0 else (p1[1] + p2[1]) / 2.0
                if not hasattr(self, "_raised"):
                    self._raised = {}
                used = self._raised.setdefault(sp["key"], [])
                pref = 1.0 if angle == 0 else sx                    # 기본 쪽(가로: 위, 세로: 왼쪽)
                # 이웃 글자와 겹치면 먼저 치수선 반대쪽으로 넘기고(예외 규칙, 사용자 2026-11-17: 좁은 치수가 많이 겹칠 때만), 그래도 겹치면 단을 올린다
                choice = None
                for lvl in range(0, 4):
                    for side in (pref, -pref):
                        if not any(s_ == side and l_ == lvl and not (c + tw / 2 + 0.3 * th < a_ or c - tw / 2 - 0.3 * th > b_) for (s_, l_, a_, b_) in used):
                            choice = (side, lvl)
                            break
                    if choice:
                        break
                side, lvl = choice or (pref, 0)
                used.append((side, lvl, c - tw / 2, c + tw / 2))
                up = (1.3 + 1.7 * lvl) * th
                loc = (c, base[1] + side * up) if angle == 0 else (base[0] + side * up, c)
        d = self.m.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, dimstyle=self.dimstyle, text=label,
                                  location=loc, override={"dimdec": 0}, dxfattribs={"layer": LAY["치수"]})
        d.render()
        if ext is not None:
            self.line(ext[0], ext[1], LAY["치수"])

    def bar(self, pts, dia):
        """철근 표기: 중심선 한 가닥(중심선 레이어) + 두께를 나타내는 바깥 외곽선 두 줄(중심선에서 지름/2 간격), 양끝은 두 줄을 잇는 선으로 마감."""
        from ezdxf.math import offset_vertices_2d, Vec2
        if OPT["thick"]:
            self.pline(list(pts), LAY["철근"], width=dia)
            return
        v = [Vec2(p) for p in pts]
        self.pline([(p.x, p.y) for p in v], LAY["중심선"])
        sides = []
        for off in (dia / 2.0, -dia / 2.0):
            o = list(offset_vertices_2d(v, offset=off, closed=False))
            self.pline([(p.x, p.y) for p in o], LAY["철근"])
            sides.append(o)
        for k in (0, -1):
            self.line((sides[0][k].x, sides[0][k].y), (sides[1][k].x, sides[1][k].y), LAY["철근"])

    def bar_segs(self, segs, dia, tf):
        """철근 표기(호는 하나의 호): 중심선 + 지름/2 떨어진 바깥 외곽선 두 줄, 양끝은 선으로 마감. tf = 좌표 이동 함수."""
        lay_c, lay_r = LAY["중심선"], LAY["철근"]
        h = dia / 2.0
        self.cur_dia = dia
        def draw_arc(c, r, a0, a1, ccw, layer):
            c = tf(c)
            if r <= 0:
                return
            if ccw:
                self.m.add_arc(c, r, a0, a1, dxfattribs=cattr(layer, self.cur_dia))
            else:
                self.m.add_arc(c, r, a1, a0, dxfattribs=cattr(layer, self.cur_dia))
        ends = []
        for sg in segs:
            if sg["type"] == "line":
                (x0, y0), (x1, y1) = sg["p0"], sg["p1"]
                L = math.hypot(x1 - x0, y1 - y0)
                nx, ny = -(y1 - y0) / L, (x1 - x0) / L
                self.line(tf((x0, y0)), tf((x1, y1)), lay_c)
                for sgn in (1, -1):
                    self.line(tf((x0 + sgn * h * nx, y0 + sgn * h * ny)), tf((x1 + sgn * h * nx, y1 + sgn * h * ny)), lay_r)
                if not ends:
                    ends.append(((x0, y0), (nx, ny)))
                last = ((x1, y1), (nx, ny))
            else:
                draw_arc(sg["c"], sg["r"], sg["a0"], sg["a1"], sg["ccw"], lay_c)
                left_r = sg["r"] - h if sg["ccw"] else sg["r"] + h           # 진행 방향 왼쪽 외곽선의 반지름
                draw_arc(sg["c"], left_r, sg["a0"], sg["a1"], sg["ccw"], lay_r)
                draw_arc(sg["c"], 2 * sg["r"] - left_r, sg["a0"], sg["a1"], sg["ccw"], lay_r)
                if not ends:
                    ends.append((sg["p0"], None))
                last = (sg["p1"], None)
        for (pt, nn) in (ends[0], last):
            if nn:
                self.line(tf((pt[0] + h * nn[0], pt[1] + h * nn[1])), tf((pt[0] - h * nn[0], pt[1] - h * nn[1])), lay_r)

    def arc_dim(self, sg, tf, dia, flip=None, label=False):
        """호 길이 치수(분해된 형태, 양쪽 같은 방식). 호 접점에서 반지름 방향 연장선 = 이웃 직선 구간 치수의 연장선과 같은 선, 점 = 접점에서 바깥으로 기준 치수선 거리(15 용지 mm x E)(이웃 치수의 점과 같은 점),
        호는 그 두 점을 지나는 같은 중심의 호, 끝 표시는 옆 치수와 같은 점 블록, 글자는 호 바깥 위(접선 방향)에 숫자만. 호 길이 값 = 모델 호(중심선) 반지름 x 중심각."""
        ap_ = STD["치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)"]
        E = self.s
        th = self.th["치수"]
        lay = LAY["치수"]
        cx, cy = sg["c"]
        r = sg["r"]
        p0, p1 = sg["p0"], sg["p1"]
        phi = math.radians(arc_sweep(sg))
        if flip is None:                                                  # 기본: 호 바깥(위로 가는 쪽). 위로 가면 반대(안쪽)로 뒤집는다 = 위로 간 치수는 아래로
            flip = ((p0[1] - cy) + (p1[1] - cy)) > 0 and FLIP_UP
        sg_ = -1.0 if flip else 1.0
        off1 = sg_ * self.off1
        dots, ext = [], []
        for p in (p0, p1):                                               # 호 양끝(접점)에서 반지름 방향 = 이웃 직선 구간 치수의 연장선과 같은 선
            nx, ny = (p[0] - cx) / r, (p[1] - cy) / r
            dots.append((p[0] + nx * off1, p[1] + ny * off1))
            ext.append(((p[0] + nx * (off1 - sg_ * ap_["dimfxl"] * E), p[1] + ny * (off1 - sg_ * ap_["dimfxl"] * E)),
                        (p[0] + nx * (off1 + sg_ * ap_["dimexe"] * E), p[1] + ny * (off1 + sg_ * ap_["dimexe"] * E))))
        rd = r + off1
        ang = [math.degrees(math.atan2(d[1] - cy, d[0] - cx)) for d in dots]
        a0, a1 = (ang[0], ang[1]) if sg["ccw"] else (ang[1], ang[0])
        ln = r * phi
        self.m.add_arc(tf((cx, cy)), rd, a0, a1, dxfattribs={"layer": lay})
        for (e0, e1), d in zip(ext, dots):
            self.line(tf(e0), tf(e1), lay)
            self.m.add_blockref("CXXAA00-DOT", tf(d), dxfattribs={"layer": lay, "xscale": ap_["dimasz"] * E, "yscale": ap_["dimasz"] * E})
        mid_d = a0 + ((a1 - a0) % 360.0) / 2.0
        mid = math.radians(mid_d)
        tr = rd + sg_ * (ap_["dimgap"] * E + 0.5 * th)                  # 호길이 글자는 CAD 호 길이 치수처럼 치수 호의 바깥(위)쪽(사용자 2026-11-17 확정: 치수는 CAD 기본 방향 — 글자는 진행 방향 왼쪽/위)
        rot = (mid_d - 90.0) % 360.0
        if rot > 90 and rot <= 270:
            rot -= 180.0
        c = tf((cx, cy))
        self.m.add_mtext("{:,}".format(round(ln)), dxfattribs={"layer": lay, "color": 3, "char_height": th, "style": "TB_TEXT(E)", "attachment_point": 5,
                                                              "insert": (c[0] + tr * math.cos(mid), c[1] + tr * math.sin(mid)), "rotation": rot})
        self.arc_info = getattr(self, "arc_info", [])
        self.arc_info.append({"c": c, "rc": r, "mid": mid, "tr": tr, "sg": sg_, "rot": rot, "mpt": (sg["p0"][0] + sg["p1"][0]) / 2, "mz": (sg["p0"][1] + sg["p1"][1]) / 2, "tf": tf})
        if label and abs(math.degrees(phi) - 90.0) > 0.5:             # 모든 시공상세도 공통: 굽힘이 90°가 아닐 때만 화살표 지시선 + 각도(두 직선 다리 사이 안쪽 각)
            self.angle_leader(self.arc_info[-1], 180.0 - math.degrees(phi))
        return ln

    def angle_leader(self, ai, ang_deg):
        """각도 표기: 호길이 글자와 겹치지 않게 호를 따라 옆으로 비껴서, 화살표 지시선이 굽힘부 중심선을 가리키고 끝에 각도 글자(사용자 2026-11-17: 90°는 생략, 90°가 아니면 이 표기를 모든 상세에 일괄)."""
        th_ = self.th["치수"]
        sg_ = ai.get("sg", 1.0)
        rr = ai["tr"] + sg_ * 2.5 * th_
        ma = ai["mid"] + math.radians(24.0)
        cm, sm = math.cos(ma), math.sin(ma)
        self.m.add_mtext("%g°" % round(ang_deg, 1), dxfattribs={"layer": LAY["치수"], "color": 3, "char_height": th_, "style": "TB_TEXT(E)", "attachment_point": 5,
                                                              "insert": (ai["c"][0] + rr * cm, ai["c"][1] + rr * sm), "rotation": ai["rot"]})
        tip = (ai["c"][0] + ai["rc"] * cm, ai["c"][1] + ai["rc"] * sm)
        tail = (ai["c"][0] + (rr - sg_ * 0.9 * th_) * cm, ai["c"][1] + (rr - sg_ * 0.9 * th_) * sm)
        self.line(tail, tip, LAY["치수"])
        dxv, dyv = tip[0] - tail[0], tip[1] - tail[1]
        Lv = math.hypot(dxv, dyv) or 1.0
        ux_, uy_ = dxv / Lv, dyv / Lv
        ah, aw = 0.9 * th_, 0.25 * th_
        bx_, by_ = tip[0] - ux_ * ah, tip[1] - uy_ * ah
        self.m.add_solid([tip, (bx_ - uy_ * aw, by_ + ux_ * aw), (bx_ + uy_ * aw, by_ - ux_ * aw), (bx_ + uy_ * aw, by_ - ux_ * aw)], dxfattribs={"layer": LAY["치수"], "color": 3})

    def tick_leader(self, pts, mark, dia, below=False):
        """철근이 여러 가닥이면 모든 가닥을 한 줄 지시선으로 꿰고 가닥마다 사선(/) 표시를 한 뒤 마크 풍선을 단다(사용자 2026-11-17: 평면도·정면도 모두 가닥 전부 체크).
        pts = 가닥마다 지시선이 지나갈 점(용지 좌표, 세로로 늘어선 것)."""
        if len(pts) < 2:
            return self.balloon(pts[0], mark, dia, below=below)
        pts = sorted(pts, key=lambda q: q[1])
        lay_l = STYLE["철근 마킹(샘플 W2 형식)"]["지시선 레이어"]
        d_ = 0.9 * self.th["일반"] * 0.7071
        xs = sum(q[0] for q in pts) / len(pts)
        self.line((xs, pts[0][1]), (xs, pts[-1][1]), lay_l)
        for q in pts:
            self.m.add_line((xs - d_, q[1] - d_), (xs + d_, q[1] + d_), dxfattribs={"layer": lay_l, "lineweight": 50})
        self.balloon((xs, pts[-1][1] if not below else pts[0][1]), mark, dia, below=below)

    def _icons_under(self, mark, x, y):
        """번호 풍선의 직경 글자 아래에 철근 형상 칸(RebarDimDetail 라이브러리, 철근 형상에 맞는 블록)을 단다. 조각이 여럿이면 나란히."""
        names = [n for n in (self.mark_icons.get(mark) or []) if n]
        if not names:
            return
        try:
            doc = self.m.doc
            for lay_, col_ in (("99_가이드라인", 8), ("CS-RBAR-EREC", 6)):
                if lay_ not in doc.layers:
                    doc.layers.add(lay_, color=col_)
            k = 9.0 * self.s / 560.0                                 # 칸 폭 용지 약 9 mm
            for i, nm in enumerate(names):
                RI.import_block(doc, nm)
                self.m.add_blockref(nm, (x + i * 10.5 * self.s, y - 1.0 * self.s), dxfattribs={"layer": "99_가이드라인", "xscale": k, "yscale": k, "zscale": k})
        except Exception:
            pass

    def balloon(self, target, mark, dia, below=False, fan=None, ang=None, tick=True):
        """철근 마킹(샘플 W2 형식, 기준: 지시선 기본각도 60°). 마크 글자는 원의 중심에 두고(가운데 맞춤), 원에 안 들어가면 글자 높이를 줄인다."""
        if not OPT["balloon"]:
            return
        cfg = STYLE["철근 마킹(샘플 W2 형식)"]
        h = self.th["일반"]                                        # 기준 일반 글자 400 → 용지 4 mm
        r = max(cfg["원 반지름(용지 mm, 기준 상세 표시 R300÷100)"] * self.s, 0.92 * max(1, len(mark)) * h / (2 * 0.72))   # 기준 R300÷100 = 3 mm, 글자(기준 4 mm)가 지름의 72 % 안에 들어가도록 필요하면 키움
        hm = h
        lay = cfg["지시선 레이어"]
        ang = math.radians(STYLE["지시선 각도(도)"] if ang is None else ang)          # ang=0: 가로 지시선 끝에 풍선(체크 선의 끝에 바로 단다)
        L = 4.0 * r
        x0, y0 = target[0] + L * math.cos(ang), target[1] + (-1 if below else 1) * L * math.sin(ang)
        center = (x0 + r, y0 + r)
        self.m.add_circle(center, r, dxfattribs={"layer": lay})
        e = self.m.add_mtext(mark, dxfattribs={"layer": LAY["문자"], "char_height": hm, "style": "TB_TEXT(E)" if mark.isascii() else "TB_TEXT", "attachment_point": 5, "insert": center})
        tx0 = center[0] + r + 3.0 * self.s                         # 직경 글자 시작(기준 Lead line: 가로 300 mm, 세로 100 mm @1:100 → 용지 3·1 mm)
        x_end = tx0 + len(dia) * 0.7 * h + 1.0 * self.s            # 받침선은 원 아래에서 직경 글자(H29) 끝까지
        self.line((x0, y0), (x_end, y0), lay)
        self.text(dia, (tx0, y0 + 1.0 * self.s), h, layer=LAY["문자"], align="BOTTOM_LEFT")
        self._icons_under(mark, tx0, y0)
        self.line((x0, y0), target, lay)
        d_ = 0.9 * h * 0.7071                                      # 지시선 끝: 지시선에 수직인 45° 사선 표시(굵게)
        if tick and not fan:                                       # 단면도(부채꼴 지시선)에서는 끝 사선 표기를 넣지 않는다(사용자 2026-11-17)
            t = self.m.add_line((target[0] - d_, target[1] - d_), (target[0] + d_, target[1] + d_), dxfattribs={"layer": lay, "lineweight": 50})
        for tg in (fan or []):                                     # 단면: 같은 마크의 철근 여러 개(가운데 둘레 5개)를 한 풍선에서 부채꼴 지시선으로 가리킨다(사용자 2026-11-17)
            self.line((x0, y0), tg, lay)


def fan_pick(points, k=5):
    """단면의 같은 마크 철근 점들에서 가운데 둘레 k 개를 고른다 → (기준점, [나머지])."""
    pts = sorted(points, key=lambda q: q[0])
    c = len(pts) // 2
    lo = max(0, min(c - k // 2, len(pts) - k))
    sel = pts[lo:lo + k]
    base = pts[c]
    return base, [q for q in sel if q != base]


def paper(pos, s):
    return (pos[0] * s, pos[1] * s)


# ---------------------------------------------------------------- 재료표 한 행 복사
def table_row(dxf_path, mark):
    """재료표 dxf 에서 머리글 줄과 해당 마크 줄의 글자(위치 그대로)를 가져온다. 나란히 있는 다른 표의 글자는 마크 둘째 위치에서 자른다."""
    import table_generic as TG
    msp = ezdxf.readfile(str(dxf_path)).modelspace()
    T = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer in TG.TABLE_LAYERS:
            T.append((e.dxf.insert.y, e.dxf.insert.x, TG._text(e), getattr(e.dxf, "height", None) or getattr(e.dxf, "char_height", 3)))
    T.sort(key=lambda t: -t[0])
    rows, cur, cy = [], [], None
    for y, x, s, h in T:
        if cy is None or abs(y - cy) > 40:
            if cur:
                rows.append(cur)
            cur, cy = [(y, x, s, h)], y
        else:
            cur.append((y, x, s, h))
    if cur:
        rows.append(cur)
    hdr_i = row_i = None
    for i, r in enumerate(rows):
        toks = [s for _, _, s, _ in sorted(r, key=lambda t: t[1])]
        if hdr_i is None and any(t.replace(" ", "") in ("번호", "형식") for t in toks):
            hdr_i = i
        if toks and toks[0] == mark and TG._one_row(TG._segments(toks)[0], None)[1]:
            row_i = i
            break
    if row_i is None:
        raise SystemExit("재료표에서 %s 행을 못 찾음" % mark)
    rr = sorted(rows[row_i], key=lambda t: t[1])
    seg = TG._segments([s for _, _, s, _ in rr])[0]
    x_lo, x_hi = rr[0][1] - 120, rr[len(seg) - 1][1] + 120          # 마크 행이 차지하는 좌우 범위(나란히 있는 다른 표 글자는 제외)
    out = []
    for k in [hdr_i, hdr_i + 1, row_i]:
        if k is None or k >= len(rows):
            continue
        out.append([t for t in sorted(rows[k], key=lambda t: t[1]) if x_lo <= t[1] <= x_hi])
    return out


# ---------------------------------------------------------------- 쪽 배치(넘치면 다음 장)
def plan_layout(sizes, order=None):
    """sizes = {뷰 이름: (왼쪽, 오른쪽, 위, 아래)} 기준점에서 각 방향 용지 mm. 배치 가능 영역에 위에서 아래로 줄을 채우고, 안 들어가면 다음 줄, 줄도 안 들어가면 다음 장.
    반환: ({뷰: (장 번호 0부터, 기준점 x, 기준점 y)}, 장 수) — 좌표는 그 장 도곽 왼쪽 아래 기준 용지 mm."""
    A = STYLE["배치 가능 영역(용지 mm)"]
    gap = STYLE["뷰 사이 간격(용지 mm)"]
    out, sheet, x, ytop, rowh = {}, 0, A["x0"], A["y1"], 0.0
    for name in (order or STYLE["뷰 순서(안 들어가면 다음 장)"]):
        if name not in sizes:
            continue
        l, r, up, dn = sizes[name]
        w, h = l + r, up + dn
        if w > A["x1"] - A["x0"] or h > A["y1"] - A["y0"]:
            raise SystemExit("뷰 %s 가 한 장보다 커서 배치할 수 없음(%.0f x %.0f 용지 mm)" % (name, w, h))
        if x + w > A["x1"]:                                   # 줄 바꿈
            x, ytop, rowh = A["x0"], ytop - rowh - gap, 0.0
        if ytop - h < A["y0"]:                                # 장 바꿈
            sheet, x, ytop, rowh = sheet + 1, A["x0"], A["y1"], 0.0
        out[name] = (sheet, x + l, ytop - up)
        x += w + gap
        rowh = max(rowh, h)
    return out, sheet + 1


# ---------------------------------------------------------------- 기준 적용
def a1_scale(S):
    """도곽 배율 S 를 A1 환산 배율로. 기준(시공상세도 작성기준)의 글자 400·치수 값은 A1 도곽 1:100 기준이므로, 같은 내용이 A3 에서는 배율이 2배 크다
    (A3 1:50 = A1 1:25, 사용자 2026-11-06). 환산 = S / (A1 폭 841 ÷ 도곽 폭)."""
    k = round(841.0 / STYLE["용지 크기(용지 mm)"][0])
    return S / float(k)


def import_frame(doc, frame_dxf):
    """새 도곽 파일(블록 한 개)의 블록을 가져온다. 같은 이름 블록이 이미 있으면 새 것으로 바꾼다."""
    from ezdxf.addons.importer import Importer
    src = ezdxf.readfile(str(frame_dxf))
    nm = STYLE["도곽 블록 이름"]
    if nm in doc.blocks:
        doc.blocks.delete_block(nm, safe=False)
    imp = Importer(src, doc)
    imp.import_block(nm)
    imp.finalize()


def prepare_doc(doc, S, std_dxf):
    S = a1_scale(S)            # 이 함수의 S 는 A1 환산 배율(E)
    """시공상세도 작성기준 적용: 선종류·블록을 기준 도면에서 가져오고, 치수 스타일(틀 HS_0100(E), dimscale = 도곽 배율)을 만들고, 레이어 색·LTSCALE(도곽 배율의 10배)을 맞춘다."""
    if std_dxf:
        from ezdxf.addons.importer import Importer
        src = ezdxf.readfile(str(std_dxf))
        imp = Importer(src, doc)
        for nm in STYLE["기준에서 가져올 선종류"]:
            if nm in src.linetypes and nm not in doc.linetypes:
                imp.import_table("linetypes", [nm])
        for nm in STYLE["기준에서 가져올 블록"]:
            if nm in src.blocks and nm not in doc.blocks:
                imp.import_block(nm)
        imp.finalize()
    name = "HS_%04d(E)" % S
    tmpl = STD["치수 스타일"][STYLE["치수 스타일 틀"]]
    if name not in doc.dimstyles:
        ds = doc.dimstyles.new(name)
    else:
        ds = doc.dimstyles.get(name)
    for k, v in tmpl.items():
        if v is not None:
            ds.dxf.set(k, v)
    for k, v in STD.get("치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)", {}).items():
        ds.dxf.set(k, v)                                   # 기준 도면의 치수가 실제로 쓰는 값: 연장선 띄움 5, 고정 길이 10 …
    ds.dxf.dimfxlon = 1                                    # 연장선(다리발) 길이 고정
    ds.dxf.dimscale = S
    for nm, v in STD["레이어"].items():
        if nm in doc.layers:
            doc.layers.get(nm).dxf.color = v["색"]
        elif nm in set(STYLE["레이어"].values()):
            doc.layers.add(nm, color=v["색"], linetype=v["선종류"] if v["선종류"] in doc.linetypes else "Continuous")
    dflt = STYLE.get("레이어 기본 색(템플릿·기준에 없는 레이어)", {})
    for nm in STYLE["레이어"].values():                      # 템플릿·기준에 없는 레이어는 만들어 둔다(없으면 색이 흰색으로 나옴)
        if nm not in doc.layers:
            doc.layers.add(nm, color=dflt.get(nm, 7), linetype="Continuous")
    u = STYLE["단위"]
    doc.header["$INSUNITS"] = u["INSUNITS"]                  # 도면 단위 mm
    doc.header["$MEASUREMENT"] = u["MEASUREMENT"]            # 미터법
    doc.header["$LUPREC"] = u["LUPREC"]
    doc.header["$LTSCALE"] = 10.0 * S               # 기준: LTscale 은 도곽 Scale 의 10배 (1:100 → 1000)
    doc.header["$DIMSCALE"] = 1.0


def draw_table(sh, table, mark, dia_s, P, E, S, extra=None):
    # 4) 재료표: 시공상세도 작성기준의 철근 재료표 형식(Mark·Dia·Length·NO.·Total·KG/M·Total(ton)·Remark, Sub Total 줄, 할증). 마크가 여럿이면 마크마다 한 줄 + Sub Total
    import table_generic as TG
    allrows = TG.read_rows(table)
    items = [(mark, dia_s)] + list(extra or [])
    recs = []
    for mk_, ds_ in items:
        row = next((r for r in allrows if r["mark"] == mk_), None)
        if row is None:
            raise SystemExit("재료표에서 %s 행을 못 찾음" % mk_)
        n_, L_ = row["n"], row["L_mm"]
        tot_ = round(L_ * n_ / 1000.0, 3)
        kgm_ = UW[str(int("".join(c for c in ds_ if c.isdigit())))]
        recs.append(dict(mark=mk_, dia=ds_, n=n_, L=L_, tot=tot_, kgm=kgm_, ton=round(tot_ * kgm_ / 1000.0, 3)))
    add = STYLE["재료표 할증"]
    tot = round(sum(r["tot"] for r in recs), 3)
    ton = round(sum(r["ton"] for r in recs), 3)
    ton_add = round(ton * (1 + add["비율"]), 3)
    kgm = recs[0]["kgm"] if len(set(r["kgm"] for r in recs)) == 1 else None
    try:
        import j_rule
        fy = j_rule.read_marks_grade(table).get(mark)
    except Exception:
        fy = None
    G = STD["재료표 격자(용지 mm = 1:100 모델 mm / 100)"]          # 기준 재료표: 열 너비·머리글 높이·행 높이(용지 mm)
    cw = [w * E for w in G["열 너비"]]
    hh, rh = G["머리글 높이"] * E, G["행 높이"] * E
    th = sh.th["일반"]
    tx, ty = P["재료표"][0] * S, P["재료표"][1] * S           # 표 왼쪽 위
    xs_ = [tx]
    for w in cw:
        xs_.append(xs_[-1] + w)
    ys_ = [ty, ty - hh] + [ty - hh - (k + 1) * rh for k in range(len(recs) + 1)]       # 위, 머리글 아래, 자료 줄들 아래, Sub Total 줄 아래
    cx_ = lambda i: (xs_[i] + xs_[i + 1]) / 2
    names = ["Mark", "Dia", "Length", "NO.", "Total", "KG/M", "Total", "Remark"]
    units = ["", "(mm)", "(mm)", "(EA)", "(m)", "", "(ton)", ""]
    sh.text("철 근 재 료 표", (xs_[0], ty + 2.2 * th * 2), sh.th["제목"], layer=LAY["표 글자"], align="MIDDLE_LEFT")
    if fy:
        sh.text("( SD%d )" % round(fy), (xs_[0], ty + 1.0 * th), th, layer=LAY["표 글자"], align="MIDDLE_LEFT")
    for i, (nm, u) in enumerate(zip(names, units)):
        sh.fit_text(nm, (cx_(i), ty - hh * 0.30), cw[i], th, layer=LAY["표 글자"])
        if u:
            sh.fit_text(u, (cx_(i), ty - hh * 0.72), cw[i], th, layer=LAY["표 글자"])
    for k, r in enumerate(recs):
        data = [r["mark"], r["dia"], "{:,}".format(r["L"]), str(r["n"]), "%.3f" % r["tot"], "", "", add["문구"] if k == 0 else ""]
        for i, v in enumerate(data):
            if v:
                sh.fit_text(v, (cx_(i), (ys_[1 + k] + ys_[2 + k]) / 2), cw[i], th, layer=LAY["표 글자"])
    sub = {1: "Sub Total", 4: "%.3f" % tot, 6: "%.3f" % ton, 7: "%.3f" % ton_add}
    if kgm is not None:
        sub[5] = "%.3f" % kgm
    yl = (ys_[-2] + ys_[-1]) / 2
    for i, v in sub.items():
        sh.fit_text(v, (cx_(i) if i != 1 else (xs_[1] + xs_[3]) / 2, yl), cw[i] if i != 1 else cw[1] + cw[2], th, layer=LAY["표 글자"])
    for yy in ys_:
        sh.line((xs_[0], yy), (xs_[-1], yy), LAY["표 선"])
    for i_, xx in enumerate(xs_):
        sh.line((xx, ys_[0]), (xx, ys_[-2] if i_ == 2 else ys_[-1]), LAY["표 선"])      # Sub Total 칸은 Dia~Length 두 칸에 걸쳐 쓰므로 그 사이 세로선은 마지막 줄에서 뺀다


# ---------------------------------------------------------------- 메인
def build(model, mark, sample, table, out, scale, xsec, std_dxf=None, frame_dxf=None):
    S = scale
    marks_all = [m_.strip() for m_ in mark.split("+") if m_.strip()]           # 'C2+C3' → 한 장에 두 마크를 같이 그린다(2026-11-16)
    mark = marks_all[0]
    mark_label = "·".join(marks_all)
    extras = []
    for m_ in marks_all[1:]:
        cop_, bars_ = read_model(model, m_)
        dia_x = float("".join(c for c in bars_[0][2] if c.isdigit()) or 0)
        extras.append((m_, bars_, bars_[0][2], dia_x, bar_profile(bars_[0][1]), bar_segments(bars_[0][1])))
    cop, bars = read_model(model, mark)
    poly, ylo, yhi = coping_xz(cop)
    name0, curve0, dia_s = bars[0]
    dia = float("".join(c for c in dia_s if c.isdigit()) or 0)
    prof, straight = bar_profile(curve0)
    segs = bar_segments(curve0)
    _icon_segs = {None: segs}
    ys = sorted(round(b[1].GetBoundingBox().Min.Y, 3) for b in bars)

    doc = ezdxf.readfile(str(sample))
    msp = doc.modelspace()
    msp.delete_all_entities()
    prepare_doc(doc, S, std_dxf)
    if frame_dxf:
        import_frame(doc, frame_dxf)
    E = a1_scale(S)                                           # A1 환산 배율(글자·치수·간격 크기용). 도곽 삽입 배율·위치 좌표는 S 그대로
    sh = Sheet(msp, E)
    sh.cur_dia = dia
    try:                                                       # 철근 형상 칸: 굽힘 순서로 라이브러리 형상 선택
        sh.mark_icons[mark] = [RI.pick(RI.from_bar_segments(segs))]
        for (m_, b_, d_, dx_, pr_, sg_) in extras:
            sh.mark_icons[m_] = [RI.pick(RI.from_bar_segments(sg_))]
    except Exception:
        pass
    sh.dimstyle = "HS_%04d(E)" % round(E)
    ap_ = STD["치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)"]
    sh.off1 = (ap_["dimfxl"] + ap_["dimexo"]) * E                          # 치수선이 물체에서 떨어진 거리 = 다리발(고정 연장선) 길이 + 띄움 (기준 5 + 10 = 15 용지 mm)
    sh.pitch = STD["치수 스타일"][STYLE["치수 스타일 틀"]]["dimdli"] * E     # 치수선 줄 간격(기준 10 용지 mm)
    # 쪽 배치: 뷰 크기(용지 mm)를 먼저 계산해 한 장에 넣고, 안 들어가면 다음 장으로 넘긴다
    xs0 = [p[0] for p in poly]; zs0 = [p[1] for p in poly]
    Wc, Hc = (max(xs0) - min(xs0)) / S, (max(zs0) - min(zs0)) / S
    zb0, zt0 = top_bottom_at(poly, xsec if xsec is not None else 0.0)
    Hr = (zt0 - zb0) / S
    ylo_, yhi_ = coping_xz(cop)[1:]
    Wr = (yhi_ - ylo_) / S
    Wb = (max(p[0] for p in prof) - min(p[0] for p in prof)) / S
    Hb = (max(p[1] for p in prof) - min(p[1] for p in prof)) / S
    u = E / S                                                 # A1 환산 용지 mm → 이 도곽 용지 mm 비율(A3: 0.5)
    off1p, tit = sh.off1 / S, 14.0 * u
    G = STD["재료표 격자(용지 mm = 1:100 모델 mm / 100)"]
    Wt = G["전체 너비"]
    plan_h = Wr
    sizes = {"정면도": (Wc / 2, Wc / 2, Hc / 2 + off1p + tit + 24 * u, Hc / 2 + 10 * u),
             "평면도": (Wc / 2 + off1p + 14 * u, Wc / 2 + 6 * u, plan_h / 2 + off1p + tit + 2 * (sh.pitch / S) + 8 * u, plan_h / 2 + off1p + 4 * u),
             "단면도": (Wr / 2 + 6 * u, Wr / 2 + off1p + 12 * u, Hr / 2 + off1p + 10 * u + tit + 4 * u, Hr / 2 + 10 * u),
             "철근 상세": (Wb / 2 + off1p + 8 * u, Wb / 2 + off1p + 8 * u, Hb / 2 + off1p + tit + 4 * u, Hb / 2 + (12 + (14 if FLIP_UP else 0)) * u),
             "재료표": (0.0, Wt * u, 22.0 * u, (G["머리글 높이"] + 2 * G["행 높이"] + 2) * u)}
    plan, nsheet = plan_layout(sizes)
    P = {k: [v[1] + v[0] * (STYLE["용지 크기(용지 mm)"][0] + STYLE["도곽 사이 간격(용지 mm)"]), v[2]] for k, v in plan.items()}
    sheet_of = {k: v[0] for k, v in plan.items()}
    blk = STYLE["도곽 블록 이름"]
    for k_ in range(nsheet):
        att = {kk: "" for kk in STYLE["도곽에 비울 속성"]}
        att.update(TD_DNAME_MAIN=STYLE["제목 문구"].format(mark=mark_label), SCALE=STYLE["도곽 배율 문구"].format(S=S))
        if nsheet > 1:
            att["TD_DWGNO"] = "(%d/%d)" % (k_ + 1, nsheet)
        ox_ = k_ * (STYLE["용지 크기(용지 mm)"][0] + STYLE["도곽 사이 간격(용지 mm)"]) * S
        ref = msp.add_blockref(blk, (ox_, 0), dxfattribs={"layer": "도각", "xscale": S, "yscale": S, "zscale": S})
        ref.add_auto_attribs(att)

    # 1) 정면도(입면): 코핑 둘레 + 철근
    xs = [p[0] for p in poly]; zs = [p[1] for p in poly]
    cx, cz = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
    ox, oz = P["정면도"][0] * S - cx, P["정면도"][1] * S - cz
    T = lambda p: (p[0] + ox, p[1] + oz)
    sh.pline([T(p) for p in poly], LAY["콘크리트"], close=True)
    sh.bar_segs(segs, dia, T)
    for (m_, bars_, dia_s_, dia_x, (prof_, st_), segs_) in extras:
        sh.bar_segs(segs_, dia_x, T)
    sh.text("%s (%s)" % (mark, dia_s), T((prof[len(prof) // 2][0], prof[len(prof) // 2][1])), sh.th["일반"], align="BOTTOM_CENTER") if False else None
    if xsec is not None:
        xc = xsec
    elif z_at(prof, 0.0) is not None:
        xc = 0.0                                                 # 기본 단면 위치 = 코핑 중심(x=0) — 철근이 지나면
    else:                                                        # 지나지 않으면 철근 x 범위의 가운데(도면마다 철근 위치가 다름 — 위치를 코드에 박지 않음)
        _px = [p[0] for p in prof]
        xc = round((min(_px) + max(_px)) / 2.0, 1)
    zb, zt = top_bottom_at(poly, xc)
    # 철근 위치 치수(정면도): 철근 최상단 높이, 철근 양끝 높이
    zbar = z_at(prof, xc)
    if zbar is None:
        raise SystemExit("이 철근은 단면 위치(x=%g)를 지나지 않는다 — 단면 위치(--x)를 철근이 지나는 곳으로 지정해야 한다" % xc)
    px_ = [p[0] for p in prof]
    sh.balloon(T((xc + 6 * E, zbar)), mark, dia_s, below=True)
    for (m_, bars_, dia_s_, dia_x, (prof_, st_), segs_) in extras:
        zx_ = z_at(prof_, xc)
        if zx_ is None:                                          # 이 마크가 단면 위치를 안 지나면 철근 중간 점에 풍선
            mid_ = prof_[len(prof_) // 2]
            sh.balloon(T((mid_[0], mid_[1])), m_, dia_s_, below=False)
        else:
            sh.balloon(T((xc - 6 * E, zx_)), m_, dia_s_, below=False)
    # 피복·높이 치수
    top_here = T((xc, zt)); bar_here = T((xc, zbar))
    sh.dim((top_here[0], top_here[1]), (bar_here[0], bar_here[1]), (top_here[0] + sh.off1, top_here[1]), angle=90)
    # 철근 전체 길이(입면): 철근 위쪽 모서리 높이에서 양끝, 치수선은 코핑 위쪽에서 기준 거리만큼
    px = [p[0] for p in prof]
    zbar_top = max(p[1] for p in prof)
    a, b = T((min(px), zbar_top)), T((max(px), zbar_top))
    ztop_all = T((0, max(zs)))[1]
    sh.dim(a, b, (a[0], max(ztop_all, a[1]) + sh.off1), angle=0, loc=(a[0] + 0.3 * (b[0] - a[0]), max(ztop_all, a[1]) + sh.off1 + 1.3 * sh.th["치수"]))
    # 단면 절단 표시(기준 블록): 절단선 + 위쪽 끝 ARW1(원 안 단면 이름, 아래 도면 번호, 보는 방향 왼쪽) + 아래쪽 끝 ARW4
    x_cut = T((xc, 0))[0]
    y_mark = max(ztop_all, a[1]) + sh.off1 + 2.0 * E
    y_bot = T((0, min(zs)))[1] - 4.0 * E
    # 단면 표시의 가운데 연결선은 그리지 않는다 — 양 끝 기호만(사용자 2026-11-17, 모든 시공상세도 공통)
    k_ = E / 100.0                                             # 기준 블록은 A1 1:100 크기
    r1 = msp.add_blockref("CZSECMU-ARW1", (x_cut, y_mark), dxfattribs={"layer": LAY["절단선"], "xscale": -k_, "yscale": k_, "zscale": k_})
    r1.add_auto_attribs({"BLSECM": "A", "BLSECS": "-"})
    r4 = msp.add_blockref("CZSECMU-ARW4", (x_cut, y_bot), dxfattribs={"layer": LAY["절단선"], "xscale": k_, "yscale": k_, "zscale": k_, "rotation": 90})
    r4.add_auto_attribs({"SMKH": "A", "SMKV": ""})
    sh.text("정 면 도  (%s 철근 위치)" % mark_label, (min(xs) + ox, max(ztop_all, a[1]) + sh.off1 + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")

    # 2) 단면도(Y–Z): 코핑 단면 사각형 + 철근 단면 원
    sx, sz = P["단면도"][0] * S, P["단면도"][1] * S
    cy_mid = (ylo + yhi) / 2
    q = lambda y, z: (sx + (y - cy_mid), sz + (z - (zb + zt) / 2))
    rect = [q(ylo, zb), q(yhi, zb), q(yhi, zt), q(ylo, zt)]
    sh.pline(rect, LAY["콘크리트"], close=True)
    for y in ys:
        c = q(y, zbar)
        sh.m.add_circle(c, dia / 2.0, dxfattribs=cattr(LAY["철근 단면"], dia))
        h = sh.m.add_hatch(color=7, dxfattribs={"layer": LAY["철근 단면"]})
        h.paths.add_polyline_path([(c[0] - dia / 2, c[1]), (c[0] + dia / 2, c[1])], is_closed=False) if False else None
    for (m_, bars_, dia_s_, dia_x, (prof_, st_), segs_) in extras:
        zx_ = z_at(prof_, xc)
        if zx_ is None:
            continue
        for y_ in sorted(round(b_[1].GetBoundingBox().Min.Y, 3) for b_ in bars_):
            sh.m.add_circle(q(y_, zx_), dia_x / 2.0, dxfattribs=cattr(LAY["철근 단면"], dia_x))
        b0_, f0_ = fan_pick([q(y_, zx_) for y_ in sorted(round(b_[1].GetBoundingBox().Min.Y, 3) for b_ in bars_)])
        sh.balloon(b0_, m_, dia_s_, below=True, fan=f0_)
    # 치수: 면~첫 철근, 철근 간격(같은 간격이면 묶음), 끝 철근~면, 높이 피복
    base_y = rect[2][1] + sh.off1
    sh.dim(q(ylo, zt), q(ys[0], zt), (q(ylo, zt)[0], base_y), angle=0)
    pts_y = [ylo] + ys + [yhi]
    gaps = [round(b - a, 1) for a, b in zip(ys, ys[1:])]
    i = 0
    while i < len(gaps):                      # 같은 간격이 이어지면 n@간격=합 으로 묶는다
        j = i
        while j + 1 < len(gaps) and abs(gaps[j + 1] - gaps[i]) < 0.5:
            j += 1
        n_ = j - i + 1
        y_a, y_b = ys[i], ys[j + 1]
        sh.dim(q(y_a, zt), q(y_b, zt), (q(y_a, zt)[0], base_y), angle=0, text=("%d@%s=%s" % (n_, "{:,}".format(round(gaps[i])), "{:,}".format(round(y_b - y_a)))) if n_ > 1 else None)
        i = j + 1
    sh.dim(q(ys[-1], zt), q(yhi, zt), (q(ys[-1], zt)[0], base_y), angle=0)
    sh.dim(q(ylo, zt), q(yhi, zt), (q(ylo, zt)[0], base_y + sh.pitch), angle=0)
    sh.text("단 면 도 (A-A)", (sx - (yhi - ylo) / 2, base_y + sh.pitch + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
    pr = q(yhi, zt), q(yhi, zbar)
    sh.dim(pr[0], pr[1], (pr[0][0] + sh.off1, pr[0][1]), angle=90)
    pb = q(yhi, zbar), q(yhi, zb)
    sh.dim(pb[0], pb[1], (pb[0][0] + sh.off1, pb[0][1]), angle=90)
    xtot = q(yhi, zt)[0] + sh.off1 + sh.pitch
    sh.dim(q(yhi, zb), q(yhi, zt), (xtot, q(yhi, zb)[1]), angle=90)           # 전체 높이(둘째 줄), 글자는 바깥쪽

    mid_s, fan_s = fan_pick([q(y_, zbar) for y_ in ys])
    sh.balloon(mid_s, mark, dia_s, below=False, fan=fan_s)

    # 2-2) 평면도(X-Y): 코핑 평면 윤곽 + 이 마크의 철근 전부(평면에 투영) + 마크 풍선 + 치수(철근 길이·끝 간격·폭 방향 간격) — 사용자 2026-11-16
    def _plan_pts(curve):
        pts_ = []

        def one_(c):
            if hasattr(c, "SegmentCount") and c.SegmentCount > 0:
                for i_ in range(c.SegmentCount):
                    one_(c.SegmentCurve(i_))
                return
            if type(c).__name__ == "PolylineCurve":
                for i_ in range(c.PointCount):
                    q_ = c.Point(i_)
                    pts_.append((q_.X, q_.Y))
            elif type(c).__name__ == "LineCurve":
                pts_.append((c.PointAtStart.X, c.PointAtStart.Y))
                pts_.append((c.PointAtEnd.X, c.PointAtEnd.Y))
            else:
                d_ = c.Domain
                for k_ in range(13):
                    q_ = c.PointAt(d_.T0 + (d_.T1 - d_.T0) * k_ / 12.0)
                    pts_.append((q_.X, q_.Y))
        one_(curve)
        out_ = []
        for q_ in pts_:
            if not out_ or abs(out_[-1][0] - q_[0]) + abs(out_[-1][1] - q_[1]) > 1e-6:
                out_.append(q_)
        return out_
    allv = [_pt(v_.Location) for v_ in cop.Vertices]
    hx = sorted({(round(v_[0], 2), round(v_[1], 2)) for v_ in allv})

    def _hull(P_):
        P_ = sorted(P_)

        def cr_(o_, a_, b_):
            return (a_[0] - o_[0]) * (b_[1] - o_[1]) - (a_[1] - o_[1]) * (b_[0] - o_[0])
        lo_, up_ = [], []
        for q_ in P_:
            while len(lo_) >= 2 and cr_(lo_[-2], lo_[-1], q_) <= 0:
                lo_.pop()
            lo_.append(q_)
        for q_ in reversed(P_):
            while len(up_) >= 2 and cr_(up_[-2], up_[-1], q_) <= 0:
                up_.pop()
            up_.append(q_)
        return lo_[:-1] + up_[:-1]
    hull_ = _hull(hx)
    pxm = (min(q_[0] for q_ in hull_) + max(q_[0] for q_ in hull_)) / 2.0
    pym = (min(q_[1] for q_ in hull_) + max(q_[1] for q_ in hull_)) / 2.0
    ppx, ppy = P["평면도"][0] * S, P["평면도"][1] * S
    Tp = lambda q_: (ppx + (q_[0] - pxm), ppy + (q_[1] - pym))
    sh.pline([Tp(q_) for q_ in hull_], LAY["콘크리트"], close=True)
    bar_xy = []
    for _n, _c, _d in bars:
        pts_ = _plan_pts(_c)
        bar_xy.append(pts_)
        draw_thick(sh, pts_, dia, Tp)                                 # 중심선이 아니라 철근 직경을 반영해 그린다
    for (m_, bars_, dia_s_, dia_x, (prof_, st_), segs_) in extras:
        for _n, _c, _d in bars_:
            pe_ = _plan_pts(_c)
            bar_xy.append(pe_)
            draw_thick(sh, pe_, dia_x, Tp)
    pl_ys = sorted(round(min(q_[1] for q_ in pts_), 1) for pts_ in bar_xy)
    bx0 = min(q_[0] for pts_ in bar_xy for q_ in pts_)
    bx1 = max(q_[0] for pts_ in bar_xy for q_ in pts_)
    hx0 = min(q_[0] for q_ in hull_)
    hx1 = max(q_[0] for q_ in hull_)
    hy0 = min(q_[1] for q_ in hull_)
    hy1 = max(q_[1] for q_ in hull_)
    top_y = Tp((0, hy1))[1] + sh.off1
    if bx0 - hx0 > 1.0:
        sh.dim(Tp((hx0, hy1)), Tp((bx0, hy1)), (Tp((hx0, hy1))[0], top_y), angle=0)
    sh.dim(Tp((bx0, hy1)), Tp((bx1, hy1)), (Tp((bx0, hy1))[0], top_y), angle=0)
    if hx1 - bx1 > 1.0:
        sh.dim(Tp((bx1, hy1)), Tp((hx1, hy1)), (Tp((bx1, hy1))[0], top_y), angle=0)
    sh.dim(Tp((hx0, hy1)), Tp((hx1, hy1)), (Tp((hx0, hy1))[0], top_y + sh.pitch), angle=0)
    lx = Tp((hx0, 0))[0] - sh.off1
    sh.dim(Tp((bx0, hy0)), Tp((bx0, pl_ys[0])), (lx, Tp((bx0, hy0))[1]), angle=90)
    gp = [round(b_ - a_, 1) for a_, b_ in zip(pl_ys, pl_ys[1:])]
    i_ = 0
    while i_ < len(gp):
        j_ = i_
        while j_ + 1 < len(gp) and abs(gp[j_ + 1] - gp[i_]) < 0.5:
            j_ += 1
        n_ = j_ - i_ + 1
        ya_, yb_ = pl_ys[i_], pl_ys[j_ + 1]
        sh.dim(Tp((bx0, ya_)), Tp((bx0, yb_)), (lx, Tp((bx0, ya_))[1]), angle=90, text=("%d@%s=%s" % (n_, "{:,}".format(round(gp[i_])), "{:,}".format(round(yb_ - ya_)))) if n_ > 1 else None)
        i_ = j_ + 1
    sh.dim(Tp((bx0, pl_ys[-1])), Tp((bx0, hy1)), (lx, Tp((bx0, pl_ys[-1]))[1]), angle=90)
    lx2 = lx - sh.pitch
    sh.dim(Tp((bx0, hy0)), Tp((bx0, hy1)), (lx2, Tp((bx0, hy0))[1]), angle=90)
    mid_i = len(bar_xy) // 2
    mq = bar_xy[mid_i]
    mxm = (min(q_[0] for q_ in mq) + max(q_[0] for q_ in mq)) / 2.0
    ymid_ = sum(q_[1] for q_ in mq) / len(mq)
    if len(bar_xy) > 1:                                         # 평면도: 가닥 전부에 사선 표시(한 줄 지시선)
        sh.tick_leader([Tp((mxm, sum(q_[1] for q_ in bq) / len(bq))) for bq in bar_xy], mark, dia_s, below=False)
    else:
        sh.balloon(Tp((mxm + 4 * E, ymid_)), mark, dia_s, below=False)
    sh.text("평 면 도  (%s 철근 배치)" % mark_label, (Tp((hx0, hy1))[0], top_y + sh.pitch + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")

    # 3) 철근 상세(꺾임 치수·각도): 곧은 구간 연장선 교점(표 길이 기준 모서리)
    dx, dz = P["철근 상세"][0] * S, P["철근 상세"][1] * S
    pcx, pcz = (min(px) + max(px)) / 2, (min(p[1] for p in prof) + max(p[1] for p in prof)) / 2
    D = lambda p: (p[0] - pcx + dx, p[1] - pcz + dz)
    sh.bar_segs(segs, dia, D)
    arc_lens_f = [sh.arc_dim(sg, D, dia) for sg in segs if sg["type"] == "arc"]
    arc_lens = [round(v) for v in arc_lens_f]
    bx = pcx + 8 * E                                            # 마킹 지시선 끝 = 철근 중심선 위의 점(곧은 구간 중 x 범위에 드는 것, 없으면 가장 가까운 것)
    cand = [(a_, b_) for (a_, b_) in straight if min(a_[0], b_[0]) <= bx <= max(a_[0], b_[0]) and abs(b_[0] - a_[0]) > 1e-6]
    if cand:
        a_, b_ = cand[0]
        bz = a_[1] + (b_[1] - a_[1]) * (bx - a_[0]) / (b_[0] - a_[0])
    else:
        bz = max(p[1] for p in prof)
    sh.balloon(D((bx, bz)), mark, dia_s, below=False)
    sh.text("상 세  (%s 철근 %s)" % (mark, dia_s), (dx - (max(px) - min(px)) / 2, D((pcx, max(p[1] for p in prof)))[1] + sh.off1 + 14.0 * E), sh.th["제목"], align="MIDDLE_LEFT")
    corners = [straight[0][0]]
    for l1, l2 in zip(straight, straight[1:]):
        k = line_x(l1, l2)
        corners.append(k if k else l1[1])
    corners.append(straight[-1][1])
    info = [round(math.hypot(b_[0] - a_[0], b_[1] - a_[1]), 1) for a_, b_ in zip(corners, corners[1:])]     # 모서리 기준(호 없을 때) 길이 = 재료표 A·B·C
    st_info = []
    for (a_, b_) in straight:                                   # 도면 치수는 호를 그린 철근의 직선 구간(호 접점~접점) 길이
        ln = math.hypot(b_[0] - a_[0], b_[1] - a_[1])
        st_info.append(round(ln, 1))
        va, vb = D(a_), D(b_)
        ang = math.degrees(math.atan2(vb[1] - va[1], vb[0] - va[0]))
        off = sh.off1
        nx, nz_ = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
        sgn = 1 if nz_ >= 0 else -1
        if FLIP_UP and abs(nz_) > 0.5:
            sgn = -1 if nz_ > 0 else 1                               # 위로 가는 치수선은 아래로(철근 반대쪽)
        sh.dim(va, vb, ((va[0] + vb[0]) / 2 + sgn * nx * off, (va[1] + vb[1]) / 2 + sgn * nz_ * off), angle=ang, text="{:,}".format(round(ln)))
    # 꺾임 각도 표기(굽힘 안쪽각)
    angs = []
    for i in range(1, len(corners) - 1):
        a_, c_, b_ = corners[i - 1], corners[i], corners[i + 1]
        v1 = (a_[0] - c_[0], a_[1] - c_[1]); v2 = (b_[0] - c_[0], b_[1] - c_[1])
        cosv = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
        angs.append(round(math.degrees(math.acos(max(-1, min(1, cosv)))), 1))
        pc = D(c_)
        if abs(angs[-1] - 90.0) <= 0.5:                         # 90° 는 표기하지 않는다
            continue
        ai = min(getattr(sh, "arc_info", []), key=lambda q: math.hypot(q["tf"]((q["mpt"], q["mz"]))[0] - pc[0], q["tf"]((q["mpt"], q["mz"]))[1] - pc[1]), default=None)
        if ai is None:
            sh.text("%g°" % angs[-1], (pc[0] + (6.0 if i == 1 else -6.0) * sh.th["치수"], pc[1] - 2.4 * sh.th["치수"]), sh.th["치수"])
        else:                                                   # 각도는 가장 가까운 호 길이 치수 글자 바로 바깥(반지름 방향)에 같은 방향으로
            th_ = sh.th["치수"]
            sg_ = ai.get("sg", 1.0)
            rr = ai["tr"] + sg_ * 2.5 * th_
            ma = ai["mid"] + math.radians(24.0)                    # 호길이 글자와 겹치지 않게 각도를 옆으로 비껴서 지시선·각도 글자를 둔다
            cm, sm = math.cos(ma), math.sin(ma)
            sh.m.add_mtext("%g°" % angs[-1], dxfattribs={"layer": LAY["치수"], "color": 3, "char_height": th_, "style": "TB_TEXT(E)", "attachment_point": 5,
                                                          "insert": (ai["c"][0] + rr * cm, ai["c"][1] + rr * sm), "rotation": ai["rot"]})
            # 화살표 지시선: 각도 글자 → 철근 굽힘부 중심선을 가리킨다
            tip = (ai["c"][0] + ai["rc"] * cm, ai["c"][1] + ai["rc"] * sm)
            tail = (ai["c"][0] + (rr - sg_ * 0.9 * th_) * cm, ai["c"][1] + (rr - sg_ * 0.9 * th_) * sm)
            sh.line(tail, tip, LAY["치수"])
            dxv, dyv = tip[0] - tail[0], tip[1] - tail[1]
            Lv = math.hypot(dxv, dyv) or 1.0
            ux_, uy_ = dxv / Lv, dyv / Lv
            ah, aw = 0.9 * th_, 0.25 * th_
            bx_, by_ = tip[0] - ux_ * ah, tip[1] - uy_ * ah
            sh.m.add_solid([tip, (bx_ - uy_ * aw, by_ + ux_ * aw), (bx_ + uy_ * aw, by_ - ux_ * aw), (bx_ + uy_ * aw, by_ - ux_ * aw)], dxfattribs={"layer": LAY["치수"], "color": 3})
    real_len = sum(st_info) + sum(arc_lens_f)

    draw_table(sh, table, mark, dia_s, P, E, S, extra=[(m_, d_) for (m_, b_, d_, dx_, pr_, sg_) in extras])
    save_slim(doc, out)
    return dict(본수=len(ys), 직경=dia_s, 간격=gaps, 철근폭=(ys[0], ys[-1]), 꺾임_길이=info, 직선_길이=st_info, 호포함_실제길이=round(real_len, 1), 꺾임_각도=angs, 호길이=arc_lens, 단면_x=xc, 단면_높이=(zb, zt), 철근_높이=zbar)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("mark")
    ap.add_argument("sample")
    ap.add_argument("table")
    ap.add_argument("out")
    ap.add_argument("--scale", type=int, default=STYLE["배율 기본"])
    ap.add_argument("--frame", default=None, help="도곽 블록 dxf(예: 도곽_블럭rev03.dxf)")
    ap.add_argument("--std", default=None, help="시공상세도 작성기준 dxf(선종류·블록 가져옴)")
    ap.add_argument("--x", type=float, default=None)
    ap.add_argument("--thick", action="store_true", help="철근을 굵은 선으로(옛 초안 재현)")
    ap.add_argument("--no-balloon", action="store_true")
    ap.add_argument("--flip-up", action="store_true", help="위로 가는 호·직선 치수를 반대쪽(아래)으로")
    a = ap.parse_args()
    globals()["FLIP_UP"] = a.flip_up
    OPT["thick"], OPT["balloon"] = a.thick, not a.no_balloon
    print(json.dumps(build(a.model, a.mark, a.sample, a.table, a.out, a.scale, a.x, a.std, a.frame), ensure_ascii=False, indent=1))
