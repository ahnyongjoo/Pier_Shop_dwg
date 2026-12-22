# -*- coding: utf-8 -*-
"""다른 앱·사람이 만든 철근 모델(.3dm)을 시공상세도 생성기가 읽는 형식으로 정규화한 사본을 만든다(2026-11-18, 운곡교 수정26 모델로 시험).
읽는 것: 레이어 '…철근::중심선' 의 곡선 + 사용자 속성 mark·dia(·shape·design_length).  없는 것: 부재(member)·기둥(column) → 마크 이름과 같은 이름의 다른 레이어(철근::코핑::C1 등)·마크 머리글자로 채운다.
교량·마크 값은 코드에 없다. 원본은 건드리지 않는다.
사용: python normalize_model.py <입력.3dm> <출력.3dm>"""
import re
import sys

import rhino3dm as R

sys.stdout.reconfigure(encoding="utf-8")
PREFIX = {"B": "기초", "C": "코핑", "P": "기둥", "S": "기둥"}        # 레이어에서 못 찾을 때만 쓰는 머리글자 규칙(재료표 마크 체계)
MEMBER_WORDS = ("기초", "코핑", "기둥", "말뚝")


def normalize(src, dst):
    m = R.File3dm.Read(src)
    if m is None:
        raise SystemExit("읽을 수 없음: %s" % src)
    lay = {l.Index: l.FullPath for l in m.Layers}
    # 1) 레이어 이름에서 마크 → 부재 대응(예: '…::철근::코핑::C7' → C7 = 코핑)
    mem_of = {}
    for o in m.Objects:
        a = o.Attributes
        L = lay.get(a.LayerIndex, "")
        mk = a.GetUserString("mark")
        parts = L.split("::")
        if mk and "철근" in parts and not L.endswith("철근::중심선"):
            for w in parts:
                if w in MEMBER_WORDS:
                    mem_of.setdefault(mk, w)
    out = R.File3dm()
    out.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    ly = R.Layer()
    ly.Name = "철근::중심선"
    out.Layers.Add(ly)
    # 콘크리트(코핑·기둥·기초 등 부재 솔리드)도 가져온다: 시공상세도 생성기가 '…::코핑' 층의 솔리드를 윤곽으로 쓴다. 층 이름의 마지막 단어가 부재 이름이면 그 이름으로 저장.
    n_conc = 0
    for o in m.Objects:
        a = o.Attributes
        L = lay.get(a.LayerIndex, "")
        last = L.split("::")[-1]
        if "철근" in L.split("::") or last not in MEMBER_WORDS or type(o.Geometry).__name__ != "Brep":
            continue
        li = next((i for i, l2 in enumerate(out.Layers) if l2.Name == "구조::" + last), None)
        if li is None:
            l2 = R.Layer()
            l2.Name = "구조::" + last
            li = out.Layers.Add(l2)
        a.LayerIndex = li
        out.Objects.Add(o.Geometry, a)
        n_conc += 1
    n, nomem = 0, set()
    for o in m.Objects:
        a = o.Attributes
        L = lay.get(a.LayerIndex, "")
        if not L.endswith("철근::중심선") or not a.GetUserString("mark"):
            continue
        g = o.Geometry
        if not hasattr(g, "PointAtStart"):
            continue
        mk = a.GetUserString("mark")
        mem = a.GetUserString("member") or mem_of.get(mk) or PREFIX.get(mk[:1])
        if not mem:
            nomem.add(mk)
            continue
        a.LayerIndex = 0
        a.SetUserString("member", mem)
        if mem == "기둥" and not a.GetUserString("column"):
            a.SetUserString("column", "1")
        out.Objects.Add(g, a)
        n += 1
    ok = out.Write(dst, 7)
    print("정규화: 콘크리트", n_conc, "· 철근", n, "개 저장", "OK" if ok else "실패", dst)
    if nomem:
        print("부재를 못 정한 마크:", sorted(nomem))
    return n


if __name__ == "__main__":
    normalize(sys.argv[1], sys.argv[2])
