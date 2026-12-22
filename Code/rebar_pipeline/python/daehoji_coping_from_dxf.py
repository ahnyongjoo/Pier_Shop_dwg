# -*- coding: utf-8 -*-
"""대호지교 두부보(코핑) 철근을 도면(DXF)에서 읽어 철근 데이터(JSON)로 만든다 (P1~P3, P5~P8 공통 도면).

입력
  - 코핑구조도 DXF  : 윤곽(정면도 CS-CONC-MAJR), 조립도의 철근 선, 정면도의 스터럽 선·단면 점(CSBSEC1), 단면 철근 선
  - 재료표 JSON     : 웹 모듈(src/rebar-model/material-table.ts)이 읽은 결과(마크·형식·강종·개수·A~E·R·X1/X2·길이·총길이)
출력
  - 코핑 로컬 좌표(s=길이방향, w=폭방향, z=위, mm)의 철근 조각(pieces: 꼭짓점 목록 + 굽힘 반지름)과 코핑 윤곽

원칙(Code/rebar_pipeline/README.md): 도면 선 길이가 재료표 치수와 같으면 그 선이 철근 중심선이다. 피복·간격은 도면 선에서 그대로 읽는다.
굽힘 반지름(중심선)은 KDS 24 14 21 최소: 지름 16 이하 1.5d, 19 이상 2.25d (Ramp-A 작업과 같은 값).
"""
import os
import json
import re
import math
import sys
import ezdxf

DXF = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교\코핑구조도(P1~P3,P5~P8).dxf"
TABLE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_material_table.json"
OUT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_coping_bars.json"

DIA = {"H16": 15.9, "H19": 19.1, "H22": 22.2, "H25": 25.4, "H29": 28.6}
EXTRA = 47.6  # 재료표 A·B = 중심선 + 47.6 (= 2 x (주철근 r + 스터럽 r)): 도면은 스터럽이 주철근을 바깥에서 감싼다


def bend_radius(dia):
    return 1.5 * dia if dia <= 16.0 else 2.25 * dia


