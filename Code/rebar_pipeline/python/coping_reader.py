# -*- coding: utf-8 -*-
"""코핑구조도 dxf 에서 '배치'를 읽는다(RULES G21). 좌표·마크별 개수를 코드에 박지 않고 도면에서 찾는다.
  1) 뷰 찾기: 제목 글자(평면도·정면도·단면 A-A·주철근 조립도 ①②) + 콘크리트 윤곽(CS-CONC-MAJR)을 끝점으로 이어 붙인 덩어리 -> 제목 바로 아래 덩어리가 그 뷰.
     뷰 기준점 = 윤곽 덩어리 bbox 의 최솟값 모서리(단면 w=0·z=0, 조립도 s=0·z=0).
  2) 풍선 -> 철근: 풍선(INSERT 속성 RB_NO)의 꼬리 끝에서 시작하는 지시선(CS-DIML 선)의 반대 끝점이 놓인 철근 선(CS-RBAR-MAJR)을 찾는다.
  3) 철근 한 개 = 재료표 길이들(a·b·c·d)과 같은 선분들이 끝점으로 이어진 사슬. 같은 길이 조합이 둘 이상 나오거나 하나도 없으면 멈춘다(추정 금지).
단위 mm, 좌표는 도면 좌표. 사용: coping_general.py 가 가져다 쓴다."""
import collections
import itertools
import math
import re

import json
import os

import ezdxf

# CAD 표기 이름은 data/cad_standard.json (RULES G23) — 다른 CAD 표준 도면이면 그 파일만 바꾼다
STD = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "cad_standard.json"), encoding="utf-8"))
LAYER = STD["layers"]
BLK = STD["blocks"]
VIEW = STD["views"]

TOL_PT = 1.5   # 끝점이 같다고 보는 거리(mm)
TOL_LEN = 2.5  # 선 길이가 표 치수와 같다고 보는 오차(mm, 표는 m 3자리 반올림)


def load(path):
    return ezdxf.readfile(path).modelspace()


def lines_of(msp, layer):
    out = []
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer == layer:
            a, b = e.dxf.start, e.dxf.end
            out.append((a.x, a.y, b.x, b.y))
    return out


def _bbox(ls):
    xs = [v for l in ls for v in (l[0], l[2])]
    ys = [v for l in ls for v in (l[1], l[3])]
    return (min(xs), min(ys), max(xs), max(ys))


def conc_components(msp):
    """콘크리트 윤곽 선을 끝점으로 이어 붙인 덩어리(선 3개 이상) 목록: [{'bbox':..., 'lines':[...]}]"""
    L = lines_of(msp, LAYER["conc"])
    par = list(range(len(L)))

    def f(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    pts = collections.defaultdict(list)
    for i, l in enumerate(L):
        for k in (0, 2):
            pts[(round(l[k]), round(l[k + 1]))].append(i)
    for v in pts.values():
        for j in v[1:]:
            par[f(j)] = f(v[0])
    comp = collections.defaultdict(list)
    for i in range(len(L)):
        comp[f(i)].append(L[i])
    return [{"bbox": _bbox(c), "lines": c} for c in comp.values() if len(c) >= 3]


def _clean(t):
    t = t.replace("\\P", " ")
    t = re.sub(r"\\[A-Za-z][^;]*;", "", t)
    return re.sub(r"[{}]", "", t).strip()


def titles(msp):
    """뷰 제목 글자(TEXT 와 MTEXT 모두; MTEXT 서식 코드는 제거)."""
    out = {}
    for e in msp:
        if e.dxftype() == "TEXT":
            t, p = e.dxf.text.strip(), e.dxf.insert
        elif e.dxftype() == "MTEXT":
            t, p = _clean(e.text), e.dxf.insert
        else:
            continue
        if re.search(VIEW["assembly_regex"], t):
            out[t] = (p.x, p.y)
    return out


def read_views(msp):
    """제목 -> 뷰(bbox, 윤곽 선). 제목 아래에서 제목 x 를 가로지르는 가장 가까운 윤곽 덩어리."""
    comps = conc_components(msp)
    views = {}
    for name, (tx, ty) in titles(msp).items():
        cand = [c for c in comps if c["bbox"][0] - 700 <= tx <= c["bbox"][2] + 700 and c["bbox"][3] <= ty + 100]
        if not cand:
            continue
        views[name] = min(cand, key=lambda c: ty - c["bbox"][3])
    return views


def view_key(name):
    if name.startswith(VIEW["assembly_prefix"]):
        return "조립" + ("1" if "①" in name else "2")
    return name


def balloons(msp):
    """[(마크, 삽입점 x, y, 가로 배율)] — 마크는 속성 RB_NO."""
    out = []
    for e in msp:
        if e.dxftype() == "INSERT":
            att = {a.dxf.tag: a.dxf.text for a in e.attribs}
            if att.get(BLK["balloon_attr"]):
                out.append((att[BLK["balloon_attr"]].strip(), e.dxf.insert.x, e.dxf.insert.y, e.dxf.xscale))
    return out


def _seg_dist(px, py, l):
    x0, y0, x1, y1 = l
    dx, dy = x1 - x0, y1 - y0
    d2 = dx * dx + dy * dy
    t = 0.0 if d2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / d2))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def balloon_hits(msp, rebar_lines, tail=None, near=130.0, on=8.0):
    tail = BLK["balloon_tail_len"] if tail is None else tail
    """풍선마다 지시선(CS-DIML)의 반대 끝점이 놓인 철근 선 인덱스 목록: [(마크, [선 인덱스...])]"""
    diml = lines_of(msp, LAYER["leader"])
    res = []
    for mk, px, py, xs in balloons(msp):
        anchors = [(px, py), (px + tail * xs, py)]
        hits = set()
        for l in diml:
            for p, q in (((l[0], l[1]), (l[2], l[3])), ((l[2], l[3]), (l[0], l[1]))):
                if any(math.hypot(p[0] - a[0], p[1] - a[1]) < near for a in anchors):
                    for i, r in enumerate(rebar_lines):
                        if _seg_dist(q[0], q[1], r) < on:
                            hits.add(i)
        res.append((mk, sorted(hits), (px, py)))
    return res


