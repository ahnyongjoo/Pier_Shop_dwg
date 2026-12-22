# -*- coding: utf-8 -*-
"""기초 B 계열 위치·높이 계산 시험(RULES G24-l). 코드에 숫자를 박지 않고 도면·표·규칙 파일(data/footing_rules.json)에서 읽는다.
  기초 두께 : 단면 윤곽 왼쪽의 N.NNN 치수 글자(예 2.200) -> 기초 아래면 = 단면 윤곽 위 - 두께 (아래 나머지 = 버림 콘크리트, 윤곽 선 존재 확인)
  위/아래   : 풍선이 가리키는 단면 점들의 평균 높이가 기초 가운데보다 위인지
  옆 피복   : (기초 평면 치수 - 표 직선부 A)/2 - 철근 방향마다 도면·표에서 구함
  펼침 폭   : 직각 방향 평면 치수 - 2x(그 방향 철근들의 옆 피복 중앙값); (n-1)x간격이 그 안이면 간격대로, 아니면 폭에 고르게
  간격      : 마크 자기 점들의 줄 간격 (여러 마크 풍선이 같이 가리킨 점은 점이 가장 적은 마크의 것으로 배정)
  높이      : 규칙 파일의 바깥 겹 중심(아래 / 위) + 안쪽 겹은 맞닿게. 바깥 겹 = 같은 쪽에서 지름이 큰 방향
사용: python footing_gen.py <도면폴더> [모델.3dm]"""
import collections
import glob
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import drawing_reader as DR
import text_table_reader as TT
import footing_layout as FL

RULES = json.load(open(os.path.join(HERE, "..", "data", "footing_rules.json"), encoding="utf-8"))
THK_RE = re.compile(r"^\d\.\d{3}$")


def _dots(ents, hits):
    out = []
    for k in hits:
        kind, g = ents[k]
        if kind == "POLY" and len(g) == 1 and 20 <= abs(g[0][2] - g[0][0]) + abs(g[0][3] - g[0][1]) <= 34:
            out.append((round((g[0][0] + g[0][2]) / 2), round((g[0][1] + g[0][3]) / 2)))
        elif kind == "CIRCLE" and 10 <= g[0][2] <= 17:   # 복원된 DXF(dxf_restore)의 점은 원
            out.append((round(g[0][0]), round(g[0][1])))
    return out


def read(folder):
    paths = [p for p in sorted(glob.glob(os.path.join(folder, "*.dxf"))) if "검토표시" not in p]
    rows, plan, secs = [], None, []
    for p in paths:
        if DR.classify_dxf(p) == "tables_text":
            rows += TT.read_tables(p)
    rows = {r["mark"]: r for r in rows}
    marks_dots = collections.defaultdict(set)
    dot_marks = collections.defaultdict(set)
    for p in paths:
        msp = CR.load(p)
        fp = FL.footing_plan(msp)
        plan = fp or plan
        comps = CR.conc_components(msp)
        ents = CR.rebar_entities(msp)
        thk = [(e.dxf.insert.x, e.dxf.insert.y, int(round(float(e.dxf.text) * 1000))) for e in msp
               if e.dxftype() == "TEXT" and e.dxf.layer == "CS-DIMT" and THK_RE.match(e.dxf.text.strip())]
        for mk, hits, pos in CR.balloon_hits_text(msp, ents):
            if mk not in rows:
                continue
            for d in _dots(ents, hits):
                cand = [c for c in comps if c["bbox"][0] <= d[0] <= c["bbox"][2] and c["bbox"][1] <= d[1] <= c["bbox"][3]
                        and c["bbox"][3] - c["bbox"][1] > 1500]
                if not cand:
                    continue
                c = min(cand, key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]))
                key = (os.path.basename(p), d[0], d[1])
                marks_dots[mk].add(key)
                dot_marks[key].add(mk)
                secs.append((os.path.basename(p), c, thk, d, mk))
    return rows, plan, marks_dots, dot_marks, secs


def section_of(sec_list, min_width):
    """점이 든 단면 윤곽들 중, 왼쪽 두께 치수(N.NNN)로 계산한 기초 아래면 선이 실제로 윤곽에 있는 것 -> (기초 아래 y, 위 y, 두께, 버림 두께).
    그런 윤곽이 하나도 없거나 서로 두께가 다르면 멈춘다. 점이 가장 많이 든 윤곽을 쓴다."""
    cnt = collections.Counter()
    info = {}
    for f, c, thk, d, mk in sec_list:
        key = (f, tuple(round(v) for v in c["bbox"]))
        cnt[key] += 1
        info[key] = (c, thk)
    good = []
    for key, n in cnt.most_common():
        c, thk = info[key]
        b = c["bbox"]
        if b[2] - b[0] < 0.9 * min_width or (b[3] - b[1]) > 0.5 * (b[2] - b[0]):   # 기초 단면은 기초 평면 짧은 변 정도의 폭에 높이는 폭의 절반 이하 — 기둥·말뚝 단면과 평면 윤곽은 제외
            continue
        ts = sorted((abs(x - b[0]) + abs(y - (b[1] + b[3]) / 2), v) for x, y, v in thk
                    if b[0] - 7000 <= x <= b[0] and b[1] <= y <= b[3])
        for _, T in ts:
            fb = b[3] - T
            if any(abs(l[1] - fb) < 1 and abs(l[1] - l[3]) < 1 for l in c["lines"]):
                good.append((n, fb, b[3], T, fb - b[1], key))
                break
    if not good:
        raise SystemExit("기초 두께 치수와 윤곽의 아래면 선이 맞는 단면을 못 찾음 - 멈춤")
    Ts = {g[3] for g in good}
    if len(Ts) > 1:
        raise SystemExit("단면마다 기초 두께가 다름 %s - 멈춤" % sorted(Ts))
    g = good[0]
    return g[1], g[2], g[3], g[4]


