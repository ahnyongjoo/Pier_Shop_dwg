# -*- coding: utf-8 -*-
"""재료표 형식 번호를 '표준 형식'으로 바꾼다(2026-11-13).
형식 번호(I~XX)의 뜻은 시트마다 다르지만, 범례 형상 아이콘은 표준 블록(CSBSHPE-*)이라 같은 모양이면 같은 블록이다.
그래서 행마다 (범례 블록의 모양, 그 행의 치수 개수)로 표준 형식을 정한다. 표준 형식 = 이 프로젝트가 처음 만든 곡천교 도면 세트의 번호 체계(코핑·기둥·기초 코드와 형식 해석표가 쓰는 번호).
  원이 있는 닫힌 모양                                   → VIII  (원형 띠철근)
  닫힌 사각(선 4개)                                      → VI    (수평 닫힌 고리)
  열린 3구간, 가로세로비 ≤ 3                              → V     (수직 전단철근 ㄷ 한 쌍)
  꺾임 구간 4개 이상(비스듬한 구간·호 포함), 치수 4개        → VII   (꺾임 철근)   (비스듬한 구간 6개 이상 = IX 갈고리형)
  열린 3구간, 가로세로비 > 3:
      치수 0개 → I,  치수 2개: 다리 작은 아이콘(높이 ≤ 320) → II, 큰 아이콘 → III,  치수 3개 → IV,  치수 4개 → IX
위 규칙으로 정할 수 없는 모양은 바꾸지 않는다(원래 번호 그대로, 표 행에 type_canon = None).
이 시트의 범례 블록이 곡천교 기준 범례(data/shape_reference.json 의 번호→블록 표)와 같으면 번호가 이미 표준이므로 그대로 둔다.
환경변수 CANON=1 일 때만 table_generic.read_rows / text_table_reader.read_tables 가 이 변환을 적용한다.
사용: python shape_canon.py <교각 시트 dxf>"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shape_from_block as SB  # noqa: E402

REF = os.path.join(HERE, "..", "data", "shape_reference.json")
_CACHE = {}


def legend_blocks(path):
    key = os.path.abspath(path)
    if key not in _CACHE:
        try:
            _CACHE[key] = SB.read(path)
        except Exception:
            _CACHE[key] = {}
    return _CACHE[key]


def is_reference(path):
    """범례의 (번호→블록)이 기준 범례(곡천교 도면 세트)와 같으면 True — 번호가 이미 표준."""
    try:
        ref = json.load(open(REF, encoding="utf-8"))["blocks"]
    except Exception:
        return False
    F = legend_blocks(path)
    if not F:
        return False
    return all(ref.get(t) == v["block"] for t, v in F.items())


def canon_of(f, ndims, n=0, dims=None, L=None):
    """범례 특징 f(shape_from_block.features 결과)·치수 개수·본수 n 으로 표준 형식을 정한다. 정할 수 없으면 None.
    열린 3구간 직선형(다리 달린 직선): 치수 0개 → I.  본수 20개 이하(긴 주철근형) → 치수 2개 II, 3개 이상 IV.  본수 21개 이상(짧은 철근 여러 개) → III.
    (같은 블록이라도 긴 주철근인지 짧은 철근인지는 개수로 갈린다 — 코핑 코드가 쓰는 구분과 같음)"""
    if f["circle"]:
        return "VIII"
    if f["closed"] and f["n_line"] == 4 and f["hor"] == 2 and f["ver"] == 2:
        return "VI"
    if (not f["closed"]) and f["n_arc"] == 0 and f["n_line"] == 3 and f["hor"] == 1 and f["ver"] == 2:
        wh = max(f["w"], f["h"]) / max(1.0, min(f["w"], f["h"]))
        if wh <= 3.0:
            return "V"
        if ndims == 0:
            return "I"
        if ndims == 4:                      # 치수 4개: 작은 아이콘(높이 ≤ 320) = 한쪽 끝 2단 갈고리 형(IX), 큰 아이콘 = 양 끝 다리 + 겹침 J(IV 와 같은 다리 철근)
            return "IX" if f["h"] <= 320 else "IV"
        if ndims == 2 and dims and L and dims[1]:                 # 다리 개수는 아이콘이 아니라 재료표 길이로 정한다: L ≈ A + B → 한쪽 다리(II), L ≈ A + 2B → 양쪽 다리(III)
            k = (L - dims[0]) / float(dims[1])
            if abs(k - 1.0) <= 0.15:
                return "II"
            if abs(k - 2.0) <= 0.15:
                return "III"
        if n and n > 20:
            return "III"
        return "II" if ndims == 2 else ("IV" if ndims == 3 else None)
    if (not f["closed"]) and f["n_line"] + f["n_arc"] >= 4 and f["skew"] >= 1 and ndims == 4:
        return "IX" if f["skew"] >= 6 else "VII"
    return None


def canon_type(path, sheet_type, ndims, n=0, dims=None, L=None):
    """시트의 형식 번호 → 표준 형식(없으면 원래 번호)."""
    if is_reference(path):
        return sheet_type
    f = legend_blocks(path).get(sheet_type)
    if not f:
        return sheet_type
    c = canon_of(f, ndims, n, dims, L)
    return c or sheet_type


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = sys.argv[1]
    print("기준 범례와 같음" if is_reference(p) else "기준 범례와 다름 — 형식 번호 변환 적용")
    for t, f in legend_blocks(p).items():
        print(t, f["block"], {(d, nn): canon_of(f, d, nn) for d in (0, 2, 3, 4) for nn in (10, 60)})


_BUSY = [False]


def _dims_by_mark(path):
    """TT.read_tables 처럼 dims 가 비어 있는 행을 위해 table_generic 이 읽은 (치수 개수, 치수 목록, 표 길이)를 마크별로 가져온다."""
    if _BUSY[0]:
        return {}
    _BUSY[0] = True
    try:
        import table_generic as TG
        out = {}
        for r in TG.read_rows(path):
            dm = [v for v in (r.get("dims") or []) if v is not None]
            out[r["mark"]] = (len(dm), dm, r.get("L_mm"))
        return out
    except Exception:
        return {}
    finally:
        _BUSY[0] = False


def apply_rows(path, rows):
    """재료표 행 목록의 type 을 표준 형식으로 바꾼다(원래 번호는 type_sheet). 환경변수 CANON=1 이고 이 시트 범례가 기준 범례와 다를 때만."""
    if os.environ.get("CANON") != "1" or _BUSY[0] or not isinstance(path, (str, os.PathLike)):
        return rows
    path = str(path)
    if is_reference(path):
        return rows
    nd_map = None
    for r in rows:
        t = r.get("type")
        if not t:
            continue
        dm = r.get("dims")
        if isinstance(dm, list):
            dl = [v for v in dm if v is not None]
            nd, L = len(dl), r.get("L_mm")
        else:
            if nd_map is None:
                nd_map = _dims_by_mark(path)
            nd, dl, L = nd_map.get(r.get("mark"), (0, [], None))
        c = canon_type(path, t, nd, r.get("n") or 0, dl, L)
        if c != t:
            r["type_sheet"] = t
            r["type"] = c
    return rows
