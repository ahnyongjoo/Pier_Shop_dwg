# -*- coding: utf-8 -*-
"""일반도의 '말뚝좌표' 표(교각별 좌측·우측 기둥(말뚝)의 X·Y)를 읽는다(2026-11-16, 대호지교). 교량·교각 값은 코드에 없다.
표 모양: 제목 '말뚝좌표', 머리글 줄에 '좌측'·'우측', 그 아래 'NO.'·'X'·'Y'·'X'·'Y', 이어서 교각 이름(P\d+) 줄마다 숫자 4개(좌 X·좌 Y·우 X·우 Y).
머리글 'X'·'Y' 의 가로 위치에 가장 가까운 열로 값을 넣는다(다른 글자가 같은 줄에 끼어도 열로 구분).
반환: {교각 이름: dict(left=(X, Y), right=(X, Y))}  (도면 단위 그대로, 한국 좌표 X=북·Y=동)
사용: python pile_coords_read.py <일반도 dxf>"""
import json
import re
import sys

import ezdxf

NUM = re.compile(r"^-?\d{3,}\.\d+$")


def read(dxf):
    msp = ezdxf.readfile(dxf).modelspace()
    T = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT"):
            s = (e.dxf.text if e.dxftype() == "TEXT" else e.text).replace("\n", " ").strip()
            if s:
                T.append((e.dxf.insert.x, e.dxf.insert.y, s))
    out = {}
    for hx, hy, hs in [t for t in T if t[2].replace(" ", "") == "말뚝좌표"]:
        near = [t for t in T if abs(t[0] - hx) < 16000 and -9000 < t[1] - hy < 800]
        xs = [t for t in near if t[2] == "X"]
        ys = [t for t in near if t[2] == "Y"]
        if len(xs) < 2 or len(ys) < 2:
            continue
        hdr_y = max(t[1] for t in xs + ys)
        cols = sorted((t[0], t[2]) for t in near if t[2] in ("X", "Y") and abs(t[1] - hdr_y) < 60)
        if len(cols) != 4:
            continue
        for nx, ny, nm in near:
            if re.fullmatch(r"P\d+", nm) and ny < hdr_y - 30:
                vals = {}
                for x, y, s in near:
                    if abs(y - ny) < 60 and NUM.match(s):
                        ci = min(range(4), key=lambda i: abs(cols[i][0] - x))
                        vals[ci] = float(s)
                if len(vals) == 4:
                    out[nm] = dict(left=(vals[0], vals[1]), right=(vals[2], vals[3]))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(read(sys.argv[1]), ensure_ascii=False, indent=1))
