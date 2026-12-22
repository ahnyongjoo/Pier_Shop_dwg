# -*- coding: utf-8 -*-
"""교량받침배치도의 '교량받침 좌표' 표(머리글 'P2(전)'·'P2(후)' 아래 행: 번호 | 받침 | X | Y | EL | 각도)를 읽어
교각 시트(재료표 옆 받침 ELEVATION 표의 EL'X' 열)의 EL 과 맞는 교각·덩어리(교량 1개/2개 방향)를 골라 json 으로 쓴다.
교량·교각 이름·좌표를 코드에 쓰지 않는다(교각 시트의 EL 값으로 짝을 찾는다).
사용: python bearing_coords_read.py <받침배치도_복원.dxf> <교각시트.dxf> <출력.json>"""
import collections
import json
import re
import sys

import ezdxf

NUM = re.compile(r"^-?\d+\.\d+$")


def texts(path):
    d = ezdxf.readfile(path)
    out = []
    for e in d.modelspace():
        if e.dxftype() == "TEXT" and e.dxf.text.strip():
            out.append((e.dxf.insert[0], e.dxf.insert[1], e.dxf.text.strip()))
        elif e.dxftype() == "MTEXT" and e.text.strip():               # 표 칸이 MTEXT 로 저장된 도면도 읽는다
            t_ = re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", e.text.replace("\\P", " ")).strip()
            if t_:
                out.append((e.dxf.insert[0], e.dxf.insert[1], t_))
    return out


KIND = re.compile(r"\d[\d,]*\s*k?N")          # 받침 용량 칸: '2800kN' 또는 '2800000 N 양방향' 처럼 힘 단위(kN·N)가 붙은 칸


def sheet_els(path):
    """교각 시트 표의 EL.'X' 열 값(받침 윗면 EL, m)"""
    d = ezdxf.readfile(path)
    T = []
    for e in d.modelspace():
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            T.append((e.dxf.insert[0], e.dxf.insert[1], t))
    hx = [x for x, y, t in T if re.fullmatch(r"EL\.\s*['\"]?X['\"]?", t)]
    vals = set()
    for hx0 in hx:
        for x, y, t in T:
            if abs(x - hx0) < 400 and re.fullmatch(r"\d{2}\.\d{3}", t):
                vals.add(round(float(t), 3))
    return vals


def sheet_els_front(path):
    """받침 ELEVATION 표(EL'X' 열)가 없는 교각 시트: 도면 안의 'EL. dd.ddd' 글자(코핑 윗면 EL)를 모은다. 받침 좌표표의 EL 과 0.01 m 안에서 맞춰 쓴다."""
    d = ezdxf.readfile(path)
    vals = set()
    for e in d.modelspace():
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            m = re.fullmatch(r"EL\.\s*(\d{2}\.\d{3,4})", t)
            if m:
                vals.add(round(float(m.group(1)), 4))
    return vals


def read_blocks(path):
    T = texts(path)
    heads = [(x, y, t) for x, y, t in T if re.fullmatch(r"[A-Za-z]+\d*\((전|후)\)", t)]
    # 표 머리글이 교각 이름만 있는 표(P5·P7 …)는 '전·후' 표 한 쌍 위에 놓인다: '구분·교량받침·X좌표…' 머리줄 두 개 중 왼쪽 표 = 전, 오른쪽 표 = 후 로 보고 머리글 두 개로 나눈다.
    hdr = [(x, y) for x, y, t in T if t == "교량받침"]
    named = {(round(x), round(y)) for x, y, t in heads}
    for x, y, t in T:
        if not re.fullmatch(r"[A-Za-z]+\d*", t):
            continue
        below = sorted(hx for hx, hy in hdr if 0 < y - hy < 3500 and abs(hx - x) < 70000)
        if len(below) == 1 and not any(abs(round(x) - nx) < 3000 and abs(round(y) - ny) < 100 for nx, ny in named):
            heads.append((x, y, "%s(전)" % t))                  # 머리줄이 하나뿐(표 하나) — 그 표의 이름
            continue
        if len(below) >= 2 and not any(abs(round(x) - nx) < 3000 and abs(round(y) - ny) < 100 for nx, ny in named):
            others_ = [1 for x2, y2, t2 in T if re.fullmatch(r"[A-Za-z]+\d*(\((전|후)\))?", t2) and t2 != t and abs(y2 - y) < 100 and 0 < abs(x2 - x) < 70000]
            if others_:                                  # 같은 높이에 다른 표 제목이 따로 있으면 이 제목은 자기 표 하나만의 이름(전·후 구분 없이 한 표)
                heads.append((x, y, "%s(전)" % t))
                continue
            off = below[1] - below[0]
            heads.append((x, y, "%s(전)" % t))
            heads.append((x + off, y, "%s(후)" % t))
    rows = []
    byy = collections.defaultdict(list)
    for x, y, t in T:
        byy[round(y)].append((x, t))
    for y, items in byy.items():
        items.sort()
        toks = [t for x, t in items]
        # 한 줄에 [번호, 받침, X, Y, EL., 각도] 가 두 번(왼쪽·오른쪽 표) 나온다
        xs = [x for x, t in items]
        i = 0
        while i + 5 < len(toks):
            if toks[i].isdigit() and KIND.search(toks[i + 1]) and NUM.match(toks[i + 2]) and NUM.match(toks[i + 3]) and toks[i + 4].startswith("EL."):
                rows.append(dict(x_col=xs[i], y_row=y, no=int(toks[i]), kind=toks[i + 1], X=float(toks[i + 2]), Y=float(toks[i + 3]), EL=float(toks[i + 4][3:])))
                i += 6
            else:
                i += 1
    # 머리글 배정: 행의 왼쪽 열 x 와 가장 가까운 오른쪽(0~40000)의 머리글 열 중 바로 위의 머리글
    for r in rows:
        cand = [(y, t, x) for x, y, t in heads if y > r["y_row"] and 0 <= x - r["x_col"] < 40000]
        if not cand:
            continue
        best = min(cand, key=lambda c: (round(c[0] - r["y_row"]), c[2] - r["x_col"]))      # 바로 위의 머리글(세로로 가장 가까운 것), 같은 높이면 x 가 가까운 것
        r["head"], r["head_y"] = best[1], best[0]
    return [r for r in rows if "head" in r]


