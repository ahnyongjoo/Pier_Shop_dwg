# -*- coding: utf-8 -*-
"""한 도면(dxf)에 교각이 여러 개 위아래로 쌓여 있을 때 교각별 dxf 로 자른다 (곡천교 교각도 시험 2026-11-09, 특정 교량·마크를 코드에 쓰지 않음).
  1) 재료표 글자(층 CS-TABL-TEX2)의 첫 마크가 가장 많이 놓인 x 열에서, 같은 마크가 놓인 y 들 = 표 하나씩(table_generic 과 같은 마크 규칙)
  2) 표 사이 간격 = 시트 간격(최소 간격). 요소 밀도가 가장 낮은 위상(시트 사이 빈 구간)을 자르는 선으로 정한다.
  3) 시트 하나 = 그 선 사이의 y 구간. 구간 밖 요소를 지운 dxf 를 <출력>/<이름>_표N.dxf 로 저장(N = 위에서부터 1).
사용: python sheet_split.py <복원 dxf> <출력 폴더>   (출력: 파일 목록 json 도 같이)"""
import collections
import json
import re
import sys
from pathlib import Path

import ezdxf

LAYER_TABLE_TEXT = "CS-TABL-TEX2"
MARK_RE = re.compile(r"^[A-Z]{1,2}\d+$")


def _plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


def _y(e):
    t = e.dxftype()
    try:
        if t == "LINE":
            return e.dxf.start[1]
        if t in ("CIRCLE", "ARC"):
            return e.dxf.center[1]
        if t == "LWPOLYLINE":
            return e.get_points()[0][1]
        if t in ("TEXT", "MTEXT", "INSERT", "POINT"):
            return (e.dxf.insert if t != "POINT" else e.dxf.location)[1]
        if t == "POLYLINE":
            return e.vertices[0].dxf.location[1]
        if t == "HATCH":
            return e.paths[0].vertices[0][1] if e.paths and hasattr(e.paths[0], "vertices") and e.paths[0].vertices else None
    except Exception:
        return None
    return None


def table_ys(msp):
    """재료표 마크 열의 y 목록(위 -> 아래)."""
    tx = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer == LAYER_TABLE_TEXT:
            t = _plain(e.text if e.dxftype() == "MTEXT" else e.dxf.text)
            if MARK_RE.match(t):
                tx.append((t, e.dxf.insert[0], e.dxf.insert[1]))
    cnt = collections.Counter(t for t, x, y in tx)
    first = max(cnt, key=lambda m: (cnt[m], -len(m)))           # 가장 여러 번 나오는 마크(표마다 있는 마크)
    col = collections.Counter(round(x) for t, x, y in tx if t == first).most_common(1)[0][0]
    return sorted({round(y) for t, x, y in tx if t == first and abs(x - col) < 200}, reverse=True), first


def split(src, out_dir):
    doc = ezdxf.readfile(src)
    msp = doc.modelspace()
    ys, first = table_ys(msp)
    if len(ys) < 2:
        return [{"table": 1, "file": str(src), "note": "표 1개 — 자르지 않음"}]
    # 인접 표 간격의 최대공약(근사) = 시트 간격: 가장 작은 간격
    gaps = sorted(a - b for a, b in zip(ys, ys[1:]))
    step = gaps[0]
    hist = collections.Counter()
    for e in msp:
        y = _y(e)
        if y is None or not (ys[-1] - step < y < ys[0] + step):
            continue
        hist[int(((y - ys[0]) % step) // (step / 50.0))] += 1
    # 가장 빈 연속 구간의 가운데 = 자르는 위상
    bins = [hist.get(i, 0) for i in range(50)]
    best, bi = None, 0
    for i in range(50):
        s = sum(bins[(i + k) % 50] for k in range(4))
        if best is None or s < best:
            best, bi = s, i
    cut = ys[0] + (bi + 2) * (step / 50.0)                         # 위쪽 경계(구간 가운데)
    res = []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for k, y0 in enumerate(ys, 1):
        # 위쪽 경계 = 표 y0 보다 위에서 cut 위상이 되는 가장 가까운 값
        phase = (cut - ys[0]) % step
        top = y0 + phase
        if top - y0 > step / 2:                                    # 위상이 반 간격보다 크면 한 칸 내림(표가 구간 위쪽에 놓이도록)
            top -= step
        lo = top - step
        d2 = ezdxf.readfile(src)
        m2 = d2.modelspace()
        drop = [e for e in m2 if (lambda yy: yy is not None and not (lo < yy <= top))(_y(e))]
        for e in drop:
            m2.delete_entity(e)
        f = out_dir / ("%s_표%d.dxf" % (Path(src).stem, k))
        d2.saveas(str(f))
        res.append({"table": k, "y_table": y0, "y_range": [round(lo), round(top)], "removed": len(drop), "file": str(f)})
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = split(sys.argv[1], sys.argv[2])
    Path(sys.argv[2], "sheet_split.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in r:
        print(x)
