# -*- coding: utf-8 -*-
"""코핑 철근 일반 생성기(RULES G21): 코핑구조도 dxf 와 재료표만으로 철근을 만든다(좌표·마크별 개수를 코드에 박지 않음).
1단계 범위: 조립도(①②CYCLE)의 주철근(형식 I·II·III·IV·VII). 나머지(스터럽 V, 고리 VI·VIII, 타이 III)는 다음 단계.
검증: 기존 생성기(daehoji_coping_from_dxf.py, 대호지 전용) 결과와 같은지 비교(python coping_general.py --compare).
다르게 나오면 '새 도면 또는 규칙 위반' 으로 보고 멈춘다(추정 금지)."""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import rebar_shapes as RS

DXF = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교\코핑구조도(P1~P3,P5~P8).dxf"
TABLE = os.path.join(HERE, "..", "data", "daehoji_material_table.json")
OLD = os.path.join(HERE, "..", "data", "daehoji_coping_bars.json.bak_대호지전용생성기_수정20")  # 기준: 대호지 전용 생성기 결과(수정20)
DIA = {"H13": 12.7, "H16": 15.9, "H19": 19.1, "H22": 22.2, "H25": 25.4, "H29": 28.6}


_KDS = json.load(open(os.path.join(HERE, "..", "data", "bend_radius_kds.json"), encoding="utf-8"))["by_designation"]   # 공통사항 표(RULES G39)


def bend_radius(d):
    """중심선 굽힘 반지름 — 공통사항 표(KDS 24 14 21 표 4.5-1, data/bend_radius_kds.json)에서 직경별로 읽는다. d = 공칭직경(mm) 또는 호칭 번호."""
    r = _KDS.get(str(int(round(d))))
    if r:
        return r["min_center_R"]
    return 1.5 * d if d <= 16.0 else 2.25 * d     # 표에 없는 직경만 예전 식


def table_rows():
    return {r["mark"]: r for r in json.load(open(TABLE, encoding="utf-8"))["rows"]}


def expected_lengths(shape, dims):
    mid = {k: (v[0] + v[1]) / 2.0 for k, v in dims.items()}
    if shape == "I":
        return [mid["A"]]
    if shape == "II":
        return [mid["A"], mid["B"]]
    if shape == "III":
        return [mid["A"], mid["B"], mid["B"]]
    if shape == "IV":
        return [mid["A"], mid["B"], mid["C"]]
    if shape == "VII":
        return [mid["A"], mid["B"], mid["C"], mid["D"]]
    return None


def section_w(msp, views, name=None):
    name = name or CR.VIEW["section_ref"]
    """단면 철근 점(CSBSEC1)의 폭 방향 위치: 아래 줄(1주기) w1, 위 줄에서 w1 을 뺀 것(2주기) w2. 기준 = 단면 윤곽 bbox 최솟값."""
    v = views[name]
    bx0, bz0, bx1, bz1 = v["bbox"]
    dots = []
    for e in msp:
        if e.dxftype() == "INSERT" and e.dxf.name == CR.BLK["section_dot"]:
            p = e.dxf.insert
            if bx0 - 300 <= p.x <= bx1 + 300 and bz0 - 300 <= p.y <= bz1 + 300:
                dots.append((p.x - bx0, p.y - bz0))
    zmin = min(z for w, z in dots)
    zmax = max(z for w, z in dots)
    w1 = sorted(round(w, 1) for w, z in dots if abs(z - zmin) < 30)
    w2 = [w for w in sorted(round(w, 1) for w, z in dots if abs(z - zmax) < 30) if all(abs(w - a) > 1 for a in w1)]
    return w1, w2


