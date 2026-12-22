# -*- coding: utf-8 -*-
"""커플러 규격(표)와 모양(상세도 외곽선)을 도면에서 읽는다 — 교량·직경 값은 코드에 없다(2026-11-13).
 1) '커플러 규격(COUPLER SIZE)' 표: 머리글 줄의 직경(D13·D16 …) 열마다 '커플러 외경(D)'·'체결후 길이(L)'·'덮개(T)'·'주철근/띠철근 커플러 개수'
 2) 'COUPLER 상세도': 중심선(CS-CENT)을 축으로, 치수선 '체결후 길이'가 잡은 구간 안에서 외곽선(CS-BNTB 선·호)의 위쪽 포락선 = 커플러 외형.
    외형을 (길이 방향 위치 t = 0~1, 반지름 비율 ρ = 0~1) 로 정규화해 두면 직경마다 표의 L·D 에 맞춰 늘려 쓴다(도면 상세도는 'S = NONE' 척도 없음).
반환: dict(table={직경번호: {D, L, T, 주철근 개수, 띠철근 개수}}, profile=[(t, ρ) …]) — 못 읽으면 빈 값."""
import math
import re
import sys

import ezdxf


def _texts(msp):
    out = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            if t:
                out.append((e.dxf.insert[0], e.dxf.insert[1], t))
    return out


def read_table(msp):
    T = _texts(msp)
    heads = [(x, y, t) for x, y, t in T if re.fullmatch(r"D\d{2}", t)]
    if not heads:
        return {}
    # 같은 줄에 가장 많이 놓인 'D##' 글자 = 머리글
    rows = {}
    for x, y, t in heads:
        rows.setdefault(round(y / 50), []).append((x, t))
    hy, hs = max(rows.items(), key=lambda kv: len(kv[1]))
    hs = sorted(hs)
    cols = {int(t[1:]): x for x, t in hs}
    # 줄 이름은 표 머리글 왼쪽·머리글 아래 가까운 곳의 글자만 쓴다(상세도 안의 같은 낱말 글자와 섞이지 않게). 괄호 글자까지 맞춰 구분한다.
    lab = {"D": r"커플러외경\(D\)", "L": r"체결후길이\(L\)", "T": r"덮개\(T\)", "주철근": r"주철근커플러개수", "띠철근": r"띠철근커플러개수"}
    table = {d: {} for d in cols}
    xmin = min(cols.values()) - 700
    xmax = max(cols.values()) + 700
    hy_ = hy * 50.0
    for key, pat in lab.items():
        ly = [y for x, y, t in T if re.fullmatch(pat, t.replace(" ", "")) and xmin - 3000 < x < xmin + 700 and hy_ - 3800 < y < hy_ + 200]
        for y0 in ly:
            cand = [(abs(y - y0), x, t) for x, y, t in T if abs(y - y0) < 150 and xmin <= x <= xmax and re.fullmatch(r"\d+(\.\d+)?", t)]
            for _, x, t in sorted(cand):
                d = min(cols, key=lambda c: abs(cols[c] - x))
                if abs(cols[d] - x) < 420:
                    table[d][key] = float(t)
    return {d: v for d, v in table.items() if v.get("D") and v.get("L")}


def read_profile(msp, samples=40):
    T = _texts(msp)
    title = [(x, y) for x, y, t in T if "COUPLER" in t.upper() and "상세" in t]
    if not title:
        return []
    tx, ty = title[0]
    box = (tx - 1800, tx + 6200, ty - 5200, ty + 400)
    inb = lambda p: box[0] <= p[0] <= box[1] and box[2] <= p[1] <= box[3]
    cent = [e for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-CENT" and inb(e.dxf.start)]
    if not cent:
        return []
    ay = cent[0].dxf.start[1]
    # '체결후 길이' 치수선(가로) 범위
    lt = [(x, y) for x, y, t in T if t.replace(" ", "") == "체결후길이" and inb((x, y))]
    if not lt:
        return []
    lx, ly = lt[0]
    dl = [e for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIM" and abs(e.dxf.start[1] - e.dxf.end[1]) < 1 and abs(e.dxf.start[1] - ly) < 400 and abs(e.dxf.start[0] - e.dxf.end[0]) > 1000 and inb(e.dxf.start)]
    if not dl:
        return []
    xa = min(min(e.dxf.start[0], e.dxf.end[0]) for e in dl)
    xb = max(max(e.dxf.start[0], e.dxf.end[0]) for e in dl)
    # 외곽선 점들: 선(끝점)·호(둘레 표본)
    pts = []
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-BNTB" and inb(e.dxf.start):
            p, q = e.dxf.start, e.dxf.end
            for i in range(0, 11):
                t = i / 10.0
                pts.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        elif e.dxftype() == "ARC" and e.dxf.layer == "CS-BNTB" and inb(e.dxf.center):
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            if a1 < a0:
                a1 += 2 * math.pi
            for i in range(0, 13):
                a = a0 + (a1 - a0) * i / 12.0
                pts.append((e.dxf.center[0] + e.dxf.radius * math.cos(a), e.dxf.center[1] + e.dxf.radius * math.sin(a)))
    up = [(x, y - ay) for x, y in pts if xa - 1 <= x <= xb + 1 and y > ay]
    if not up:
        return []
    # 외경 치수선(세로) = 최대 반지름 한계(그보다 큰 점은 치수선·글자 영향)
    prof = []
    rmax = 0.0
    for i in range(samples + 1):
        x = xa + (xb - xa) * i / samples
        near = [r for xx, r in up if abs(xx - x) <= (xb - xa) / samples * 0.8]
        r = max(near) if near else 0.0
        prof.append((i / samples, r))
        rmax = max(rmax, r)
    if rmax <= 0:
        return []
    return [(round(t, 4), round(r / rmax, 4)) for t, r in prof]


def read(dxf):
    msp = ezdxf.readfile(dxf).modelspace()
    return dict(table=read_table(msp), profile=read_profile(msp))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = read(sys.argv[1])
    for d, v in sorted(r["table"].items()):
        print("D%d" % d, v)
    print("외형 점 수", len(r["profile"]), r["profile"][:6], "...", r["profile"][-3:])
