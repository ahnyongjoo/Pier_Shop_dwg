# -*- coding: utf-8 -*-
"""기초 주철근·중간 철근·고리를 풍선 지시선에서 읽는다(2026-11-18 운곡교 시험, 모든 교량 공통 규칙. 마크 번호·교량 이름은 코드에 없음).
 읽는 순서
  1) 평면도·정면도의 풍선(밑줄+마크 글자)과 지시선(footing_leaders): 점 hit(정면도 단면 점 CSBSEC1), 선 hit(지시선이 철근 선을 가로지르며 표시선이 있는 곳)
  2) 재료표 행(길이식 A + k*B, 형식, 직경, 기초당 본수)으로 방향 판정: A 가 기초 가로-2피복 이면 x 방향, 세로-2피복 이면 y 방향, 두 치수가 모두 크고 L=2(A+B) 이면 고리
  3) y 방향 철근 = 정면도 점 hit: 점 행의 높이 z, 간격(풍선 '@N'), 위치 잔여값(상대 x mod N) 이 같은 그 행의 모든 점(거울) 이 그 마크 위치.
     본수가 모자라면 같은 행의 맨 바깥 점(가장자리 철근)으로 채운다(기록). N 이 점 간격보다 작으면(엇갈림) 같은 잔여값의 다른 행도 포함.
  4) x 방향 철근 = 평면도 선 hit: y 위치 표본(상대 y)에서 간격 N·잔여값을 읽고 평면 치수(격자 한계) 안의 거울 위치로 확장, 가장자리(±(세로/2-피복)) 철근으로 본수 보충.
     높이 = 정면도 풍선이 가로선을 가리키면 그 가로선(중간 높이), 아니면 같은 면(평면 지시선 x 쪽: 글자 '하면'·'상면' 위치) 정면도 가로선을 바깥 → 안쪽 순서로 직경 큰 쪽 → 작은 쪽과 짝지음(가정으로 기록).
  5) 층 보정: 피복(도면 글자)은 항상 우선 — 상면 철근 무리는 통째로 아래로, 하면 철근은 위로 밀어 피복을 지킨다(기록).
"""
import collections
import re

import footing_leaders as FL


def dia_num(s):
    return float("".join(c for c in s if c.isdigit()))


