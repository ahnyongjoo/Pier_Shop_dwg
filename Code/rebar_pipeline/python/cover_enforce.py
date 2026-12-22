# -*- coding: utf-8 -*-
"""주철근 중심 피복 강제(일반 코드): 철근 끝이 콘크리트 면(끝면·옆면·윗면·아랫면)에 피복보다 가깝게 나가면, 끝 구간을 철근 방향으로 줄여 피복을 지킨다.
도면의 2D 선은 피복 없이 끝면까지 그려진 경우가 많다(곡천교 C2·C7 등 끝면 0). 우선순위: 피복(주철근 중심 100) → 도면 길이(줄어든 만큼은 점검표에 기록).
특정 교량·마크 값을 쓰지 않는다. 콘크리트 모양은 구조읽기 json 의 정면도 윤곽·사교·폭에서 만든다.
사용: make_cover_fn(S 구조읽기 dict, zmap) -> fn((x', y, z)) = 가장 가까운 콘크리트 면까지 거리(mm, 안쪽 +)
      trim_ends(points, fn, cover) -> (새 점 목록, 줄어든 길이 합)"""
import math


def make_zmap(S):
    st = S["structure"]
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    ytop_col = st["columns"][0]["y_top_drawn"]
    return lambda yd: el0 + (yd - yb) + (brk if yd >= ytop_col - 0.5 else 0.0)


def make_cover_fn(S, zmap):
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    pr = st["coping_profile_drawn"]
    cp = st["coping_plan"]
    W, k = cp["width"], cp["shear_k"]
    top = [(a - cl, b - cl, zmap(c)) for a, b, c in pr["top"]]
    sof = [(x1 - cl, zmap(y1), x2 - cl, zmap(y2)) for x1, y1, x2, y2 in pr["soffit"]]
    XL, XR = pr["x_left"] - cl, pr["x_right"] - cl

    def topz(u):
        for a, b, z in top:
            if a - 1 <= u <= b + 1:
                return z
        return top[-1][2] if u > 0 else top[0][2]

    def sofz(u):
        for x1, z1, x2, z2 in sof:
            if x1 - 1 <= u <= x2 + 1:
                return z1 if x2 == x1 else z1 + (z2 - z1) * (u - x1) / (x2 - x1)
        return sof[0][1]

    def fn(p):
        x, y, z = p
        u = x + k * y
        return min(W / 2.0 - abs(y), u - XL, XR - u, topz(u) - z, z - sofz(u))
    return fn


def _lerp(p, q, t):
    return tuple(p[i] + t * (q[i] - p[i]) for i in range(3))


def trim_ends(pts, fn, cover):
    pts = [tuple(p) for p in pts]
    trimmed = 0.0
    for end in (0, -1):
        guard = 0
        while len(pts) >= 2 and guard < 6:
            guard += 1
            i0, i1 = (0, 1) if end == 0 else (len(pts) - 1, len(pts) - 2)
            p, q = pts[i0], pts[i1]
            if fn(p) >= cover - 0.5:
                break
            if fn(q) <= fn(p) + 0.5:                       # 끝을 줄여도 나아지지 않는 위반(예: 옆면에 평행한 철근) -> 줄이지 않음
                break
            if fn(q) < cover - 0.5:                        # 이 구간 전체가 피복 안쪽이 아님 -> 꼭짓점 제거(다리 전체 삭제) 후 다음 구간
                trimmed += math.dist(p, q)
                pts.pop(i0)
                continue
            lo, hi = 0.0, 1.0                              # lo = 위반, hi = 만족
            for _ in range(40):
                mid = (lo + hi) / 2.0
                if fn(_lerp(p, q, mid)) >= cover:
                    hi = mid
                else:
                    lo = mid
            newp = _lerp(p, q, hi)
            trimmed += math.dist(p, newp)
            pts[i0] = newp
            break
    return pts, trimmed


def _len(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def push_inside(pts, fn, cover):
    """피복보다 가까운 꼭짓점을 가장 가까운 면의 안쪽 법선 방향으로 밀어 넣는다(끝이 끝면에 닿은 직선은 줄어들고, 끝면을 따라 서 있는 다리(예: 꺾임 철근의 수직 구간)는 통째로 안쪽으로 이동).
    반환: (새 점 목록, 줄어든 길이 합 = 이전 길이 − 이후 길이)"""
    before = _len(pts)
    out = []
    for p in pts:
        p = tuple(p)
        for _ in range(8):
            c = fn(p)
            if c >= cover - 0.5:
                break
            h = 1.0
            g = []
            for i in range(3):
                a = list(p)
                a[i] += h
                b = list(p)
                b[i] -= h
                g.append((fn(tuple(a)) - fn(tuple(b))) / (2 * h))
            gn = math.sqrt(sum(v * v for v in g))
            if gn < 1e-6:
                break
            step = (cover - c) / gn
            p = tuple(p[i] + g[i] / gn * step * 1.0 for i in range(3))
        out.append(p)
    return out, max(0.0, before - _len(out))
