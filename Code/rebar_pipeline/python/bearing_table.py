# -*- coding: utf-8 -*-
"""교각 시트의 '교량받침 ELEVATION TABLE'(받침별 EL'X'·h1~h4·A·B·C1~C6·E·S1·S2)을 읽는다. 열 위치는 머리글 글자 x 로 정하고
행 값은 가장 가까운 머리글 열에 넣는다(일부 행은 값 칸이 비어 글자 수가 달라도 정렬이 유지됨). 교량·마크 값을 코드에 쓰지 않는다.
반환: {번호(int): {'EL': 88.003, 'h1': 77, ..., 'C3': 2600, 'C6': 1220, 'kind': '3500 kN 양방향'}}"""
import re
import sys

import ezdxf


def read(dxf):
    d = ezdxf.readfile(dxf)
    T = []
    for e in d.modelspace():
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            if t:
                T.append((e.dxf.insert[0], e.dxf.insert[1], t))
    # 머리글: 'NO.' 와 같은 줄에 'EL.'X'' 'h1' 가 있는 줄
    nos = [(x, y) for x, y, t in T if t == "NO."]
    hdr = None
    for x, y in nos:
        names = {t: xx for xx, yy, t in T if abs(yy - y) < 5}
        if "h1" in names and "A" in names:                       # S1·S2 열(받침 보강 철근 개수)은 도면에 따라 없을 수 있다 — 필수는 h1·A 열
            hdr = (y, names)
            break
    if not hdr:
        return {}
    hy, names = hdr
    cols = {k: v for k, v in names.items() if k in ("NO.", "교량받침", "EL.'X'", "h1", "h2", "h3", "h4", "A", "B", "C1", "C2", "C3", "C4", "C5", "C6", "E", "S1", "S2")}
    xs = sorted(cols.items(), key=lambda kv: kv[1])
    rows = {}
    for x, y, t in T:
        if y < hy - 100 and x >= cols["NO."] - 300 and x <= max(cols.values()) + 500:
            rows.setdefault(round(y), []).append((x, t))
    out = {}
    for y, items in rows.items():
        items.sort()
        first = items[0]
        if abs(first[0] - cols["NO."]) > 400 or not re.fullmatch(r"\d{1,3}", first[1]):
            continue
        # 같은 줄에 받침 종류(kN) 글자가 있어야 받침 표의 행
        if not any("kN" in t for x, t in items):
            continue
        r = {"no": int(first[1])}
        for x, t in items[1:]:
            if "kN" in t:
                r["kind"] = t
                continue
            k = min(xs, key=lambda kv: abs(kv[1] - x))
            if abs(k[1] - x) > 520:
                continue
            try:
                v = float(t.replace(",", ""))
            except ValueError:
                continue
            r["EL" if k[0] == "EL.'X'" else k[0]] = v
        out[r["no"]] = r
    # 값 칸이 비어 있는 행(C2~C6 없음, 도면 표에서 일부 행이 '-')은 같은 종류·같은 A 의 완전한 행 값을 쓴다(받침 상세 치수는 같은 받침 종류에서 같음)
    full = [r for r in out.values() if "C3" in r and "C6" in r]
    for r in out.values():
        if "C3" in r and "C6" in r:
            continue
        cand = [f for f in full if f.get("kind") == r.get("kind") and f.get("A") == r.get("A")] or [f for f in full if f.get("A") == r.get("A")]
        if cand:
            for k in ("C2", "C3", "C4", "C5", "C6"):
                if k in cand[0] and k not in r:
                    r[k] = cand[0][k]
            r["filled_from"] = cand[0]["no"]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t = read(sys.argv[1])
    for k in sorted(t):
        print(k, t[k])