def build_main_bars(dxf=DXF):
    msp = CR.load(dxf)
    views = CR.read_views(msp)
    asm = {CR.view_key(n): v for n, v in views.items() if n.startswith(CR.VIEW["assembly_prefix"])}
    w1, w2 = section_w(msp, views)
    rb = CR.lines_of(msp, CR.LAYER["rebar"])
    table = table_rows()
    hits = CR.balloon_hits(msp, rb)
    bars, log = [], []
    done = set()
    fail = {}
    for mk, hit_idx, pos in sorted(hits, key=lambda h: (int(h[0][1:]), h[2])):
        if mk in done or mk not in table:
            continue
        row = table[mk]
        exp = expected_lengths(row["shape"], row["dims"])
        if exp is None:
            continue  # 스터럽·고리·타이 등은 다음 단계
        # 풍선이 가리키는 선이 속한 조립도 뷰
        chains = []
        for hi in hit_idx:
            l = rb[hi]
            for key, v in asm.items():
                b = v["bbox"]
                if b[0] - 50 <= min(l[0], l[2]) and max(l[0], l[2]) <= b[2] + 50 and b[1] - 50 <= min(l[1], l[3]) and max(l[1], l[3]) <= b[3] + 3500:
                    local = [x for x in rb if b[0] - 50 <= min(x[0], x[2]) and max(x[0], x[2]) <= b[2] + 50 and b[1] - 50 <= min(x[1], x[3]) and max(x[1], x[3]) <= b[3] + 3500]
                    li = local.index(l)
                    for ch in CR.find_chains(local, li, exp):
                        pts = CR.chain_points_any(local, ch)
                        if pts:
                            chains.append((key, pts))
        uniq = {}
        for key, pts in chains:
            uniq[(key, tuple(sorted((round(p[0]), round(p[1])) for p in pts)))] = (key, pts)
        if len(uniq) != 1:
            fail[mk] = "%s: 사슬 후보 %d개(표 길이 %s)" % (mk, len(uniq), [round(x) for x in exp])
            continue
        key, pts = list(uniq.values())[0]
        b = asm[key]["bbox"]
        ws = w1 if key == "조립1" else w2
        if len(ws) != row["n"]:
            fail[mk] = "%s: 단면 점 %d개 ≠ 표 개수 %d" % (mk, len(ws), row["n"])
            continue
        dia = DIA[row["size"]]
        R = bend_radius(dia) if len(pts) > 2 else 0.0
        for i, w in enumerate(ws):
            P = [[round(p[0] - b[0], 2), w, round(p[1] - b[1], 2)] for p in pts]
            bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P, "radius": round(R, 2)}], "note": key})
        done.add(mk)
        fail.pop(mk, None)
        log.append("%s: 도면에서 %s 의 선 %d개 사슬 -> %d본" % (mk, key, len(pts) - 1, len(ws)))
    for mk, msg in fail.items():
        if mk not in done:
            log.append("미해결 " + msg + (" (조립도가 아닌 뷰의 철근 — 다음 단계)" if table[mk]["shape"] == "III" else " — 멈춤/이슈 대상"))
    return bars, log


def compare(bars):
    """기존(대호지 전용) 생성기 결과와 비교: 마크별 같은 w 위치의 점 목록이 TOL 안에서 같은지."""
    old = json.load(open(OLD, encoding="utf-8"))["bars"]
    oldm = {}
    for b in old:
        oldm.setdefault(b["mark"], []).append(b)
    bad = 0
    for mk in sorted({b["mark"] for b in bars}, key=lambda s: int(s[1:])):
        new = [b for b in bars if b["mark"] == mk]
        o = oldm[mk]
        if len(new) != len(o):
            print("  %s 개수 새 %d / 기존 %d" % (mk, len(new), len(o)))
            bad += 1
            continue
        maxd = 0.0
        for nb, ob in zip(sorted(new, key=lambda b: b["pieces"][0]["pts"][0][1]), sorted(o, key=lambda b: b["pieces"][0]["pts"][0][1])):
            A = nb["pieces"][0]["pts"]
            B = ob["pieces"][0]["pts"]
            sa = sorted((round(p[0]), round(p[1]), round(p[2])) for p in A)
            sb = sorted((round(p[0]), round(p[1]), round(p[2])) for p in B)
            if len(sa) != len(sb):
                maxd = 9999
                break
            for x, y in zip(sorted(A, key=lambda p: (p[1], p[0], p[2])), sorted(B, key=lambda p: (p[1], p[0], p[2]))):
                maxd = max(maxd, math.dist(x, y))
        ok = maxd <= 2.5
        print("  %s %s 최대 점 차이 %.2f mm (새 %d본)" % (mk, "OK" if ok else "다름", maxd, len(new)))
        bad += 0 if ok else 1
    return bad


COVER = 120.0  # 피복 우선(G18 단서·G20): 스터럽 중심 피복이 이보다 작으면 120 에 맞춘다(재료표 길이 오류로 기록, issues.TABLE_ERRORS)


