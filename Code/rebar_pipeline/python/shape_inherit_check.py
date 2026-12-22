# -*- coding: utf-8 -*-
"""형상 승계 점검(RULES G34): 도면에서 형상을 새로 읽지 못하는 마크(코핑 C7·C8·S1·S2 등)는 완성도가 가장 높은 기준 모델(운곡교 P1 완도방향)의 형상을 따른다(사용자 지시 2026-11-05).
단, 기준 도면의 재료표 행과 이 교각 재료표 행이 **형식·직경·개수·치수(A~E,J,R)·길이 L 이 모두 같을 때만** 승계한다. 하나라도 다르면 '승계 불가'로 멈추고 도면에서 새로 읽어야 한다.
마크 번호는 교각마다 다를 수 있으므로(광주 C14 이후 +1) 필요하면 --map 으로 대응시킨다.
사용: python shape_inherit_check.py <기준 재료표 dxf> <이 교각 재료표 dxf> <마크,마크,...> [--map 새마크=기준마크,...]"""
import sys

import text_table_reader as TT

KEYS = ("type", "dia", "n", "length")


def compare(ref_dxf, new_dxf, marks, mapping=None):
    mapping = mapping or {}
    ref = {r["mark"]: r for r in TT.read_tables(ref_dxf)}
    new = {r["mark"]: r for r in TT.read_tables(new_dxf)}
    out = []
    for mk in marks:
        rm = mapping.get(mk, mk)
        a, b = ref.get(rm), new.get(mk)
        if not a or not b:
            out.append((mk, rm, False, "표에 행 없음"))
            continue
        diff = [k for k in KEYS if str(a[k]) != str(b[k])]
        for k in sorted(set(a["dims"]) | set(b["dims"])):
            if a["dims"].get(k) != b["dims"].get(k):
                diff.append("치수 " + k)
        out.append((mk, rm, not diff, "동일 — 완도 형상 승계 가능" if not diff else "다름: " + ", ".join(diff)))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    mp = {}
    if "--map" in sys.argv:
        mp = dict(x.split("=") for x in sys.argv[sys.argv.index("--map") + 1].split(","))
    for mk, rm, ok, msg in compare(sys.argv[1], sys.argv[2], sys.argv[3].split(","), mp):
        print("%-4s (기준 %-4s) %s %s" % (mk, rm, "OK " if ok else "NO ", msg))
    sys.exit(0)
