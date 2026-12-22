# -*- coding: utf-8 -*-
"""코핑 주철근 중 형식 a+b+c(도면 스케치로 확정된 양끝 꺾임 철근, 운곡교 C1~C6 형식 VIII) 생성(RULES G27).
입력: 복원된 코핑 도면 DXF(평면도·정면도·단면) + 재료표 DXF. 좌표·개수를 코드에 박지 않는다.
  형식 판정 : shape_legend 로 도면 스케치에서 공식이 a+b+c 로 확정되고 표 길이가 맞는 형식의 마크만(다른 형식은 목록으로 보고)
  높이 z     : 풍선이 가리키는 정면도 가로 철근선의 y - 정면도 윤곽 아래(반올림). 단면 점 줄의 높이와 같아야 함(교차 검사)
  폭 w       : 같은 단면에서 이 마크 점 줄 전체(풍선이 가리킨 점 3개로 간격·위상을 정하고, 같은 줄에서 그 위상인 점) — 개수가 표 n 과 다르면 멈춤
  길이 방향  : 표 a 를 정면도 가운데(윤곽 폭 가운데) 대칭 배치. 정면도에 그려진 쪽 끝의 꺾임 선(길이≈표 b 또는 c)에서 어느 글자인지·기울기를 읽고,
               반대쪽은 표의 나머지 글자 길이와 각도(X1·X2)로 같은 면(정면도 평면)에서 대칭 방향으로 만든다.
  좌표       : (s, w, z) = (정면도 윤곽 왼쪽부터, 단면 윤곽 왼쪽부터, 정면도 윤곽 아래부터)
사용: python coping_c.py <도면1 복원.dxf> <도면3 복원.dxf> <출력.json>"""
import collections
import json
import math
import re
import sys

HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import shape_legend as SL
import text_table_reader as TT
import coping_general as G

TOL = 3.0


def _len(l):
    return math.hypot(l[2] - l[0], l[3] - l[1])


def _near(p, q, t=1.5):
    return math.hypot(p[0] - q[0], p[1] - q[1]) < t


def angle_deg(v):
    return math.degrees(math.atan2(v[1], v[0]))