def front_profile(view):
    """정면도 윤곽 덩어리 -> (s, z) 다각형(왼쪽 위에서 시계 방향), 기준 = bbox 최솟값."""
    import collections
    segs = set()
    for l in view["lines"]:
        p, q = (round(l[0]), round(l[1])), (round(l[2]), round(l[3]))
        if p != q:
            segs.add((p, q) if p <= q else (q, p))
    adj = collections.defaultdict(list)
    for p, q in segs:
        adj[p].append(q)
        adj[q].append(p)
    start = min(adj, key=lambda v: (v[0], -v[1]))
    path, prev, cur = [start], None, start
    for _ in range(len(adj) + 2):
        nxt = [v for v in adj[cur] if v != prev]
        if not nxt:
            break
        nxt.sort(key=lambda v: (v[0], v[1]), reverse=(prev is None))
        n = nxt[0]
        if n == start:
            break
        path.append(n)
        prev, cur = cur, n
    x0, y0 = round(view["bbox"][0]), round(view["bbox"][1])  # 윤곽 점을 정수로 반올림하므로 기준도 정수(뷰 위치 s 와 같은 기준)
    return [(v[0] - x0, v[1] - y0) for v in path]


def span_at(poly, sv):
    zs = []
    for i in range(len(poly)):
        (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % len(poly)]
        if x1 != x2 and min(x1, x2) <= sv <= max(x1, x2):
            zs.append(z1 + (z2 - z1) * (sv - x1) / float(x2 - x1))
    return (min(zs), max(zs)) if zs else (0.0, 3000.0)


def section_boxes(msp, views, name=None):
    name = name or CR.VIEW["section_ref"]
    """단면의 스터럽 박스 열: 가장 낮은 줄의 짧은 가로선(폭 < 2000) 구간 목록 [(w0, w1)]. 기준 = 단면 윤곽 bbox 최솟값."""
    b = views[name]["bbox"]
    H = [l for l in CR.lines_of(msp, CR.LAYER["rebar"])
         if abs(l[1] - l[3]) < 0.5 and b[0] - 200 <= min(l[0], l[2]) and max(l[0], l[2]) <= b[2] + 200 and b[1] - 200 <= l[1] <= b[3] + 200
         and abs(l[2] - l[0]) < 2000]
    zmin = min(l[1] for l in H)
    return sorted((round(min(l[0], l[2]) - b[0], 1), round(max(l[0], l[2]) - b[0], 1)) for l in H if abs(l[1] - zmin) < 1.0)


