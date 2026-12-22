# -*- coding: utf-8 -*-
"""교좌면(받침 콘크리트 + 보강근 격자) 읽기 — 교각 시트의 '교량받침 ELEVATION TABLE', '교량받침 상세'(평면), '단면 X-X 상세'(보강근 격자 치수)를 읽어
구조읽기.json 의 structure.bearing_pedestals 에 넣는다. 교량·마크 번호·치수 값은 코드에 없다(2026-11-12, 곡천교에서 정리한 규칙).

읽는 규칙(도면 → 값)
 1. 받침 좌표(받침좌표.json: 도면의 받침 X·Y·EL) → 교각 국부 좌표(x' = 교각축, y = 평면 폭 방향).
 2. 받침 표: 받침별 EL'X'·h1·C2~C6(받침대 평면 크기). 받침대 하나가 받침 두 개(전·후)를 함께 받치므로, 가장 가까운 반대편 받침과 짝지어 하나의 받침대로 본다.
    받침대 긴 변(C3)의 방향 = 짝 받침을 잇는 방향(사교 때문에 코핑 끝면과 같은 각도로 기울어 있음), 짧은 변(C6)은 그 수직 방향.
 3. 받침대(받침 콘크리트) 두께 = 표 h1, 아랫면 = 코핑 윗면(정면도 계단에서). 표 EL'X' − h1 − h2 가 코핑 윗면과 같은지 점검 메시지로 남긴다.
 4. '단면 X-X 상세' 의 치수 사슬(예 50 | 20@125=2.500 | 50, 50 | 123 | 7@125=875 | 123 | 50)에서 보강근 위치를 읽는다.
    사슬 = 같은 줄(가로) 또는 같은 열(세로)의 치수 글자를 순서대로 이은 것. 안쪽 경계마다 철근 한 줄, n@p 구간은 p 간격으로 n+1 줄.
    받침대(C3, C6)와 합계가 같은 상세를 그 받침대에 쓴다(받침 종류가 다르면 상세가 따로 있음).
사용: python seat_pedestal.py <구조읽기.json> <받침좌표.json> <교각 시트 dxf>   (json 을 제자리에서 갱신)"""
import json
import math
import re
import sys

import ezdxf

import bearing_table as BT
import place_pier_world as PW

_THOU = re.compile(r"\d{1,3}(\.\d{3})+$")


def _val(t):
    t = t.strip().replace(",", "")
    if _THOU.fullmatch(t):
        return float(t.replace(".", ""))
    if re.fullmatch(r"\d+(\.\d+)?", t):
        return float(t)
    return None


def _rep(t):
    m = re.fullmatch(r"(\d+)@(\d+(?:\.\d+)?)\s*=\s*([\d.,]+)", t.strip())
    return (int(m.group(1)), float(m.group(2))) if m else None


def _texts(d):
    out = []
    for e in d.modelspace():
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
            if t:
                rot = round(getattr(e.dxf, "rotation", 0.0) or 0.0) % 360
                out.append((e.dxf.insert[0], e.dxf.insert[1], rot, t))
    return out


def _chain_bars(members, horizontal):
    """치수 글자 목록 → (합계, 철근 위치 목록(받침대 한쪽 끝에서의 거리))"""
    members = sorted(members, key=(lambda m: m[0]) if horizontal else (lambda m: -m[1]))
    spans, pos, bars = [], 0.0, set()
    for x, y, rot, t in members:
        r = _rep(t)
        if r:
            n, p = r
            spans.append((pos, n, p))
            pos += n * p
        else:
            v = _val(t)
            spans.append((pos, 0, v))
            pos += v
    total = pos
    for i, (st, n, p) in enumerate(spans):
        if n:
            for j in range(n + 1):
                bars.add(round(st + j * p, 1))
        if 0 < i:
            bars.add(round(st, 1))                       # 구간 사이 경계 = 철근 한 줄
    bars = sorted(b for b in bars if 0 < b < total)
    return total, bars


def chains(dxf):
    """도면에서 '단면 X-X 상세' 마다 보강근 격자 치수 사슬을 읽는다. → [{title, long_total, long_bars, short_total, short_bars}]"""
    d = ezdxf.readfile(dxf)
    T = _texts(d)
    titles = [(x, y, t) for x, y, rot, t in T if re.search(r"단면\s*\S+\s*상세", t)]
    out = []
    for tx, ty, tt in titles:
        below = [y for x, y, _ in titles if abs(x - tx) < 3000 and y < ty - 500]
        ybot = max(below) + 300 if below else ty - 9500
        reg = [(x, y, rot, t) for x, y, rot, t in T if tx - 6000 <= x <= tx + 8000 and ybot <= y <= ty - 300 and (_val(t) is not None or _rep(t))]
        reps = [m for m in reg if _rep(m[3])]
        found = []
        for rx, ry, rrot, rt in reps:
            horiz = rrot in (0, 180)
            if horiz:
                mem = [m for m in reg if m[2] in (0, 180) and abs(m[1] - ry) <= 400]
            else:
                mem = [m for m in reg if m[2] in (90, 270) and abs(m[0] - rx) <= 400]
            tot, bars = _chain_bars(mem, horiz)
            found.append((horiz, tot, bars, len(mem)))
        # 가로·세로 사슬 중 합계가 큰 쪽 = 긴 변(C3 방향)
        if len(found) >= 2:
            found.sort(key=lambda f: -f[1])
            L, S_ = found[0], found[1]
            if L[1] == S_[1]:
                continue
            out.append(dict(title=tt, long_total=L[1], long_bars=L[2], short_total=S_[1], short_bars=S_[2]))
    return out


