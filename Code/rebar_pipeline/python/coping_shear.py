# -*- coding: utf-8 -*-
"""코핑 철근 일반 생성기 2단계(RULES G21): 수평전단철근 띠 VI·갈고리 VIII 와 타이 III 를 도면에서 읽어 만든다.
coping_general.py(주철근 I·II·IV·VII, 스터럽 V)와 같은 방식: 좌표·개수를 코드에 박지 않고 도면 + 재료표에서 읽고, 안 맞으면 멈춘다.
재료표는 DD-09 결정에 따라 교각도(17) 코핑 재료표(`table_from_coping_17`)를 쓴다.
검증: python coping_shear.py --compare  (기존 대호지 전용 생성기 결과 = 수정20 과 비교)"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import coping_general as G
import rebar_shapes as RS

DIA = G.DIA
bend_radius = G.bend_radius


def table_from_coping_17(dxf17=None):
    """교각도(17) 코핑 재료표 -> table_rows() 와 같은 모양: mark -> {shape,size,n,dims{A:[min,max]..},R}."""
    import drawing_reader as DR
    import verify_tables as V
    t = DR.read_coping_table(dxf17 or DR.find_dxf(V.BASE, "교각도(17)"))
    out = {}
    for m, r in t.items():
        dims = {}
        for k in ("A", "B", "C", "D"):
            if r.get(k) is not None:
                if "~" in str(r[k]):
                    a, b = str(r[k]).split("~")
                    lo, hi = sorted((RS.num(a), RS.num(b)))
                    dims[k] = [lo, hi]
                else:
                    x = RS.num(r[k])
                    dims[k] = [x, x]
        out[m] = {"mark": m, "shape": r["shape"], "size": r["dia"], "n": r["n"], "dims": dims, "R": RS.num(r["R"]) if r.get("R") else None}
    return out


def _front_lines(msp, views, kind):
    fv = views[CR.VIEW["front"]]["bbox"]
    out = []
    for l in CR.lines_of(msp, CR.LAYER["rebar"]):
        if fv[0] - 300 <= min(l[0], l[2]) and max(l[0], l[2]) <= fv[2] + 300 and fv[1] - 300 <= min(l[1], l[3]) and max(l[1], l[3]) <= fv[3] + 300:
            if (kind == "h" and abs(l[1] - l[3]) < 0.5) or (kind == "v" and abs(l[0] - l[2]) < 0.5):
                out.append(l)
    return out


def _section_columns(msp, views):
    """{단면 이름: {z(반올림): [w...]}} 단면 점(CSBSEC1) 줄별 폭 위치, 기준 = 단면 윤곽 bbox 최솟값."""
    out = {}
    for nm in CR.VIEW["sections"]:
        if nm not in views:
            continue
        b = views[nm]["bbox"]
        rows = {}
        for e in msp:
            if e.dxftype() == "INSERT" and e.dxf.name == CR.BLK["section_dot"]:
                p = e.dxf.insert
                if b[0] - 300 <= p.x <= b[2] + 300 and b[1] - 300 <= p.y <= b[3] + 300:
                    rows.setdefault(round(p.y - b[1]), []).append(round(p.x - b[0], 1))
        out[nm] = rows
    return out


def build_loops_hooks(dxf=G.DXF, table=None):
    """띠 VI(닫힌 직사각 고리) + 갈고리 VIII(양끝 135°). 위치 = 정면도 수평 철근선 줄(길이가 띠 A 범위에 드는 줄), 폭 = 단면 점 8열(바깥 2열 = 띠 변, 안쪽 = 갈고리 열),
    길이 = 재료표 A, 띠 폭 = 재료표 B, 갈고리 각도 = 호 길이 B / 반지름 R, 꼬리 = C. 갈고리 방향 = 가까운 바깥면 쪽."""
    table = table or table_from_coping_17()
    msp = CR.load(dxf)
    views = CR.read_views(msp)
    fx0, fy0 = round(views[CR.VIEW["front"]]["bbox"][0]), round(views[CR.VIEW["front"]]["bbox"][1])
    width = views[CR.VIEW["section_ref"]]["bbox"][2] - views[CR.VIEW["section_ref"]]["bbox"][0]
    loops = sorted((m for m, r in table.items() if r["shape"] == "VI"), key=lambda s: int(s[1:]))
    hooks = sorted((m for m, r in table.items() if r["shape"] == "VIII"), key=lambda s: int(s[1:]))
    if len(loops) != len(hooks):
        raise SystemExit("고리 %s 와 갈고리 %s 개수가 다름 — 멈춤" % (loops, hooks))
    rows = sorted({(round(l[1] - fy0), round(min(l[0], l[2]) - fx0), round(max(l[0], l[2]) - fx0)) for l in _front_lines(msp, views, "h")})
    secs = _section_columns(msp, views)
    cand_rows = []
    for (z, a0, a1) in rows:
        ln = a1 - a0
        c = [m for m in loops if table[m]["dims"]["A"][0] - 60 <= ln <= table[m]["dims"]["A"][1] + 10]
        if len(c) == 1:
            cand_rows.append((z, a0, a1, c[0]))

    def eight_rows(rws):
        return [zz for zz, w in rws.items() if len(set(w)) == 8]
    # 고리 줄 = 단면의 8열 점 줄과 높이가 같은 정면도 수평선(길이만 같은 다른 선 제외). 가장 많이 맞는 단면을 기준으로 한다.
    best, bestn = None, -1
    for nm, rws in secs.items():
        n = sum(1 for (z, a0, a1, m) in cand_rows if any(abs(z - zz) < 30 for zz in eight_rows(rws)))
        if n > bestn:
            best, bestn = nm, n
    zz8 = eight_rows(secs[best])
    assign = {m: [] for m in loops}
    for (z, a0, a1, m) in cand_rows:
        if any(abs(z - zz) < 30 for zz in zz8):
            assign[m].append((z, a0, a1))
    for m in loops:
        if len(assign[m]) != table[m]["n"]:
            raise SystemExit("고리 %s: 정면도 줄 %d개 ≠ 표 개수 %d — 멈춤" % (m, len(assign[m]), table[m]["n"]))
    cols = None
    for zz, w in secs[best].items():
        if len(set(w)) == 8:
            cols = sorted(set(w))
            break
    inner = cols[1:-1]
    for k, h in enumerate(hooks):
        if table[h]["n"] != table[loops[k]]["n"] * len(inner):
            raise SystemExit("갈고리 %s 개수 %d ≠ 고리 %d × 안쪽 열 %d — 멈춤" % (h, table[h]["n"], table[loops[k]]["n"], len(inner)))
    d_loop = DIA[table[loops[0]]["size"]]
    out = []
    kk = {m: 0 for m in loops + hooks}
    allrows = sorted((z, a0, a1, m) for m in loops for (z, a0, a1) in assign[m])
    for (zr, a0o, a1o, loop) in allrows:
        hook = hooks[loops.index(loop)]
        B = table[loop]["dims"]["B"][0]
        wl, wr = (width - B) / 2.0, width - (width - B) / 2.0
        lmax = max(b1 - b0 for (z, b0, b1) in assign[loop])
        ext_l = (table[loop]["dims"]["A"][1] - lmax) / 2.0
        ext_h = (table[hook]["dims"]["A"][1] - lmax) / 2.0
        a0, a1 = a0o - ext_l, a1o + ext_l
        pts = [(a0, wl, zr), (a1, wl, zr), (a1, wr, zr), (a0, wr, zr), (a0, wl, zr)]
        P = [[round(x[0], 2), round(x[1], 2), round(x[2], 2)] for x in pts]
        out.append({"mark": loop, "dia": d_loop, "pieces": [{"id": "%s-%02d" % (loop, kk[loop]), "role": "bar", "pts": P, "radius": round(bend_radius(d_loop), 2)}], "note": "z=%d s %d..%d" % (zr, a0, a1)})
        kk[loop] += 1
        d_h = DIA[table[hook]["size"]]
        Rh = table[hook]["R"]
        ang = table[hook]["dims"]["B"][0] / Rh
        tl = Rh * math.tan(ang / 2.0)
        tail = table[hook]["dims"]["C"][0]
        h0, h1 = a0o - ext_h, a1o + ext_h
        for w in inner:
            sgn = -1.0 if w < width / 2.0 else 1.0
            dirn = (math.cos(ang), sgn * math.sin(ang))
            v1 = (h1 + tl, w)
            f1 = (v1[0] + dirn[0] * (tl + tail), v1[1] + dirn[1] * (tl + tail))
            v0 = (h0 - tl, w)
            d0 = (-math.cos(ang), sgn * math.sin(ang))
            f0 = (v0[0] + d0[0] * (tl + tail), v0[1] + d0[1] * (tl + tail))
            ptsv = [[round(f0[0], 2), round(f0[1], 2), round(zr, 2)], [round(v0[0], 2), round(v0[1], 2), round(zr, 2)],
                    [round(v1[0], 2), round(v1[1], 2), round(zr, 2)], [round(f1[0], 2), round(f1[1], 2), round(zr, 2)]]
            out.append({"mark": hook, "dia": d_h, "pieces": [{"id": "%s-%02d" % (hook, kk[hook]), "role": "bar", "pts": ptsv, "radius": Rh}],
                        "note": "z=%d w=%d s %d..%d" % (zr, w, h0, h1)})
            kk[hook] += 1
    return out, ["고리·갈고리 %s / %s: 줄 %d개, 안쪽 열 %d (단면 %s 열 %s)" % (loops, hooks, len(allrows), len(inner), best, cols)]


def build_ties(dxf=G.DXF, table=None):
    """타이 III: 폭 방향 타이(C25 형: 길이 A < 코핑 폭) = 정면도 점 위치 + 재료표 A 폭, 길이 방향 타이(C26 형) = 정면도의 길이 A 선 + 단면에서 개수 n 인 점 줄.
    다리 = 콘크리트 안쪽(가까운 바깥면의 반대) 방향."""
    table = table or table_from_coping_17()
    msp = CR.load(dxf)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0 = round(fv["bbox"][0]), round(fv["bbox"][1])
    poly = G.front_profile(fv)
    width = views[CR.VIEW["section_ref"]]["bbox"][2] - views[CR.VIEW["section_ref"]]["bbox"][0]
    out = []
    marks = sorted((m for m, r in table.items() if r["shape"] == "III"), key=lambda s: int(s[1:]))
    secs = _section_columns(msp, views)
    for m in marks:
        row = table[m]
        d = DIA[row["size"]]
        A, B = row["dims"]["A"][0], row["dims"]["B"][0]
        R = round(bend_radius(d), 2)
        if A < width - 100:
            pts = []
            b = fv["bbox"]
            for e in msp:
                if e.dxftype() == "INSERT" and e.dxf.name == CR.BLK["section_dot"]:
                    p = e.dxf.insert
                    if b[0] - 300 <= p.x <= b[2] + 300 and b[1] - 300 <= p.y <= b[3] + 300:
                        pts.append((round(p.x - fx0), round(p.y - fy0)))
            if len(pts) != row["n"]:
                raise SystemExit("타이 %s: 정면도 점 %d개 ≠ 표 개수 %d — 멈춤" % (m, len(pts), row["n"]))
            wl, wr = (width - A) / 2.0, width - (width - A) / 2.0
            for i, (sv, zv) in enumerate(sorted(pts)):
                lo, hi = G.span_at(poly, float(sv))
                up = (zv - lo) < (hi - zv)
                sg = 1.0 if up else -1.0
                P = [[sv, wl, zv + sg * B], [sv, wl, zv], [sv, wr, zv], [sv, wr, zv + sg * B]]
                out.append({"mark": m, "dia": d, "pieces": [{"id": "%s-%03d" % (m, i), "role": "bar", "pts": [[round(float(x), 2) for x in q] for q in P], "radius": R}],
                            "note": "hook %s" % ("up" if up else "down")})
        else:
            ln = [l for l in _front_lines(msp, views, "h") if abs(math.hypot(l[2] - l[0], l[3] - l[1]) - A) < 2.5]
            if len(ln) != 1:
                raise SystemExit("타이 %s: 정면도에서 길이 %.0f 선 %d개 — 멈춤" % (m, A, len(ln)))
            l = ln[0]
            s0, s1, zc = min(l[0], l[2]) - fx0, max(l[0], l[2]) - fx0, l[1] - fy0
            ws = None
            for nm, rws in secs.items():
                for zz, w in rws.items():
                    if len(w) == row["n"] and len(set(w)) == len(w) and (ws is None or nm == CR.VIEW["section_pref"]):
                        ws = sorted(w)
            if ws is None:
                raise SystemExit("타이 %s: 단면에서 점 %d개 줄을 못 찾음 — 멈춤" % (m, row["n"]))
            lo, hi = G.span_at(poly, (s0 + s1) / 2.0)
            sg = 1.0 if (zc - lo) < (hi - zc) else -1.0
            for i, w in enumerate(ws):
                P = [[s0, w, zc + sg * B], [s0, w, zc], [s1, w, zc], [s1, w, zc + sg * B]]
                out.append({"mark": m, "dia": d, "pieces": [{"id": "%s-%02d" % (m, i), "role": "bar", "pts": [[round(float(x), 2) for x in q] for q in P], "radius": R}], "note": "tie"})
    return out, ["타이 %s: %d본" % (",".join(marks), len(out))]


def main():
    lh, l1 = build_loops_hooks()
    tie, l2 = build_ties()
    for l in l1 + l2:
        print(" ", l)
    if "--compare" in sys.argv:
        r = 0
        for new in (lh, tie):
            r = G.compare_pieces(new, {b["mark"] for b in new}) or r
        return 1 if r else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
