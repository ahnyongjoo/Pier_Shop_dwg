# -*- coding: utf-8 -*-
"""이미 합성된 풍선 블록(CSBNUM1-ST) 삽입을 밑줄 길이만큼 늘려(xscale) 밑줄 양 끝이 지시선 붙는 점으로 읽히게 한다(2026-11-18, 운곡교 C7).
사용: python patch_balloon_underline.py <복원 dxf> ..."""
import sys
import ezdxf
sys.stdout.reconfigure(encoding="utf-8")
for f in sys.argv[1:]:
    d = ezdxf.readfile(f); m = d.modelspace()
    ul = [(min(e.dxf.start.x, e.dxf.end.x), max(e.dxf.start.x, e.dxf.end.x), e.dxf.start.y) for e in m if e.dxftype() == "LINE" and abs(e.dxf.start.y - e.dxf.end.y) < 1 and abs(e.dxf.start.x - e.dxf.end.x) > 300]
    n = 0
    for e in m:
        if e.dxftype() == "INSERT" and e.dxf.name == "CSBNUM1-ST":
            x, y = e.dxf.insert.x, e.dxf.insert.y
            c = [u for u in ul if abs(u[0] - x) < 2 and abs(u[2] - y) < 2]
            if c:
                e.dxf.xscale = max(1.0, max(u[1] - u[0] for u in c)); n += 1
    d.saveas(f); print(f.split("\\")[-1], "풍선", n)
