# -*- coding: utf-8 -*-
"""기초 철근 풍선 지시선 읽기(2026-11-18, 운곡교 시험 · 모든 교량 공통 규칙).
 풍선 = 밑줄(CS-SYMB-LIN3 긴 선) + 마크 글자(RB_NO 블록 또는 'B12' 같은 글자). 지시선 = 밑줄 양 끝에서 이어지는 CS-DIML 선들(끝점 공유로 이어짐).
 지시선이 닿는 곳 = (1) 끝점이 단면 점(CSBSEC1)에 있음 -> 점 hit, (2) 지시선이 철근 선(CS-RBAR-MAJR/EREC)을 가로지르고 그 교차점에 짧은 표시선(CS-MISC)이 있음 -> 선 hit.
"""
import math
import re

MARK_RE = re.compile(r"B\d+$")


def _plain(t):
    return re.sub(r"\[A-Za-z][^;]*;|[{}]", "", t).strip()


def collect(msp, box):
    """box=(x0,x1,y0,y1) 안 개체 모음."""
    x0, x1, y0, y1 = box
    ins = lambda x, y: x0 <= x <= x1 and y0 <= y <= y1
    L, texts, dots, balloons = [], [], [], []
    for e in msp:
        t = e.dxftype()
        if t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            if ins(a[0], a[1]) or ins(b[0], b[1]):
                L.append((e.dxf.layer, a[0], a[1], b[0], b[1], (e.dxf.linetype or "").upper()))
        elif t in ("TEXT", "MTEXT"):
            p = e.dxf.insert
            if ins(p[0], p[1]):
                s = _plain(e.dxf.text if t == "TEXT" else e.text)
                texts.append((s, p[0], p[1], getattr(e.dxf, "rotation", 0) or 0))
        elif t == "INSERT":
            p = e.dxf.insert
            if ins(p[0], p[1]):
                if e.dxf.name == "CSBSEC1":
                    dots.append((p[0], p[1]))
                elif e.dxf.name.startswith("CSBNUM1"):
                    a = {x.dxf.tag: x.dxf.text for x in e.attribs}
                    balloons.append((a.get("RB_NO", ""), p[0], p[1], a.get("RB_DIA", "")))
                    # 밑줄이 블록 안에 든 속성 블록 풍선(예: 중인천교): 블록의 선을 풍선 밑줄(CS-SYMB-LIN3)로 더한다(밑줄이 따로 있는 도면은 중복 안 되게 건너뜀, 2026-11-18)
                    try:
                        for v in e.virtual_entities():
                            if v.dxftype() == "LINE":
                                sa, sb = v.dxf.start, v.dxf.end
                                if not any(l_[0] == "CS-SYMB-LIN3" and ((abs(l_[1] - sa[0]) < 3 and abs(l_[2] - sa[1]) < 3 and abs(l_[3] - sb[0]) < 3 and abs(l_[4] - sb[1]) < 3) or (abs(l_[1] - sb[0]) < 3 and abs(l_[2] - sb[1]) < 3 and abs(l_[3] - sa[0]) < 3 and abs(l_[4] - sa[1]) < 3)) for l_ in L):
                                    L.append(("CS-SYMB-LIN3", sa[0], sa[1], sb[0], sb[1], ""))
                    except Exception:
                        pass
    return dict(lines=L, texts=texts, dots=dots, balloons=balloons)


def _near(p, q, t=3.0):
    return abs(p[0] - q[0]) <= t and abs(p[1] - q[1]) <= t


def find_balloons(C):
    """밑줄 + 마크 글자 -> [(mark, underline, label_text)]"""
    out = []
    unders = [l for l in C["lines"] if l[0] == "CS-SYMB-LIN3" and math.hypot(l[3] - l[1], l[4] - l[2]) > 800 and (abs(l[1] - l[3]) < 1 or abs(l[2] - l[4]) < 1)]
    for u in unders:
        horiz = abs(u[2] - u[4]) < 1
        lab = None
        for s, x, y, rot in C["texts"]:
            if not MARK_RE.fullmatch(s):
                continue
            if horiz:
                if min(u[1], u[3]) - 60 <= x <= max(u[1], u[3]) and 0 < y - u[2] < 300:
                    lab = s
            else:
                if min(u[2], u[4]) - 60 <= y <= max(u[2], u[4]) and 0 < abs(x - u[1]) < 300:
                    lab = s
        for bm, x, y, dia in C["balloons"]:
            if MARK_RE.fullmatch(bm) and (_near((x, y), (u[1], u[2])) or _near((x, y), (u[3], u[4]))):
                lab = bm
        if lab:
            out.append((lab, u))
    return out


