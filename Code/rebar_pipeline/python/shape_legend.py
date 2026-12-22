# -*- coding: utf-8 -*-
"""이형 철근 상세(형식 I~XVII 스케치)를 도면에서 읽는다(RULES G26). 표에서 역산한 공식 대신 도면 스케치로 형식 정의를 구한다.
  1) 칸: 형식 번호 글자(CS-DIMT, 로마 숫자) = 칸 왼쪽 위(칸 4,000 x 4,000: x0 = 글자x-300, 위 = 글자y+300).
  2) 스케치: 칸 안의 CS-RBAR-EREC 선(직선 구간)·호/원. 철근 중심선 모양 그대로(도면 축척으로 그려짐).
  3) 치수 글자(a b c d e j r r1 r2 x1 x2 ...)는 CS-DIMS 치수선에 붙음: 글자 가까이(400 mm)에 있고 스케치 구간과 평행·같은 범위인 치수선의 구간이 그 글자의 구간.
  4) 같은 길이로 거울처럼 놓인 구간은 같은 글자.  글자가 안 붙은 구간이 남으면 '미확정'.
출력: {형식: {'segs': [(x0,y0,x1,y1,글자)], 'arcs': n, 'circles': n, 'unlabeled': k, 'formula': {글자: 개수}}}
사용: python shape_legend.py <재료표·상세 dxf>"""
import collections
import math
import re
import sys

import ezdxf

ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split()
CELL = 4000.0
LABEL_PAD = 300.0
NEAR = 400.0
TOL = 15.0


def _pos(e):
    p = e.dxf.align_point if (e.dxf.halign or e.dxf.valign) else e.dxf.insert
    return p.x, p.y


def read(path):
    msp = ezdxf.readfile(path).modelspace() if isinstance(path, str) else path
    texts, lines, arcs, circles = [], [], [], []
    for e in msp:
        t = e.dxftype()
        if t == "TEXT":
            texts.append((e.dxf.layer, e.dxf.text.strip(), _pos(e)))
        elif t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            lines.append((e.dxf.layer, (a.x, a.y, b.x, b.y)))
        elif t == "LWPOLYLINE" and e.dxf.layer in ("CS-RBAR-EREC", "CS-DIMS"):
            pts = [(p[0], p[1]) for p in e.get_points()]
            for i in range(len(pts) - 1):
                lines.append((e.dxf.layer, (pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])))
        elif t == "ARC" and e.dxf.layer == "CS-RBAR-EREC":
            arcs.append((e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
        elif t == "CIRCLE" and e.dxf.layer == "CS-RBAR-EREC":
            circles.append((e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
    return texts, lines, arcs, circles


def _inside(p, box):
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def _len(s):
    return math.hypot(s[2] - s[0], s[3] - s[1])


def _proj_range(s, ux, uy):
    a = s[0] * ux + s[1] * uy
    b = s[2] * ux + s[3] * uy
    return min(a, b), max(a, b)


def legend(path):
    texts, lines, arcs, circles = read(path)
    cells = {}
    for layer, t, (x, y) in texts:
        if layer == "CS-DIMT" and t in ROMAN:
            cells[t] = (x - LABEL_PAD, y + LABEL_PAD - CELL, x - LABEL_PAD + CELL, y + LABEL_PAD)
    out = {}
    for name, box in cells.items():
        segs = [s for l, s in lines if l == "CS-RBAR-EREC" and (_inside((s[0], s[1]), box) or _inside((s[2], s[3]), box))]
        dims = [s for l, s in lines if l == "CS-DIMS" and _len(s) >= 150 and (_inside((s[0], s[1]), box) or _inside((s[2], s[3]), box))]
        letters = [(t, p) for l, t, p in texts if l in ("CS-TEXT", "CS-DIMT") and re.match(r"^[a-z]\d?$", t) and _inside(p, box)]
        na = sum(1 for a in arcs if _inside(a[:2], box))
        nc = sum(1 for c in circles if _inside(c[:2], box))
        lab = []
        for s in segs:
            L = _len(s)
            ux, uy = (s[2] - s[0]) / L, (s[3] - s[1]) / L
            lo, hi = _proj_range(s, ux, uy)
            got = set()
            for d in dims:
                dl = _len(d)
                if abs((d[2] - d[0]) * uy - (d[3] - d[1]) * ux) > 0.02 * dl:    # 평행 아님
                    continue
                dlo, dhi = _proj_range(d, ux, uy)
                if abs(dlo - lo) > TOL or abs(dhi - hi) > TOL:
                    continue
                mx, my = (d[0] + d[2]) / 2, (d[1] + d[3]) / 2
                near = [t for t, p in letters if math.hypot(p[0] - mx, p[1] - my) < max(NEAR, dl / 2 + NEAR)
                        and abs((p[0] - mx) * uy - (p[1] - my) * ux) < NEAR]
                got.update(near)
            lab.append(sorted(got))
        # 거울: 같은 길이이고 글자 없는 구간은 글자 있는 구간의 글자를 이어받음
        for i, s in enumerate(segs):
            if not lab[i]:
                for j, s2 in enumerate(segs):
                    if lab[j] and abs(_len(s) - _len(s2)) <= TOL:
                        lab[i] = lab[j]
                        break
        formula = collections.Counter()
        unl = 0
        for l in lab:
            if len(l) == 1:
                formula[l[0]] += 1
            else:
                unl += 1
        out[name] = {"segs": [(round(s[0]), round(s[1]), round(s[2]), round(s[3]), l) for s, l in zip(segs, lab)],
                     "arcs": na, "circles": nc, "unlabeled": unl, "formula": dict(formula)}
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for k, v in legend(sys.argv[1]).items():
        print(k, "구간", len(v["segs"]), "호", v["arcs"], "원", v["circles"], "미확정", v["unlabeled"], v["formula"])
