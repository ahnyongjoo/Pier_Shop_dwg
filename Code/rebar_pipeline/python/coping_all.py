# -*- coding: utf-8 -*-
"""코핑 철근 생성기 묶음 실행(RULES G27·G28): 양끝 꺾임(coping_c) + 상부 직선·다리(coping_top) -> JSON + .3dm.
사용: python coping_all.py <도면1 복원.dxf> <도면3 복원.dxf> <출력.3dm> [출력.json]"""
import json
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coping_c as C
import coping_top as T
import coping_cross as X
import coping_stirrup as S
import coping_reader as CR
import coping_general as G

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p1, p3, out = sys.argv[1:4]
    bars, log, bad, info = C.build(p1, p3)
    b2, l2, bad2, _ = T.build(p1, p3)
    bars += b2
    b3, l3, bad3 = X.build(p1, p3, skip_marks={b['mark'] for b in bars})
    bars += b3
    l2 = l2 + l3
    b4, l4, _ = S.build(p1, p3, main_dia=28.6)
    bars += b4
    l2 = l2 + l4
    for l in log + l2:
        print(" ", l)
    done = {b["mark"] for b in bars}
    for k, v in {**bad, **bad2}.items():
        if k not in done:
            print("  못 만듦", k, v)
    print("철근", len(bars), "본, 마크", sorted(done, key=lambda s: int(s[1:])))
    msp = CR.load(p1)
    fv = CR.read_views(msp)[CR.VIEW["front"]]
    wd = max(c["bbox"][2] - c["bbox"][0] for c in CR.conc_components(msp) if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000)
    C.write_3dm(bars, G.front_profile(fv), wd, out)
    if len(sys.argv) > 4:
        json.dump({"bars": bars, "notes": log + l2}, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False)
    print("->", out)
