# -*- coding: utf-8 -*-
"""코핑 재료표 JSON(data/daehoji_material_table.json, TS 로 읽은 것)의 직경(size)을 교각도(17) 재료표(〃 표기 해석, 총중량 검산 일치)로 바로잡는다.
개수 n 이 같은 마크만 바꾸고, 다르면 중단한다. 원본은 .bak 로 보관. (사용 사례: C1·C4·C5 가 H25 로 잘못 읽혀 있었음)"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR

BASE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"
P = os.path.join(HERE, "..", "data", "daehoji_material_table.json")
t17 = DR.read_coping_table(DR.find_dxf(BASE, "교각도(17)"))
d = json.load(open(P, encoding="utf-8"))
changed = []
for r in d["rows"]:
    m = r["mark"]
    if m not in t17:
        raise SystemExit("교각도(17)에 없는 마크: %s" % m)
    if r["n"] != t17[m]["n"]:
        raise SystemExit("개수가 다름 %s: %s / %s" % (m, r["n"], t17[m]["n"]))
    if r["size"] != t17[m]["dia"]:
        changed.append("%s %s -> %s" % (m, r["size"], t17[m]["dia"]))
        r["size"] = t17[m]["dia"]
if changed:
    if not os.path.exists(P + ".bak"):
        shutil.copy(P, P + ".bak")
    json.dump(d, open(P, "w", encoding="utf-8"), ensure_ascii=False)
print("직경 정정 %d건:" % len(changed), changed)
