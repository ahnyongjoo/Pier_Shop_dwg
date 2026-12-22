# -*- coding: utf-8 -*-
"""철근 형상 칸(RebarDimDetail_*.dxf) 라이브러리: 형상 번호 N × 변형 k 의 블록 'N_k' 에 꺾은선(호는 bulge)이 들어 있다.
철근 한 가닥의 단면·평면·입면 윤곽(중심선 꺾은선)을 받아 '굽힘 각도 순서'로 형상 번호를 고르고, 그 철근이 놓인 방향에 가장 가까운 변형을 고른다.
교량·마크 이름은 코드에 없다(굽힘 순서만 비교). 라이브러리 경로는 data/detail_inputs.json 의 "icon_library" 또는 환경변수 ICON_LIB."""
import json
import math
import os
import re
from pathlib import Path

import ezdxf

HERE = Path(__file__).resolve().parent
_LIB = None
DEFAULT_LIB = str(HERE.parent / "data" / "RebarDimDetail_2024.07.29.dxf")  # 저장소에 함께 넣은 철근 형상 기호 도면(환경 변수 ICON_LIB 로 바꿀 수 있음)


def lib_path():
    p = os.environ.get("ICON_LIB")
    if p:
        return p
    try:
        cfg = json.loads((HERE.parent / "data" / "detail_inputs.json").read_text(encoding="utf-8"))
        if cfg.get("icon_library"):
            return cfg["icon_library"]
    except Exception:
        pass
    return DEFAULT_LIB


def _bulge_pts(p0, p1, b, n=12):
    """bulge(= tan(θ/4)) 호를 점열로."""
    if abs(b) < 1e-9:
        return [p1]
    th = 4.0 * math.atan(b)
    cx, cy = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
    chord = math.dist(p0, p1)
    r = chord / (2.0 * math.sin(abs(th) / 2.0))
    d = r * math.cos(abs(th) / 2.0)
    ux, uy = (p1[0] - p0[0]) / chord, (p1[1] - p0[1]) / chord
    nx, ny = -uy, ux
    sgn = 1.0 if b > 0 else -1.0
    ccx, ccy = cx + sgn * nx * d, cy + sgn * ny * d
    a0 = math.atan2(p0[1] - ccy, p0[0] - ccx)
    out = []
    for k in range(1, n + 1):
        a = a0 + th * k / n
        out.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return out


def poly_points(e):
    pts = list(e.get_points("xyb"))
    out = [(pts[0][0], pts[0][1])]
    for i in range(len(pts) - 1):
        out += _bulge_pts((pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1]), pts[i][2])
    return out


def _q(a):
    return int(round(a / 15.0)) * 15


def bends_from_segs(segs):
    """segs = [("line", (x0,y0), (x1,y1)) | ("arc", (x0,y0), (x1,y1), 부호 있는 회전각°, 시작 접선 방향°)] → (굽힘 목록(부호 있는 회전각°, 호는 호 각도, 직선-직선 모서리는 방향 차), 시작 방향°)."""
    bends, prev_h, first_h = [], None, None
    for sg in segs:
        if sg[0] == "line":
            h = math.degrees(math.atan2(sg[2][1] - sg[1][1], sg[2][0] - sg[1][0]))
            if first_h is None:
                first_h = h
            if prev_h is not None:
                t = (h - prev_h + 180.0) % 360.0 - 180.0
                if abs(t) > 1.0:
                    bends.append(t)
            prev_h = h
        else:
            sweep, h0 = sg[3], sg[4]
            if first_h is None:
                first_h = h0
            if prev_h is not None:
                t = (h0 - prev_h + 180.0) % 360.0 - 180.0
                if abs(t) > 1.0:
                    bends.append(t)
            if bends and sg is not None and prev_h is not None and False:
                pass
            bends.append(sweep)
            prev_h = h0 + sweep
    # 연속한 같은 방향 호·모서리는 그대로 두되 90° 이하 조각이 이어지면(호를 잘게 쪼갠 도형) 합친다
    out = []
    for b in bends:
        if out and (b > 0) == (out[-1] > 0) and abs(b) < 60.0 and abs(out[-1]) < 60.0 and False:
            out[-1] += b
        else:
            out.append(b)
    return out, (first_h if first_h is not None else 0.0)


