# -*- coding: utf-8 -*-
"""코핑 철근 일반 생성기(RULES G21): 코핑구조도 dxf + 코핑 재료표만으로 코핑 철근 전체를 만든다.
주철근(coping_general.build_main_bars) + 스터럽(build_stirrups) + 고리·갈고리·타이(coping_shear). 좌표·개수를 코드에 박지 않는다.
재료표: DD-09 결정에 따라 교각도(17) 코핑 재료표. 출력 JSON 은 기존 daehoji_coping_bars.json 과 같은 모양(rhino/10b_build_coping_f3.py 가 읽음).
사용: python coping_build.py [코핑구조도.dxf] [--out 경로] [--compare]
  --compare : 기존 대호지 전용 생성기 결과(data/daehoji_coping_bars.json)와 전체 비교"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import coping_general as G
import coping_shear as SH

DATA = os.path.join(HERE, "..", "data")


def build(dxf=G.DXF):
    table = SH.table_from_coping_17()
    msp = CR.load(dxf)
    views = CR.read_views(msp)
    poly = G.front_profile(views["정면도"])
    width = views["단면 B-B"]["bbox"][2] - views["단면 B-B"]["bbox"][0]
    w1, w2 = G.section_w(msp, views)
    main, l1 = G.build_main_bars(dxf)
    st, l2 = G.build_stirrups(dxf)
    lh, l3 = SH.build_loops_hooks(dxf, table)
    tie, l4 = SH.build_ties(dxf, table)
    bars = main + st + lh + tie
    marks = {b["mark"] for b in bars}
    miss = [m for m in table if m not in marks]
    log = l1 + l2 + l3 + l4
    if miss:
        raise SystemExit("재료표 마크 중 생성되지 않은 것: %s — 멈춤" % miss)
    # 개수 검증: 마크별 본수(스터럽은 박스 열 포함) = 표 개수
    cnt = {}
    for b in bars:
        cnt[b["mark"]] = cnt.get(b["mark"], 0) + 1
    bad = [(m, cnt[m], table[m]["n"]) for m in table if cnt.get(m) != table[m]["n"]]
    if bad:
        raise SystemExit("마크별 개수가 표와 다름: %s — 멈춤" % bad)
    return {"bars": bars, "notes": log, "coping": {"profile_s_z": [list(p) for p in poly], "width": width}, "w1": w1, "w2": w2}, log


def main():
    dxf = G.DXF
    argv = list(sys.argv[1:])
    if "--out" in argv:
        i = argv.index("--out")
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("--")]
    if args:
        dxf = args[0]
    out, log = build(dxf)
    for l in log:
        print(" ", l)
    print("전체 %d본, 마크 %d개 (재료표 마크 전부, 마크별 개수 = 표)" % (len(out["bars"]), len({b["mark"] for b in out["bars"]})))
    path = os.path.join(DATA, "daehoji_coping_bars_general.json")
    if "--out" in sys.argv:
        path = sys.argv[sys.argv.index("--out") + 1]
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    print("->", path)
    if "--compare" in sys.argv:
        old = json.load(open(G.OLD, encoding="utf-8"))
        r = 0
        for m in sorted({b["mark"] for b in out["bars"]}, key=lambda x: int(x[1:])):
            r = G.compare_pieces(out["bars"], {m}) or r
        print("기존(대호지 전용) 대비 전체 비교:", "일치" if not r else "다름", "(기존 %d본 / 새 %d본)" % (len(old["bars"]), len(out["bars"])))
        return 1 if r else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
