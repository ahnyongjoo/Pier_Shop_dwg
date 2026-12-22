# -*- coding: utf-8 -*-
"""재료표 + 형식 해석표로 마크의 역할을 정한다(RULES G41). 마크 번호를 코드에 박지 않는다 — 어떤 교량이 와도 같은 규칙으로 역할이 나온다.
역할: main(주철근) / bar(그 밖의 직선·꺾임 철근) / stirrup(수직 전단철근, ㄷ 한 쌍) / loop(수평 전단철근, J 겹침) / ring(띠철근·링: 커플러 무시 원 또는 J 겹침) / hook(갈고리 철근)
걸림(host): stirrup·loop·ring·hook 이 걸려 들어가는 주철근 = 같은 부재의 주철근 중 지름이 가장 큰 마크(바깥 층). 전단철근·갈고리철근은 그 주철근에 걸려서 들어가므로 피복 기준은 주철근에 맞춘다(사용자 방침).
사용: roles(rows, member_len) -> {마크: {...}}   member_len = {'기초': 9350, '코핑': 12400, '기둥·말뚝': 12227} (앱 params 에서 읽은 부재 대표 길이, mm)"""
import json
from pathlib import Path

import text_table_reader as TT

import os
_SR = os.environ.get("SHAPE_ROLES")          # 도면 세트 표준별 형식 해석표(RULES G41). 없으면 운곡교형.
SPEC = json.loads((Path(_SR) if _SR else Path(__file__).resolve().parent.parent / "data" / "shape_roles.json").read_text(encoding="utf-8"))


def member_of(mark):
    return SPEC["member_by_prefix"].get(mark[0], "기타")


def roles(rows, member_len=None):
    member_len = member_len or {}
    ratio = SPEC["main_bar_min_length_ratio"]
    out = {}
    for r in rows:
        mk = r["mark"]
        spec = SPEC["by_type"].get(r["type"], {"role": "bar"})
        mem = member_of(mk)
        A = TT.dim_mm(r["dims"].get("A"))
        role = spec["role"]
        if role == "bar":
            L = member_len.get(mem)
            if L and A and A >= ratio * L and float(r["dia"][1:]) >= SPEC.get("main_bar_min_dia", 0):
                role = "main"
        out[mk] = {"member": mem, "role": role, "type": r["type"], "dia": r["dia"], "n": r["n"], "A": A,
                   "pair": bool(spec.get("pair")), "lap": bool(spec.get("lap")), "coupler": bool(spec.get("coupler")), "top_bar": bool(spec.get("top_bar")), "lap_dim": spec.get("lap_dim"), "lap_dim_n": int(spec.get("lap_dim_n", 1))}
    for mk, v in out.items():
        if v["role"] in ("stirrup", "loop", "ring", "hook"):
            cand = [m for m, x in out.items() if x["role"] == "main" and x["member"] == v["member"]]
            if not cand:   # 같은 부재에 주철근이 없으면(예: 기초 링 → 기초 주철근) 모든 부재의 주철근 중 가장 굵은 것
                cand = [m for m, x in out.items() if x["role"] == "main"]
            if cand:
                v["host"] = max(cand, key=lambda m: (float(out[m]["dia"][1:]), -int("".join(c for c in m if c.isdigit()) or 0)))
    return out