def poly_segs(e):
    """LWPOLYLINE(꼭짓점 + bulge) → segs."""
    pts = list(e.get_points("xyb"))
    out = []
    for i in range(len(pts) - 1):
        p0, p1, b = (pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1]), pts[i][2]
        if abs(b) < 1e-9:
            out.append(("line", p0, p1))
        else:
            th = 4.0 * math.atan(b)
            chord = math.dist(p0, p1)
            ch = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
            h0 = math.degrees(ch - th / 2.0)                  # 호 시작 접선 = 현 방향 − θ/2
            out.append(("arc", p0, p1, math.degrees(th), h0))
    return out


def load():
    global _LIB
    if _LIB is not None:
        return _LIB
    doc = ezdxf.readfile(lib_path())
    items = []
    for b in doc.blocks:
        m = re.fullmatch(r"(\d+)[_-](\d+)", b.name)
        if not m:
            continue
        pl = [e for e in b if e.dxftype() == "LWPOLYLINE"]
        if not pl:
            continue
        segs = poly_segs(max(pl, key=lambda e: len(e)))
        bends, h0 = bends_from_segs(segs)
        items.append(dict(name=b.name, shape=int(m.group(1)), var=int(m.group(2)), bends=[_q(x) for x in bends], head=h0))
    _LIB = (doc, items)
    return _LIB


def pick(segs):
    """철근 한 가닥의 윤곽 segs(bar_segments 결과를 위 형식으로 바꾼 것) → 라이브러리 블록 이름(없으면 None).
    굽힘 순서가 같은(철근을 반대 끝에서 읽은 것 포함) 후보 중 시작 방향이 가장 가까운 변형."""
    if not segs:
        return None
    bends, h0 = bends_from_segs(segs)
    bq = [_q(x) for x in bends]
    rsegs = []
    for sg in reversed(segs):                                   # 반대 끝에서 읽기
        if sg[0] == "line":
            rsegs.append(("line", sg[2], sg[1]))
        else:
            rsegs.append(("arc", sg[2], sg[1], -sg[3], sg[4] + sg[3] + 180.0))
    rb, rh = bends_from_segs(rsegs)
    rq = [_q(x) for x in rb]
    doc, items = load()
    best, bd = None, None
    for seq, hh in ((bq, h0), (rq, rh)):
        for it in items:
            if it["bends"] != seq:
                continue
            dh = abs((hh - it["head"] + 180.0) % 360.0 - 180.0)
            if bd is None or dh < bd:
                best, bd = it, dh
    return best["name"] if best else None


def from_bar_segments(segs):
    """rebar_detail_drawing.bar_segments 결과(dict 목록) → pick() 용 segs."""
    out = []
    for g in segs:
        if g["type"] == "line":
            out.append(("line", g["p0"], g["p1"]))
        else:
            sweep = (g["a1"] - g["a0"]) % 360.0
            if not g["ccw"]:
                sweep = -((g["a0"] - g["a1"]) % 360.0)
            h0 = g["a0"] + (90.0 if g["ccw"] else -90.0)
            out.append(("arc", g["p0"], g["p1"], sweep, h0))
    return out


def import_block(doc, name):
    """블록 name 과 mini-bar(틀)을 doc 으로 가져온다(이미 있으면 그대로)."""
    from ezdxf.addons.importer import Importer
    src, _ = load()
    need = [n for n in (name, "mini-bar") if n in src.blocks and n not in doc.blocks]
    if need:
        imp = Importer(src, doc)
        for n in need:
            imp.import_block(n)
        imp.finalize()
