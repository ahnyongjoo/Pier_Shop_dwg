# -*- coding: utf-8 -*-
"""기초 B 계열 높이·위치를 규칙으로 계산해 기존 모델과 비교(RULES G24-j/k). 시험용.
규칙: 위/아래 = 정면도 선 높이가 윤곽 높이의 절반 이상이면 위, 아니면 아래.  같은 쪽에서 지름 큰 방향이 바깥 겹(중심 아래 150 / 위 100),
안쪽 겹은 맞닿게(바깥 중심 ± (바깥 지름/2 + 안쪽 지름/2)).  펼침: (n−1)×간격이 철근 중심 허용폭(기초 치수−2×100) 안이면 간격대로 가운데 정렬, 아니면 허용폭에 고르게.
사용: python footing_z.py <도면폴더> <모델.3dm>"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import footing_layout as FL
import footing_dots as FD
import text_table_reader as TT

BOT, TOP, COVER_SPAN = 150.0, 100.0, 100.0


def run(folder, model):
    import rhino3dm, collections
    plan, rep = FL.run(folder)
    W, Hh, _ = plan
    rows = {r["mark"]: r for r in sum((TT.read_tables(os.path.join(folder, f)) for f in ("3.dxf",)), [])}
    spac = {mk: v[0][2][0] for mk, v in FD.run(folder).items() if v and v[0][2]}
    T = 2200.0  # 기초 두께 = 단면 외곽 − 버림 콘크리트(도면 8016~10316 중 위 2,200). 시험: 단면에서 읽는 코드는 아직 없음
    items = []
    for x in rep:
        mk = x["mark"]
        if mk not in ("B1", "B2", "B5", "B6", "B8"):
            continue
        r = rows[mk]
        dia = float(r["dia"][1:])
        h = [v for f, v, l in x["정면도"] if f == "2.dxf"]
        side = "위" if h and max(h) >= 1000 else "아래"
        items.append(dict(mark=mk, dia=dia, side=side, dir=x["방향"], n=x["n"], A=x["A"], s=spac.get(mk, 250)))
    # B4 (형식 I 약함)도 층 계산에는 필요 — 표에서 직접
    r4 = [r for r in TT.read_tables(os.path.join(folder, "3.dxf")) if r["mark"] == "B4"][0]
    items.append(dict(mark="B4", dia=float(r4["dia"][1:]), side="아래", dir="세로", n=r4["n"], A=TT.dim_mm(r4["dims"]["A"]), s=250))
    out = {}
    for side in ("아래", "위"):
        grp = [i for i in items if i["side"] == side]
        dirs = sorted({i["dir"] for i in grp}, key=lambda d: -max(i["dia"] for i in grp if i["dir"] == d))
        outer = dirs[0]
        od = max(i["dia"] for i in grp if i["dir"] == outer)
        for i in grp:
            if i["dir"] == outer:
                c = BOT if side == "아래" else T - TOP
            else:
                idia = i["dia"]
                c = BOT + od / 2 + idia / 2 if side == "아래" else T - TOP - od / 2 - idia / 2
            i["z"] = c
    for i in items:
        span = (Hh if i["dir"] == "가로" else W) - 2 * COVER_SPAN
        need = (i["n"] - 1) * i["s"]
        i["spread"] = need if need <= span else span
        i["half"] = i["A"] / 2
        out[i["mark"]] = i
    # 모델
    m = rhino3dm.File3dm.Read(model)
    lay = {l.Index: l.FullPath for l in m.Layers}
    ft = [o.Geometry.GetBoundingBox() for o in m.Objects if o.Attributes.Name == "P1-FT"][0]
    z0 = ft.Min.Z
    mdl = collections.defaultdict(list)
    for o in m.Objects:
        a = o.Attributes
        if "중심선" in lay.get(a.LayerIndex, "") and a.GetUserString("host") == "P1-FT":
            bb = o.Geometry.GetBoundingBox()
            mdl[a.GetUserString("mark")].append(bb)
    res = []
    for mk, i in sorted(out.items()):
        bbs = mdl[mk]
        zmin = min(b.Min.Z for b in bbs) - z0
        zmax = max(b.Max.Z for b in bbs) - z0
        ext_x = max(b.Max.X for b in bbs) - min(b.Min.X for b in bbs)
        ext_y = max(b.Max.Y for b in bbs) - min(b.Min.Y for b in bbs)
        res.append((mk, i["side"], i["dir"], i["dia"], i["n"], len(bbs), round(i["z"], 1), round(zmin, 1), round(zmax, 1),
                    round(i["half"] * 2), round(ext_x if i["dir"] == "가로" else ext_y), round(i["spread"]), round(ext_y if i["dir"] == "가로" else ext_x)))
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("마크 쪽 방향 지름 표n 모델n | 계산z 모델zmin 모델zmax | 길이(표) 길이(모델) | 펼침(계산) 펼침(모델)")
    for r in run(sys.argv[1], sys.argv[2]):
        print(*r)
