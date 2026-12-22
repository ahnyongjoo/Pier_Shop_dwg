# -*- coding: utf-8 -*-
"""받침대(교좌면 보강) 철근 S 마크 읽기 — 받침 좌표(받침 배치도)가 없는 도면 세트용(교각 시트 한 장만으로).
교량·마크 번호·치수 값은 코드에 없다. 도면에서 읽는 것:
 1. '교량받침 ELEVATION TABLE'(bearing_table.read): 받침별 EL'X'·h1·C3(긴 변)·C6(짧은 변) → 받침 개수, 받침대 크기, 받침대 두께.
 2. 평면도의 받침대 외곽선: 선(LINE) 4개로 된, 변 길이가 표의 C3 × C6 인 (기울어진) 직사각형. 일반도 쪽 반쪽에만 그려져 있으므로
    온전히 그려진 것(2개 이상)에서 방향(기울기)·중심·간격(pitch)을 읽고, 같은 간격으로 코핑 평면 범위 안까지 늘려 받침대 위치를 정한다.
    (늘린 개수가 표 받침 수 ÷ 2 와 다르면 점검 메모 — 받침대 하나에 받침 두 개[전열·후열]).
 3. 받침대 격자 치수 사슬: '교좌면 보강' 제목 아래 정면 뷰의 가로 사슬(50|75|18@125|75|50, 합 = C3) → 긴 변(e1) 방향 위치,
    그 뷰의 단면 절단 표기 글자(예 C)와 같은 이름의 '단면 C-C' 평면 뷰의 세로 사슬(50|113|7@125|113|50, 합 = C6) → 짧은 변(e2) 방향 위치.
 4. 받침대 높이 기준: 아랫면 = 코핑 윗면(정면도 계단, seat_pedestal._top_z_fn), 윗면 = 아랫면 + 짝 받침들의 h1 평균.
결과는 coping_rebar.py 가 이미 읽는 structure.bearing_pedestals 형식(seat_pedestal.py 와 같음)으로 구조읽기.json 에 넣는다 → coping_rebar 의 seat_bars() 가 그대로 S 마크를 만든다.
사용: python seat_s_marks.py <구조읽기.json> <교각 시트 dxf>   (json 을 제자리에서 갱신; 이미 bearing_pedestals 가 있으면 건드리지 않음)"""
import json
import math
import re
import sys

import ezdxf

import bearing_table as BT
import seat_pedestal as SP

_NUM = re.compile(r"\d{1,3}(?:[.,]\d{3})+$|\d+(?:\.\d+)?$")


def _tok(t):
    """치수 글자 → ('v', 값) | ('r', 개수, 간격) | None  ('=합계' 로 시작하는 글자·합계 붙은 n@p 는 n@p 만 쓴다)"""
    t = t.strip()
    if t.startswith("="):
        return None
    m = re.match(r"(\d+)@(\d+(?:\.\d+)?)(?:\s*=\s*[\d.,]+)?$", t)
    if m:
        return ("r", int(m.group(1)), float(m.group(2)))
    if _NUM.fullmatch(t):
        v = SP._val(t)
        return ("v", v) if v is not None else None
    return None


def _chain(members, horizontal):
    """[(x, y, rot, text)] → (합계, 철근 위치 목록[한쪽 끝 기준]) — 구간 경계마다 철근 한 줄, n@p 구간은 p 간격 n+1 줄(seat_pedestal._chain_bars 와 같은 규칙)"""
    mem = sorted(members, key=(lambda m: m[0]) if horizontal else (lambda m: -m[1]))
    spans, pos = [], 0.0
    for x, y, rot, t in mem:
        k = _tok(t)
        if not k:
            continue
        if k[0] == "r":
            spans.append((pos, k[1], k[2]))
            pos += k[1] * k[2]
        else:
            spans.append((pos, 0, k[1]))
            pos += k[1]
    bars = set()
    for i, (st, n, p) in enumerate(spans):
        if n:
            for j in range(n + 1):
                bars.add(round(st + j * p, 1))
        if i > 0:
            bars.add(round(st, 1))
    return pos, sorted(b for b in bars if 0 < b < pos)


