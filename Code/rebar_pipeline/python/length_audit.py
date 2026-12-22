# -*- coding: utf-8 -*-
"""재료표 길이 ↔ 모델 형상 길이 전수 대조(RULES G44, 공통사항 C-9·C-8): 속성값이 아니라 중심선 곡선의 실제 길이를 잰다.
마크별로 본수(n)와 길이(L)를 재료표와 비교하고, 한 철근이 두 조각(⊔+ㄷ, 겹침 J)이면 조각 길이를 합친다.
사용: python length_audit.py <모델.3dm> <재료표 dxf> [--json 출력] [--tol 1.0]"""
import collections
import json
import math
import re
import sys
from pathlib import Path

import rhino3dm

sys.path.insert(0, str(Path(__file__).resolve().parent))
import text_table_reader as TT  # noqa: E402


def _len(g):
    """rhino3dm 곡선 길이: 선분/호/폴리곡선을 조각별로 더한다."""
    if hasattr(g, "GetLength"):
        return g.GetLength()
    if hasattr(g, "SegmentCount"):
        return sum(_len(g.SegmentCurve(i)) for i in range(g.SegmentCount))
    if hasattr(g, "Line"):
        return g.Line.Length
    if hasattr(g, "Arc"):
        return g.Arc.Length
    d = g.Domain
    pts = [g.PointAt(d.T0 + (d.T1 - d.T0) * k / 400.0) for k in range(401)]
    return sum(pts[i].DistanceTo(pts[i + 1]) for i in range(400))


def sharp_len(g):
    """꺾임 모서리 기준 길이: 굽힘 호를 두 접선이 만나는 모서리로 환원한다(재료표 길이의 정의). 호 하나당 R·θ 대신 2·R·tan(θ/2). 반원(≥170°) 갈고리는 환원할 수 없어 호 길이를 그대로 쓰고 flag 로 표시한다."""
    try:
        n = g.SegmentCount
    except Exception:
        return _len(g), 0, 0.0
    tot, flag, half = 0.0, 0, 0.0
    for i in range(n):
        sg = g.SegmentCurve(i)
        arc = None
        try:
            arc = sg.TryGetArc()
        except Exception:
            pass
        if arc is not None and 0 < arc.AngleRadians < math.radians(350) and arc.Radius <= 120:
            th = arc.AngleRadians
            if th < math.radians(170):
                tot += 2 * arc.Radius * math.tan(th / 2)
            else:
                tot += arc.Radius * th
                flag = 1
                half += arc.Radius * th
        else:
            tot += _len(sg)
    return tot, flag, half


