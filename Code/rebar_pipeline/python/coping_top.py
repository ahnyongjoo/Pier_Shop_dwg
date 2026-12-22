# -*- coding: utf-8 -*-
"""코핑 상부 철근(형식 II·III: 직선 + 아래 다리, 정면도에 가로선으로 그려진 것) 생성(RULES G28). 운곡교 광주방향 C16·C17.
규칙(모두 도면·표에서 읽음, 값을 코드에 박지 않음):
  - 선: 풍선이 가리키는 정면도 가로 철근선. 높이 z = 선 y - 정면도 윤곽 아래.
  - 정면도는 대칭축(윤곽 가운데)에서 잘려 반쪽만 그려진다: 선이 가운데 축에서 시작하고 길이가 표 A 보다 짧으면, 나머지(A - 선 길이)는 축을 넘어 반대쪽으로 이어진다(복사본 아님).
  - 다리: 선 끝에 그려진 수직선(길이 ≈ 표 B) = 그 끝의 다리. 형식이 필요로 하는 다리 수(II = 1, III = 2) 중 그려지지 않은 몫은 축을 넘어 이어진 끝에 둔다(한 곳만 남을 때).
  - 폭 w: 단면에서 점 개수가 표 n 과 같은 줄 하나(둘 이상이면 멈춤). 점 위치 그대로.
사용: python coping_top.py <도면1 복원.dxf> <도면3 복원.dxf> [정답모델.3dm]"""
import collections
import math
import sys

HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import shape_legend as SL
import text_table_reader as TT
import coping_general as G

TOL_LEG = 6.0


def build(p1, p3):
    msp = CR.load(p1)
    views = CR.read_views(msp)
    fv = views[CR.VIEW["front"]]
    fx0, fy0, fx1, fy1 = fv["bbox"]
    fx0r, fy0r = round(fx0), round(fy0)
    xc = (fx0 + fx1) / 2.0
    lg = SL.legend(p3)
    rows = TT.read_tables(p3)
    ents = CR.rebar_entities(msp)
    lines = [g[0] for kind, g in ents if kind == "LINE"]
    hits = CR.balloon_hits_text(msp, ents)
    comps = CR.conc_components(msp)
    sect = [c for c in comps if 1500 < c["bbox"][2] - c["bbox"][0] < 4000 and c["bbox"][3] - c["bbox"][1] > 1000
            and not (fx0 - 50 <= c["bbox"][0] and c["bbox"][2] <= fx1 + 50 and fy0 - 50 <= c["bbox"][1])]
    dots = [(e.dxf.center.x, e.dxf.center.y) for e in msp
            if e.dxftype() == "CIRCLE" and 10 <= e.dxf.radius <= 30 and e.dxf.layer.startswith("CS-RBAR")]
    bars, log, bad = [], [], {}
    legs_need = {"I": 0}
    for r in rows:
        f = lg.get(r["type"], {}).get("formula")
        if not f or lg[r["type"]]["unlabeled"] or lg[r["type"]]["arcs"] or set(f) - {"a", "b"} or f.get("a") != 1 or "b" not in f:
            continue
        mk = r["mark"]
        nleg = f["b"]
        dia = float(r["dia"][1:])
        A, B = TT.dim_mm(r["dims"]["A"]), TT.dim_mm(r["dims"]["B"])
        cand = {}
        for mk_, hidx, pos in hits:
            if mk_ != mk:
                continue
            for k in hidx:
                kind, g = ents[k]
                if kind == "LINE":
                    l = g[0]
                    if abs(l[1] - l[3]) < 1.0 and fx0 - 5 <= min(l[0], l[2]) and max(l[0], l[2]) <= fx1 + 5 and fy0 - 5 <= l[1] <= fy1 + 5:
                        cand[tuple(round(v) for v in l)] = l
        if len(cand) != 1:
            if cand or any(mk_ == mk for mk_, h, p in hits):
                bad[mk] = "정면도 가로 철근선 후보 %d개 — 멈춤(풍선이 정면도 선을 못 가리키면 배치 규칙이 다른 마크)" % len(cand)
            continue
        L = list(cand.values())[0]
        z = round(L[1] - fy0r)
        s0, s1 = sorted((L[0], L[2]))
        ln = s1 - s0
        cut_left = abs(s0 - xc) < 3.0
        cut_right = abs(s1 - xc) < 3.0
        ext = 0.0
        if (cut_left or cut_right) and ln < A - 3.0:
            ext = A - ln
        elif abs(ln - A) > 3.0:
            bad[mk] = "선 길이 %.0f 가 표 A %.0f 와 다르고 가운데 축에서 시작하지도 않음 — 멈춤" % (ln, A)
            continue
        # 그려진 다리
        drawn = {}
        for l in lines:
            if abs(l[0] - l[2]) < 1.0 and abs(abs(l[3] - l[1]) - B) <= TOL_LEG:
                for end, sx in (("L", s0), ("R", s1)):
                    if abs(l[0] - sx) < 3.0 and abs(min(l[1], l[3]) - L[1]) < 3.0 or abs(max(l[1], l[3]) - L[1]) < 3.0 and abs(l[0] - sx) < 3.0:
                        drawn[end] = True
        ends = {"L": s0, "R": s1}
        if ext:
            if cut_left:
                ends["L"] = s0 - ext
            else:
                ends["R"] = s1 + ext
        missing = nleg - len(drawn)
        cont_end = ("L" if cut_left else "R") if ext else None
        legs = dict(drawn)
        if missing > 0:
            if cont_end and missing == 1 and cont_end not in legs:
                legs[cont_end] = True
            else:
                bad[mk] = "그려지지 않은 다리 %d개를 둘 끝이 정해지지 않음 — 멈춤" % missing
                continue
        sL, sR = ends["L"] - fx0r, ends["R"] - fx0r
        zz = z
        pts_base = [(sL, zz), (sR, zz)]
        pts = list(pts_base)
        if legs.get("L"):
            pts = [(sL, zz - B)] + pts
        if legs.get("R"):
            pts = pts + [(sR, zz - B)]
        # 폭: 점 개수가 n 인 줄 하나
        rowsets = []
        for sc in sect:
            sb = sc["bbox"]
            ys = collections.defaultdict(set)
            for x, y in dots:
                if sb[0] <= x <= sb[2] and sb[1] <= y <= sb[3]:
                    ys[round(y)].add(round(x - sb[0], 1))
            for y, xs in ys.items():
                if len(xs) == r["n"]:
                    rowsets.append((tuple(round(v) for v in sb[:2]), y - round(sb[1]), sorted(xs)))
        uniq = {tuple(xs) for _, _, xs in rowsets}
        if len(uniq) != 1:
            bad[mk] = "점 개수가 n(%d) 인 단면 줄 %d종 — 멈춤" % (r["n"], len(uniq))
            continue
        ws = list(uniq)[0]
        for i, w in enumerate(ws):
            P = [[round(p[0], 2), w, round(p[1], 2)] for p in pts]
            bars.append({"mark": mk, "dia": dia, "pieces": [{"id": "%s-%02d" % (mk, i), "role": "bar", "pts": P,
                                                               "radius": round(G.bend_radius(dia), 2)}], "note": "정면도 z=%d" % z})
        log.append("%s(%s): z=%d s %d~%d (표 A %.0f, 그려진 길이 %.0f%s), 다리 %s, 폭 점 %d개" % (
            mk, r["type"], z, sL, sR, A, ln, ", 가운데 축 너머로 %d 이어짐" % ext if ext else "", "+".join(sorted(legs)) or "없음", len(ws)))
    return bars, log, bad, {"xc": xc - fx0r, "front": [round(v) for v in fv["bbox"]]}