def _top_z_fn(S):
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    yc = st["columns"][0]["y_top_drawn"]
    zmap = lambda yd: el0 + (yd - yb) + (brk if yd >= yc - 0.5 else 0.0)
    top = st["coping_profile_drawn"]["top"]
    k = st["coping_plan"]["shear_k"]

    def top_z(x, y):
        xd = x + k * y + cl
        for a, b, yy in top:
            if a - 1 <= xd <= b + 1:
                return zmap(yy)
        return zmap(top[-1][2])
    return top_z


def read(S, bearing_json, dxf):
    """→ (받침대 목록, 메모 목록)"""
    js = json.loads(open(bearing_json, encoding="utf-8").read())
    ce, cn, ux, uy = PW.solve(js)
    brg = PW.local(js, ce, cn, ux, uy)
    tab = BT.read(dxf)
    notes = []
    if not brg or not tab:
        return [], ["받침 표 또는 받침 좌표를 읽지 못해 받침대를 만들지 않음"]
    ch = chains(dxf)
    top_z = _top_z_fn(S)
    side = {b["no"]: b for b in brg}
    used, peds = set(), []
    for b in sorted(brg, key=lambda r: r["no"]):
        if b["no"] in used:
            continue
        near = sorted((c for c in brg if c["no"] != b["no"] and c["no"] not in used), key=lambda c: math.hypot(c["x"] - b["x"], c["y"] - b["y"]))
        c = near[0] if near else None
        t = tab.get(b["no"])
        if not t or "C3" not in t or "C6" not in t:
            notes.append("받침 %d: 표에 받침대 크기(C3·C6)가 없어 받침대를 만들지 않음" % b["no"])
            continue
        C3, C6 = t["C3"], t["C6"]
        if c and math.hypot(c["x"] - b["x"], c["y"] - b["y"]) < C3:
            dx, dy = c["x"] - b["x"], c["y"] - b["y"]
            if dy < 0:
                dx, dy = -dx, -dy
            n = math.hypot(dx, dy)
            e1 = (dx / n, dy / n)
            cx, cy = (b["x"] + c["x"]) / 2.0, (b["y"] + c["y"]) / 2.0
            nos = [b["no"], c["no"]]
            tc = tab.get(c["no"], t)
        else:
            e1 = (0.0, 1.0)
            cx, cy, nos, tc = b["x"], b["y"], [b["no"]], t
            notes.append("받침 %d: 짝 받침을 못 찾아 단독 받침대(방향 = 평면 폭 방향)로 가정" % b["no"])
        e2 = (e1[1], -e1[0])
        used.update(nos)
        nn_ = [n_ for n_ in nos if n_ in tab]
        h1 = sum(tab[n_]["h1"] for n_ in nn_) / max(1, len(nn_))                        # 받침 콘크리트 두께 = 표 h1 (사용자 확인 2026-11-12)
        z_base = top_z(cx, cy)                                                         # 아랫면 = 코핑 윗면(정면도 계단)
        z_top = z_base + h1
        # 점검: 표의 EL'X' − h1 − h2 (받침 아래 바닥) 이 정면도 코핑 윗면과 같은지
        zel = sum(tab[n_]["EL"] * 1000.0 - tab[n_]["h1"] - (tab[n_].get("h2") or 0.0) for n_ in nn_) / max(1, len(nn_))
        if abs(zel - z_base) > 2:
            notes.append("받침대(받침 %s): 표 EL'X' − h1 − h2 = %.0f 와 정면도 코핑 윗면 %.0f 가 %.0f mm 다름 — 코핑 윗면(정면도) 기준으로 받침대를 세움" % (nos, zel, z_base, zel - z_base))
        sel = [s_ for s_ in ch if abs(s_["long_total"] - C3) <= 5 and abs(s_["short_total"] - C6) <= 5]
        p = dict(nos=nos, cx=round(cx, 1), cy=round(cy, 1), e1=[round(v, 5) for v in e1], e2=[round(v, 5) for v in e2], C3=C3, C6=C6,
                 z_base=round(z_base, 1), z_top=round(z_top, 1), h2=t.get("h2"))
        if sel:
            p["long_bars"], p["short_bars"] = sel[0]["long_bars"], sel[0]["short_bars"]
            p["grid_source"] = sel[0]["title"]
        else:
            notes.append("받침대(받침 %s, C3×C6 = %g×%g): 맞는 '단면 상세' 치수 사슬을 못 찾음 → 보강근 격자는 규칙 파일 값으로 대신함" % (nos, C3, C6))
        peds.append(p)
    return peds, notes


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    jp, bj, dxf = sys.argv[1:4]
    S = json.loads(open(jp, encoding="utf-8").read())
    peds, notes = read(S, bj, dxf)
    S["structure"]["bearing_pedestals"] = peds
    S["structure"]["bearing_pedestal_notes"] = notes
    open(jp, "w", encoding="utf-8").write(json.dumps(S, ensure_ascii=False, indent=1))
    print("받침대 %d개" % len(peds), notes)
    for p in peds:
        print(p["nos"], p["C3"], p["C6"], p["z_base"], p["z_top"], len(p.get("long_bars", [])), len(p.get("short_bars", [])), p["e1"])