def sharp_len(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def load():
    doc = ezdxf.readfile(DXF)
    msp = doc.modelspace()
    ents = list(msp)
    tab = json.load(open(TABLE, encoding="utf-8"))["rows"]
    return ents, {r["mark"]: r for r in tab}


def lines_in(ents, layer, box, orient=None):
    x0, x1, y0, y1 = box
    out = []
    for e in ents:
        if e.dxftype() == "LINE" and e.dxf.layer == layer:
            a, b = e.dxf.start, e.dxf.end
            if x0 <= a.x <= x1 and x0 <= b.x <= x1 and y0 <= a.y <= y1 and y0 <= b.y <= y1:
                if orient == "v" and abs(a.x - b.x) > 1:
                    continue
                if orient == "h" and abs(a.y - b.y) > 1:
                    continue
                out.append((a.x, a.y, b.x, b.y))
    return out


def outline_front(ents):
    """정면도 윤곽을 (s,z) 다각형으로. s 는 코핑 왼쪽 끝, z 는 가장 낮은 바닥이 0."""
    segs = set()
    for e in ents:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-CONC-MAJR":
            a, b = e.dxf.start, e.dxf.end
            if 860000 <= a.x <= 890000 and 312500 <= a.y <= 322500 and 860000 <= b.x <= 890000 and 312500 <= b.y <= 322500:
                p, q = (round(a.x), round(a.y)), (round(b.x), round(b.y))
                if p != q:
                    segs.add((p, q) if p <= q else (q, p))
    adj = {}
    for p, q in segs:
        adj.setdefault(p, []).append(q)
        adj.setdefault(q, []).append(p)
    start = min(adj, key=lambda v: (v[0], -v[1]))  # 왼쪽 끝에서 가장 위
    path = [start]
    prev = None
    cur = start
    for _ in range(len(adj) + 2):
        nxt = [v for v in adj[cur] if v != prev]
        if not nxt:
            break
        # 시계방향(위로 먼저 오른쪽으로) 우선: 갈림길이면 x 가 큰 쪽
        nxt.sort(key=lambda v: (v[0], v[1]), reverse=(prev is None))
        n = nxt[0]
        if n == start:
            break
        path.append(n)
        prev, cur = cur, n
    x0 = min(v[0] for v in path)
    y0 = min(v[1] for v in path)
    return [(v[0] - x0, v[1] - y0) for v in path], x0, y0


def main():
    ents, table = load()
    out = {"bars": [], "notes": [], "coping": {}}

    # ------------------------------------------------ 코핑 윤곽(정면도) + 폭
    poly, fx0, fy0 = outline_front(ents)
    out["coping"] = {"profile_s_z": poly, "width": 3500.0}
    print("윤곽 꼭짓점", len(poly), "x0", fx0, "y0(최저 바닥)", fy0)

    # ------------------------------------------------ 폭 방향 위치: 단면 B-B 의 점
    bx0, bz0 = 890500.0, 304530.0
    dots = [(e.dxf.insert.x, e.dxf.insert.y) for e in ents if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1"]
    bb = [(x - bx0, y - bz0) for x, y in dots if 889500 <= x <= 895000 and 303500 <= y <= 308500]
    bottom_row = sorted(round(w, 1) for w, z in bb if abs(z - 134) < 30)
    top_row = sorted(round(w, 1) for w, z in bb if abs(z - 2867) < 30)
    w1 = bottom_row  # 1주기 14본
    w2 = [w for w in top_row if all(abs(w - a) > 1 for a in w1)]  # 2주기 13본
    print("1주기 w", len(w1), w1[:3], "...", w1[-2:], "| 2주기 w", len(w2), w2[:3], "...", w2[-2:])
    out["w1"], out["w2"] = w1, w2

    # ------------------------------------------------ 조립도: 주철근 선 (s 는 조립도 윤곽 왼쪽 끝 기준)
    ax0 = 893145.0
    base1, base2 = 328569.0, 319196.0  # 조립도1·2 윤곽의 가장 낮은 바닥 y

    def S(x):
        return x - ax0

    def Z1(y):
        return y - base1

    def Z2(y):
        return y - base2

    def bar(mark, pieces, note=""):
        d = DIA[table[mark]["size"]]
        out["bars"].append({"mark": mark, "dia": d, "pieces": pieces, "note": note})

    def piece(pid, pts, role="bar"):
        return {"id": pid, "role": role, "pts": [[round(v, 2) for v in p] for p in pts], "radius": 0.0}

    def with_r(p, d):
        p["radius"] = round(bend_radius(d), 2)
        return p

    # C1 (IV): 위 층 z=2879 길이 23960, 양 끝에서 1297 아래로
    xL, xR = S(893264.0), S(917224.0)
    zc1, zc2 = Z1(331448.0), Z1(331348.0)
    zl = Z1(330151.0)
    d = DIA["H25"]
    for i, w in enumerate(w1):
        bar("C1", [with_r(piece("C1-%02d" % i, [(xL, w, zl), (xL, w, zc1), (xR, w, zc1), (xR, w, zl)]), d)])
    # C2 (II) 왼쪽 절반, C3 오른쪽 절반: 9930 + 끝 100 (아래로)
    xm1, xm2 = S(903194.0), S(907294.0)
    for i, w in enumerate(w1):
        bar("C2", [with_r(piece("C2-%02d" % i, [(xL, w, zc2 - 100), (xL, w, zc2), (xm1, w, zc2)]), d)])
        bar("C3", [with_r(piece("C3-%02d" % i, [(xm2, w, zc2), (xR, w, zc2), (xR, w, zc2 - 100)]), d)])
    # C4~C7: 2주기, 위 두 층 (조립도2). C4 왼쪽 위층, C5 오른쪽 위층, C6 왼쪽 아래층, C7 오른쪽 아래층(풍선 인출선 기준)
    zt1, zt2 = Z2(322075.0), Z2(321975.0)
    for i, w in enumerate(w2):
        bar("C4", [piece("C4-%02d" % i, [(xL, w, zt1), (xm1, w, zt1)])], "왼쪽 위층")
        bar("C5", [piece("C5-%02d" % i, [(xm2, w, zt1), (xR, w, zt1)])], "오른쪽 위층")
        bar("C6", [piece("C6-%02d" % i, [(xL, w, zt2), (xm1, w, zt2)])], "왼쪽 아래층")
        bar("C7", [piece("C7-%02d" % i, [(xm2, w, zt2), (xR, w, zt2)])], "오른쪽 아래층")
    # C8 (VII) 왼쪽: 630 위 -> 경사 4167 -> 평탄 3159 -> 경사 2331 ; C10 은 좌우 대칭
    p0 = (S(893264.0), Z1(330781.0))
    p1 = (S(893264.0), Z1(330151.0))
    p2 = (S(897166.0), Z1(328688.0))
    p3 = (S(900325.0), Z1(328688.0))
    p4 = (S(902536.0), Z1(329425.0))
    mid = (xL + xR) / 2.0
    for i, w in enumerate(w1):
        pts = [(p[0], w, p[1]) for p in (p0, p1, p2, p3, p4)]
        bar("C8", [with_r(piece("C8-%02d" % i, pts), d)])
        pts2 = [(2 * mid - p[0], w, p[1]) for p in (p0, p1, p2, p3, p4)]
        bar("C10", [with_r(piece("C10-%02d" % i, pts2), d)])
    # C9 (H29) 아래 중앙 8539, C11 (H25, 2주기) 아래 중앙 8339
    for i, w in enumerate(w1):
        bar("C9", [piece("C9-%02d" % i, [(S(900975.0), w, Z1(329188.0)), (S(909514.0), w, Z1(329188.0))])])
    for i, w in enumerate(w2):
        bar("C11", [piece("C11-%02d" % i, [(S(901075.0), w, Z2(319815.0)), (S(909414.0), w, Z2(319815.0))])])

    # ------------------------------------------------ 정면도 윤곽에서 위치 s 의 위·아래 z (타이 갈고리 방향 판정용)
    def span_at(sv):
        zs = []
        n = len(poly)
        for i in range(n):
            (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % n]
            if x1 == x2:
                continue
            if min(x1, x2) <= sv <= max(x1, x2):
                zs.append(z1 + (z2 - z1) * (sv - x1) / float(x2 - x1))
        return (min(zs), max(zs)) if zs else (0.0, 3000.0)

    # ------------------------------------------------ 스터럽 C12~C18: 정면도의 수직 선 110개(위치 s, 아래 z, 위 z)
    fv = lines_in(ents, "CS-RBAR-MAJR", (860000, 890000, 312500, 326000), "v")
    st = sorted({(round(a - fx0), round(min(b, d_) - fy0), round(max(b, d_) - fy0)) for a, b, c, d_ in [(l[0], l[1], l[2], l[3]) for l in fv]})
    stir = [t for t in st if t[2] - t[1] > 1000 and t[0] not in (120, 24080)]
    print("스터럽 위치", len(stir))
    groups = [("C12", 19), ("C13", 13), ("C14", 10), ("C15", 26), ("C16", 10), ("C17", 13), ("C18", 19)]
    boxes = [(120.0, 1125.0), (625.0, 1875.0), (1625.0, 2875.0), (2375.0, 3380.0)]
    k = 0
    d22 = DIA["H22"]
    h = EXTRA / 2.0  # 스터럽은 주철근을 바깥에서 감싼다: 도면 선(주철근 축선)보다 사방 (주철근 r + 스터럽 r) = 23.8 바깥
    COVER = 120.0  # [DD-06, 사용자 결정 2026-11-04] 피복이 가장 중요: 스터럽 중심선 피복이 120 미만이면 120 에 맞춘다(재료표 길이가 잘못 산정된 것으로 기록)
    for mark, n in groups:
        for j in range(n):
            s, zb, zt = stir[k]
            k += 1
            lo, hi = span_at(float(s))
            for bi, (wa, wb) in enumerate(boxes):
                wa2 = COVER if bi == 0 else wa - h  # 바깥 옆 중심 피복 120 (폭 120 / 3380)
                wb2 = 3500.0 - COVER if bi == len(boxes) - 1 else wb + h
                ztop = min(float(zt) + h, hi - COVER)
                zbot = max(float(zb) - h, lo + COVER)
                a = (float(s), wa2, ztop)
                b = (float(s), wb2, ztop)
                bottom = with_r(piece("%s-s%03d-b%d" % (mark, k, bi), [a, (a[0], a[1], zbot), (b[0], b[1], zbot), b], "bottom"), d22)
                lid = with_r(piece("%s-s%03d-b%d-s2" % (mark, k, bi), [(a[0], a[1], a[2] - 510.0), a, b, (b[0], b[1], b[2] - 510.0)], "lid"), d22)
                bar(mark, [bottom, lid], "station s=%d box %d" % (s, bi))

    d19, d16 = DIA["H19"], DIA["H16"]
    # ------------------------------------------------ C26 (III, H19, 15본): 정면도 12160 선(z 3003, s 6020..18180), 양 끝 350 아래로
    c26 = [(l[0] - fx0, l[1] - fy0, l[2] - fx0, l[3] - fy0) for l in lines_in(ents, "CS-RBAR-MAJR", (860000, 890000, 312500, 326000), "h") if abs(math.hypot(l[2] - l[0], l[3] - l[1]) - 12160) < 2]
    s0c, s1c, zc = min(c26[0][0], c26[0][2]), max(c26[0][0], c26[0][2]), c26[0][1]
    cx0, cz0 = 908995.0, 304530.0
    cc = [(x - cx0, y - cz0) for x, y in dots if 908000 <= x <= 913500 and 303500 <= y <= 308500]
    wtop = sorted(round(w, 1) for w, z in cc if abs(z - 2491) < 30)
    print("C26 w", len(wtop), wtop[:3], "...", wtop[-3:], "s", s0c, s1c, "z", zc)
    for i, w in enumerate(wtop):
        bar("C26", [with_r(piece("C26-%02d" % i, [(s0c, w, zc - 350.0), (s0c, w, zc), (s1c, w, zc), (s1c, w, zc - 350.0)]), d19)])

    # ------------------------------------------------ C25 (III, H16, 114본): 정면도의 점 114개 = 타이 위치(s,z), 평면도 3260 선 = w 120..3380
    fd = [(x - fx0, y - fy0) for x, y in dots if 860000 <= x <= 890000 and 312500 <= y <= 326000]
    for i, (sv, zv) in enumerate(sorted(fd)):
        lo, hi = span_at(sv)
        up = (zv - lo) < (hi - zv)  # 아래쪽 절반이면 위로, 위쪽 절반이면 아래로 갈고리(가정: 도면에 방향 없음)
        sg = 1.0 if up else -1.0
        bar("C25", [with_r(piece("C25-%03d" % i, [(sv, 120.0, zv + sg * 300.0), (sv, 120.0, zv), (sv, 3380.0, zv), (sv, 3380.0, zv + sg * 300.0)]), d16)], "hook %s" % ("up" if up else "down"))

    # ------------------------------------------------ C19~C24 (H16): 정면도의 수평 철근선 행(z, s0, s1)
    rows = sorted({(round(l[1] - fy0), round(min(l[0], l[2]) - fx0), round(max(l[0], l[2]) - fx0)) for l in lines_in(ents, "CS-RBAR-MAJR", (860000, 890000, 312500, 326000), "h")})
    hz = [r for r in rows if r[0] in (320, 520, 720, 920, 1120, 1320, 1520, 1720, 1920, 2120, 2320, 2520, 2720) and r[2] - r[1] > 4000]
    wv = [661.0, 1089.0, 1661.0, 1839.0, 2411.0, 2839.0]  # 단면 점 8열 중 안쪽 6열(VIII), 바깥 2열 156·3344 = 띠(VI) 변
    # [DD-09, 사용자 결정 2026-11-03] 도면(재료표)대로: 띠 폭 B 와 철근 길이 A 는 교각도(17) 재료표 값을 쓴다.
    #  - 폭: 재료표 B(3,260) → 코핑 폭 3,500 양쪽 (3500-B)/2 = 120 / 3,380 (단면 점 3,188 이 아니라 재료표)
    #  - 길이: 재료표 A 범위 최댓값 − 정면도 철근 선 최대 길이 = 45 → 선 양끝에서 22.5 씩 더 나감(양끝 피복 97.5 < 120: 도면 오류로 인한 모델 오류로 기록)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import drawing_reader as _DR
    _t = _DR.read_coping_table(_DR.find_dxf(r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교", "교각도(17)"))
    _B = float(_t["C19"]["B"]) * 1000.0
    wl, wr = (3500.0 - _B) / 2.0, 3500.0 - (3500.0 - _B) / 2.0
    _ext = {}
    for _lm in ("C19", "C21", "C23"):
        _amax = max(float(x) for x in re.findall(r"\d+\.\d+", _t[_lm]["A"])) * 1000.0
        _lmax = max(a1 - a0 for (zr, a0, a1) in hz if ("C19" if zr in (320, 520) else ("C21" if zr <= 1520 else "C23")) == _lm)
        _ext[_lm] = (_amax - _lmax) / 2.0
    _exth = {}
    for _hm, _lm in (("C20", "C19"), ("C22", "C21"), ("C24", "C23")):  # 갈고리 철근 A 는 띠 A 와 13 다르다(재료표) → 따로 연장
        _amax = max(float(x) for x in re.findall(r"\d+\.\d+", _t[_hm]["A"])) * 1000.0
        _lmax = max(a1 - a0 for (zr, a0, a1) in hz if ("C19" if zr in (320, 520) else ("C21" if zr <= 1520 else "C23")) == _lm)
        _exth[_hm] = (_amax - _lmax) / 2.0
    print("DD-09 재료표 따름: B %.0f 폭 %.0f..%.0f, 길이 연장(양끝) %s" % (_B, wl, wr, {k: round(v, 2) for k, v in _ext.items()}))
    rr = bend_radius(d16)
    kk = {"C19": 0, "C21": 0, "C23": 0, "C20": 0, "C22": 0, "C24": 0}
    ang = math.radians(134.65)
    tl = 60.0 * math.tan(ang / 2.0)
    for (zr, a0, a1) in hz:
        loop = "C19" if zr in (320, 520) else ("C21" if zr <= 1520 else "C23")
        a0o, a1o = float(a0), float(a1)
        a0, a1 = a0o - _ext[loop], a1o + _ext[loop]  # 재료표 A (DD-09)
        hook = {"C19": "C20", "C21": "C22", "C23": "C24"}[loop]
        # 띠: 평면에서 닫힌 직사각형(긴 변 a0..a1, 짧은 변 w 156..3344)
        pts = [(a0, wl, zr), (a1, wl, zr), (a1, wr, zr), (a0, wr, zr), (a0, wl, zr)]
        bar(loop, [with_r(piece("%s-%02d" % (loop, kk[loop]), pts), d16)], "z=%d s %d..%d" % (zr, a0, a1))
        kk[loop] += 1
        # 갈고리 철근 6본: 양 끝 135° 갈고리(R60, 호 141, 끝 100). 방향은 가까운 바깥면 쪽(가정)
        a0, a1 = a0o - _exth[hook], a1o + _exth[hook]  # 갈고리 철근의 재료표 A
        for w in wv:
            sgn = -1.0 if w < 1750.0 else 1.0
            dirn = (math.cos(ang), sgn * math.sin(ang))  # +s 방향으로 가던 철근이 ang 만큼 돌아간 방향
            # 정점(꼭짓점)은 직선 끝에서 tl 만큼 앞: (a1+tl, w). 거기서 dirn 방향으로 tl+100
            v1 = (a1 + tl, w)
            f1 = (v1[0] + dirn[0] * (tl + 100.0), v1[1] + dirn[1] * (tl + 100.0))
            v0 = (a0 - tl, w)
            dirn0 = (-math.cos(ang), sgn * math.sin(ang))
            f0 = (v0[0] + dirn0[0] * (tl + 100.0), v0[1] + dirn0[1] * (tl + 100.0))
            ptsv = [(f0[0], f0[1], zr), (v0[0], v0[1], zr), (v1[0], v1[1], zr), (f1[0], f1[1], zr)]
            p = piece("%s-%02d" % (hook, kk[hook]), ptsv)
            p["radius"] = 60.0
            bar(hook, [p], "z=%d w=%d s %d..%d (hook dir %s)" % (zr, w, a0, a1, "−w" if sgn < 0 else "+w"))
            kk[hook] += 1
    print("C19~C24 생성:", kk)

    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print("bars", len(out["bars"]), "->", OUT)


if __name__ == "__main__":
    main()
