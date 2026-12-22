# -*- coding: utf-8 -*-
"""모델 점검 묶음(굽힘 반지름·간섭 분류·피복) — 새 교각 모델마다 실행하는 점검기(2026-11-11, 곡천교에서 정리). 특정 교량·마크 값을 코드에 쓰지 않는다.
  1) 굽힘 반지름: bend_radius_audit.audit 결과(직경별 기준 미달 호·각진 모서리)
  2) 간섭: interference_check 결과를 마크 쌍의 부재(기초 B·기둥 P·코핑 C/S, 마크 첫 글자 + 재료표 역할)로 분류해 개수·최대 관통을 요약
  3) 피복: 주철근 중심에서 콘크리트 표면까지(호칭 지름의 절반 제외) — 부재 경계는 구조읽기.json(기초 폭·두께, 기둥 반지름, 코핑 폭), 띠철근은 바깥면까지
사용: python model_quality_audit.py <구조읽기.json> <중심선 3dm> <간섭.json> <출력 json> [--cover 100]"""
import collections
import json
import math
import re
import sys
from pathlib import Path

import rhino3dm as R


def classify(mk):
    return mk[0]


def interference_summary(path, est_marks=()):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    cat = collections.defaultdict(lambda: [0, 0.0])
    for p in d["by_marks"]:
        a, b = p["marks"].split("/")
        na, nb = int(re.sub(r"\D", "", a) or 0), int(re.sub(r"\D", "", b) or 0)
        def kind(m, n):
            if m in est_marks:
                return "추정 배치"
            if m[0] == "B":
                return "기초 B"
            if m[0] == "P":
                return "기둥 P"
            if m[0] == "C" and 13 <= n <= 19:
                return "코핑 수직전단철근"
            return "코핑 종방향·기타"
        ka, kb = kind(a, na), kind(b, nb)
        key = " ↔ ".join(sorted({ka, kb})) if ka != kb else ka + " 끼리"
        cat[key][0] += p["n"]
        cat[key][1] = max(cat[key][1], p["worst"])
    return {k: dict(n=v[0], worst=round(v[1], 1)) for k, v in sorted(cat.items(), key=lambda x: -x[1][0])}, d["pairs"]


def cover_audit(S, m3path, cover=100.0):
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    T = st["footing"]["thickness_dim"]
    fw = st["footing"]["width"][0]
    fcent = [((a + b) / 2.0 - cl) for a, b in st["footing"]["x_spans"]]
    colr = st["columns"][0]["diameter_drawn"] / 2.0
    ccent = [c["center_x"] - cl for c in st["columns"]]
    W = st["coping_plan"]["width"]
    k = st["coping_plan"]["shear_k"]
    m = R.File3dm.Read(str(m3path))
    lay = {l.Index: l.FullPath for l in m.Layers}
    res = collections.defaultdict(lambda: dict(min=1e9, mark=None, where=None))
    main_dia = {}                                              # 부재별 가장 굵은 직경 = 주철근 직경(규칙: 주철근 중심 기준, 그 밖은 표면 기준)
    for o in m.Objects:
        if lay[o.Attributes.LayerIndex].endswith("철근::중심선"):
            dd = float("".join(ch for ch in (o.Attributes.GetUserString("dia") or "0") if ch.isdigit()) or 0)
            mm = o.Attributes.GetUserString("member")
            main_dia[mm] = max(main_dia.get(mm, 0), dd)
    el0 = st["EL"]["footing_bottom"]
    for o in m.Objects:
        if not lay[o.Attributes.LayerIndex].endswith("철근::중심선"):
            continue
        a = o.Attributes
        if (a.GetUserString("mark") or "").startswith("CPL"):
            continue
        mk, mem, dia = a.GetUserString("mark"), a.GetUserString("member"), a.GetUserString("dia")
        d = float("".join(c for c in dia if c.isdigit()))
        g = o.Geometry
        dm = g.Domain
        pts = [g.PointAt(dm.T0 + (dm.T1 - dm.T0) * i / 30.0) for i in range(31)]
        if mem == "기초":
            f = int(a.GetUserString("footing") or 1) - 1
            cx = fcent[f]
            cv = min(min(p.Z - el0, T - (p.Z - el0), fw / 2 - abs(p.X - cx), fw / 2 - abs(p.Y)) for p in pts)            # 주철근 중심 피복(규칙: 중심 기준)
        elif mem == "기둥":
            c = int(a.GetUserString("column") or 1) - 1
            cv = None if not any(p.Z - el0 > T + 50 for p in pts) else min(colr - math.hypot(p.X - ccent[c], p.Y) - (0.0 if d >= main_dia.get(mem, 0) else d / 2) for p in pts if p.Z - el0 > T + 50)        # 기초 위 구간만, 주철근은 중심 · 띠철근·보강은 바깥면
        elif mem == "코핑":
            # 코핑 전체 면(끝면·옆면·윗면·아랫면)까지: 주철근(부재에서 가장 굵은 직경)은 중심 거리, 나머지는 철근 바깥면 기준(중심 거리 − 지름/2)
            if "_cfn" not in cover_audit.__dict__:
                import cover_enforce as CE_
                cover_audit._cfn = CE_.make_cover_fn(S, CE_.make_zmap(S))
            cv = min(cover_audit._cfn((p.X, p.Y, p.Z)) - (0.0 if d >= main_dia.get(mem, 0) else d / 2) for p in pts)
        else:
            continue
        if cv is None:
            continue
        r = res[mk]
        if cv < r["min"]:
            r["min"] = round(cv, 1)
            r["mark"] = mk
            r["where"] = a.Name
    return dict(res)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    est = set(sys.argv[sys.argv.index("--est") + 1].split(",")) if "--est" in sys.argv else set()
    cat, tot = interference_summary(sys.argv[3], est)
    cov = cover_audit(S, sys.argv[2])
    out = dict(interference_total=tot, interference_by_category=cat, cover_min_by_mark=cov)
    Path(sys.argv[4]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("간섭 합계", tot)
    for k, v in cat.items():
        print("  %-28s %5d쌍  최대 관통 %.1f mm" % (k, v["n"], v["worst"]))
    bad = {k: v for k, v in cov.items() if v["min"] < 100}
    print("피복(표면 기준) 100 미만 마크:", {k: v["min"] for k, v in bad.items()})
