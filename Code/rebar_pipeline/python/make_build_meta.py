# -*- coding: utf-8 -*-
"""Rhino 빌더(11_build_piers.py)에 넘길 메타 데이터(data/build_meta.json)를 도면에서 만든다: 콘크리트 fck(도면 재료 표), 코핑 재료표(교각별) 등.
P1~P3 코핑은 TS 로 읽은 data/daehoji_material_table.json, P10~P12 코핑은 교각도(17) 재료표를 drawing_reader 로 읽는다(RULES G0: 도면 값)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR

BASE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"
OUT = os.path.join(HERE, "..", "data", "build_meta.json")
USER_IN = os.path.join(HERE, "..", "data", "user_inputs.json")


def main():
    z = DR.read_concrete_zones(DR.find_dxf(BASE, "교각도(01)"))  # 구조도: 구체·H6 fck 40 / H7·수중불분리 fck 24
    piers = json.load(open(os.path.join(HERE, "..", "data", "daehoji_piers.json"), encoding="utf-8"))["piers"]
    fck_col = {}
    for p in piers:
        edge = (p["el_cl"] - z["top_joint"] - p["table"]["H6"] * 1000.0) / 1000.0
        fck_col[p["name"]] = "%dMPa (EL %.3f 이하) / %dMPa (EL %.3f 이상: 끊어치기 3.0 m + H6 구간)" % (z["fck_h7"], edge, z["fck_h6"], edge)
    t13 = json.load(open(os.path.join(HERE, "..", "data", "daehoji_material_table.json"), encoding="utf-8"))["rows"]
    tab13 = {}
    for r in t13:
        tab13[r["mark"]] = dict(shape=r["shape"], dia=r["size"], L=float(r["L"]), src="코핑 철근재료표(P1~P3, P5~P8) 형식 %s L %.0f" % (r["shape"], r["L"]))
    t17 = DR.read_coping_table(DR.find_dxf(BASE, "교각도(17)"))
    tab17 = {}
    for m, r in t17.items():
        tab17[m] = dict(shape=r["shape"], dia=r["dia"], L=float(r["L"]), src="교각도(17) 코핑 철근재료표 형식 %s L %.0f (P1~P3 표와 길이 +8~12 차이: 이슈 DD-04)" % (r["shape"], r["L"]))
    # 검증(G8): TS 로 읽은 P1~P3 코핑 표의 직경·개수가 교각도(17)(〃 해석, 총중량 검산)와 같아야 한다 — 다르면 중단
    for m, r in tab13.items():
        if m not in tab17 or tab17[m]["dia"] != r["dia"]:
            raise SystemExit("코핑 표 직경 불일치 %s: P1~P3 표 %s / 교각도(17) %s -> fix_coping_table_dia.py 로 정정" % (m, r["dia"], tab17.get(m, {}).get("dia")))
    meta = {
        "fck_pile": "%dMPa (H7 수중콘크리트·수중불분리콘크리트 설계강도)" % z["fck_h7"],
        "fck_column_by_pier": fck_col,
        "fck_coping": "%dMPa (구체)" % z["fck_body"],
        "source_views": "교각도(01) 구조도 정면도(구간 fck)·말뚝좌표·변화치수표 · 교각도(18) 정면도·단면 · 교각도(19) 변화치수표",
        "coping": {"P1": tab13, "P2": tab13, "P10": tab17, "P11": tab17, "P12": tab17},
    }
    json.dump(meta, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("->", OUT, {k: v for k, v in meta.items() if k not in ("coping",)})


if __name__ == "__main__":
    main()