def _dim_texts(d):
    out = []
    for e in d.modelspace():
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            if t:
                rot = round(getattr(e.dxf, "rotation", 0.0) or 0.0) % 360
                out.append((e.dxf.insert[0], e.dxf.insert[1], rot, t))
    return out


def read_grid(d, C3, C6, notes):
    """'교좌면 보강' 제목 뷰의 가로 사슬(= C3)과 짝 단면 뷰의 세로 사슬(= C6). → (long_bars, short_bars, 근거 글) 못 읽으면 (None, None, 이유)"""
    T = _dim_texts(d)
    heads = [(x, y, t) for x, y, r, t in T if "교좌면" in t and "보강" in t]
    why = "'교좌면 보강' 제목 없음"
    for hx, hy, ht in sorted(heads):
        # 가로 사슬: 제목 아래 뷰 안의 n@p 글자가 있는 줄
        reg = [m for m in T if hx - 3500 <= m[0] <= hx + 9000 and hy - 4500 <= m[1] <= hy - 200 and m[2] == 0 and _tok(m[3])]
        reps = [m for m in reg if _tok(m[3])[0] == "r"]
        long_bars, lsrc = None, ""
        for rx, ry, _, rt in reps:
            band = [m for m in reg if abs(m[1] - ry) <= 450]
            tot, bars = _chain(band, True)
            if abs(tot - C3) <= 5:
                long_bars, lsrc = bars, "%s 가로 사슬 %s" % (ht, "|".join(m[3] for m in sorted(band, key=lambda m: m[0])))
                break
        if not long_bars:
            why = "정면 뷰 가로 사슬 합계가 C3(%g)와 맞는 줄 없음" % C3
            continue
        # 단면 절단 표기: 제목 뷰 양쪽의 글자 한 개(예 'C')
        marks = {t for x, y, r, t in T if re.fullmatch(r"[A-Z]", t) and hx - 3500 <= x <= hx + 9000 and hy - 3500 <= y <= hy - 500}
        for mk in sorted(marks):
            sec = [(x, y, t) for x, y, r, t in T if re.fullmatch(r"단면\s*%s\s*-\s*%s" % (mk, mk), t) and x > hx and abs(y - hy) <= 2500]
            for tx, ty, tt in sorted(sec):
                reg2 = [m for m in T if tx - 5500 <= m[0] <= tx + 8000 and ty - 7000 <= m[1] <= ty - 300 and m[2] == 90 and _tok(m[3])]
                for rx, ry, _, rt in [m for m in reg2 if _tok(m[3])[0] == "r"]:
                    band = [m for m in reg2 if abs(m[0] - rx) <= 450]
                    tot, bars = _chain(band, False)
                    if abs(tot - C6) <= 5:
                        return long_bars, bars, "%s; %s 세로 사슬 %s" % (lsrc, tt, "|".join(m[3] for m in sorted(band, key=lambda m: -m[1])))
            why = "단면 절단 표기 %s 와 짝인 '단면 %s-%s' 뷰의 세로 사슬(합 C6=%g)을 못 찾음" % (sorted(marks), "?", "?", C6)
    return None, None, why