def audit(model, table_dxf, tol=1.5, expected=None, jvals=None):
    rows = {r["mark"]: r for r in TT.read_tables(table_dxf)}
    # 머리글 열 위치가 형식마다 달라 '길이' 칸을 못 읽는 도면(곡천교 등)은 열 위치와 무관한 범용 표 읽기(본수 x 길이 = 총길이)로 L·n 을 보충한다(RULES G49)
    if any(r.get("length") is None for r in rows.values()):
        import table_generic as TG_
        gen = {}
        for g_ in TG_.read_rows(table_dxf):
            gen.setdefault(g_["mark"], g_)
        for mk_, g_ in gen.items():
            if g_.get("L_mm") is None or g_.get("n") is None:      # 표에서 길이·본수를 못 읽은 행(읽기실패)은 대조에서 뺀다
                continue
            r_ = rows.setdefault(mk_, dict(mark=mk_, type=g_["type"], dia=g_["dia"], n=g_["n"], dims={}, angles={}, table=0))
            r_["length"] = "%.3f" % (g_["L_mm"] / 1000.0)
            r_["n"] = g_["n"]
            if not r_.get("dia"):
                r_["dia"] = g_["dia"]
    jvals = jvals or {}
    import os as _os
    notes = {}
    _np = _os.environ.get("LENGTH_NOTES")
    if _np and Path(_np).exists():
        notes = {k_: v_ for k_, v_ in json.loads(Path(_np).read_text(encoding="utf-8")).items() if not k_.startswith("_")}
    holds = json.loads((Path(__file__).resolve().parent.parent / "data" / "length_exceptions.json").read_text(encoding="utf-8"))["hold_prefixes"]
    planned = {}
    if expected and Path(expected).exists():                       # 사용자가 승인한 계획된 차이(마크 -> 사유)
        for pf in json.loads(Path(expected).read_text(encoding="utf-8")).get("planned_fail", []):
            key = (pf.get("item_prefix") or pf.get("item") or "").split(" ")[0]
            planned.setdefault(key, []).append("%s (%s)" % (pf.get("reason"), pf.get("approved")))
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    bars = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0, 0, 0, 0.0, 0.0]))
    for o in m.Objects:
        a = o.Attributes
        if "중심선" not in lay.get(a.LayerIndex, ""):
            continue
        mk = a.GetUserString("mark")
        if mk not in rows:
            continue
        jv_ = a.GetUserString("J")                                    # 모델이 겹침 J 를 속성으로 남긴 철근(링·수평 루프): 표에 J 가 없어도 설계 길이에 J 를 더해 비교(RULES G38)
        if jv_ and mk not in jvals:
            try:
                jvals[mk] = float(jv_)
            except ValueError:
                pass
        occ = (a.GetUserString("occurrence") or a.Name or "")
        occ = occ.rsplit("-s", 1)[0] if "-s" in occ[-4:] else occ          # 조각 번호(-s2, -s3, -s4)는 같은 철근
        occ = re.sub(r"(?<=\d)[a-z]$", "", occ)                           # L32a / L32b = 한 링의 위·아래 반쪽
        sl, fl, hf = sharp_len(o.Geometry)
        b = bars[mk][occ]
        b[0] += _len(o.Geometry)
        b[1] += sl
        b[2] |= fl
        b[3] += 1                                                    # 조각 수
        b[4] += hf                                                   # 반원(≥170°) 호 길이
        try:
            b[5] += float(a.GetUserString("cover_trim_mm") or 0)         # 주철근 피복 강제로 줄인 길이(규칙) — 표 길이와 비교할 때 더해 준다
            b[5] += float(a.GetUserString("coupler_mm") or 0)           # 커플러가 차지한 길이(철근 하나당 한 번) — 표 길이와 비교할 때 더해 준다
        except ValueError:
            pass
    out = []
    for mk, r in rows.items():
        L = TT.dim_mm(r["length"]) + float(jvals.get(mk, 0))         # 겹침 J 는 표 L 에 들어 있지 않으므로(J 칸 비어 있음) 설계 길이 = 표 L + J
        got = list(bars.get(mk, {}).values())
        if not got:
            hold = [v for k, v in holds.items() if mk.startswith(k)]
            out.append(dict(mark=mk, dia=r["dia"], n_table=r["n"], n_model=0, L_table=L, 판정="보류(사용자 방침)" if hold else "모델에 없음", 사유=hold[0] if hold else ""))
            continue
        jn = max(g[3] for g in got) if jvals.get(mk) else 1               # 조각이 둘 이상인 링은 이음이 조각 수만큼 있다
        Lx = TT.dim_mm(r["length"]) + float(jvals.get(mk, 0)) * (jn if jn >= 2 else 1)
        dev_c = [g[1] + g[5] - Lx for g in got]                            # 모서리 환원 길이 기준(+ 피복 단축분)
        dev_k = [g[0] + g[5] - Lx for g in got]                                   # 곡선 길이 기준(호 바깥 꼬리 등 환원할 수 없는 형식)
        dev_h = [g[1] + g[5] - g[4] - Lx for g in got]                            # 모서리 환원 길이에서 반원 호를 뺀 직선 합(표가 호를 빼고 a+b+c 만 더하는 형식)
        cand = {"모서리": dev_c, "곡선": dev_k}
        if any(g[4] for g in got):
            cand["직선합(반원 호 제외)"] = dev_h
        basis = min(cand, key=lambda k: max(abs(d) for d in cand[k]))
        dev = cand[basis]
        L = Lx
        half = any(g[2] for g in got)
        st = "일치" if max(abs(d) for d in dev) <= tol else "길이 다름"
        spread = max(g[1] for g in got) - min(g[1] for g in got)
        if st != "일치" and spread > 100 and abs(sum(dev_c) / len(dev_c)) <= tol:
            st = "일치"                                                 # 범위 표기 마크(길이가 철근마다 달라지는 형식): 표 L 은 평균 길이로 보고 평균으로 판정
            basis = "모서리(범위 표기 평균)"
        if len(got) != r["n"]:
            st = "본수 다름"
        out.append(dict(mark=mk, dia=r["dia"], n_table=r["n"], n_model=len(got), L_table=round(L, 1), L_curve_min=round(min(g[0] for g in got), 1), L_curve_max=round(max(g[0] for g in got), 1),
                        L_corner_mean=round(sum(g[1] for g in got) / len(got), 1), dev_mean=round(sum(g[1] + g[5] for g in got) / len(got) - L, 1), L_corner_min=round(min(g[1] for g in got), 1), L_corner_max=round(max(g[1] for g in got), 1), dev_min=round(min(dev), 1), dev_max=round(max(dev), 1),
                        반원갈고리=bool(half), 기준별_평균차={k: round(sum(v) / len(v), 1) for k, v in cand.items()}, J=jvals.get(mk), 이음수=jn if jvals.get(mk) else 0, 기준=basis, 판정=st, 계획된_차이=planned.get(mk, [])))
        if st != "일치" and planned.get(mk):
            out[-1]["판정"] = "계획된 차이(사용자 승인)"
        elif st != "일치" and mk in notes:
            out[-1]["판정"] = "설명된 차이(%s)" % notes[mk]["type"]
            out[-1]["사유"] = notes[mk]["reason"]

    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    tol = float(sys.argv[sys.argv.index("--tol") + 1]) if "--tol" in sys.argv else 1.5
    if "--tol" in sys.argv:
        a = [x for x in a if x != sys.argv[sys.argv.index("--tol") + 1]]
    ex = sys.argv[sys.argv.index("--expected") + 1] if "--expected" in sys.argv else None
    jv = json.loads(sys.argv[sys.argv.index("--j") + 1]) if "--j" in sys.argv else {}
    a = [x for x in a if x not in (ex, sys.argv[sys.argv.index("--j") + 1] if "--j" in sys.argv else None)]
    res = audit(a[0], a[1], tol, ex, jv)
    for x in res:
        print("%-4s %-4s 본수 %3s/%-3s L표 %9s 모서리기준 %s~%s (차 %s~%s)%s 판정 %s" % (x["mark"], x["dia"], x["n_table"], x["n_model"], x["L_table"], x.get("L_corner_min"), x.get("L_corner_max"), x.get("dev_min"), x.get("dev_max"), " [반원갈고리 포함]" if x.get("반원갈고리") else "", x["판정"]) + ("  (평균 차 %s)" % x.get("dev_mean") if x.get("dev_mean") not in (None, 0.0) and x["판정"] != "일치" else ""))
    ok = sum(1 for x in res if x["판정"] == "일치")
    pl = sum(1 for x in res if x["판정"].startswith(("계획된", "보류", "설명된")))
    print("일치 %d / %d, 설명된·보류 차이 %d, 설명 안 되는 차이 %d" % (ok, len(res), pl, len(res) - ok - pl))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
