# -*- coding: utf-8 -*-
"""도면 형식이 달라도 쓰는 재료표 읽기 + 전수 대조 (사용자 지시 2026-11-06: "도면 형식이 달라도 쓸 수 있는 재료표 길이·형상 전수 대조").
열 위치·머리글에 의존하지 않고 '본수 x 길이 = 총길이' 관계로 한 행에서 본수 n, 길이 L, 총길이를 찾는다(옥성·산외·Ramp-A·운곡 공통):
  1) 재료표 글자(층 CS-TABL-TEX2)를 y 로 묶어 행을 만든다. 첫 글자가 마크(C12·B10·P3-1 …)인 행만 쓴다.
  2) 행의 숫자 글자 중 (n, L, 총길이)가 n x L = 총길이(허용 0.003 m)가 되는 조합을 찾는다. 길이는 '9.259'(m), '8,617'(mm) 두 표기를 모두 다룬다.
  3) 직경은 H25·S29 형태, 같음 표시(")는 위 행의 직경. 형식(로마 숫자)이 있으면 같이 기록.
  4) 상세 글자 'L=41.152  N=5  a=9.448  b=9.448  j=560X6'(옥성 철근상세)는 L·N 이 같은 표 행에 붙이고, 길이 공식(2a+2b+6j 처럼)을 찾는다.
대조(audit): 모델 철근 중심선의 마크별 총길이·조각 수를 표의 총길이·본수와 비교한다(한 철근이 겹침 조각으로 나뉘어도 총길이로 비교).
사용: python table_generic.py <모델.3dm> <도면 dxf> [<도면 dxf> ...]"""
import collections
import itertools
import re
import sys
from pathlib import Path

import ezdxf

MARK = re.compile(r"^[A-Z]{1,2}\d{1,2}(-\d)?$")
DIA = re.compile(r"^[HSD]\d{2}$")
ROMAN = re.compile(r"^[IVX]{1,5}$")
TABLE_LAYERS = ("CS-TABL-TEX2",)


def _text(e):
    if e.dxftype() == "TEXT":
        return e.dxf.text.strip()
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", e.text.replace(chr(92) + "P", " ")).strip()


def _rows(msp, layers=TABLE_LAYERS, tol=40):
    T = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer in layers:
            T.append((e.dxf.insert.y, e.dxf.insert.x, _text(e)))
    T.sort(key=lambda t: -t[0])
    out, cur, cy = [], [], None
    for y, x, s in T:
        if cy is None or abs(y - cy) > tol:
            if cur:
                out.append(sorted(cur))
            cur, cy = [(x, s)], y
        else:
            cur.append((x, s))
    if cur:
        out.append(sorted(cur))
    return out


def _as_m(tok):
    """길이 후보(m): '9.259' -> 9.259, '8,617' -> 8.617, 범위(a~b)·글자는 None."""
    t = tok.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+", t):
        return float(t.replace(",", "")) / 1000.0
    if re.fullmatch(r"\d+\.\d{3}", t):
        return float(t)
    return None


STD_DIA = {10, 13, 16, 19, 22, 25, 29, 32, 35, 38, 41, 51}


def is_mark(t):
    """마크 글자 모양이면서 표준 철근 지름 숫자(S25·D13 …)는 마크가 아니라 직경·커플러 표 머리글로 본다."""
    if not MARK.match(t):
        return False
    m = re.fullmatch(r"[HSD](\d{2})", t)
    return not (m and int(m.group(1)) in STD_DIA)


def _segments(toks):
    """한 행에 표가 나란히 두 개 이상 있으면(예: 왼쪽 P2-1 | 오른쪽 P1) 마크 + (직경 또는 같음 표시)로 시작하는 곳에서 나눈다."""
    def dia_at(k):
        return k < len(toks) and (bool(DIA.match(toks[k])) or toks[k] == '"')
    starts = [i for i, t in enumerate(toks) if is_mark(t) and (i == 0 or dia_at(i + 1) or (i + 1 < len(toks) and ROMAN.match(toks[i + 1]) and dia_at(i + 2)))]
    if not starts or starts[0] != 0:
        starts = ([0] if is_mark(toks[0]) else []) + [i for i in starts if i > 0]
    return [toks[a:b] for a, b in zip(starts, starts[1:] + [len(toks)])]