def _on_seg(p, l, t=3.0):
    """점 p 가 선분 l 위(끝점 포함)에 있는가"""
    x0, y0, x1, y1 = l[1:5]
    dx, dy = x1 - x0, y1 - y0
    n2 = dx * dx + dy * dy
    if n2 < 1e-9:
        return _near(p, (x0, y0), t)
    u = max(0.0, min(1.0, ((p[0] - x0) * dx + (p[1] - y0) * dy) / n2))
    return math.hypot(p[0] - (x0 + u * dx), p[1] - (y0 + u * dy)) <= t


def leader_segments(C, u):
    """밑줄 양 끝에서 CS-DIML 선들을 따라간다. 연결 = 한 선의 끝점이 다른 선 위(끝점·T 접합)에 있음. 교차(양쪽 끝점이 상대 선 위에 없음)는 연결 아님."""
    diml = [l for l in C["lines"] if l[0] == "CS-DIML"]
    seen, front = set(), [("pt", (u[1], u[2])), ("pt", (u[3], u[4]))]
    segs = []
    while front:
        kind, o = front.pop()
        for i, l in enumerate(diml):
            if i in seen:
                continue
            ends = ((l[1], l[2]), (l[3], l[4]))
            if kind == "pt":
                ok = _on_seg(o, l) or any(_near(e, o) for e in ends)
            else:                                       # o = 선분: 그 선분 위에 내 끝점이 있거나 내 선 위에 그 끝점이 있음
                ok = any(_on_seg(e, o) for e in ends) or any(_on_seg((o[1], o[2]), l) or _on_seg((o[3], o[4]), l) for _ in (0,))
            if ok:
                seen.add(i)
                segs.append(l)
                front.append(("seg", l))
    return segs


def hits(C, segs, u):
    """지시선 hit: 점(CSBSEC1) + 철근 선 교차(표시선 있음)."""
    res = dict(dots=[], lines=[])
    ends = []
    for s_ in segs:
        for p in ((s_[1], s_[2]), (s_[3], s_[4])):
            if _near(p, (u[1], u[2])) or _near(p, (u[3], u[4])):
                continue
            if any(o is not s_ and _on_seg(p, o) for o in segs):
                continue
            ends.append(p)
    for p in ends:
        d = min(C["dots"], key=lambda q: math.hypot(q[0] - p[0], q[1] - p[1]), default=None)
        if d and math.hypot(d[0] - p[0], d[1] - p[1]) < 12:
            res["dots"].append((round(d[0], 1), round(d[1], 1)))
    ticks = [l for l in C["lines"] if l[0] == "CS-MISC" and math.hypot(l[3] - l[1], l[4] - l[2]) < 200]
    bars = [l for l in C["lines"] if l[0] in ("CS-RBAR-MAJR", "CS-RBAR-EREC")]
    for s in segs:
        for b in bars:
            q = _cross(s, b)
            if q is None:
                continue
            if any(abs((t[1] + t[3]) / 2 - q[0]) < 45 and abs((t[2] + t[4]) / 2 - q[1]) < 45 for t in ticks):
                res["lines"].append((b, (round(q[0], 1), round(q[1], 1))))
    return res


def label_pitch(C, u):
    """풍선 옆 '@250' 글자의 숫자(없으면 None)"""
    horiz = abs(u[2] - u[4]) < 1
    best = None
    for s, x, y, rot in C["texts"]:
        m = re.fullmatch(r"@\s*(\d+)", s)
        if not m:
            continue
        if horiz:
            ok = min(u[1], u[3]) - 60 <= x <= max(u[1], u[3]) + 300 and 0 < y - u[2] < 300
        else:
            ok = min(u[2], u[4]) - 60 <= y <= max(u[2], u[4]) + 300 and 0 < abs(x - u[1]) < 400
        if ok:
            best = int(m.group(1))
    return best


def collections_counter(segs):
    import collections
    c = collections.Counter()
    keyed = {}
    for l in segs:
        for p in ((l[1], l[2]), (l[3], l[4])):
            k = None
            for kk in keyed:
                if _near(kk, p):
                    k = kk
                    break
            if k is None:
                keyed[p] = p
                k = p
            c[k] += 1
    return c


def _cross(s, b):
    """두 선분 교차점(수직·수평 직교만 취급)"""
    sx0, sy0, sx1, sy1 = s[1:5]
    bx0, by0, bx1, by1 = b[1:5]
    s_h, s_v = abs(sy0 - sy1) < 1, abs(sx0 - sx1) < 1
    b_h, b_v = abs(by0 - by1) < 1, abs(bx0 - bx1) < 1
    if s_v and b_h:
        x, y = sx0, by0
        if min(bx0, bx1) - 1 <= x <= max(bx0, bx1) + 1 and min(sy0, sy1) - 1 <= y <= max(sy0, sy1) + 1:
            return (x, y)
    if s_h and b_v:
        x, y = bx0, sy0
        if min(by0, by1) - 1 <= y <= max(by0, by1) + 1 and min(sx0, sx1) - 1 <= x <= max(sx0, sx1) + 1:
            return (x, y)
    return None
