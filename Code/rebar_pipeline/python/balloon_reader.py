# -*- coding: utf-8 -*-
"""철근 번호 풍선(마크 + 직경)을 도면에서 읽는다 — 풍선이 블록이든 분해돼 있든 읽는다(2026-11-16, 사용자: 도면마다 풍선 모양이 달라 최대한 변화에 맞춰야 함).
읽는 형태(위에서부터 시도, 같은 풍선은 한 번만):
  A. 블록 삽입(INSERT)에 속성 RB_NO·RB_DIA 가 붙은 풍선 — 블록 이름이 무엇이든 속성으로 판단(CSBNUM1-ST·CSBNUM1-FITT·CSBNUM1 …)
  B. 분해된 풍선: 마크 글자(A12·C3-1 처럼 영문 1~2자+숫자) 둘레에 작은 원(반지름 ≤ 700)이 있는 것 — 원 중심과 글자 위치가 가까움
  C. 원이 없는 풍선: 'H25 @ 250' 같은 직경 글자 바로 옆(같은 높이 근처)의 마크 글자
반환: [dict(mark, dia, x, y, form)] — x·y 는 풍선(원) 중심 또는 삽입점(지시선이 붙는 점)
사용: balloons(msp)"""
import math
import re

MARK = re.compile(r"^[A-Z]{1,2}\d{1,3}(-\d{1,2})?$")
DIA = re.compile(r"^[HDS]\s?\d{1,2}(\s*@\s*\d+)?(\s*\(.*\))?$")


def _text(e):
    return (e.dxf.text if e.dxftype() == "TEXT" else e.text).replace("\n", " ").strip()


def balloons(msp):
    out = []
    seen = set()
    # A. 속성이 있는 블록 삽입(이름 무관)
    for e in msp:
        if e.dxftype() == "INSERT" and e.attribs:
            at = {a.dxf.tag: a.dxf.text.strip() for a in e.attribs}
            mk = at.get("RB_NO")
            if mk:
                key = (round(e.dxf.insert.x), round(e.dxf.insert.y), mk)
                if key not in seen:
                    seen.add(key)
                    out.append(dict(mark=mk, dia=at.get("RB_DIA", ""), x=e.dxf.insert.x, y=e.dxf.insert.y, form="block"))
    # B·C. 분해된 풍선: 글자 + 원
    texts, circles, arcs = [], [], []
    for e in msp:
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"):
            s = _text(e)
            if s:
                texts.append((e.dxf.insert.x, e.dxf.insert.y, s))
        elif t == "CIRCLE" and e.dxf.radius <= 700:
            circles.append((e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
        elif t == "ARC" and e.dxf.radius <= 700:
            arcs.append((e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
    rings = circles + arcs
    marks = [(x, y, s) for x, y, s in texts if MARK.match(s)]
    dias = [(x, y, s) for x, y, s in texts if DIA.match(s)]
    have = {(round(b["x"] / 50), round(b["y"] / 50)) for b in out}
    for x, y, s in marks:
        ring = None
        best = 1e18
        for cx, cy, r in rings:
            d = math.hypot(cx - x, cy - y)
            if d <= r * 1.3 + 60 and d < best:
                best, ring = d, (cx, cy, r)
        if ring:
            cx, cy = ring[0], ring[1]
            if (round(cx / 50), round(cy / 50)) in have:
                continue
            dia = ""
            bd = 1e18
            for dx, dy, ds in dias:
                d = math.hypot(dx - cx, dy - cy)
                if d < 1800 and d < bd:
                    bd, dia = d, ds
            have.add((round(cx / 50), round(cy / 50)))
            out.append(dict(mark=s, dia=dia, x=cx, y=cy, form="exploded"))
    return out


if __name__ == "__main__":
    import sys

    import ezdxf
    sys.stdout.reconfigure(encoding="utf-8")
    m = ezdxf.readfile(sys.argv[1]).modelspace()
    b = balloons(m)
    import collections
    print("풍선", len(b), dict(collections.Counter(x["form"] for x in b)))
    for x in b[:8]:
        print(x)
