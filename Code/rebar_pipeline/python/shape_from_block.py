# -*- coding: utf-8 -*-
"""재료표 범례(형식 I~XX 칸)의 형상 아이콘 블록(CSBSHPE-*)에서 철근 모양을 읽는다 — 형식 번호의 뜻을 코드에 박지 않는다(2026-11-13).
 1) 범례 칸: 형식 번호 글자(층 CS-DIMT, 로마 숫자) 오른쪽·아래 4000 x 4000 칸 안의 CSBSHPE 블록 삽입.
 2) 블록을 펼쳐(virtual_entities) 선·호를 모은다. 철근 중심선 = 끝점이 서로 이어진 가장 긴 선 사슬. 치수선·화살표·보조선은 이어지지 않아 빠진다.
 3) 사슬의 모양 → 형상 특징: 닫힘 여부, 구간 수, 꺾임 수, 원/호 포함, 가로·세로 구간 수.
반환: {형식: dict(block, closed, n_seg, n_arc, n_bend, circle, bbox_ratio, segs)}
사용: python shape_from_block.py <교각 시트 dxf>"""
import math
import re
import sys

import ezdxf

ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split()
CELL = 4000.0
EPS = 0.6                                  # 블록 단위 좌표 이음 허용(블록 좌표는 ±30 정도)


def _legend_labels(msp):
    labs = {}
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer == "CS-DIMT":
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            if t in ROMAN:
                labs.setdefault(t, []).append((e.dxf.insert.x, e.dxf.insert.y))
    return labs


def _chain(ents):
    """선·호 끝점이 이어진 가장 큰 연결 묶음의 구성 요소(선분: (x0,y0,x1,y1), 호: ('A', cx, cy, r, a0, a1)) 반환"""
    segs = []
    for e in ents:
        t = e.dxftype()
        if t == "LINE":
            segs.append(("L", e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y))
        elif t == "ARC":
            c, r = e.dxf.center, e.dxf.radius
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            segs.append(("A", c.x + r * math.cos(a0), c.y + r * math.sin(a0), c.x + r * math.cos(a1), c.y + r * math.sin(a1), c.x, c.y, r))
        elif t == "CIRCLE":
            segs.append(("C", e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
    if not segs:
        return []
    pts = lambda s: [(s[1], s[2]), (s[3], s[4])] if s[0] in ("L", "A") else []
    n = len(segs)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if any(math.hypot(a[0] - b[0], a[1] - b[1]) < EPS for a in pts(segs[i]) for b in pts(segs[j])):
                par[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(segs[i])

    def size(g):                       # 묶음의 크기 = 총 길이(치수선은 짧은 조각 여럿이 이어지지 않으므로 작다)
        tot = 0.0
        for s in g:
            tot += math.hypot(s[3] - s[1], s[4] - s[2]) if s[0] in ("L", "A") else 2 * math.pi * s[3]
        return tot
    return max(groups.values(), key=size)


def features(ents):
    ch = _chain(ents)
    if not ch:
        return None
    lines = [s for s in ch if s[0] == "L"]
    arcs = [s for s in ch if s[0] == "A"]
    circ = [s for s in ch if s[0] == "C"]
    # 끝점 차수: 사슬 끝(차수 1)이 없으면 닫힌 모양
    deg = {}
    for s in ch:
        if s[0] in ("L", "A"):
            for p in ((round(s[1], 1), round(s[2], 1)), (round(s[3], 1), round(s[4], 1))):
                deg[p] = deg.get(p, 0) + 1
    ends = [p for p, k in deg.items() if k == 1]
    xs = [v for s in ch if s[0] in ("L", "A") for v in (s[1], s[3])]
    ys = [v for s in ch if s[0] in ("L", "A") for v in (s[2], s[4])]
    w = (max(xs) - min(xs)) if xs else 0.0
    h = (max(ys) - min(ys)) if ys else 0.0
    hor = sum(1 for s in lines if abs(s[2] - s[4]) < 0.2)
    ver = sum(1 for s in lines if abs(s[1] - s[3]) < 0.2)
    return dict(closed=bool(circ) or (not ends and bool(lines or arcs)), circle=bool(circ), n_line=len(lines), n_arc=len(arcs), n_end=len(ends),
                n_bend=max(0, len(lines) + len(arcs) - 1) if ends else len(lines) + len(arcs), hor=hor, ver=ver, w=round(w, 1), h=round(h, 1),
                skew=len(lines) - hor - ver)


def read(path):
    d = ezdxf.readfile(path)
    msp = d.modelspace()
    labs = _legend_labels(msp)
    ins = [e for e in msp if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBSHPE")]
    out = {}
    for t, poss in labs.items():
        for (x, y) in poss:
            cell = [e for e in ins if x - 300 <= e.dxf.insert.x <= x + CELL - 300 and y - CELL + 300 <= e.dxf.insert.y <= y + 300]
            if not cell:
                continue
            e = cell[0]
            ents = list(e.virtual_entities())
            f = features(ents)
            if f:
                out[t] = dict(block=e.dxf.name, **f)
                break
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for t, v in read(sys.argv[1]).items():
        print(t, v)