def _one_row(toks, last_dia):
    dia = next((t for t in toks[1:4] if DIA.match(t)), None)
    if dia is None and '"' in toks[1:4]:
        dia = last_dia
    typ = next((t for t in toks[1:4] if ROMAN.match(t)), None)
    ints = [(i, int(t)) for i, t in enumerate(toks) if i > 0 and re.fullmatch(r"\d{1,3}", t)]
    decs = [(i, _as_m(t)) for i, t in enumerate(toks) if i > 0 and _as_m(t) is not None]
    for (ti, tm) in reversed(decs):                      # 총길이는 보통 행의 끝쪽
        for (ni, n) in ints:
            if ni >= ti or n == 0:
                continue
            for (li, lm) in decs:
                if li != ti and abs(n * lm - tm) <= max(0.003, 0.0004 * tm):
                    return dia, dict(mark=toks[0], dia=dia, type=typ, n=n, L_mm=round(lm * 1000), total_m=tm, tokens=toks, dims=_row_dims(toks, (n, lm, tm)))
    # 본수 칸 글자가 도면에서 빠진 행(예: 운곡교 B9): 총길이 ÷ 길이가 정수로 떨어지는 길이 칸으로 본수를 역산한다(역산했음을 기록). 틀리면 읽지 못한 행으로 남는다.
    for (ti, tm) in reversed(decs):
        for (li, lm) in reversed(decs):
            if li >= ti or lm <= 0:
                continue
            n = round(tm / lm)
            if n >= 2 and abs(n * lm - tm) <= max(0.003, 0.0004 * tm):
                return dia, dict(mark=toks[0], dia=dia, type=typ, n=n, L_mm=round(lm * 1000), total_m=tm, tokens=toks, dims=_row_dims(toks, (n, lm, tm), derived=True), 본수역산=True)
    return dia, None


def read_rows(dxf):
    msp = ezdxf.readfile(str(dxf)).modelspace()
    out, last_dia = [], None
    for r in _rows(msp):
        toks = [s for _, s in r]
        if not toks:
            continue
        for seg in _segments(toks):
            d, rec = _one_row(seg, last_dia)
            if d:
                last_dia = d
            out.append(rec or dict(mark=seg[0], dia=d, type=None, n=None, L_mm=None, total_m=None, tokens=seg, dims=[], 읽기실패=True))
    import shape_canon as SC_                                    # 시트마다 다른 형식 번호를 표준 형식으로(CANON=1 일 때, 기준 범례와 같은 시트는 그대로)
    return SC_.apply_rows(dxf, out)


def _dim_mm(tok):
    t = tok.replace(" ", "")
    if "°" in t or not re.fullmatch(r"[\d.,~]+", t):
        return None
    def one(x):
        if re.fullmatch(r"\d{1,3}(,\d{3})+", x):
            return float(x.replace(",", ""))
        if re.fullmatch(r"\d+\.\d{3}", x):
            return float(x) * 1000.0
        if re.fullmatch(r"\d+", x):
            return float(x)
        return None
    parts = [one(x) for x in t.split("~")]
    return None if any(v is None for v in parts) else sum(parts) / len(parts)       # 범위(a~b)는 중간값(표 길이의 기준)


def _row_dims(toks, best, derived=False):
    """행에서 본수 뒤 ~ 길이 앞의 치수 칸(도면 열 A·B·C… 순서)을 mm 로. 각도·형식·직경 글자는 뺀다."""
    n, lm, tm = best
    vals = []
    started = False
    for t in (toks[1:] if not derived else [x for x in toks[1:] if not ROMAN.match(x) and not DIA.match(x) and x != '"']):
        if derived and not started:
            started = True                                     # 본수 칸이 없는 행: 형식·직경 글자 뒤 첫 칸부터 치수
        if re.fullmatch(r"\d{1,3}", t) and int(t) == n and not started:
            started = True
            continue
        if not started:
            continue
        v = _dim_mm(t)
        if v is None:
            continue
        if abs(v - lm * 1000.0) < 0.6 or abs(v / 1000.0 - tm) < 0.002:        # 길이·총길이 칸은 제외
            continue
        vals.append(v)
    return vals[:6]


def row_formula(L_mm, vals, tol=1.6):
    """표 치수 칸으로 길이 공식 d1·d2… 의 계수(0~4) 찾기. 표 자체의 일관성 점검(도면↔도면)."""
    if not vals:
        return None
    best = None
    for coef in itertools.product(range(0, 5), repeat=len(vals)):
        if abs(sum(c * v for c, v in zip(coef, vals)) - L_mm) <= tol and sum(coef) > 0:
            if best is None or sum(coef) < sum(best):
                best = coef
    if not best:
        return "맞는 공식 없음"
    return "+".join(("%s" % (c if c > 1 else "")) + "d%d" % (i + 1) for i, c in enumerate(best) if c)