def compute(folder):
    rows, plan, marks_dots, dot_marks, secs = read(folder)
    W, Hh, _ = plan
    fb, ft, T, lean = section_of(secs, min(W, Hh))
    out, skipped = {}, {}
    for mk, ds in marks_dots.items():
        r = rows[mk]
        A = TT.dim_mm(r["dims"].get("A"))
        dia = float(r["dia"][1:])
        dirs = [n for n, dim in (("가로", W), ("세로", Hh)) if A and abs(dim - A) <= 500]
        if len(dirs) != 1:
            skipped[mk] = "방향 판정 불가(%s)" % dirs
            continue
        mid = (fb + ft) / 2
        side = "위" if statistics.mean([d[2] for d in ds]) > mid else "아래"
        own = {d for d in ds if min(dot_marks[d], key=lambda m: (len(marks_dots[m]), m)) == mk}   # 여러 마크 풍선이 가리킨 점은 점이 가장 적은 마크의 것
        rows_y = collections.defaultdict(list)
        for f, x, y in own:
            rows_y[(f, round(y / 5))].append(x)
        diffs = collections.Counter()
        for v in rows_y.values():
            v = sorted(v)
            for a, b in zip(v, v[1:]):
                diffs[round((b - a) / 5) * 5] += 1
        if not diffs:
            skipped[mk] = "점 줄 간격 못 읽음"
            continue
        sp = diffs.most_common(1)[0][0]
        c_side = ((W if dirs[0] == "가로" else Hh) - A) / 2.0
        out[mk] = dict(dia=dia, side=side, dir=dirs[0], n=r["n"], A=A, s=sp, c=c_side)
    cs = {d: statistics.median([v["c"] for v in out.values() if v["dir"] == d]) for d in ("가로", "세로")
          if any(v["dir"] == d for v in out.values())}
    for side in ("아래", "위"):
        grp = [v for v in out.values() if v["side"] == side]
        if not grp:
            continue
        dd = {}
        for v in grp:
            dd[v["dir"]] = max(dd.get(v["dir"], 0), v["dia"])
        outer = max(dd, key=dd.get)
        od = dd[outer]
        for v in grp:
            if v["dir"] == outer:
                v["z"] = RULES["bottom_outer_center_from_bottom"] if side == "아래" else T - RULES["top_outer_center_from_top"]
            else:
                off = od / 2 + v["dia"] / 2
                v["z"] = (RULES["bottom_outer_center_from_bottom"] + off) if side == "아래" else (T - RULES["top_outer_center_from_top"] - off)
    for mk, v in out.items():
        perp = "세로" if v["dir"] == "가로" else "가로"
        span = (Hh if v["dir"] == "가로" else W) - 2 * cs.get(perp, cs[v["dir"]])
        v["spread"] = min((v["n"] - 1) * v["s"], span)
        v["span"] = span
    return out, skipped, dict(W=W, H=Hh, T=T, lean=lean)


def compare(out, model):
    import rhino3dm
    m = rhino3dm.File3dm.Read(model)
    lay = {l.Index: l.FullPath for l in m.Layers}
    z0 = [o.Geometry.GetBoundingBox().Min.Z for o in m.Objects if o.Attributes.Name == "P1-FT"][0]
    mdl = collections.defaultdict(list)
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("host") == "P1-FT":
            mdl[a.GetUserString("mark")].append(o.Geometry.GetBoundingBox())
    rows = []
    for mk, v in sorted(out.items(), key=lambda kv: int(kv[0][1:])):
        b = mdl.get(mk)
        if not b:
            rows.append((mk, "모델에 없음"))
            continue
        zmin = min(x.Min.Z for x in b) - z0
        zmax = max(x.Max.Z for x in b) - z0
        ex = max(x.Max.X for x in b) - min(x.Min.X for x in b)
        ey = max(x.Max.Y for x in b) - min(x.Min.Y for x in b)
        along = ex if v["dir"] == "가로" else ey
        perp = ey if v["dir"] == "가로" else ex
        okz = abs(v["z"] - zmin) < 1.0 or abs(v["z"] - zmax) < 1.0
        rows.append((mk, v["side"], v["dir"], "n %d/%d" % (v["n"], len(b)), "길이 %d/%d" % (v["A"], round(along)),
                     "펼침 %d/%d" % (round(v["spread"]), round(perp)), "z %.1f/[%.1f~%.1f]" % (v["z"], zmin, zmax),
                     "z일치" if okz else "z다름"))
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out, skipped, info = compute(sys.argv[1])
    print("기초:", info)
    if len(sys.argv) > 2:
        for r in compare(out, sys.argv[2]):
            print(*r)
    else:
        for k, v in out.items():
            print(k, v)
    print("건너뜀:", skipped)
