# -*- coding: utf-8 -*-
"""교각 시트 1장(dxf) 안의 내부 일치 점검: 재료표 직경 ↔ 정면도·단면 풍선(CSBNUM1-ST: RB_NO, RB_DIA='S25 @ 250') 직경.
사용자 규칙(2026-11-12): 시트끼리 같은 마크의 직경이 달라도 오류가 아니다(교각별 설계값). 한 시트 안에서 표와 풍선이 다를 때만 불일치.
특정 교량·마크 값을 코드에 쓰지 않는다. 사용: python drawing_sheet_check.py <시트 dxf> [--json 출력]"""
import json
import re
import sys

import ezdxf

import table_generic as TG


def check(dxf):
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    bal = {}
    for e in ezdxf.readfile(dxf).modelspace():
        if e.dxftype() == "INSERT" and e.attribs:
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            mk, dia = a.get("RB_NO"), (a.get("RB_DIA") or "").strip()
            if mk and dia:
                bal.setdefault(mk, set()).add(re.split(r"\s*@", dia)[0].strip())
    out = []
    for mk, r in rows.items():
        b = bal.get(mk)
        td = (r.get("dia") or "").strip()
        if not b:
            out.append(dict(mark=mk, table=td, balloons=[], 판정="풍선 없음(비교 불가)"))
        elif b == {td} or (td in ('"', "") and len(b) == 1):
            out.append(dict(mark=mk, table=td, balloons=sorted(b), 판정="일치"))
        else:
            out.append(dict(mark=mk, table=td, balloons=sorted(b), 판정="시트 내부 불일치"))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = check(sys.argv[1])
    bad = [r for r in res if r["판정"] == "시트 내부 불일치"]
    print("마크 %d, 일치 %d, 풍선 없음 %d, 시트 내부 불일치 %d" % (len(res), sum(1 for r in res if r["판정"] == "일치"), sum(1 for r in res if r["판정"].startswith("풍선")), len(bad)))
    for r in bad:
        print("  ", r)
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