DET = re.compile(r"^([A-Za-z]\d?)\s*=\s*([\d.,~]+)(?:\s*[xX]\s*(\d+))?$")


def read_details(dxf):
    """상세 글자(L= N= a= b= c= j= …)를 L 글자 기준으로 묶는다: {(L_mm, N): {a:(값mm, 개수), …}}."""
    msp = ezdxf.readfile(str(dxf)).modelspace()
    items = []
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer == "CS-TEXT":
            s = _text(e)
            m = DET.match(s)
            if m:
                items.append((e.dxf.insert.x, e.dxf.insert.y, m.group(1), m.group(2), int(m.group(3) or 1)))
    Ls = [it for it in items if it[2] == "L"]
    out = {}
    for lx, ly, _k, lv, _c in Ls:
        grp = {}
        for x, y, k, v, c in items:
            if abs(y - ly) <= 330 and -300 <= x - lx <= 4500:
                grp[k] = (v, c)
        Lm = _as_m(lv.replace(",", "")) or None
        n = grp.get("N", ("0", 1))[0]
        if Lm is None:
            try:
                Lm = float(lv)
            except ValueError:
                continue
        dims = {k: (round(float(v.replace(",", "")) * 1000) if "." in v else float(v.replace(",", "")), c) for k, (v, c) in grp.items() if k not in ("L", "N") and "~" not in v}
        try:
            out[(round(Lm * 1000), int(float(n)))] = dims
        except ValueError:
            pass
    return out


def formula(L_mm, dims, tol=1.6):
    """상세 치수(a,b,c,j…)로 길이 공식 찾기: L = sum(계수 x 치수). 계수는 0..4(j 는 표기된 개수 x 계수 1). 가장 단순한(계수 합이 작은) 해."""
    keys = sorted(dims)
    best = None
    for coef in itertools.product(range(0, 5), repeat=len(keys)):
        tot = 0.0
        for k, cf in zip(keys, coef):
            v, cnt = dims[k]
            tot += cf * v * (cnt if k.lower() == "j" and cf else 1)
        if abs(tot - L_mm) <= tol and sum(coef) > 0:
            if best is None or sum(coef) < sum(best):
                best = coef
    if not best:
        return None
    return "+".join(("%s%s" % (c if c > 1 else "", k)) + ("x%d" % dims[k][1] if k.lower() == "j" and dims[k][1] > 1 else "") for k, c in zip(keys, best) if c)


def model_marks(model):
    import rhino3dm
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import length_audit as LA
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    out = collections.defaultdict(lambda: dict(pieces=0, total=0.0, corner=0.0))
    for o in m.Objects:
        a = o.Attributes
        if "중심선" not in lay.get(a.LayerIndex, ""):
            continue
        mk = a.GetUserString("mark")
        if not mk:
            continue
        sl = LA.sharp_len(o.Geometry)
        e = out[mk]
        e["pieces"] += 1
        e["total"] += LA._len(o.Geometry)
        e["corner"] += sl[0]
    return out


def classify(rec, jvals=(), dia_mm=None):
    """차이의 원인 후보를 규칙으로 분류(교량·마크 이름을 쓰지 않는다). 확정이 아니라 확인 순서를 정하기 위한 표시."""
    if rec["판정"] == "모델에 없음":
        return "모델에 철근 없음: 마크 대응·생성 누락 확인"
    if rec["판정"] == "일치":
        return "일치"
    n, pc = rec["n"], rec.get("조각수", 0)
    dc, dv = rec["바당_차_모서리"], rec["바당_차_곡선"]
    d = dc if abs(dc) <= abs(dv) else dv
    why = []
    if rec.get("표_일관성") == "맞는 공식 없음":
        why.append("표 자체 불일치(표 치수↔표 L, 도면↔도면)")
    if pc and n and pc % n == 0 and pc // n > 1:
        k = pc // n
        hit = []
        for j in jvals:
            for kk in (1, 2, 3, 4):
                if j and any(abs(x - kk * j) <= 3 for x in (dc, dv)):
                    hit.append("%g x %d" % (j, kk))
        why.append("한 철근이 %d조각" % k + (": 모델이 표 L 보다 겹침 J(%s)만큼 김 — 도면 J 를 더한 결과(의도, 표 L 에 J 미포함)" % ", ".join(hit) if hit else ": 겹침 조각 합 확인"))
    if abs(d) > 1000 and pc == n:
        why.append("차이 1 m 초과·조각 수 같음: 마크 대응 또는 형상 자체 확인")
    elif abs(d) <= 60 and not why:
        why.append("작은 차(60 mm 이하): 굽힘 호·범위 치수 중간값·반올림 후보")
    if not why:
        why.append("원인 미분류: 형상·마크 확인")
    return "; ".join(why)


