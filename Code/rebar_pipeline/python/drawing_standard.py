# -*- coding: utf-8 -*-
"""시공상세도 작성기준(dxf, 사용자 제공 2026-11-06 'v2.0_241216')에서 값을 읽어 data/drawing_standard.json 으로 저장한다.
도면 작성 코드는 기준 값을 코드에 박지 않고 이 json 을 읽는다. 기준 파일이 바뀌면 다시 실행한다.
사용: python drawing_standard.py <기준.dxf> [<결과.json>]
읽는 것: 치수 스타일(HS_xxxx), 문자 스타일, 레이어(색·선종류), 문자 크기표(TEXT SIZE: 숫자 + 용도 글자가 같은 줄), '#' 으로 시작하는 작성 규칙 원문, 재료표 머리글·합계 글자"""
import json
import re
import sys
from pathlib import Path

import ezdxf

DIMKEYS = ("dimscale", "dimtxt", "dimasz", "dimblk", "dimexe", "dimexo", "dimdli", "dimgap", "dimtxsty", "dimdec", "dimclrd", "dimclre", "dimclrt", "dimtad", "dimtih", "dimtoh")


def _t(e):
    s = e.dxf.text if e.dxftype() == "TEXT" else e.text
    return re.sub(r"\[A-Za-z][^;]*;|[{}]", "", s.replace(chr(92) + "P", " ")).strip()


def read(dxf):
    d = ezdxf.readfile(str(dxf))
    m = d.modelspace()
    T = []
    for e in m:
        if e.dxftype() in ("TEXT", "MTEXT"):
            T.append((e.dxf.insert.y, e.dxf.insert.x, _t(e), e.dxf.get("height", 0) or 0, e.dxf.layer, e.dxf.get("style", "")))
    out = {"출처": Path(dxf).name}
    out["치수 스타일"] = {s.dxf.name: {k: s.dxf.get(k) for k in DIMKEYS} for s in d.dimstyles if s.dxf.name.startswith("HS_")}
    import collections
    ov = collections.Counter()
    for e in m:
        if e.dxftype() == "DIMENSION" and e.dxf.dimstyle.startswith("HS_"):
            try:
                a = e.override().dimstyle_attribs
            except Exception:
                continue
            if a:
                ov[json.dumps({k: a[k] for k in sorted(a)}, sort_keys=True)] += 1
    if ov:
        top = json.loads(ov.most_common(1)[0][0])
        top.pop("dimscale", None)                          # 배율은 도곽 배율로 대체
        out["치수 실제 적용 값(기준 도면의 치수 중 가장 많은 값)"] = top
        out["치수 실제 적용 개수"] = ov.most_common(1)[0][1]
    out["문자 스타일"] = {s.dxf.name: s.dxf.font for s in d.styles}
    out["레이어"] = {l.dxf.name: {"색": l.dxf.color, "선종류": l.dxf.linetype} for l in d.layers if not l.dxf.name.startswith("$")}
    # 문자 크기표: 'TEXT SIZE' 아래에서 숫자 글자와 같은 줄(y 오차 120)에 있는 한글 용도 글자를 짝짓는다
    tx = [t for t in T if t[2] == "TEXT SIZE(mm)"]
    sizes = {}
    if tx:
        x0, y0 = tx[0][1], tx[0][0]
        nums = [t for t in T if re.fullmatch(r"\d{3}", t[2]) and abs(t[1] - x0) < 3500 and t[0] < y0]
        for n in nums:
            row = [t for t in T if abs(t[0] - n[0]) < 400 and n[1] < t[1] < n[1] + 16000 and not re.fullmatch(r"\d{3}", t[2]) and t[0] < y0]
            sizes.setdefault(n[2], []).append(" / ".join(t[2] for t in sorted(row, key=lambda t: t[1])))
    out["문자 크기표(기준 도곽 배율 1:100, 모델 mm)"] = sizes
    out["작성 규칙 원문"] = [t[2] for t in sorted(T, key=lambda t: (-t[0], t[1])) if t[2].startswith("#") or t[2].startswith("(예") or "LTscale" in t[2]]
    V, H = set(), set()
    box = None
    for e in m:
        if e.dxf.layer.startswith("CS-TABL"):
            if e.dxftype() == "LINE":
                a, b = e.dxf.start, e.dxf.end
                if 83000 < a.x < 104000 and 17000 < a.y < 36000:
                    if abs(a.x - b.x) < 1:
                        V.add(round(a.x))
                    elif abs(a.y - b.y) < 1 and abs(a.x - b.x) > 5000:
                        H.add(round(a.y))
            elif e.dxftype() == "LWPOLYLINE":
                pts = list(e.get_points("xy"))
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                if len(pts) == 4 and 83000 < min(xs) < 104000 and 17000 < min(ys) < 36000 and max(xs) - min(xs) > 10000:
                    box = (min(xs), min(ys), max(xs), max(ys))
    if box and V and H:
        xs_ = sorted(V | {round(box[0]), round(box[2])})
        hs = sorted(H, reverse=True)
        pitch = [hs[i] - hs[i + 1] for i in range(len(hs) - 1)]
        out["재료표 격자(용지 mm = 1:100 모델 mm / 100)"] = {"열 너비": [(b - a) / 100.0 for a, b in zip(xs_, xs_[1:])], "전체 너비": (box[2] - box[0]) / 100.0,
                                                    "행 높이": max(set(pitch), key=pitch.count) / 100.0, "머리글 높이": (box[3] - (hs[0] + max(set(pitch), key=pitch.count))) / 100.0}
    hdr = [t[2] for t in sorted(T, key=lambda t: (-t[0], t[1])) if t[4] == "CS-TEXT" and t[1] > 83000 and 30000 < t[0] < 36000]
    out["재료표 머리글"] = hdr
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = read(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "data" / "drawing_standard.json"
    dst.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(dst, "크기표", r["문자 크기표(기준 도곽 배율 1:100, 모델 mm)"])
