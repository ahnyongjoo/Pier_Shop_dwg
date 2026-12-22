# -*- coding: utf-8 -*-
"""시험(RULES G24-g): 표 역산으로 확정된 형식(III·XII·XVI)의 마크를 풍선→철근 선→표 치수 사슬로 도면에서 찾는다.
찾은 사슬이 정확히 하나일 때만 '찾음', 없거나 둘 이상이면 그대로 보고(추정 금지)."""
import glob, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import text_table_reader as TT
import shape_from_table as SFT


def lines_of_all(msp):
    L = []
    for kind, g in CR.rebar_entities(msp):
        if kind in ("LINE", "POLY"):
            L += g
    return L


def run(folder):
    paths = [p for p in sorted(glob.glob(os.path.join(folder, "*.dxf"))) if "검토표시" not in p]
    rows = []
    for p in paths:
        rows += TT.read_tables(p)
    sol = SFT.solve(rows)
    ok = {t for t, v in sol.items() if v["verdict"] == "확정"}
    res = {}
    for p in paths:
        msp = CR.load(p)
        L = lines_of_all(msp)
        ents = CR.rebar_entities(msp)
        # 도형 인덱스 -> 선 인덱스
        start, idx = 0, {}
        for k, (kind, g) in enumerate(ents):
            if kind in ("LINE", "POLY"):
                idx[k] = list(range(start, start + len(g)))
                start += len(g)
        for mk, hits, pos in CR.balloon_hits_text(msp, ents):
            row = next((r for r in rows if r["mark"] == mk), None)
            if not row or row["type"] not in ok:
                continue
            f = SFT.solve([row] + [r for r in rows if r["type"] == row["type"] and r is not row])[row["type"]]["solutions"][0]
            lens = []
            for k, c in f.items():
                lens += [TT.dim_mm(row["dims"][k])] * c
            n_found = set()
            for k in hits:
                for li in idx.get(k, []):
                    for ch in CR.find_chains(L, li, lens):
                        n_found.add(tuple(sorted(ch)))
            res.setdefault(mk, []).append((os.path.basename(p), row["type"], len(hits), len(n_found)))
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(sys.argv[1])
    for mk in sorted(r, key=lambda m: (m[0], int(m[1:]))):
        print(mk, r[mk])
