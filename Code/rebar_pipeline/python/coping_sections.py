# -*- coding: utf-8 -*-
"""코핑 단면도(단면 A-A 등)에서 철근 점(블록 CSBSEC1)과 마크 풍선(CSBNUM1-ST) 지시선을 읽어 마크별 단면 위치(폭 방향 y, 단면 안 높이)를 만든다(2026-11-11, 곡천교).
특정 교량·마크 번호를 코드에 쓰지 않는다.
읽는 순서
  1) 단면 제목('단면 X-X' 글자, 층 CZ-TEX1): 제목 아래의 콘크리트 사각형(층 CS-CONC-MAJR 수평선 두 개, 길이 = 코핑 폭)을 단면 영역으로.
  2) 영역 안 철근 점: INSERT CSBSEC1 (층 CS-RBAR-MAJR) 위치 -> 같은 높이(허용 5)끼리 한 단(줄).
  3) 풍선: 영역 가까이의 CSBNUM1-ST 의 RB_NO. 지시선 = 층 CS-DIML 선 중 한 끝이 풍선 삽입점인 것, 반대 끝이 가리키는 점(허용 60).
  4) 같은 단(줄)에 서로 다른 마크가 번갈아 놓이면(줄 점 수 = k × 마크 수) 지시된 점의 순서 번호 mod k 가 같은 점이 한 마크(새교량_적용절차 3절). 한 단에 마크가 하나면 그 단 전체.
출력: {단면 이름: {rect:(x0,x1,ytop,ybot), rows:[{y, dots:[x…], marks:{마크:[점 index…]}}], balloons:[…], issues:[…]}}
사용: python coping_sections.py <교각 dxf> <출력 json>"""
import collections
import json
import math
import re
import sys
from pathlib import Path

import ezdxf


def plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