def build(p1, p3):
    msp = CR.load(p1)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    fx0r, fy0r = round(fx0), round(fy0)
    xc = (fx1 + fx0) / 2.0 - fx0r
    lg = SL.legend(p3)
    rows = TT.read_tables(p3)
    target_types = [t for t, v in lg.items() if v["formula"] == {"a": 1, "b": 1, "c": 1} and not v["unlabeled"] and not v["arcs"]]
    ents = CR.rebar_entities(msp)
    lines = []
    for kind, g in ents:
        if kind == "LINE":
            lines.append(g[0])
    hits = CR.balloon_hits_text(msp, ents)
    comps = CR.conc_components(msp)
    sect = [c for c in comps if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000
            and not (fx0 - 50 <= c["bbox"][0] and c["bbox"][2] <= fx1 + 50 and fy0 - 50 <= c["bbox"][1])]
    dots = [(e.dxf.center.x, e.dxf.center.y) for e in msp
            if e.dxftype() == "CIRCLE" and 10 <= e.dxf.radius <= 30 and e.dxf.layer.startswith("CS-RBAR")]
    bars, log, bad = [], [], {}
    for r in rows:
        if r["type"] not in target_types or "X1" not in r["angles"] or "X2" not in r["angles"]:
            continue
        mk = r["mark"]
        dia = float(r["dia"][1:])
        d = {k: TT.dim_mm(v) for k, v in r["dims"].items()}
        a, b, c = d["A"], d["B"], d["C"]
        x1, x2 = TT.dim_mm(r["angles"]["X1"]), TT.dim_mm(r["angles"]["X2"])
        # 정면도 가로 철근선 + 꺾임 선
        cand = []
        for mk_, hidx, pos in hits:
            if mk_ != mk:
                continue
            for k in hidx:
                kind, g = ents[k]
                if kind != "LINE":
                    continue
                l = g[0]
                if abs(l[1] - l[3]) < 1.0 and fx0 - 5 <= min(l[0], l[2]) and max(l[0], l[2]) <= fx1 + 5 and fy0 - 5 <= l[1] <= fy1 + 5:
                    cand.append(l)
        cand = {tuple(round(v) for v in l): l for l in cand}
        if not cand:
            # 풍선이 정면도 선을 안 가리키면: 단면 점 줄 높이와 같은 정면도 가로 철근선 중 꺾임 선 길이가 표와 맞는 것 하나
            zs = set()
            for mk_, hidx, pos in hits:
                if mk_ != mk:
                    continue
                for k in hidx:
                    kind, g = ents[k]
                    if kind == "CIRCLE":
                        for sc in sect:
                            sb = sc["bbox"]
                            if sb[0] <= g[0][0] <= sb[2] and sb[1] <= g[0][1] <= sb[3]:
                                zs.add(round(g[0][1] - sb[1]))
            for l in lines:
                if abs(l[1] - l[3]) < 1.0 and fx0 - 5 <= min(l[0], l[2]) and max(l[0], l[2]) <= fx1 + 5 and fy0 - 5 <= l[1] <= fy1 + 5                         and any(abs(round(l[1] - fy0r) - zz) <= 10 for zz in zs) and abs(abs(l[2] - l[0]) - a / 2.0) <= 0.01 * a:
                    cand[tuple(round(v) for v in l)] = l
        if len(cand) != 1:
            bad[mk] = "정면도 가로 철근선 후보 %d개 — 멈춤" % len(cand)
            continue
        L = list(cand.values())[0]
        z = round(L[1] - fy0r)
        ends = [(L[0], L[1]), (L[2], L[3])]
        hook = None
        for e in ends:
            for l in lines:
                if l is L or abs(l[1] - l[3]) < 1.0:
                    continue
                for p, q in (((l[0], l[1]), (l[2], l[3])), ((l[2], l[3]), (l[0], l[1]))):
                    if _near(p, e):
                        ln = _len(l)
                        for letter, val, ang in (("b", b, x1), ("c", c, x2)):
                            if abs(ln - val) <= TOL * 2:
                                hook = (e, q, letter, ln)
        if not hook:
            bad[mk] = "정면도에서 꺾임 선(길이 ≈ 표 b %.0f 또는 c %.0f)을 못 찾음 — 멈춤" % (b, c)
            continue
        e, q, letter, ln = hook
        half = abs(L[2] - L[0])
        # 그려진 쪽 끝이 가운데에서 먼 쪽이어야 함(반쪽 선)
        far = max(ends, key=lambda p: abs(p[0] - (fx0 + xc)))
        if not _near(far, e, 2.0) or abs(half - a / 2.0) > 0.01 * a:
            bad[mk] = "정면도 선이 가운데에서 끝까지의 반쪽(%.0f)이 아님(표 a/2 = %.0f) — 멈춤" % (half, a / 2.0)
            continue
        side = 1 if e[0] > fx0 + xc else -1            # 그려진 꺾임이 있는 쪽 (+s / -s)
        # 꺾임 방향(그려진 쪽): 단위 벡터, 반대쪽 = 표의 다른 글자 길이·각도, 거울 방향
        vd = ((q[0] - e[0]) / ln, (q[1] - e[1]) / ln)
        other = "b" if letter == "c" else "c"
        ang_drawn = x2 if letter == "c" else x1
        ang_other = x1 if letter == "c" else x2
        # 그려진 꺾임의 실제 각도 = 정면도 선 방향과 주철근(바깥쪽 = side 방향 반대)의 사이각
        main_dir = (-side, 0.0)
        cosang = vd[0] * main_dir[0] + vd[1] * main_dir[1]
        real = math.degrees(math.acos(max(-1, min(1, cosang))))
        if abs(real - ang_drawn) > 1.0:
            bad[mk] = "정면도 꺾임 각 %.1f° ≠ 표 %s° — 멈춤" % (real, ang_drawn)
            continue
        ln_other = b if other == "b" else c
        # 반대쪽 꺾임: 같은 아래/위 방향(수직 성분 부호 같음), 각 = 표 값
        t = math.radians(ang_other)
        main_dir_o = (side, 0.0)
        vz = math.copysign(math.sin(t), vd[1])
        vo = (math.cos(math.pi - t) * (-side) * -1 * -1, 0)  # 자리표시(아래서 다시 계산)
        # 주철근 방향(안쪽) = main_dir_o 의 반대가 아니라, 반대쪽 끝에서 바깥쪽으로 나가는 축 = -side*(+) ... 정리:
        #   그려진 쪽 끝 E_d = (xc + side*a/2), 반대쪽 끝 E_o = (xc - side*a/2). 반대쪽에서 주철근 안쪽 방향 = +side.
        #   꺾임 벡터 v_o 와 안쪽 방향 사이각 = ang_other  ->  v_o = (cos(ang_other)*(+side), vsign*sin(ang_other))
        vo = (math.cos(t) * side, math.copysign(math.sin(t), vd[1]))
        Ed = (xc + side * a / 2.0, z)
        Eo = (xc - side * a / 2.0, z)
        Hd = (Ed[0] + vd[0] * ln, Ed[1] + vd[1] * ln)
        # 표 c/b 길이를 그려진 쪽에 정확히 쓰기(그려진 길이와 ±TOL 안에서 같음)
        Hd = (Ed[0] + vd[0] * (c if letter == "c" else b), Ed[1] + vd[1] * (c if letter == "c" else b))
        Ho = (Eo[0] + vo[0] * ln_other, Eo[1] + vo[1] * ln_other)
        pts_sz = [Ho, Eo, Ed, Hd] if side > 0 else [Hd, Ed, Eo, Ho]
        if side < 0:
            pts_sz = [Hd, Ed, Eo, Ho]
        # 단면 점 줄
        row_ok = False
        counts = []
        def rowlen(sc):
            sb_ = sc["bbox"]
            ys = [y for mk_, hidx, pos in hits if mk_ == mk for kk in hidx for kind, g in [ents[kk]] if kind == "CIRCLE" and sb_[0] <= g[0][0] <= sb_[2] and sb_[1] <= g[0][1] <= sb_[3] for y in [g[0][1]]]
            return len({round(x, 1) for x, yy in dots if sb_[0] <= x <= sb_[2] and ys and abs(yy - ys[0]) < 3.0})
        for sc in sorted(sect, key=lambda c: -rowlen(c)):
            sb = sc["bbox"]
            own = []
            for mk_, hidx, pos in hits:
                if mk_ != mk:
                    continue
                for k in hidx:
                    kind, g = ents[k]
                    if kind == "CIRCLE" and 10 <= g[0][2] <= 30 and sb[0] <= g[0][0] <= sb[2] and sb[1] <= g[0][1] <= sb[3]:
                        own.append((g[0][0], g[0][1]))
            if not own:
                continue
            rz = round(own[0][1] - sb[1])
            if abs(rz - z) > 5:
                continue
            rx = sorted({round(x - sb[0], 1) for x, y in dots if sb[0] <= x <= sb[2] and abs(y - own[0][1]) < 3.0})
            # 같은 줄에 여러 마크가 번갈아 놓임: 줄 점 수 = k x n 이면 x 순서 번호의 k 로 나눈 나머지가 같은 점들이 한 마크
            k_ = len(rx) // r["n"] if r["n"] and len(rx) % r["n"] == 0 else 0
            hit_idx = sorted({min(range(len(rx)), key=lambda t: abs(rx[t] - (p[0] - sb[0]))) for p in own})
            sel = []
            if k_ >= 1 and len({t % k_ for t in hit_idx}) == 1:
                res_ = hit_idx[0] % k_
                sel = [rx[t] for t in range(len(rx)) if t % k_ == res_]
            counts.append((tuple(round(v) for v in sb[:2]), len(sel)))
            if len(sel) == r["n"]:
                row_ok = True
                for i, w in enumerate(sel):
                    P = [[round(p[0], 2), w, round(p[1], 2)] for p in pts_sz]
                    bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P,
                                                                       "radius": round(G.bend_radius(dia), 2)}], "note": "정면도 z=%d 단면 %s" % (z, [round(v) for v in sb])})
                log.append("%s(%s): z=%d, 단면 점 %d개, 꺾임 %s 쪽 그려진 글자 %s %.0f° / 반대 %s %.0f°" % (mk, r["type"], z, len(sel), "+s" if side > 0 else "-s", letter, ang_drawn, other, ang_other))
                break
        if not row_ok:
            bad[mk] = ("단면 점 줄 점 수 %s ≠ 표 개수 %d — 멈춤" % (counts, r["n"])) if counts else "높이 %d 와 같은 점 줄이 있는 단면을 못 찾음 — 멈춤" % z
    seen = collections.defaultdict(dict)
    for b in bars:
        pts = b["pieces"][0]["pts"]
        z, w = round(pts[1][2]), round(pts[1][1])
        if w in seen[z] and seen[z][w] != b["mark"]:
            bad["겹침"] = "높이 %d 폭 %d 에 %s 와 %s 가 겹침 — 멈춤" % (z, w, seen[z][w], b["mark"])
        seen[z][w] = b["mark"]
    return bars, log, bad, {"types": target_types, "front": [round(v) for v in fv["bbox"]], "xc": xc}