def pick(rows, els):
    grp = collections.defaultdict(list)
    for r in rows:
        name = re.match(r"([A-Za-z]+\d*)\((전|후)\)", r["head"])
        blk = 0 if r["y_row"] > 200000 else 1                  # 덩어리(교량 방향) 구분: 세로 위치 군집
        grp[(blk, name.group(1))].append(dict(r, side=name.group(2)))
    best, bs = None, -1
    for k, v in grp.items():
        sc = sum(1 for r in v if round(r["EL"], 3) in els or any(abs(round(r["EL"], 3) - e) < 0.0006 for e in els))
        if sc > bs:
            best, bs = k, sc
    return best, bs, grp


def main(dxf04, dxfsheet, out):
    rows = read_blocks(dxf04)
    els = sheet_els(dxfsheet)
    tol = 0.0006
    els_note = "교각 시트 받침 ELEVATION 표(EL'X')"
    if not els:
        els = sheet_els_front(dxfsheet)
        tol = 0.01
        els_note = "받침 ELEVATION 표 없음 — 시트 안 EL 글자(코핑 윗면)로 짝을 찾음(오차 0.01 m 이내)"
    # 교각 한 곳은 '전'·'후' 줄이 서로 다른 표 머리글(P2(전), P2(후))에 나뉘어 들어 있어 이름으로 묶는다
    # 덩어리 구분은 y 로 군집(좌표표 두 덩어리의 y 간격이 큼)
    ys = sorted({r["y_row"] for r in rows})
    gaps_ = [ys[i] - ys[i - 1] for i in range(1, len(ys))]
    gap = max(range(1, len(ys)), key=lambda i: ys[i] - ys[i - 1]) if gaps_ else 0
    med_ = sorted(gaps_)[len(gaps_) // 2] if gaps_ else 0
    # 표 덩어리(교량 방향)는 세로 간격이 평소 줄 간격보다 훨씬 클 때만 나눈다 — 한 방향뿐인 도면은 하나의 덩어리
    cut = (ys[gap] + ys[gap - 1]) / 2.0 if gaps_ and max(gaps_) > 8 * max(med_, 1.0) else min(ys) - 1.0
    grp = collections.defaultdict(list)
    for r in rows:
        nm = re.match(r"([A-Za-z]+\d*)\((전|후)\)", r["head"])
        grp[(0 if r["y_row"] > cut else 1, nm.group(1))].append(dict(r, side=nm.group(2)))
    best, bs = None, -1
    for k, v in grp.items():
        sc = sum(1 for r in v if any(abs(r["EL"] - e) < tol for e in els))
        if sc > bs:
            best, bs = k, sc
    sel = []
    seen = set()
    for r in sorted(grp[best], key=lambda r: (r['side'], r['no'])):
        if any(abs(r['EL'] - e) < tol for e in els) and (r['side'], r['no']) not in seen:
            seen.add((r['side'], r['no']))
            sel.append(r)
    res = dict(el_source=els_note, el_tol=tol, source=dxf04, sheet=dxfsheet, sheet_EL=sorted(els), block_index=best[0], pier=best[1], matched=bs, rows=[dict(side=r["side"], no=r["no"], kind=r["kind"], X=r["X"], Y=r["Y"], EL=r["EL"]) for r in sorted(sel, key=lambda r: (r["side"], r["no"]))],
               candidates={"%d/%s" % k: sum(1 for r in v if any(abs(r["EL"] - e) < tol for e in els)) for k, v in grp.items()})
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = main(sys.argv[1], sys.argv[2], sys.argv[3])
    print("선택:", r["pier"], "덩어리", r["block_index"], "EL 일치", r["matched"], "행", len(r["rows"]))
    print("후보 일치 수:", r["candidates"])