def compare_model(bars, model, mapping):
    """정답 모델(완도방향 수정22)의 같은 철근과 비교: 마크 매핑 {새 마크: 모델 마크}. 가운데 기준 x 범위·개수·폭 범위·높이 범위."""
    import rhino3dm
    m = rhino3dm.File3dm.Read(model)
    lay = {l.Index: l.FullPath for l in m.Layers}
    by = collections.defaultdict(list)
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("host") == "P1-CP":
            b = o.Geometry.GetBoundingBox()
            by[a.GetUserString("mark")].append(b)
    return by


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
        by = compare_model(bars, sys.argv[3], None)
        xc = info["xc"]
        for mk in sorted({b["mark"] for b in bars}):
            bs = [b["pieces"][0]["pts"] for b in bars if b["mark"] == mk]
            xs = [p[0] - xc for pts in bs for p in pts]
            ws = sorted({p[1] for pts in bs for p in pts})
            zs = [p[2] for pts in bs for p in pts]
            print(" 새", mk, len(bs), "x(가운데 기준)", round(min(xs)), round(max(xs)), "w", round(ws[0]), round(ws[-1]), "z", round(min(zs)), round(max(zs)))
        for mk in ("C14", "C15", "C16"):
            v = by.get(mk, [])
            if v:
                print(" 모델", mk, len(v), "x", round(min(b.Min.X for b in v)), round(max(b.Max.X for b in v)), "y", round(min(b.Min.Y for b in v)), round(max(b.Max.Y for b in v)),
                      "z범위", round(max(b.Max.Z for b in v) - min(b.Min.Z for b in v)))