def read_main(info, S, spans, yb, yt, rows, nper, issues, assumptions, deviations):
    """반환 dict(bars=[mark,dir,pos,z,face,mid,r], rings=[mark,z,hx,hy])"""
    msp, cx, cy, fw, T, cover = info["msp"], info["cx"], info["cy"], info["fw"], info["T"], info["cover"]
    T = T or (yt - yb)                                     # 기초 두께 치수를 못 읽는 도면(예: 중인천교)은 정면도 기초 아래·위 높이 차를 쓴다(2026-11-18)
    sy = S["structure"]["footing"].get("size_y_plan") or fw
    xc0 = (spans[0][0] + spans[0][1]) / 2.0
    Cp = FL.collect(msp, (cx - fw / 2 - 1800, cx + fw / 2 + 1800, cy - sy / 2 - 1500, cy + sy / 2 + 100))
    Cf = FL.collect(msp, (spans[0][0] - 2000, spans[-1][1] + 2600, yb - 1900, yt + 700))
    txt = {}
    for s, x, y, lay in info["txt"]:
        if s in ("하면", "상면") and abs(x - cx) < fw and abs(y - cy) < fw:
            txt.setdefault(s, (x, y))
    left_is_bottom = True
    if "하면" in txt and "상면" in txt:
        left_is_bottom = txt["하면"][0] < txt["상면"][0]
    else:
        issues.append("평면도 '하면'·'상면' 글자를 못 찾음 — 왼쪽=하면 으로 가정")
    face_of_dx = lambda dx: ("bot" if (dx < 0) == left_is_bottom else "top")
    gy_half = None
    for s, x, y, r in Cp["texts"]:
        m = re.fullmatch(r"(\d+)@(\d+)=([\d.]+)", s)
        if m:
            tot = float(m.group(3)) * (1000 if "." in m.group(3) else 1)
            if 0.8 * sy < tot < sy:
                gy_half = tot / 2.0
    edge_y = sy / 2.0 - cover
    ylim = gy_half if gy_half else edge_y
    bal = {"plan": collections.defaultdict(list), "front": collections.defaultdict(list)}
    for nm, C, ref in (("plan", Cp, (cx, cy)), ("front", Cf, (xc0, yb))):
        for mk, u in FL.find_balloons(C):
            segs = FL.leader_segments(C, u)
            h = FL.hits(C, segs, u)
            bal[nm][mk].append(dict(u=u, hits=h, N=FL.label_pitch(C, u)))
    dots_all = [(round(x - xc0, 1), round(y - yb, 1)) for x, y in Cf["dots"]]
    dots_all = [d for d in dots_all if abs(d[0]) <= fw / 2 + 30 and -50 <= d[1] <= T + 50]
    claimed = set()
    bars, rings = [], []
    marks = [m for m in rows if m.startswith("B") and nper.get(m)]
    marks.sort(key=lambda m: int(m[1:]) if m[1:].isdigit() else 999)

    def kind(mk):
        r = rows[mk]
        d = r["dims"]
        if r["type"] == "XI":
            return "zig"
        if len(d) >= 2 and d[0] > 0.6 * (fw - 2 * cover) and d[1] > 0.6 * (sy - 2 * cover) and abs(r["L_mm"] - 2 * (d[0] + d[1])) < 3:
            return "ring"
        A = d[0] if d else r["L_mm"]
        if abs(A - (fw - 2 * cover)) <= 0.08 * fw:
            return "x"
        if abs(A - (sy - 2 * cover)) <= 0.08 * sy:
            return "y"
        return "?"

    K = {mk: kind(mk) for mk in marks}
    # --- 고리: 정면도 점 hit 가 있는 같은 x 기둥의 모든 점 = 높이
    for mk in [m for m in marks if K[m] == "ring"]:
        fh = bal["front"].get(mk)
        if not fh or not fh[0]["hits"]["dots"]:
            issues.append("%s: 정면도 풍선 지시선이 닿는 단면 점을 못 찾음 — 고리 높이를 정할 수 없어 만들지 않음" % mk)
            continue
        hx = fh[0]["hits"]["dots"][0][0] - xc0
        col = sorted(d for d in dots_all if abs(d[0] - hx) < 6)
        zs = [d[1] for d in col]
        claimed.update(col)
        if len(zs) != nper[mk]:
            issues.append("%s: 고리 높이 점 %d 개 ≠ 기초당 본수 %d" % (mk, len(zs), nper[mk]))
        rings.append(dict(mark=mk, z=zs, hx=rows[mk]["dims"][0] / 2.0, hy=rows[mk]["dims"][1] / 2.0))
        assumptions.append("%s: 고리 높이 = 정면도 풍선 지시선이 가리키는 점이 속한 기둥(x=%+.0f)의 점 %d 개 %s" % (mk, hx, len(zs), [round(z) for z in zs]))
    # --- y 방향: 정면도 점
    rowz = collections.defaultdict(list)
    for d in dots_all:
        rowz[round(d[1])].append(d)
    for mk in [m for m in marks if K[m] == "y"]:
        fh = bal["front"].get(mk)
        if not fh or not fh[0]["hits"]["dots"]:
            issues.append("%s: 정면도 풍선 지시선이 닿는 단면 점을 못 찾음 — 만들지 않음" % mk)
            continue
        h = fh[0]
        smp = [(d[0] - xc0, d[1] - yb) for d in h["hits"]["dots"]]
        z0 = round(smp[0][1])
        xs = sorted(abs(s[0]) for s in smp)
        sp = sorted({round(b - a) for a, b in zip(xs, xs[1:]) if b - a > 1})
        pitch_s = sp[0] if sp else None
        N = h["N"] or pitch_s
        if not N:
            issues.append("%s: 간격(@N·표본 점 간격)을 못 읽음" % mk)
            continue
        classes = {round(abs(s[0])) % N for s in smp}
        stag = bool(pitch_s and N < pitch_s)
        inner = lambda d: abs(d[0]) < fw / 2 - 150
        match = lambda d: round(abs(d[0])) % N in classes
        use_rows = [z0]
        if stag:
            for z, ds in rowz.items():
                if z != z0 and sum(1 for d in ds if d not in claimed and match(d) and inner(d)) >= 3:
                    use_rows.append(z)
        pos_by_z = {}
        for z in sorted(use_rows):
            ps = [d[0] for d in rowz[z] if d not in claimed and match(d) and inner(d)]
            pos_by_z[z] = sorted({round(abs(v)) for v in ps} | {-round(abs(v)) for v in ps})
        tot = sum(len(v) for v in pos_by_z.values())
        edge_note = ""
        if tot < nper[mk] and len(pos_by_z) == 1:
            rest = sorted({round(abs(d[0])) for d in rowz[z0] if d not in claimed and not match(d) and not inner(d)}, reverse=True)
            for r_ in rest:
                if tot < nper[mk]:
                    pos_by_z[z0] = sorted(set(pos_by_z[z0]) | {r_, -r_})
                    edge_note += " 가장자리 철근 ±%d 추가" % r_
                    tot = len(pos_by_z[z0])
        for z, ps in pos_by_z.items():
            for p in ps:
                for d in rowz[z]:
                    if abs(abs(d[0]) - abs(p)) < 3:
                        claimed.add(d)
        if tot != nper[mk]:
            issues.append("%s: 정면도 점으로 읽은 위치 %d 개 ≠ 재료표 기초당 본수 %d (도면 점 %d 개로 만듦 — 도면↔재료표 불일치)" % (mk, tot, nper[mk], tot))
            deviations.append(dict(mark=mk, built="정면도 점 %d 개" % tot, table="재료표 %d 본" % nper[mk], reason="도면에 그려진 점 위치만 사용(도면 우선), 모자란 위치를 추정으로 채우지 않음"))
        assumptions.append("%s: y 방향. 정면도 풍선 지시선이 점 %d 개(높이 %g, 표본 간격 %s, 풍선 @%s)를 가리킴 → 위치 = 간격 %d 잔여 %s 인 점%s%s" % (
            mk, len(smp), z0, pitch_s, h["N"], N, sorted(classes), (" (엇갈림: 점 행 %s 모두)" % sorted(pos_by_z)) if stag else "", edge_note))
        for z, ps in pos_by_z.items():
            bars.append(dict(mark=mk, dir="y", pos=ps, z=float(z), face=None, src="정면도 점 행 z=%g" % z))
    # --- x 방향: 평면 지시선이 가로선을 가리킴
    flines = [l for l in Cf["lines"] if l[0] == "CS-RBAR-MAJR" and abs(l[2] - l[4]) < 1 and abs(l[3] - l[1]) > 0.45 * fw and yb < l[2] < yt]
    zlines = sorted({round(l[2] - yb) for l in flines})
    line_used = set()
    pending = []
    for mk in [m for m in marks if K[m] == "x"]:
        ph = bal["plan"].get(mk)
        fh = bal["front"].get(mk)
        if not ph:
            issues.append("%s: 평면도 풍선을 못 찾음 — 만들지 않음" % mk)
            continue
        hh = ph[0]
        hl = [(b, q) for b, q in hh["hits"]["lines"] if abs(b[2] - b[4]) < 1]
        if not hl:
            issues.append("%s: 평면도 지시선이 닿는 가로 철근 선을 못 찾음 — 만들지 않음" % mk)
            continue
        ys = [round(q[1] - cy) for b, q in hl]
        face = face_of_dx(sum(q[0] - cx for b, q in hl) / len(hl))
        a = sorted({abs(y) for y in ys})
        N = hh["N"] or (min(b - c for c, b in zip(a, a[1:])) if len(a) > 1 else None)
        if not N:
            issues.append("%s: 간격을 못 읽음" % mk)
            continue
        inner_ = [v for v in a if v <= ylim]
        pd = dict(mk=mk, face=face, N=N, res={v % N for v in inner_}, samples=a, levels=None)
        if fh and fh[0]["hits"]["lines"]:
            pd["levels"] = sorted({round(b[2] - yb) for b, q in fh[0]["hits"]["lines"] if abs(b[2] - b[4]) < 1})
            line_used |= set(pd["levels"])
            if fh[0]["N"] and fh[0]["N"] != N:                    # 층이 여러 개인 철근은 정면도 풍선의 @간격이 층 합친 간격
                issues.append("%s: 평면 풍선 @%d 와 정면도 풍선 @%d 가 다름(도면↔도면) — 정면도 값 사용" % (mk, N, fh[0]["N"]))
                pd["N"] = fh[0]["N"]
                pd["res"] = {v % pd["N"] for v in inner_}
        pending.append(pd)

    def poses(N, res, lim):
        out = set()
        for r_ in res:
            k = 0
            while r_ + N * k <= lim + 1e-6:
                out |= {r_ + N * k, -(r_ + N * k)}
                k += 1
        return sorted(out)

    for pd in pending:
        mk, N, res, nf = pd["mk"], pd["N"], pd["res"], nper[pd["mk"]]
        if pd["levels"]:
            lv = pd["levels"]
            classes = sorted({r_ % (2 * N) for r_ in res} | {(r_ + N) % (2 * N) for r_ in res})
            lam = None
            for lim_ in range(int(ylim), int(edge_y) + 1, 50):
                sets = [poses(2 * N, [c], lim_) for c in classes]
                if sum(len(sets[i % len(sets)]) for i in range(len(lv))) == nf:
                    lam = lim_
                    break
            if lam is None:
                lam = int(edge_y)
                sets = [poses(2 * N, [c], lam) for c in classes]
            tots = 0
            # 층마다 번갈아(엇갈림): 가장 많은 위치를 갖는 종류가 맨 위층과 맞게
            order = list(range(len(sets)))
            for i, z in enumerate(reversed(lv)):
                st = sets[order[(i) % len(sets)]]
                bars.append(dict(mark=mk, dir="x", pos=st, z=float(z), face="mid", mid=True, src="정면도 가로선 z=%g" % z))
                tots += len(st)
            if tots != nf:
                issues.append("%s: 중간 높이 위치 합 %d ≠ 본수 %d" % (mk, tots, nf))
            assumptions.append("%s: x 방향 중간 높이. 정면도 풍선이 가로선 z=%s 를 가리키고 평면 지시선이 |y|=%s(간격 %d)를 가리킴 → 층마다 y 위치가 번갈아(잔여 %s mod %d). 위치 한계 |y|≤%g 는 도면에서 안 읽혀 재료표 본수에 맞춰 정함. 층↔종류 짝은 가정" % (mk, lv, pd["samples"], N, classes, 2 * N, lam))
            continue
        ps = poses(N, res, ylim)
        note = ""
        if len(ps) < nf:
            ps2 = sorted(set(ps) | {edge_y, -edge_y})
            if len(ps2) == nf:
                ps, note = ps2, " + 가장자리 철근 ±%g" % edge_y
        if len(ps) != nf:
            alt = None
            for r_ in range(0, N, 125 if N % 125 == 0 else N):
                c1 = poses(N, [r_], ylim)
                c2 = sorted(set(c1) | {edge_y, -edge_y})
                if len(c1) == nf:
                    alt = (r_, c1, "")
                    break
                if len(c2) == nf:
                    alt = (r_, c2, " + 가장자리 ±%g" % edge_y)
                    break
            if alt:
                issues.append("%s: 평면 지시선 표본(|y|=%s)으로 만든 위치 %d 개 ≠ 본수 %d → 본수가 맞는 잔여 %d%s 로 대체(도면↔재료표 불일치, 확인 필요)" % (mk, pd["samples"], len(ps), nf, alt[0], alt[2]))
                deviations.append(dict(mark=mk, built="y 위치 잔여 %d mod %d%s" % (alt[0], N, alt[2]), table="평면 지시선 표본 |y|=%s" % pd["samples"], reason="지시선 표본 위치로는 재료표 본수 %d 가 안 맞아 본수가 맞는 배치를 사용" % nf))
                ps = alt[1]
            else:
                issues.append("%s: 위치 %d 개 ≠ 본수 %d, 대체 배치 없음 — 도면 값으로 만듦" % (mk, len(ps), nf))
        assumptions.append("%s: x 방향. 평면 지시선이 |y|=%s 를 가리킴(간격 %d, 면=%s) → 위치 %d 개%s" % (mk, pd["samples"], N, "하면" if pd["face"] == "bot" else "상면", len(ps), note))
        bars.append(dict(mark=mk, dir="x", pos=ps, z=None, face=pd["face"], src="평면 지시선"))
    # --- x 방향 높이: 같은 면 정면도 가로선(중간 높이용 제외)을 바깥 → 안쪽 = 직경 큰 쪽 → 작은 쪽
    for face in ("bot", "top"):
        grp = [b for b in bars if b["dir"] == "x" and b["z"] is None and b["face"] == face]
        if not grp:
            continue
        band = [z for z in zlines if z not in line_used and ((z < T * 0.25) if face == "bot" else (z > T * 0.75))]
        band = sorted(band) if face == "bot" else sorted(band, reverse=True)
        dg = sorted({dia_num(rows[b["mark"]]["dia"]) for b in grp}, reverse=True)
        if len(dg) != len(band):
            issues.append("%s면 x 방향 마크 직경 종류 %d 개 ≠ 정면도 가로선 %d 개 — 높이 짝짓기가 불확실(가까운 선에 맞춤)" % ("하" if face == "bot" else "상", len(dg), len(band)))
        for b in grp:
            i = dg.index(dia_num(rows[b["mark"]]["dia"]))
            if band:
                b["z"] = float(band[min(i, len(band) - 1)])
                b["src"] = "정면도 가로선 z=%g (직경 큰 쪽이 바깥)" % b["z"]
        assumptions.append("%s면 x 방향 마크 %s: 정면도에 이 마크 풍선이 없어, 같은 면 정면도 가로선 z=%s 를 바깥 → 안쪽 순으로 직경 큰 마크부터 짝지음(가정)" % ("하" if face == "bot" else "상", sorted({b["mark"] for b in grp}), band))
    bars = [b for b in bars if b["z"] is not None]
    for b in bars:
        b["r"] = dia_num(rows[b["mark"]]["dia"]) / 2.0
        if b["face"] is None:
            b["face"] = "bot" if b["z"] < T * 0.25 else ("top" if b["z"] > T * 0.75 else "mid")
    top = [b for b in bars if b["face"] == "top"]
    if top:
        d_ = max(b["z"] + b["r"] for b in top) - (T - cover)
        if d_ > 0.01:
            drawn = max(b["z"] for b in top)
            for b in top:
                b["z"] -= d_
            deviations.append(dict(mark="상면 철근 전체", built="도면 높이보다 %.1f 아래" % d_, table="도면 가장 바깥 철근 중심 z=%g" % drawn, reason="피복 %g 우선 — 상면 철근 무리를 통째로 내림(도면 높이 그대로면 철근 윗면이 기초 위에서 %.1f)" % (cover, T - cover - d_ + d_ - (T - cover) + (T - (drawn + max(b["r"] for b in top))))))
    bot = [b for b in bars if b["face"] == "bot"]
    if bot:
        d_ = cover - min(b["z"] - b["r"] for b in bot)
        if d_ > 0.01:
            for b in bot:
                b["z"] += d_
            deviations.append(dict(mark="하면 철근 전체", built="도면 높이보다 %.1f 위" % d_, table="도면 최하 철근", reason="피복 %g 우선" % cover))
    return dict(bars=bars, rings=rings, kinds=K)
