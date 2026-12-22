# -*- coding: utf-8 -*-
"""교각 시트 한 장의 재료표 범례(형상 아이콘 블록)에서 '형식 번호 → 철근 역할' 해석표를 자동으로 만든다(2026-11-13).
형식 번호는 도면(시트)마다 뜻이 다르다. 그러나 형상 아이콘은 표준 형상 라이브러리 블록(CSBSHPE-*)이라 같은 모양이면 같은 블록이다 —
그래서 번호가 아니라 블록 안의 철근 사슬 모양(shape_from_block.features)으로 역할을 정한다. 마크 번호·교량 값은 쓰지 않는다.
역할 규칙(모양만 본다):
  원(CIRCLE)이 있는 닫힌 모양              → ring    (원형 띠철근, 커플러 무시 닫힌 원)
  닫힌 사각(선 4개, 가로 2·세로 2)          → loop    (수평 닫힌 고리, J 겹침)
  열린 3구간(ㄷ·ㄱ 꼴), 가로세로 비가 3 이하  → stirrup (수직 전단철근, ㄷ 한 쌍)
  그 밖의 열린 모양                         → bar     (직선·다리·꺾임, 주철근 판정은 길이로)
출력: 기존 shape_roles_*.json 과 같은 형식(by_type, member_by_prefix …)의 json. 역할별 세부 항목(lap·coupler 등)은 기준 표준 파일(data/shape_roles_곡천교형.json)의 같은 역할 항목을 따른다.
사용: python shape_roles_auto.py <교각 시트 dxf> <출력 json> [기준 표준 json]"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shape_from_block as SB  # noqa: E402

BASE = os.path.join(HERE, "..", "data", "shape_roles_곡천교형.json")


def role_of(f):
    if f["circle"]:
        return "ring"
    if f["closed"] and f["n_line"] == 4 and f["hor"] == 2 and f["ver"] == 2:
        return "loop"
    if (not f["closed"]) and f["n_line"] == 3 and f["n_arc"] == 0 and f["hor"] == 1 and f["ver"] == 2:
        wh = max(f["w"], f["h"]) / max(1.0, min(f["w"], f["h"]))
        if wh <= 3.0:
            return "stirrup"
    return "bar"


def build(dxf, base_path=BASE):
    base = json.load(open(base_path, encoding="utf-8"))
    proto = {}                                                     # 역할별 세부 항목은 기준 표준의 같은 역할 첫 항목을 따른다
    for k, v in base["by_type"].items():
        proto.setdefault(v["role"], v)
    feats = SB.read(dxf)
    by = {}
    for t, f in feats.items():
        r = role_of(f)
        e = dict(proto.get(r, {"role": r}))
        e["note"] = "시트 범례 블록 %s 의 모양에서 자동 판정 → %s (닫힘 %s, 구간 %d, 호 %d, 원 %s, 크기 %gx%g)" % (f["block"], r, f["closed"], f["n_line"], f["n_arc"], f["circle"], f["w"], f["h"])
        e["block"] = f["block"]
        by[t] = e
    out = {k: v for k, v in base.items() if k not in ("by_type", "표준", "설명")}
    out["표준"] = "시트 범례 블록 모양에서 자동 생성"
    out["설명"] = "형식 번호의 뜻은 시트마다 다르다. 이 표는 이 시트의 재료표 범례 형상 아이콘 블록(CSBSHPE-*) 모양에서 자동으로 만들었다."
    out["by_type"] = by
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = build(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else BASE)
    json.dump(res, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for t, v in res["by_type"].items():
        print(t, v["role"], v["block"])
