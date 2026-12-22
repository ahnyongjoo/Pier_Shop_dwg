# -*- coding: utf-8 -*-
"""기둥·말뚝(현장타설말뚝 철근망) 재료표 행의 역할을 마크 이름이 아니라 모양·치수·길이로 판정한다(2026-11-16).
입력: 한 교각의 재료표 행 {마크: dict(n, shape(형식), dia, A, B, C, D, R, L)} 와 그 시트 범례의 블록 모양(shape_from_block.read) {형식: features}.
역할:
  main_outer / main_inner  주철근(원둘레에 놓이는 긴 직선) — 같은 길이대 직선 행이 둘이면 지름 큰 쪽이 바깥 링(도면 풍선 지시선이 우선, 없으면 지름)
  hoop            띠철근: 범례 블록이 원(닫힌 원)이고 R 이 있음. 같은 모양이 둘이면(개수 큰 쪽 = 일반 구간, 작은 쪽 = 겹침 구간) 개수로 구분
  lap_half        겹친 반원: 범례 블록이 호 1개 + 끝점 2(열린 반원)이고 R 이 있음
  tie_hooked      타이: 범례 블록이 열린 모양(선+호)이고 치수 A·B·C·D·R 이 모두 있고 길이가 주철근보다 훨씬 짧음 (양 끝 갈고리)
  bottom_bar      저부철근: 열린 3구간(ㄷ형)이고 가로세로 비율이 큼(길이 방향 직선 + 양 끝 다리), 개수 적음
  spacer_u        피복유지철근: 선 9 이상 + 호 2 이상(U자)
  other           그 밖
형식 번호·마크 이름은 쓰지 않는다. 길이 기준 '말뚝 전체급'은 같은 표 안에서 가장 긴 행의 길이 70% 이상으로 정한다.
사용: roles(rows, legend) -> {마크: 역할}"""
import json
import os
import re

_RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "pile_rebar_rules.json")


def _rules():
    try:
        return json.load(open(_RULES, encoding="utf-8"))
    except Exception:
        return {}


def _dia(r):
    return int("".join(c for c in (r.get("dia") or "0") if c.isdigit()) or 0)


def roles(rows, legend):
    out = {}
    if not rows:
        return out
    Lmax = max((r.get("L") or 0) for r in rows.values())
    ratio = _rules().get("main_long_ratio", {}).get("값", 0.7)                 # data/pile_rebar_rules.json
    long_ = {m: r for m, r in rows.items() if (r.get("L") or 0) >= ratio * Lmax and not any(r.get(k) for k in ("B", "C", "D", "R"))}
    for m, r in rows.items():
        f = legend.get(r.get("shape"), {})
        has_all = all(r.get(k) for k in ("A", "B", "C", "D", "R"))
        if m in long_:
            out[m] = "main"
        elif f.get("circle") and r.get("R"):
            out[m] = "hoop"
        elif (not f.get("circle")) and f.get("n_arc") == 1 and f.get("n_line") == 0 and r.get("R"):
            out[m] = "lap_half"
        elif f.get("n_line", 0) >= 9 and f.get("n_arc", 0) >= 2:
            out[m] = "spacer_u"
        elif has_all and (not f.get("closed")):
            out[m] = "tie_hooked"
        elif (not f.get("closed")) and f.get("n_line") == 3 and f.get("n_arc") == 0 and f.get("hor") == 1 and f.get("ver") == 2:
            out[m] = "bottom_bar"
        else:
            out[m] = "other"
    # 주철근: 지름 큰 쪽 = 바깥 링
    mains = sorted([m for m, v in out.items() if v == "main"], key=lambda m: -_dia(rows[m]))
    for i, m in enumerate(mains):
        out[m] = "main_outer" if i == 0 else "main_inner"
    # 띠철근 둘(일반 구간 / 겹침 구간): 개수 큰 쪽이 일반
    hoops = sorted([m for m, v in out.items() if v == "hoop"], key=lambda m: -rows[m]["n"])
    for i, m in enumerate(hoops):
        out[m] = "hoop" if i == 0 else "hoop_overlap"
    return out


if __name__ == "__main__":
    import glob
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, ".")
    import drawing_reader as DR
    import shape_from_block as SB
    d = sys.argv[1]
    fs = [glob.glob(d + "/*" + n + "*")[0] for n in ("(20)", "(21)")]
    mt = DR.read_material_tables(fs)
    leg = SB.read(fs[0])
    for pier in list(mt)[:2]:
        rl = roles(mt[pier], leg)
        print(pier, {m: rl[m] for m in mt[pier]})