def _len(l):
    return math.hypot(l[2] - l[0], l[3] - l[1])


def _share(a, b):
    for p in ((a[0], a[1]), (a[2], a[3])):
        for q in ((b[0], b[1]), (b[2], b[3])):
            if math.hypot(p[0] - q[0], p[1] - q[1]) < TOL_PT:
                return True
    return False


def find_chains(lines, hit, lengths):
    """hit 선을 포함하고 길이 조합이 lengths(표 치수, 순서 무관)와 같은 선분 사슬 후보들. 각 사슬은 점 목록(이어진 순서)."""
    need = sorted(lengths)
    k = len(need)
    adj = collections.defaultdict(list)
    for i, a in enumerate(lines):
        for j, b in enumerate(lines):
            if i < j and _share(a, b):
                adj[i].append(j)
                adj[j].append(i)
    found = {}

    def dfs(path):
        if len(path) == k:
            ls = sorted(_len(lines[i]) for i in path)
            if all(abs(x - y) <= TOL_LEN for x, y in zip(ls, need)) and hit in path:
                found[tuple(sorted(path))] = list(path)
            return
        for n in adj[path[-1]]:
            if n not in path:
                dfs(path + [n])
    for s in range(len(lines)):
        if _len(lines[s]) > 0:
            dfs([s])
    return list(found.values())


def chain_points(lines, order):
    """이어진 선분 순서(order) -> 꺾임점 목록."""
    segs = [lines[i] for i in order]
    pts = []
    first, second = segs[0], segs[1] if len(segs) > 1 else None
    if second is None:
        return [(first[0], first[1]), (first[2], first[3])]
    a, b = (first[0], first[1]), (first[2], first[3])
    s0, s1 = (second[0], second[1]), (second[2], second[3])
    d = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])
    start, joint = (a, b) if min(d(b, s0), d(b, s1)) <= min(d(a, s0), d(a, s1)) else (b, a)
    pts = [start, joint]
    cur = joint
    for sg in segs[1:]:
        p, q = (sg[0], sg[1]), (sg[2], sg[3])
        nxt = q if d(cur, p) <= d(cur, q) else p
        pts.append(nxt)
        cur = nxt
    return pts


def chain_points_any(lines, chain):
    """DFS 가 준 순서가 이어진 순서가 아닐 수 있어 끝점 그래프로 다시 이어 붙인다."""
    segs = [lines[i] for i in chain]
    ends = collections.Counter()
    for sg in segs:
        for p in ((round(sg[0] / TOL_PT), round(sg[1] / TOL_PT)), (round(sg[2] / TOL_PT), round(sg[3] / TOL_PT))):
            ends[p] += 1
    # 가장 단순: 순서를 바꿔 가며 연속인 배열을 찾는다(k ≤ 6)
    for perm in itertools.permutations(range(len(segs))):
        ok = True
        for a, b in zip(perm, perm[1:]):
            if not _share(segs[a], segs[b]):
                ok = False
                break
        if ok:
            return chain_points(lines, [chain[i] for i in perm])
    return None