def read(dxf, width):
    msp = ezdxf.readfile(dxf).modelspace()
    ents = list(msp)
    titles = []
    for e in ents:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer == "CZ-TEX1":
            s = plain(e.dxf.text if e.dxftype() == "TEXT" else e.text)
            if re.fullmatch(r"단면\s*[A-Z]-[A-Z]", s):
                titles.append((s.replace(" ", ""), e.dxf.insert[0], e.dxf.insert[1]))
    # 콘크리트 수평선(길이 ≈ 코핑 폭) 목록
    hor = []
    for e in ents:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-CONC-MAJR" and abs(e.dxf.start[1] - e.dxf.end[1]) < 1:
            L = abs(e.dxf.start[0] - e.dxf.end[0])
            if abs(L - width) < 3:
                hor.append((min(e.dxf.start[0], e.dxf.end[0]), max(e.dxf.start[0], e.dxf.end[0]), e.dxf.start[1]))
    dots = [(e.dxf.insert[0], e.dxf.insert[1]) for e in ents if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1" and e.dxf.layer == "CS-RBAR-MAJR"]
    bal = []
    for e in ents:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1"):
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            anchors = [(e.dxf.insert[0], e.dxf.insert[1])]
            for v in e.virtual_entities():                       # 풍선 받침선(블록 안 선)의 두 끝 = 지시선이 붙을 수 있는 점
                if v.dxftype() == "LINE":
                    anchors += [(v.dxf.start[0], v.dxf.start[1]), (v.dxf.end[0], v.dxf.end[1])]
            bal.append((a.get("RB_NO"), e.dxf.insert[0], e.dxf.insert[1], a.get("RB_DIA"), anchors))
    leaders = collections.defaultdict(list)             # 삽입점(반올림) -> 반대 끝들
    for e in ents:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML":
            a, b = e.dxf.start, e.dxf.end
            leaders[(round(a[0]), round(a[1]))].append((b[0], b[1]))
            leaders[(round(b[0]), round(b[1]))].append((a[0], a[1]))
    out = {}
    for name, tx, ty in titles:
        # 제목 아래 가장 가까운 콘크리트 수평선 쌍(같은 x 범위, 제목 x 근처)
        cand = [h for h in hor if h[0] - 800 <= tx <= h[1] + 800 and h[2] < ty and ty - h[2] < 14000]
        if not cand:
            out[name] = dict(issues=["콘크리트 사각형(폭 %g 수평선)을 못 찾음" % width])
            continue
        # x 범위 같은 두 선 중 위·아래
        groups = collections.defaultdict(list)
        for h in cand:
            groups[(round(h[0]), round(h[1]))].append(h[2])
        best = None
        for k, ys in groups.items():
            ys = sorted(set(round(y) for y in ys))
            if len(ys) >= 2:
                sc = abs(((k[0] + k[1]) / 2) - tx)
                if best is None or sc < best[0]:
                    best = (sc, k, ys)
        if best is None:
            out[name] = dict(issues=["사각형 위·아래 선 쌍을 못 찾음"])
            continue
        (x0, x1), ys = best[1], best[2]
        ytop, ybot = ys[-1], ys[0]
        # 영역 안 점(약간 여유)
        inside = [(x, y) for x, y in dots if x0 - 40 <= x <= x1 + 40 and ybot - 40 <= y <= ytop + 40]
        rows = collections.defaultdict(list)
        for x, y in inside:
            rows[round(y / 4.0) * 4].append(x)
        rowlist = [dict(y=y, dots=sorted(xs)) for y, xs in sorted(rows.items(), reverse=True)]
        # 풍선(영역 주변 7000 이내) 지시선 -> 점
        sec_bal = []
        for mk, bx, by, dd, anchors in bal:
            if x0 - 7000 <= bx <= x1 + 7000 and ybot - 6000 <= by <= ytop + 7000:
                # 지시선이 여러 선으로 이어진 경우(받침선 끝 → 수직선 → 부채꼴 꼭짓점 → 각 점)도 따라간다. 점에 닿은 끝에서는 멈춘다(다른 풍선의 지시선과 같은 점에서 만나도 섞이지 않게).
                ends = []
                seen_ = set()
                stack_ = [(round(ax_), round(ay_)) for (ax_, ay_) in anchors]
                while stack_:
                    nd = stack_.pop()
                    if nd in seen_:
                        continue
                    seen_.add(nd)
                    for (ex_, ey_) in leaders.get(nd, []):
                        ends.append((ex_, ey_))
                        k_ = (round(ex_), round(ey_))
                        if k_ not in seen_ and not any(math.hypot(ex_ - x_, ey_ - y_) < 160 for x_, y_ in inside):
                            stack_.append(k_)
                hits = []
                for (ex, ey) in ends:
                    near = [(math.hypot(ex - x, ey - y), x, y) for x, y in inside]
                    if near:
                        d0, px, py = min(near)
                        if d0 < 160:
                            hits.append((px, py))
                if hits:
                    sec_bal.append(dict(mark=mk, balloon=(round(bx), round(by)), dia=dd, hits=[(round(x, 1), round(y, 1)) for x, y in hits]))
        # 단별 마크 결정
        for r in rowlist:
            xs = r["dots"]
            pts = collections.defaultdict(list)
            for b in sec_bal:
                for (px, py) in b["hits"]:
                    if abs(round(py / 4.0) * 4 - r["y"]) < 1:
                        pts[b["mark"]].append(min(range(len(xs)), key=lambda i: abs(xs[i] - px)))
            r["pointed"] = {m: sorted(set(v)) for m, v in pts.items()}
            r["marks"] = {}
            if len(pts) == 1:
                mk = next(iter(pts))
                r["marks"][mk] = list(range(len(xs)))
            elif len(pts) > 1:
                k = len(pts)
                if len(xs) % k == 0 or abs(len(xs) % k) <= 1:
                    resid = {}
                    ok = True
                    for mk, idxs in pts.items():
                        rs = collections.Counter(i % k for i in idxs)
                        resid[mk] = rs.most_common(1)[0][0]
                    if len(set(resid.values())) == k:
                        for mk, rr in resid.items():
                            r["marks"][mk] = [i for i in range(len(xs)) if i % k == rr]
                    else:
                        r["issues"] = ["마크 나머지 충돌 %s" % resid]
                else:
                    r["issues"] = ["줄 점 수 %d 가 마크 수 %d 로 나누어떨어지지 않음" % (len(xs), k)]
        out[name] = dict(rect=(x0, x1, ytop, ybot), rows=rowlist, balloons=sec_bal, issues=[])
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    width = float(sys.argv[3]) if len(sys.argv) > 3 else 3700.0
    r = read(sys.argv[1], width)
    Path(sys.argv[2]).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    for nm, v in r.items():
        if v.get("issues") and "rect" not in v:
            print(nm, v["issues"])
            continue
        print(nm, "사각형", v["rect"], "단 %d" % len(v["rows"]))
        for row in v["rows"]:
            print("   y", row["y"], "점", len(row["dots"]), "가리킨", {m: len(i) for m, i in row["pointed"].items()}, "결정", {m: len(i) for m, i in row["marks"].items()}, row.get("issues", ""))
