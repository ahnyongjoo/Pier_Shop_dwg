# -*- coding: utf-8 -*-
"""기초 배치 읽기 시험(RULES G24-h): 길이·개수는 재료표, 방향·간격·높이는 도면에서.
  방향  : 표 길이 A(+2·다리 제외한 직선부)가 기초 평면 치수(가로/세로) − 2×피복과 맞는 쪽
  간격  : 도면 치수 글자 'N@S=T' 중 N(또는 N−1)이 표 개수와 맞는 것 (맞는 게 없거나 둘 이상이면 None)
  높이  : 정면도 안에서 풍선이 가리키는 가로 철근선의 y − 그 정면도 윤곽 바닥 y
  반쪽 확인: 정면도 선 길이×2 = 표 직선부 인지
사용: python footing_layout.py <폴더>"""
import glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import text_table_reader as TT
import shape_from_table as SFT

SPACE_RE = re.compile(r"^(\d+)@(\d+)(?:=([\d.]+))?$")


def footing_plan(msp):
    """'기초 평면도' 제목 아래 가장 큰 윤곽 덩어리(가로, 세로, bbox)."""
    t = [(e.dxf.insert.x, e.dxf.insert.y) for e in msp if e.dxftype() == "TEXT" and e.dxf.text.strip() == "기초 평면도"]
    if not t:
        return None
    tx, ty = t[0]
    c = [c for c in CR.conc_components(msp) if c["bbox"][0] - 500 <= tx <= c["bbox"][2] + 500 and c["bbox"][3] <= ty + 100]
    if not c:
        return None
    b = max(c, key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]))["bbox"]
    return b[2] - b[0], b[3] - b[1], b


def spacing_texts(msp):
    out = []
    for e in msp:
        if e.dxftype() == "TEXT" and e.dxf.layer == "CS-DIMT":
            m = SPACE_RE.match(e.dxf.text.strip())
            if m:
                out.append((int(m.group(1)), int(m.group(2))))
    return out


def run(folder):
    paths = [p for p in sorted(glob.glob(os.path.join(folder, "*.dxf"))) if "검토표시" not in p]
    rows = []
    for p in paths:
        rows += TT.read_tables(p)
    sol = SFT.solve(rows)
    ok = {t for t, v in sol.items() if v["verdict"] == "확정"}
    plan, sp, elev = None, [], []
    hits_all = {}
    for p in paths:
        msp = CR.load(p)
        fp = footing_plan(msp)
        if fp:
            plan = fp
        sp += spacing_texts(msp)
        views = [c for c in CR.conc_components(msp)]
        ents = CR.rebar_entities(msp)
        for mk, hits, pos in CR.balloon_hits_text(msp, ents):
            for k in hits:
                kind, g = ents[k]
                if kind == "LINE":
                    s = g[0]
                    if abs(s[1] - s[3]) < 1.0:  # 가로선
                        v = [c for c in views if c["bbox"][0] <= min(s[0], s[2]) + 1 and max(s[0], s[2]) - 1 <= c["bbox"][2] and c["bbox"][1] <= s[1] <= c["bbox"][3]]
                        if v:
                            vb = min(v, key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]))["bbox"]
                            hits_all.setdefault(mk, []).append((os.path.basename(p), round(s[1] - vb[1]), round(abs(s[2] - s[0]))))
    rep = []
    for r in rows:
        if r["type"] not in ok or not r["mark"].startswith(("B", "C", "S", "P")):
            continue
        f = sol[r["type"]]["solutions"][0]
        A = TT.dim_mm(r["dims"].get("A"))
        n = r["n"]
        d = None
        if plan and A:
            for name, dim in (("가로", plan[0]), ("세로", plan[1])):
                if abs(dim - A) <= 500:
                    d = d + "/" + name if d else name
        cand = sorted({s for N, s in sp if n and N in (n, n - 1)})
        rep.append({"mark": r["mark"], "type": r["type"], "n": n, "A": A, "방향": d, "간격후보": cand, "정면도": hits_all.get(r["mark"], [])[:4]})
    return plan, rep


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    plan, rep = run(sys.argv[1])
    print("기초 평면:", plan and (plan[0], plan[1]))
    for x in rep:
        print(x)