def write_3dm(bars, profile, width, out):
    """생성한 철근(점 목록)을 원통+중심선으로, 코핑 윤곽(정면도 다각형, w=0 과 w=폭)을 참고선으로 .3dm 에 쓴다."""
    import rhino3dm as R
    import footing_model as FM
    m = R.File3dm()
    m.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    layers = {}

    def layer(name):
        if name not in layers:
            l = R.Layer()
            l.Name = name
            layers[name] = m.Layers.Add(l)
        return layers[name]
    FM.MODEL, FM.LAYER_FN = m, layer
    for w, tag in ((0.0, "앞"), (width, "뒤")):
        pl = R.Polyline(len(profile) + 1)
        for s, z in profile + [profile[0]]:
            pl.Add(s, w, z)
        at = R.ObjectAttributes()
        at.Name = "코핑윤곽-" + tag
        at.LayerIndex = layer("코핑윤곽")
        m.Objects.AddCurve(pl.ToPolylineCurve(), at)
    cnt = 0
    for b in bars:
        for pc in b["pieces"]:
            pts = pc["pts"]
            pl = R.Polyline(len(pts))
            for p in pts:
                pl.Add(*p)
            at = R.ObjectAttributes()
            at.Name = pc["id"] + "-RC"
            at.LayerIndex = layer("중심선::" + b["mark"])
            at.SetUserString("mark", b["mark"])
            at.SetUserString("dia", str(b["dia"]))
            at.SetUserString("role", pc.get("role", ""))
            m.Objects.AddCurve(pl.ToPolylineCurve(), at)
            cnt += 1
            for j in range(len(pts) - 1):
                FM.add_cyl(tuple(pts[j]), tuple(pts[j + 1]), b["dia"], b["mark"], cnt, j, {"type": pc.get("role", "bar")})
    if not m.Write(out, 7):
        raise SystemExit("모델 저장 실패: %s" % out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    bars, log, bad, info = build(sys.argv[1], sys.argv[2])
    print(info)
    for l in log:
        print(" ", l)
    for k, v in bad.items():
        print("  못 만듦", k, v)
    print("철근", len(bars), "본")
    if len(sys.argv) > 3:
        json.dump({"bars": bars, "notes": log}, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False)
    if len(sys.argv) > 4 and bars:
        msp = CR.load(sys.argv[1])
        fv = CR.read_views(msp)[CR.VIEW["front"]]
        wd = max(c["bbox"][2] - c["bbox"][0] for c in CR.conc_components(msp) if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000)
        write_3dm(bars, G.front_profile(fv), wd, sys.argv[4])
        print("->", sys.argv[4])