def plan_columns(msp, views):
    """평면도의 기둥 윤곽 = 가장 큰 호(반지름 > 500)의 중심 (s, w) 목록과 지름. 더 작은 호(안쪽 원 등)는 무시. 기준 = 평면도 윤곽 bbox 최솟값."""
    b = views[VIEW["plan"]]["bbox"]
    arcs = []
    for e in msp:
        if e.dxftype() == "ARC" and e.dxf.radius > 500:
            c = e.dxf.center
            if b[0] - 100 <= c.x <= b[2] + 100 and b[1] - 100 <= c.y <= b[3] + 100:
                arcs.append((round(e.dxf.radius, 1), round(c.x - b[0]), round(c.y - b[1])))
    if not arcs:
        raise SystemExit("평면도에서 기둥 윤곽(호)을 못 찾음 — 멈춤")
    rmax = max(a[0] for a in arcs)
    cs = sorted({(x, y) for r, x, y in arcs if r == rmax})
    return cs, 2.0 * rmax


# ---- G24: TEXT 풍선(글자+원) 읽기 — 속성 블록(RB_NO)이 없는 도면용 ----
MARK_RE = re.compile(r"^[A-Z]{1,2}\d+$")
CIRCLE_BALLOON = {"r_min": 150.0, "r_max": 400.0, "leader_gap": 40.0}


def _text_pos(e):
    p = e.dxf.align_point if (e.dxf.halign or e.dxf.valign) else e.dxf.insert
    return p.x, p.y


def balloons_text(msp):
    """원(반지름 150~400) 안에 마크 모양 글자가 든 풍선: [(마크, x, y, 반지름)]. 글자 없는 원(표 번호 등)은 제외."""
    txt = [(e.dxf.text.strip(),) + _text_pos(e) for e in msp if e.dxftype() == "TEXT"]
    txt = [t for t in txt if MARK_RE.match(t[0])]
    out = []
    for e in msp:
        if e.dxftype() == "CIRCLE" and CIRCLE_BALLOON["r_min"] <= e.dxf.radius <= CIRCLE_BALLOON["r_max"]:
            c, r = e.dxf.center, e.dxf.radius
            ts = [t for t in txt if math.hypot(t[1] - c.x, t[2] - c.y) < r * 1.1]
            if ts:
                out.append((ts[0][0], c.x, c.y, r))
    return out


def rebar_entities(msp):
    """철근 도형 전체(LINE·LWPOLYLINE·CIRCLE·ARC, 철근 층 CS-RBAR-*): [(종류, 선분 목록 또는 원 (cx,cy,r))]."""
    out = []
    for e in msp:
        if not e.dxf.layer.startswith("CS-RBAR"):
            continue
        t = e.dxftype()
        if t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            out.append(("LINE", [(a.x, a.y, b.x, b.y)]))
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points()]
            segs = [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]
            if e.closed and len(pts) > 2:
                segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
            out.append(("POLY", segs))
        elif t == "CIRCLE":
            out.append(("CIRCLE", [(e.dxf.center.x, e.dxf.center.y, e.dxf.radius)]))
        elif t == "ARC":
            out.append(("ARC", [(e.dxf.center.x, e.dxf.center.y, e.dxf.radius)]))
    return out


def _ent_dist(px, py, ent):
    kind, g = ent
    if kind in ("CIRCLE", "ARC"):
        cx, cy, r = g[0]
        d = math.hypot(px - cx, py - cy)
        return abs(d - r) if kind == "CIRCLE" else abs(d - r)
    return min(_seg_dist(px, py, s) for s in g)


def balloon_hits_text(msp, ents=None, on=15.0):
    """TEXT 풍선마다 지시선의 끝이 놓인 철근 도형: [(마크, [도형 인덱스...], (x,y))].
    지시선 = 원에 붙은 밑줄(원 둘레 가까이 지나는 선)에서 끝점으로 이어진 비철근 선들의 자유 끝."""
    ents = rebar_entities(msp) if ents is None else ents
    lines = [(e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y) for e in msp
             if e.dxftype() == "LINE" and not e.dxf.layer.startswith("CS-RBAR")]
    gap = CIRCLE_BALLOON["leader_gap"]
    res = []
    for mk, cx, cy, r in balloons_text(msp):
        seeds = [i for i, l in enumerate(lines) if _seg_dist(cx, cy, l) < r + gap and _len(l) > r]
        seen, todo = set(seeds), list(seeds)
        while todo:
            i = todo.pop()
            for j, b in enumerate(lines):
                if j not in seen and _share(lines[i], b):
                    seen.add(j)
                    todo.append(j)
        cnt = collections.Counter()
        for i in seen:
            for p in ((lines[i][0], lines[i][1]), (lines[i][2], lines[i][3])):
                cnt[(round(p[0] / TOL_PT), round(p[1] / TOL_PT))] += 1
        hits = set()
        for i in seen:
            for p in ((lines[i][0], lines[i][1]), (lines[i][2], lines[i][3])):
                if cnt[(round(p[0] / TOL_PT), round(p[1] / TOL_PT))] == 1:
                    for k, en in enumerate(ents):
                        if _ent_dist(p[0], p[1], en) < on:
                            hits.add(k)
        res.append((mk, sorted(hits), (cx, cy)))
    return res
