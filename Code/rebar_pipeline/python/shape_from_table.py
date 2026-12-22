# -*- coding: utf-8 -*-
"""형식 길이 공식을 표에서 역산(RULES G24-f). 형식 번호의 뜻은 도면 세트마다 다르므로 대호지교 공식을 가져오지 않고,
같은 형식의 모든 행에서 '길이 = Σ 계수×치수(A·B·C·D·E·J, 계수 0~4)' 가 전부 맞는 조합을 찾는다.
  해가 하나뿐이면 '확정', 둘 이상이면 '모호'(행이 더 필요 — 멈춤), 없으면 '없음'(R 호·범위·표기 누락 등).
범위 표기(a~b)가 있는 행은 제외. 이 공식은 길이 합산용이며, 꺾임 모양은 이형 철근 상세 도면이 정해야 한다(역산으로 모양을 만들지 않는다)."""
import collections
import itertools

import text_table_reader as TT

COLS = ("A", "B", "C", "D", "E", "J")


def solve(rows, tol=3.0):
    by = collections.defaultdict(list)
    for r in rows:
        if any("~" in str(v) for v in r["dims"].values()):
            continue
        L = TT.dim_mm(r["length"])
        d = {k: TT.dim_mm(v) for k, v in r["dims"].items() if k in COLS}
        if L is None or any(v is None for v in d.values()):
            continue
        by[r["type"]].append((r["mark"], d, L))
    out = {}
    for t, items in by.items():
        used = [c for c in COLS if any(c in d for _, d, _ in items)]
        sols = []
        for co in itertools.product(range(5), repeat=len(used)):
            if not any(co):
                continue
            if all(abs(sum(c * d.get(k, 0.0) for c, k in zip(co, used)) - L) <= tol for _, d, L in items):
                sols.append({k: c for k, c in zip(used, co) if c})
        # 같은 치수를 쓰지 않는 열은 무의미하므로, 모든 행에서 값이 있는 열만 쓴 해를 우선 — 부분 행에만 있는 열은 행 수로 판단
        out[t] = {"rows": [m for m, _, _ in items], "solutions": sols,
                  "verdict": ("확정" if len(items) > 1 else "약함(행 1개 — 우연 일치 가능)") if len(sols) == 1 else ("모호" if sols else "없음")}
    return out


def fmt(sol):
    return " + ".join(("%d" % c if c > 1 else "") + k for k, c in sol.items())


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    rows = TT.read_tables(sys.argv[1])
    for t, v in sorted(solve(rows).items()):
        print(t, v["rows"], v["verdict"], [fmt(s) for s in v["solutions"]][:6])
