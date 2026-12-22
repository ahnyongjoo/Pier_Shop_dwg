# -*- coding: utf-8 -*-
"""TEXT 로 그려진 철근 재료표 읽기(RULES G24). 선·블록 없이 글자 위치만으로 표를 복원한다.
  1) 머리글 행: '번 호' 글자를 기준으로 표가 몇 개 나란히 있는지(왼쪽·오른쪽 표) 찾고, 그 행의 글자 x 가 열 위치.
  2) 데이터 행: 같은 y 의 글자를 열에 배정(글자 정렬점 기준 가장 가까운 열). 마크 모양(C1, UA1, P3 …)인 행만 철근 행.
  3) 형식·직경 칸의 '"'(같음 표시)는 위 행 값을 이어받는다.
출력: [{'mark','type','dia','n','dims':{'A':..}, 'angles':{'X1':..}, 'length', 'total', 'table'}]  치수는 mm(표는 m 3자리).
소계·총계 행과 커플러 표는 읽지 않는다. 읽은 결과를 만들 수 없는 것은 값 None 으로 두고 멈추지 않으며, 호출한 쪽이 검사한다."""
import collections
import re

import ezdxf

LAYER_TABLE_TEXT = "CS-TABL-TEX2"
MARK_RE = re.compile(r"^[A-Z]{1,2}\d+$")
HEAD_ALIAS = {"번호": "mark", "형식": "type", "직경": "dia", "개수": "n", "길이": "length", "총길이": "total",
              "단위중량": "unit_w", "총중량": "total_w", "J": "J", "R": "R", "X1(º)": "X1", "X2(º)": "X2"}
DIM_COLS = ("A", "B", "C", "D", "E")


def _pos(e):
    if e.dxf.halign or e.dxf.valign:
        p = e.dxf.align_point
    else:
        p = e.dxf.insert
    return p.x, p.y


def _num(s):
    s = s.replace(",", "").replace("°", "").replace("º", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def texts(msp, layer=LAYER_TABLE_TEXT):
    out = []
    for e in msp:
        if e.dxftype() == "TEXT" and e.dxf.layer == layer:
            x, y = _pos(e)
            out.append((round(y), x, e.dxf.text.strip()))
    return out


def read_tables(path_or_msp):
    msp = ezdxf.readfile(path_or_msp).modelspace() if isinstance(path_or_msp, str) else path_or_msp
    T = texts(msp)
    heads = sorted((y, x) for y, x, t in T if t.replace(" ", "") == "번호")
    tables = []
    for y0, x0 in sorted(heads, key=lambda h: (-h[0], h[1])):
        tables.append({"y": y0, "x0": x0})
    # 같은 머리글 행의 표들: x 순으로 폭 결정
    rows = []
    byy = collections.defaultdict(list)
    for y, x, t in T:
        byy[y].append((x, t))
    out = []
    for ti, tb in enumerate(tables):
        same = sorted(h["x0"] for h in tables if abs(h["y"] - tb["y"]) < 5)
        k = same.index(tb["x0"])
        xlo = tb["x0"] - 600
        xhi = same[k + 1] - 600 if k + 1 < len(same) else 1e12
        cols = []
        for x, t in sorted(byy[tb["y"]]):
            if xlo <= x < xhi:
                key = HEAD_ALIAS.get(t.replace(" ", ""), t.replace(" ", ""))
                if key in DIM_COLS or key in ("R", "J", "X1", "X2", "mark", "type", "dia", "n", "length", "total"):
                    cols.append((x, key))
                elif key.startswith("X1"):
                    cols.append((x, "X1"))
                elif key.startswith("X2"):
                    cols.append((x, "X2"))
        if not cols:
            continue
        last_type = last_dia = None
        for y in sorted(byy, reverse=True):
            if y >= tb["y"] - 100:
                continue
            cells = {}
            for x, t in byy[y]:
                if xlo <= x < xhi:
                    key = min(cols, key=lambda c: abs(c[0] - x))[1]
                    cells.setdefault(key, []).append((x, t))
            m = cells.get("mark")
            if not m or not MARK_RE.match(m[0][1]):
                continue
            g = lambda k: cells[k][0][1] if k in cells else None
            ty, di = g("type"), g("dia")
            if ty == '"':
                ty = last_type
            if di == '"':
                di = last_dia
            last_type, last_dia = ty, di
            n = _num(g("n") or "")
            dims = {}
            for c in DIM_COLS + ("R", "J"):
                v = g(c)
                if v is not None:
                    dims[c] = v  # 원문 보존('2.956~1.376' 같은 범위 표기 포함)
            out.append({"mark": m[0][1], "type": ty, "dia": di, "n": int(n) if n is not None else None,
                        "dims": dims, "angles": {k: g(k) for k in ("X1", "X2") if g(k)},
                        "length": g("length"), "total": g("total"), "table": ti})
    import shape_canon as SC_                                    # 형식 번호 표준화(CANON=1)
    return SC_.apply_rows(path_or_msp, out)


def dim_mm(s):
    """표 치수 글자 -> mm. '11.855'(m)는 11855, '650'(mm)은 650, 범위('2.956~1.376')와 비수치는 None."""
    if s is None or "~" in s:
        return None
    v = _num(s)
    if v is None:
        return None
    return v * 1000.0 if "." in s else v