def plan_rects(d, C3, C6, box, tol=15.0):
    """box=(x0,y0,x1,y1) 안의 선 4개짜리 직사각형(긴 변 C3·짧은 변 C6) → [(cx, cy, e1(단위벡터, +y 쪽))]"""
    x0, y0, x1, y1 = box
    L = []
    for e in d.modelspace().query("LINE"):
        a, b = e.dxf.start, e.dxf.end
        if x0 <= a[0] <= x1 and y0 <= a[1] <= y1 and x0 <= b[0] <= x1 and y0 <= b[1] <= y1:
            L.append(((a[0], a[1]), (b[0], b[1]), math.dist((a[0], a[1]), (b[0], b[1]))))
    longs = [l for l in L if abs(l[2] - C3) <= tol]
    shorts = [l for l in L if abs(l[2] - C6) <= tol]
    out = []
    used = set()
    for i, a in enumerate(longs):
        for j in range(i + 1, len(longs)):
            b = longs[j]
            ua = ((a[1][0] - a[0][0]) / a[2], (a[1][1] - a[0][1]) / a[2])
            ub = ((b[1][0] - b[0][0]) / b[2], (b[1][1] - b[0][1]) / b[2])
            if abs(ua[0] * ub[1] - ua[1] * ub[0]) > 0.01:                     # 평행
                continue
            ma = ((a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2)
            mb = ((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2)
            if abs(math.dist(ma, mb) - C6) > tol * 2:
                continue
            c = ((ma[0] + mb[0]) / 2, (ma[1] + mb[1]) / 2)
            # 짧은 변 두 개가 양끝에 있어야 완전한 직사각형
            n_short = sum(1 for s in shorts if abs((s[0][0] + s[1][0]) / 2 - c[0]) < C3 / 2 + 50 and abs((s[0][1] + s[1][1]) / 2 - c[1]) < C3 / 2 + 50
                          and abs(math.hypot((s[0][0] + s[1][0]) / 2 - c[0], (s[0][1] + s[1][1]) / 2 - c[1]) - C3 / 2) < tol * 2)
            if n_short >= 2:
                e1 = ua if ua[1] > 0 else (-ua[0], -ua[1])
                out.append((c[0], c[1], e1))
    return out


def read(S, dxf):
    """→ (받침대 목록(bearing_pedestals 형식), 메모 목록, 점검 목록)"""
    notes, issues = [], []
    tab = BT.read(dxf)
    if not tab:
        return [], notes, ["교량받침 ELEVATION TABLE 을 읽지 못함 — 받침대 철근(S)을 만들지 않음"]
    full = [t for t in tab.values() if "C3" in t and "C6" in t]
    if not full:
        return [], notes, ["표에 받침대 크기(C3·C6)가 없음 — 받침대 철근(S)을 만들지 않음"]
    C3, C6 = full[0]["C3"], full[0]["C6"]
    if len({(t["C3"], t["C6"]) for t in full}) > 1:
        notes.append("표의 받침대 크기가 받침마다 다름 %s — 첫 값 %g×%g 로 외곽선을 찾음" % (sorted({(t["C3"], t["C6"]) for t in full}), C3, C6))
    d = ezdxf.readfile(dxf)
    st = S["structure"]
    cp = st["coping_plan"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    ymid = (cp["y_top"] + cp["y_bottom"]) / 2.0
    x0, x1 = cp["x_top_left"], cp["x_top_left"] + cp["length_top"]
    box = (x0 - 300, cp["y_bottom"] - 600, x1 + 300, cp["y_top"] + 600)
    rects = plan_rects(d, C3, C6, box)
    uniq = []
    for r in sorted(rects):
        if not uniq or math.dist(r[:2], uniq[-1][:2]) > 50:
            uniq.append(r)
    rects = uniq
    if len(rects) < 2:
        return [], notes, ["평면도에서 온전히 그려진 받침대 외곽선(%g×%g)이 2개 미만(%d) — 방향·간격을 읽지 못해 받침대 철근(S)을 만들지 않음(위치 추정 금지)" % (C3, C6, len(rects))]
    ang = [math.atan2(r[2][1], r[2][0]) for r in rects]
    if max(ang) - min(ang) > math.radians(0.3):
        notes.append("받침대마다 기울기가 달라 첫 번째 값을 씀")
    e1 = rects[0][2]
    pitch = min(math.dist(rects[i][:2], rects[i + 1][:2]) for i in range(len(rects) - 1))
    # 간격으로 코핑 평면 범위 안까지 늘림 (받침대가 코핑 끝면 안쪽에 들어와야 함)
    ux = (rects[1][0] - rects[0][0], rects[1][1] - rects[0][1])
    un = math.hypot(*ux)
    ux = (ux[0] / un, ux[1] / un)
    anchor = rects[0]
    centers = []
    for k in range(-30, 31):
        c = (anchor[0] + ux[0] * pitch * k, anchor[1] + ux[1] * pitch * k)
        if x0 + C6 / 2.0 <= c[0] <= x1 - C6 / 2.0:
            centers.append(c)
    n_tab = len(tab)
    if n_tab % 2 or len(centers) * 2 != n_tab:
        notes.append("평면도에서 읽은 받침대 %d개 × 받침 2 ≠ 표 받침 %d개 — 도면 확인 필요" % (len(centers), n_tab))
    drawn = sum(1 for c in centers if any(math.dist(c, r[:2]) < 60 for r in rects))
    notes.append("받침대 외곽선: 온전히 그려진 %d개에서 방향 %.2f°·간격 %.0f 를 읽고 코핑 평면 범위 안으로 %d개까지 같은 간격으로 늘림(나머지 %d개는 반쪽 도면에 안 그려져 있음)" % (drawn, math.degrees(math.atan2(e1[1], e1[0])), pitch, len(centers), len(centers) - drawn))
    lb, sb, src = read_grid(d, C3, C6, notes)
    if not lb:
        return [], notes, ["받침대 격자 치수 사슬을 못 읽음(%s) — 받침대 철근(S)을 만들지 않음" % src]
    notes.append("격자 위치 근거: " + src)
    # 받침 번호 짝: 표를 EL 순으로 두 개씩 끊어 받침대 x 순서에 배정(받침대 하나 = 전열·후열 두 개, EL 이 코핑 계단과 같이 오름)
    nos_sorted = [n for n, _ in sorted(tab.items(), key=lambda kv: (kv[1].get("EL", 0), kv[0]))]
    chunks = [nos_sorted[i:i + 2] for i in range(0, len(nos_sorted), 2)]
    top_z = SP._top_z_fn(S)
    e2 = (e1[1], -e1[0])
    peds = []
    for i, c in enumerate(sorted(centers)):
        nos = chunks[i] if i < len(chunks) else []
        lx, ly = c[0] - cl, c[1] - ymid                               # 구조 모델 국부 좌표(x' = 정면도 x − 중심선, y = 평면 중심선 기준)
        z_base = top_z(lx, ly)
        hs = [tab[n]["h1"] for n in nos if "h1" in tab[n]] or [full[0]["h1"]]
        p = dict(nos=nos, cx=round(lx, 1), cy=round(ly, 1), e1=[round(e1[0], 5), round(e1[1], 5)], e2=[round(e2[0], 5), round(e2[1], 5)],
                 C3=C3, C6=C6, z_base=round(z_base, 1), z_top=round(z_base + sum(hs) / len(hs), 1), h2=full[0].get("h2"),
                 long_bars=lb, short_bars=sb, grid_source="seat_s_marks")
        peds.append(p)
    return peds, notes, issues


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    jp, dxf = sys.argv[1:3]
    S = json.loads(open(jp, encoding="utf-8").read())
    if S["structure"].get("bearing_pedestals"):
        print("bearing_pedestals 가 이미 있음 — 건드리지 않음")
        sys.exit(0)
    peds, notes, issues = read(S, dxf)
    S["structure"]["bearing_pedestals"] = peds
    S["structure"]["bearing_pedestal_notes"] = notes + ["보류: " + s for s in issues]
    open(jp, "w", encoding="utf-8").write(json.dumps(S, ensure_ascii=False, indent=1))
    print("받침대 %d개" % len(peds), notes, issues)
    for p in peds:
        print(p["nos"], p["C3"], p["C6"], p["cx"], p["cy"], p["z_base"], p["z_top"], len(p["long_bars"]), len(p["short_bars"]), p["e1"])
