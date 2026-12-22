# -*- coding: utf-8 -*-
"""철근 직경별 색상(data/rebar_color_by_dia.json) 읽기. 모델·시공상세도·뷰어 공통. 색 값은 코드에 없고 json 에만 있다."""
import json
import re
from pathlib import Path

_P = Path(__file__).resolve().parent.parent / "data" / "rebar_color_by_dia.json"
_T = None


def table():
    global _T
    if _T is None:
        j = json.loads(_P.read_text(encoding="utf-8"))
        _T = sorted((float(k), int(v)) for k, v in j["직경별 색상 번호"].items())
    return _T


def dia_num(d):
    if isinstance(d, (int, float)):
        return float(d)
    m = re.search(r"(\d+(?:\.\d+)?)", str(d or ""))
    return float(m.group(1)) if m else 0.0


def aci_for_dia(d):
    """직경(숫자 또는 'H16' 같은 글자) → ACI 색상 번호. 표 직경 이하 중 가장 큰 것, 가장 작은 표 직경보다 작으면 가장 작은 표의 색."""
    v = dia_num(d)
    t = table()
    best = t[0][1]
    for k, c in t:
        if k <= v + 1e-9:
            best = c
    return best


def rgb_for_dia(d):
    from ezdxf.colors import aci2rgb
    return tuple(aci2rgb(aci_for_dia(d)))


def hex_for_dia(d):
    r, g, b = rgb_for_dia(d)
    return "#%02x%02x%02x" % (r, g, b)


def all_hex():
    return {("%g" % k): hex_for_dia(k) for k, _ in table()}
