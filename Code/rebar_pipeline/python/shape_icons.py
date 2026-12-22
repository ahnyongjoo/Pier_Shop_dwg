# -*- coding: utf-8 -*-
"""번호 풍선 옆 철근 모양 기호(블록 CSBSHPE-*)에서 마크별 모양 코드를 읽는다 — '형상은 정면도의 번호 아래 모양을 참조'(사용자 결정 D3, 2026-11-11).
기호는 풍선 삽입점 + (1200, -60)(도면 단위 mm, 1:60 기준)에 놓인다. 마크 번호·교량 값을 코드에 쓰지 않는다.
코드(곡천교 도면 세트): A00 직선, B00 직선 + 한쪽 다리, D00 직선 + 양쪽 다리(같은 방향), C01-C 직선 + 한쪽 끝 굽힘(호 + 다리), G14 꺾임 4구간, H07 상자(⊔ + ㄷ),
H08 닫힌 직사각, G57 직선 + 양끝 2단 갈고리, I05 원(띠철근), G65 띠철근(원) 변형, G146 한쪽 90° 다리 + 반대쪽 180° 갈고리.
사용: icon_codes(dxf) -> {마크: 코드}   (한 마크에 기호가 여러 종류면 가장 많은 것)"""
import collections
import math
import sys

import ezdxf


def icon_codes(dxf):
    msp = ezdxf.readfile(dxf).modelspace()
    ents = list(msp)
    shp = [e for e in ents if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBSHPE")]
    out = collections.defaultdict(collections.Counter)
    for e in ents:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1"):
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            mk = a.get("RB_NO")
            if not mk:
                continue
            bx, by = e.dxf.insert[0], e.dxf.insert[1]
            c = [(math.hypot(s.dxf.insert[0] - (bx + 1200), s.dxf.insert[1] - (by - 60)), s) for s in shp]
            if not c:
                continue
            d, s = min(c, key=lambda t: t[0])
            if d < 60:
                out[mk][s.dxf.name.replace("CSBSHPE-", "").replace("-ST", "")] += 1
    return {mk: cnt.most_common(1)[0][0] for mk, cnt in out.items()}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for k, v in sorted(icon_codes(sys.argv[1]).items()):
        print(k, v)