def _cluster(out):
    """같은 직경·같은 조각 비율에서 바당 차(모서리 기준)가 15 mm 안에서 같은 마크 2개 이상이면 공통 원인(겹침 처리·형식 공식)으로 묶어 표시한다."""
    g = collections.defaultdict(list)
    for r in out:
        if r["판정"] == "길이 다름" and r.get("조각수") and r["n"]:
            g[(r["dia"], r["조각수"] // r["n"] if r["조각수"] % r["n"] == 0 else 0, round(r["바당_차_모서리"] / 15))].append(r)
    for k, rs in g.items():
        if len(rs) >= 2:
            names = ", ".join(x["mark"] for x in rs)
            for x in rs:
                x["원인"] += " | 같은 차이 묶음(%d개: %s): 공통 원인 의심" % (len(rs), names)


def audit(model, dxfs, jvals=()):
    rows, det = [], {}
    for f in dxfs:
        rows += read_rows(f)
        det.update(read_details(f))
    mm = model_marks(model)
    out = []
    seen = set()
    okmarks = {r["mark"] for r in rows if not r.get("읽기실패")}
    for r in rows:
        if r.get("읽기실패") and r["mark"] in okmarks:
            continue                                       # 다른 줄에서 읽은 같은 마크가 있으면 실패 기록은 버린다
        if r["mark"] in seen:
            continue
        seen.add(r["mark"])
        if r.get("읽기실패"):
            out.append(dict(mark=r["mark"], dia=r["dia"], type=None, n=None, L_mm=None, table_total_m=None, 상세=None, 길이공식=None, 표치수=None, 표_일관성=None, 판정="표 행 읽기 실패", 원인="본수x길이=총길이 관계를 못 찾음(본수·길이 글자 누락·표기 다름): 표 행 직접 확인 — " + " ".join(r["tokens"][:12])))
            continue
        m = mm.get(r["mark"])
        d = det.get((r["L_mm"], r["n"]))
        fm = formula(r["L_mm"], d) if d else None
        rec = dict(mark=r["mark"], dia=r["dia"], type=r["type"], n=r["n"], L_mm=r["L_mm"], table_total_m=r["total_m"], 상세=d, 길이공식=fm, 표치수=r.get("dims"), 표_일관성=(row_formula(r["L_mm"], r.get("dims")) if r.get("dims") else None))
        if not m:
            rec.update(판정="모델에 없음")
        else:
            per_bar_corner = (m["corner"] - r["n"] * r["L_mm"]) / r["n"]
            per_bar_curve = (m["total"] - r["n"] * r["L_mm"]) / r["n"]
            ok = min(abs(per_bar_corner), abs(per_bar_curve)) <= 1.6
            rec.update(조각수=m["pieces"], 모델_총길이_m=round(m["corner"] / 1000.0, 3), 바당_차_모서리=round(per_bar_corner, 1), 바당_차_곡선=round(per_bar_curve, 1),
                       판정="일치" if ok else "길이 다름")
        rec["원인"] = classify(rec, jvals)
        out.append(rec)
    _cluster(out)
    return out


def main(argv):
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("dxf", nargs="+")
    ap.add_argument("--j", default="{}", help="마크별 겹침 J(JSON) — 원인 분류에만 사용")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    jv = [float(v) for v in json.loads(a.j).values() if isinstance(v, (int, float))]
    res = audit(a.model, a.dxf, jv)
    for x in res:
        print("%-5s %-4s n=%-3s L=%-6s %s 조각 %-4s 바당 차 모서리 %-8s 곡선 %-8s 원인 %s" % (x["mark"], x["dia"], x["n"], x["L_mm"], x["판정"], x.get("조각수", "-"), x.get("바당_차_모서리", "-"), x.get("바당_차_곡선", "-"), x.get("원인")))
    print("일치 %d / %d" % (sum(1 for x in res if x["판정"] == "일치"), len(res)))
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
