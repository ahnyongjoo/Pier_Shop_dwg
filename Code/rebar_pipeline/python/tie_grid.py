# -*- coding: utf-8 -*-
"""폭 방향 타이(정면도에 점으로 그려진 철근) 격자 이어 가기 — 반쪽 도면(일반도|구조도)의 점 열을 같은 간격으로 이어 반대쪽 반까지 채운다(운곡교 C14, 2026-11-18, 에이전트 시험 c14_test.py 를 함수로 옮김).
도면(dxf)에서 읽는 값만 쓴다: 코핑 윤곽(CS-CONC-MAJR), 점(CSBSEC1), 풍선 간격(@1.000 = 1000).
  1) 점 중 같은 x 에 세로 간격이 풍선 간격인 점이 있는 열 = 이 마크의 열(점이 2~3개뿐인 열도 열 격자 위에 있으면 포함), 다른 간격(예 300)의 점은 다른 마크
  2) 열 간격은 그려진 대로(첫 간격은 그려진 값, 이후 풍선 간격) 같은 방향으로 이어 가고, 왼쪽은 풍선 간격으로 이어 감(대칭 복사 아님)
  3) 열마다 세로 간격 = 풍선 간격, 짝/홀 열은 그려진 대로 어긋남, 맨 위 두 층(모든 열에 같은 y)은 그대로, 아래층은 아랫면 위 여유 ≥ 다리 B, 맨 위 층과 최소 500
  4) 콘크리트 밖(끝면 선 안쪽 피복 밖, 아랫면 + B 아래)은 뺀다
가정(점검에 기록): 왼쪽 반에는 철근이 안 그려져 있어 아랫면·끝면을 코핑 중심 대칭으로 접어서 사용, 아랫면은 수평선 끝 → 끝 모서리를 직선으로 근사."""
import collections
import re


def pitch_of(ents, mark):
    """풍선 글자 'H19 @ 1.000' → 1000.0 (없으면 None)."""
    for e in ents:
        if e.dxftype() == "INSERT" and e.attribs:
            at = {a.dxf.tag: a.dxf.text for a in e.attribs}
            if at.get("RB_NO") == mark:
                m = re.search(r"@\s*([\d.,]+)", at.get("RB_DIA", ""))
                if m:
                    v = m.group(1).replace(",", "")
                    return float(v) * 1000 if re.fullmatch(r"\d\.\d{3}", v) else float(v)
    return None


def grid_points(ents, cl, mark, cover, leg_b, n_table, y_lo, y_hi):
    """→ (점 목록[(x − cl, y 도면)], 메모) 또는 (None, 이유). y_lo·y_hi = 코핑 정면도 y 범위."""
    pitch = pitch_of(ents, mark)
    if not pitch:
        return None, "풍선 간격을 못 읽음"
    conc = [(round(e.dxf.start.x - cl, 1), round(e.dxf.start.y, 1), round(e.dxf.end.x - cl, 1), round(e.dxf.end.y, 1)) for e in ents
            if e.dxftype() == "LINE" and e.dxf.layer == "CS-CONC-MAJR" and abs(e.dxf.start.x - cl) < 9000 and y_lo - 1500 < e.dxf.start.y < y_hi + 1500]
    hor = [l for l in conc if abs(l[1] - l[3]) < 1]
    slant = [l for l in conc if abs(l[0] - l[2]) > 1 and abs(l[1] - l[3]) > 1]
    if not hor or len(slant) < 2:
        return None, "코핑 윤곽(수평·기울어진 끝면) 선을 못 읽음"
    flat = min(hor, key=lambda l: l[1])
    xr_edge = max(slant, key=lambda l: max(l[0], l[2]))
    xl_edge = min(slant, key=lambda l: min(l[0], l[2]))
    (fx0, fx1), fy = sorted((flat[0], flat[2])), flat[1]
    ctr = (min(xl_edge[0], xl_edge[2]) + max(xr_edge[0], xr_edge[2])) / 2.0
    y_end = min(xr_edge[1], xr_edge[3])
    xr_max = max(xr_edge[0], xr_edge[2])

    def soffit(x):
        u = abs(x - ctr) + ctr
        return fy if u <= fx1 else fy + (u - fx1) * (y_end - fy) / (xr_max - fx1)

    def end_x(y, side):
        e = xr_edge if side > 0 else xl_edge
        (xa, ya), (xb, yb) = (e[0], e[1]), (e[2], e[3])
        return xa + (y - ya) * (xb - xa) / (yb - ya)

    def inside(x, y):
        return end_x(y, -1) + cover <= x <= end_x(y, 1) - cover

    dots = sorted({(round(e.dxf.insert.x - cl, 1), round(e.dxf.insert.y, 1)) for e in ents if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1"
                   and min(xl_edge[0], xl_edge[2]) - 100 <= e.dxf.insert.x - cl <= xr_max + 100 and fy - 1000 < e.dxf.insert.y < y_hi})
    colx = collections.defaultdict(list)
    for x, y in dots:
        colx[x].append(y)
    cols = {x: sorted(ys) for x, ys in colx.items() if any(abs((b - a) - pitch) < 5 for a, b in zip(sorted(ys), sorted(ys)[1:]))}
    if not cols:
        return None, "풍선 간격 %g 의 세로 점 열을 못 찾음" % pitch
    ref = sorted(cols)[-1]
    for x_, ys_ in colx.items():
        if x_ not in cols and abs(((x_ - ref) + pitch / 2) % pitch - pitch / 2) < 5:
            cols[x_] = sorted(ys_)
    ycount = collections.Counter(y for ys in cols.values() for y in ys)
    pair = sorted([y for y, c in ycount.items() if c >= len(cols)], reverse=True)
    if not pair:
        return None, "모든 열에 같은 y 인 맨 위 층을 못 찾음"
    xs = sorted(cols)
    allx = list(xs)
    while allx[-1] + pitch < xr_max:
        allx.append(allx[-1] + pitch)
    x = xs[0] - pitch
    while x > min(xl_edge[0], xl_edge[2]):
        allx.insert(0, x)
        x -= pitch
    mods = {x: sorted({round((y % pitch), 1) for y in ys if y not in pair}) for x, ys in cols.items()}
    par = [m for m in mods.values() if m]
    if not par:
        return None, "아래층 점이 없음"
    mA = par[0]
    mB = next((m for m in par if m != mA), [round((mA[0] + pitch / 2) % pitch, 1)])
    pts = []
    for x in sorted(allx):
        phase = (sorted(cols).index(x) % 2) if x in cols else (round((xs[0] - x) / pitch) % 2)
        mod = mA[0] if phase == 0 else mB[0]
        for yy in pair:
            if inside(x, yy):
                pts.append((x, yy))
        y = mod - 3 * pitch + (fy // pitch) * pitch
        while y < pair[-1]:
            if y >= soffit(x) + leg_b and y <= pair[-1] - 500 and inside(x, y):
                pts.append((x, y))
            y += pitch
    note = ("풍선 간격 %g, 그려진 열 %d개·맨 위 층 %d개를 같은 간격으로 이어 격자 점 %d개(재료표 %d). 가정: 왼쪽 반은 도면에 없어 아랫면·끝면을 코핑 중심 대칭으로 접어 썼고 아랫면은 수평선 끝 → 끝 모서리 직선 근사"
            % (pitch, len(cols), len(pair), len(pts), n_table))
    return pts, note