def build_stirrups(dxf=DXF):
    """스터럽 V(C12~C18 …): 정면도 수직선 = 스터럽 위치, 단면 박스 열, 표 개수를 위치 순서대로 나눠 마크에 배정, 풍선 지시선으로 교차 확인."""
    msp = CR.load(dxf)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    poly = front_profile(fv)
    fx0, fy0 = round(fx0), round(fy0)
    boxes = section_boxes(msp, views)
    table = table_rows()
    marks = sorted((m for m, r in table.items() if r["shape"] == "V"), key=lambda s: int(s[1:]))
    nb = len(boxes)
    counts = []
    for m in marks:
        if table[m]["n"] % nb:
            raise SystemExit("스터럽 %s 개수 %d 가 박스 열 수 %d 로 나누어지지 않음 — 멈춤" % (m, table[m]["n"], nb))
        counts.append(table[m]["n"] // nb)
    # 정면도 수직선(스터럽 위치): 길이 > 1000, 양끝 피복선(윤곽 끝에서 150 이내) 제외
    rb = CR.lines_of(msp, CR.LAYER["rebar"])
    v = {}
    for l in rb:
        if abs(l[0] - l[2]) < 0.5 and abs(l[3] - l[1]) > 1000 and fx0 - 300 <= l[0] <= fx1 + 300 and fy0 - 300 <= min(l[1], l[3]) and max(l[1], l[3]) <= fy1 + 300:
            s = l[0] - fx0
            if 150 < s < (fx1 - fx0) - 150:
                v[round(s)] = (round(min(l[1], l[3]) - fy0), round(max(l[1], l[3]) - fy0))
    stations = sorted((s, zb, zt) for s, (zb, zt) in v.items())
    if len(stations) != sum(counts):
        raise SystemExit("스터럽 위치 %d개 ≠ 표 합계 %d (마크 %s %s) — 멈춤" % (len(stations), sum(counts), marks, counts))
    # 풍선 지시선 교차 확인: 스터럽 마크의 풍선이 가리키는 수직선이 그 마크 그룹에 속해야 한다
    group_of = {}
    k = 0
    for m, c in zip(marks, counts):
        for _ in range(c):
            group_of[stations[k][0]] = m
            k += 1
    msg = []
    for mk, hit_idx, pos in CR.balloon_hits(msp, rb):
        if mk in marks:
            for hi in hit_idx:
                l = rb[hi]
                if abs(l[0] - l[2]) < 0.5 and round(l[0] - fx0) in group_of and group_of[round(l[0] - fx0)] != mk:
                    msg.append("풍선 %s 가 가리킨 위치 s=%d 는 %s 그룹" % (mk, round(l[0] - fx0), group_of[round(l[0] - fx0)]))
    if msg:
        raise SystemExit("스터럽 마크 배정이 풍선과 다름 — 멈춤: " + "; ".join(msg[:5]))
    d_st = DIA[table[marks[0]]["size"]]
    mains = [DIA[r["size"]] for m, r in table.items() if r["shape"] in ("I", "II", "IV", "VII")]
    h = (d_st + min(mains)) / 2.0  # 스터럽이 주철근(작은 쪽 지름)을 바깥에서 감싸는 거리(재료표 A·B = 중심선 + 2h)
    out = []
    k = 0
    for m, c in zip(marks, counts):
        Cleg = (table[m]["dims"]["C"][0] + table[m]["dims"]["C"][1]) / 2.0
        for j in range(c):
            s, zb, zt = stations[k]
            k += 1
            lo, hi = span_at(poly, float(s))
            for bi, (wa, wb) in enumerate(boxes):
                wa2 = COVER if bi == 0 else wa - h
                wb2 = 3500.0 - COVER if bi == nb - 1 else wb + h
                ztop = min(float(zt) + h, hi - COVER)
                zbot = max(float(zb) - h, lo + COVER)
                a, b = (float(s), wa2, ztop), (float(s), wb2, ztop)
                R = round(bend_radius(d_st), 2)
                bottom = {"id": "%s-s%03d-b%d" % (m, k, bi), "role": "bottom", "pts": [list(a), [a[0], a[1], zbot], [b[0], b[1], zbot], list(b)], "radius": R}
                lid = {"id": "%s-s%03d-b%d-s2" % (m, k, bi), "role": "lid", "pts": [[a[0], a[1], a[2] - Cleg], list(a), list(b), [b[0], b[1], b[2] - Cleg]], "radius": R}
                out.append({"mark": m, "dia": d_st, "pieces": [bottom, lid], "note": "station s=%d box %d" % (s, bi)})
    return out, ["스터럽 %s: 위치 %d개 × 박스 열 %d = %d본 (그룹 %s)" % (",".join(marks), len(stations), nb, len(out), counts)]


def compare_pieces(new, mark_set):
    old = json.load(open(OLD, encoding="utf-8"))["bars"]
    o = [b for b in old if b["mark"] in mark_set]
    n = [b for b in new if b["mark"] in mark_set]
    if len(o) != len(n):
        print("  개수 새 %d / 기존 %d" % (len(n), len(o)))
        return 1
    key = lambda b: (round(min(q[0] for q in b["pieces"][0]["pts"])), round(min(q[1] for q in b["pieces"][0]["pts"])), round(min(q[2] for q in b["pieces"][0]["pts"])), b["mark"])
    maxd = 0.0
    for nb_, ob in zip(sorted(n, key=key), sorted(o, key=key)):
        for pa, pb in zip(nb_["pieces"], ob["pieces"]):
            srt = lambda P: sorted(P, key=lambda q: (round(q[1]), round(q[0]), round(q[2])))  # 철근 방향(점 순서)이 반대여도 같은 철근
            for x, y in zip(srt(pa["pts"]), srt(pb["pts"])):
                maxd = max(maxd, math.dist(x, y))
    print("  스터럽 %s 최대 점 차이 %.2f mm (%d본)" % ("OK" if maxd <= 2.5 else "다름", maxd, len(n)))
    return 0 if maxd <= 2.5 else 1


def main():
    bars, log = build_main_bars()
    for l in log:
        print(" ", l)
    st, slog = build_stirrups()
    for l in slog:
        print(" ", l)
    if "--compare" in sys.argv:
        return 1 if (compare(bars) or compare_pieces(st, {b["mark"] for b in st})) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
