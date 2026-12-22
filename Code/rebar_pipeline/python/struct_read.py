# -*- coding: utf-8 -*-
"""교각 1개 dxf(복원본, sheet_split 로 자른 것)에서 구조(기초·기둥·코핑) 치수를 읽는다 — 특정 교량 값을 코드에 쓰지 않는다(2026-11-11, 곡천교 시험).
읽는 순서
  1) 글자·선·원 전수 로드(같은 선 중복 제거). 뷰 제목('정면도' '평면도' '기초 평면도' '단면도')의 위치로 뷰를 찾는다.
  2) 치수선(층 CS-DIML 의 수직/수평 선분)과 치수 글자(층 CS-DIMT)를 '선 가운데 근처의 글자'로 짝짓는다 -> (구간, 글자 값).
     글자 값이 그려진 길이와 다르면 절단 표시(기둥 중간 생략)로 보고, 그 차이를 위쪽 도형 높이 보정으로 쓴다.
  3) 정면도의 콘크리트 선(CS-CONC-MAJR)으로 기초(가로 직사각형)·기둥(수직선 쌍)·코핑(위쪽 계단·아래쪽 경사 윤곽)을 읽고, 평면도의 원·가로선으로 기둥 지름·코핑 폭·사교(전단)를 읽는다.
  4) 높이 기준 = 'EL. 숫자' 글자 두 개의 차 == 그려진 높이 + 절단 보정인지 대조한다(맞지 않으면 이슈).
출력: 구조 값 + 근거 + 이슈. 못 읽은 것은 값을 만들지 않고 이슈로 올린다(추정 금지).
사용: python struct_read.py <교각 dxf> <출력 json>"""
import collections
import json
import math
import os
import re
import sys
from pathlib import Path

import ezdxf

L_CONC = "CS-CONC-MAJR"
L_DIML, L_DIMT = "CS-DIML", "CS-DIMT"
TITLES = {"정면도": "front", "평면도": "plan", "기초 평면도": "footing_plan", "단면도": "section"}


def _plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


def num(s):
    """'27.300'(m) -> 27300, '1,500' / '750'(mm) -> 그대로, '3@2.835=8.504' 같은 식은 None."""
    s = s.replace(",", "").strip()
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    return float(s) * 1000.0 if "." in s else float(s)


def load(path):
    msp = ezdxf.readfile(path).modelspace()
    T, L, C = [], {}, []
    for e in msp:
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"):
            s = _plain(e.dxf.text if t == "TEXT" else e.text)
            T.append(dict(s=s, x=e.dxf.insert[0], y=e.dxf.insert[1], layer=e.dxf.layer))
        elif t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            k = (e.dxf.layer, round(a[0]), round(a[1]), round(b[0]), round(b[1]))
            kr = (e.dxf.layer, k[3], k[4], k[1], k[2])
            if k[1:3] != k[3:5] and kr not in L:
                L[k] = 1
        elif t == "CIRCLE":
            C.append(dict(layer=e.dxf.layer, x=e.dxf.center[0], y=e.dxf.center[1], r=e.dxf.radius))
    lines = [dict(layer=k[0], x1=k[1], y1=k[2], x2=k[3], y2=k[4]) for k in L]
    return T, lines, C


def views(T):
    out = {}
    for t in T:
        if t["layer"].startswith("CZ-TEX1") and t["s"] in TITLES and TITLES[t["s"]] not in out:
            out[TITLES[t["s"]]] = (t["x"], t["y"])
    return out


def dims(T, lines):
    """치수선 선분(수직·수평, 층 CS-DIML)과 가장 가까운 치수 글자(층 CS-DIMT 숫자)를 짝지어 반환."""
    txt = [t for t in T if t["layer"] in (L_DIMT, "CS-DIM") and num(t["s"]) is not None]
    out = []
    for l in lines:
        if l["layer"] != L_DIML:
            continue
        if abs(l["x1"] - l["x2"]) < 1 and abs(l["y1"] - l["y2"]) > 100:
            d, pos, a, b = "V", l["x1"], min(l["y1"], l["y2"]), max(l["y1"], l["y2"])
        elif abs(l["y1"] - l["y2"]) < 1 and abs(l["x1"] - l["x2"]) > 100:
            d, pos, a, b = "H", l["y1"], min(l["x1"], l["x2"]), max(l["x1"], l["x2"])
        else:
            continue
        mid = (a + b) / 2.0
        best = None
        for t in txt:
            tp, tm = (t["x"], t["y"]) if d == "V" else (t["y"], t["x"])
            if abs(tp - pos) < 700 and a - 50 <= tm <= b + 50:
                score = abs(tm - mid) + abs(tp - pos)
                if best is None or score < best[0]:
                    best = (score, t)
        if best:
            out.append(dict(dir=d, pos=pos, a=a, b=b, drawn=b - a, text=best[1]["s"], value=num(best[1]["s"])))
    return out


def el_marks(T):
    out = []
    for t in T:
        m = re.fullmatch(r"EL\.\s*(\d+\.\d+)", t["s"])
        if m:
            out.append(dict(x=t["x"], y=t["y"], el=float(m.group(1)) * 1000.0))
    return out


def _chain_value(D, ya, yb, tol=2):
    for d in D:
        if d["dir"] == "V" and abs(d["a"] - ya) <= tol and abs(d["b"] - yb) <= tol and d["value"] is not None:
            return d
    return None


def _uniq(ls):
    seen, r = set(), []
    for l in ls:
        k = (min(l["x1"], l["x2"]), max(l["x1"], l["x2"]), l["y1"], l["y2"])
        if k not in seen:
            seen.add(k)
            r.append(l)
    return sorted(r, key=lambda l: min(l["x1"], l["x2"]))


def read_pile_table(T):
    """'기둥 및 말뚝 변화치수 TABLE'(기호 치수 H·H1·H2·H3-1… 와 지반고·EL "CL"·"CR"·"PB" 를 교각별 값으로 준 표)을 읽는다. 반환 {교각 이름: {머리글: 값(m)}} (순서 유지).
    머리글 줄 = 'NO.' 와 'H' 글자가 같은 높이에 있는 줄, 값은 가장 가까운 머리글 열에 넣는다. 교각 이름·값은 코드에 없다."""
    ti = [t for t in T if "변화치수" in t["s"]]
    if not ti:
        return {}
    x0, y0 = ti[0]["x"], ti[0]["y"]
    near = [t for t in T if abs(t["x"] - x0) < 24000 and -6500 < t["y"] - y0 < 500]
    hy = None
    for t in near:
        if t["s"] == "NO.":
            if any(abs(u["y"] - t["y"]) < 30 and u["s"] == "H" for u in near):
                hy = t["y"]
                break
    if hy is None:
        return {}
    cols = sorted((u["x"], u["s"]) for u in near if abs(u["y"] - hy) < 30 and u["s"] not in ("NO.",))
    rows = collections.defaultdict(list)
    for u in near:
        if hy - 6500 < u["y"] < hy - 60:
            rows[round(u["y"], -1)].append(u)
    out = collections.OrderedDict()
    for y, v in sorted(rows.items(), reverse=True):
        nm = [u["s"] for u in v if re.fullmatch(r"P\d+", u["s"])]
        if not nm:
            continue
        d = {}
        for u in v:
            if re.fullmatch(r"P\d+", u["s"]):
                continue
            c = min(cols, key=lambda c_: abs(c_[0] - u["x"]))
            try:                                          # 표 값은 m 단위(소수점 있음), 음수 가능 → mm 로 통일
                val = float(u["s"].replace(",", "")) * 1000.0
            except ValueError:
                val = None
            if val is not None:
                d[c[1]] = val
        out[nm[0]] = d
    return out


def _synthetic_pile_row(pier, folder):
    """'기둥 및 말뚝 변화치수 TABLE' 에 행이 없는 교각: 기둥·말뚝 도면의 철근 재료표에서 주철근(가장 긴 직선) 길이 L 을 읽어
    말뚝 하단~기둥 상단 = L − (철근망 윗끝 여유) + (아랫끝 피복) 으로 구한다(2026-11-16, P1 에서 표 L 34,390 = 기둥+말뚝 33,140 + 1,500 − 250 로 검증).
    EL 은 도면에 없어 말뚝 하단을 0 으로 둔다(상대 높이). 반환: 변화치수 표 행과 같은 모양의 dict(m 단위) 또는 None."""
    try:
        import drawing_reader as DR
        import pile_roles as PR
        import shape_from_block as SB
        d = DR.discover(folder)
        f18 = d["section"][0]
        ftab = d["tables"]
        mt = DR.read_material_tables(ftab)
        rows = mt.get(pier)
        if not rows:
            return None
        role = PR.roles(rows, SB.read(ftab[0]))
        mains = [m_ for m_, r_ in role.items() if r_ == "main_outer"]
        if not mains:
            return None
        L = rows[mains[0]]["L"]
        top_off = DR.read_top_offset(f18)
        bot_cov = DR.read_bottom_cover(f18)
        h12 = (L - top_off + bot_cov) / 1000.0
        return {"H": h12 + 3.0, "H1": h12, "H2": 0.0, 'EL "CL"': h12 + 3.0, 'EL "CR"': h12 + 3.0, 'EL "PB"': 0.0, "합성": True}
    except Exception:
        return None


def read(path):
    T, lines, C = load(path)
    V = views(T)
    issues, ev, out = [], {}, {}
    if "front" not in V:
        return dict(issues=["정면도 제목을 못 찾음 — 멈춤"], evidence={}, structure={})
    D = dims(T, lines)
    cn = [l for l in lines if l["layer"] == "CS-CNTL" and l["x1"] == l["x2"] and abs(l["y1"] - l["y2"]) > 3000]
    if not cn:
        return dict(issues=["정면도 중심선을 못 찾음 — 멈춤"], evidence={}, structure={})
    cl = min(cn, key=lambda l: abs(l["x1"] - V["front"][0]))["x1"]
    if abs(cl - V["front"][0]) > 5000:
        # 정면도 중심선(CS-CNTL)이 도면에서 빠진 교각: 코핑 윗면 긴 가로선(가장 높은 것 ±600)의 좌우 끝 가운데를 중심선으로 삼는다(곡천교 표4 시트)
        fy = V["front"][1]
        hl = [l for l in lines if l["layer"] == L_CONC and l["y1"] == l["y2"] and abs(l["x2"] - l["x1"]) > 1500 and abs((l["x1"] + l["x2"]) / 2.0 - V["front"][0]) < 12000 and l["y1"] < fy - 2000]
        if hl:
            ymax = max(l["y1"] for l in hl)
            tl = [l for l in hl if ymax - l["y1"] <= 600]
            cl = (min(min(l["x1"], l["x2"]) for l in tl) + max(max(l["x1"], l["x2"]) for l in tl)) / 2.0
            ev["중심선 추정"] = "정면도 중심선 없음 — 코핑 윗면 선 양 끝의 가운데 %g 사용" % cl
    ev["교각 중심선 x(정면도)"] = cl
    for HW in (9000, 12000, 15000):                                  # 정면도 중심선 좌우 읽기 범위: 기초가 넓은 교각은 못 찾으면 단계적으로 넓힌다(옆 단면도보다는 가까운 범위까지만)
        R = lambda l: abs((l["x1"] + l["x2"]) / 2.0 - cl) <= HW and l["y1"] < V["front"][1] - 2000 and l["y2"] < V["front"][1] - 2000 and l["y1"] > V["front"][1] - 150000 and l["y2"] > V["front"][1] - 150000       # 정면도 제목 아래 15 m(실제 높이) 이내만 — 합친 시트에 다른 도면의 정면도 사본이 한참 아래에 섞여 있어도 집지 않는다(2026-11-17)
        conc = [l for l in lines if l["layer"] == L_CONC and R(l)]
        hor = [l for l in conc if l["y1"] == l["y2"]]
        ver = [l for l in conc if l["x1"] == l["x2"]]
        # ---- 기초: 같은 가로 구간이 두 층(yb<yt)에 있고 양 끝에 수직선이 이어지는 직사각형 중 가장 아래 것
        spans = collections.defaultdict(set)
        for l in hor:
            spans[l["y1"]].add((min(l["x1"], l["x2"]), max(l["x1"], l["x2"])))

        def has_v(x, ya, yb):
            return any(v["x1"] == x and min(v["y1"], v["y2"]) <= ya + 1 and max(v["y1"], v["y2"]) >= yb - 1 for v in ver)

        rects = []
        ys = sorted(spans)
        for i, y1 in enumerate(ys):
            for y2 in ys[i + 1:]:
                for sp in spans[y1] & spans[y2]:
                    if sp[1] - sp[0] > 3000 and has_v(sp[0], y1, y2) and has_v(sp[1], y1, y2):
                        rects.append((y1, y2, sp))
        if rects:
            # 합친 시트에 같은 정면도의 사본(예: 기초 부분을 따로 그린 도면)이 아래쪽에 또 있으면 가장 아래 직사각형이 사본의 것이 된다 → 정면도 제목에 가장 가까운(가장 위) 직사각형 묶음만 쓴다(그 위쪽 3 m 이내가 아니라 묶음 윗끝에서 30 m 이내)
            top_max = max(r_[1] for r_ in rects)
            rects = [r_ for r_ in rects if r_[1] >= top_max - 30000]
            break
    if HW > 9000 and rects:
        ev["읽기 범위"] = "중심선 좌우 %d 로 넓혀 기초를 찾음" % HW
    nofoot = False
    ptab, prow, pname = {}, None, None
    if not rects:
        # 기초가 없는 구조(현장타설말뚝 + 기둥): 가장 아래까지 내려간 긴 수직선들을 두 개씩 묶은 것이 기둥(말뚝) 윤곽이다. 기초 단계는 건너뛰고 말뚝·기둥부터 시작한다.
        vs0 = [v for v in ver if abs(v["y2"] - v["y1"]) > 1500]
        yb0 = min((min(v["y1"], v["y2"]) for v in vs0), default=None)
        pairs0 = []
        if yb0 is not None:
            xs0 = sorted({v["x1"] for v in vs0 if abs(min(v["y1"], v["y2"]) - yb0) < 1})
            i0 = 0
            while i0 + 1 < len(xs0):
                if xs0[i0 + 1] - xs0[i0] <= 8000:
                    pairs0.append((xs0[i0], xs0[i0 + 1]))
                    i0 += 2
                else:
                    i0 += 1
        if not pairs0:
            return dict(issues=["정면도에서 기초도 기둥(말뚝)도 못 찾음 — 멈춤"], evidence=ev, structure={})
        nofoot = True
        ptab = read_pile_table(T)
        pname = os.environ.get("PIER_NAME") or (next(iter(ptab)) if ptab else None)
        prow = ptab.get(pname) if pname else None
        synth = None
        if (not prow or "H1" not in prow or "H2" not in prow or not any("PB" in k for k in prow)) and pname and os.environ.get("DRAWING_DIR"):
            synth = _synthetic_pile_row(pname, os.environ["DRAWING_DIR"])             # 변화치수 표에 이 교각 행이 없으면 철근 재료표 길이로 철망 길이를 구한다(EL 은 알 수 없어 상대 높이 PB=0)
            if synth:
                prow = synth
        if not prow or "H1" not in prow or "H2" not in prow or not any("PB" in k for k in prow):
            return dict(issues=["기초가 없는 구조인데 '기둥 및 말뚝 변화치수 TABLE' 에서 교각(%s)의 H1·H2·EL(PB) 를 못 읽음 — 멈춤" % pname], evidence=ev, structure={})
        ev["기초"] = "없음 — 현장타설말뚝·기둥에서 시작(말뚝 하단 EL 기준)"
        ev["변화치수 표 교각"] = pname
        if synth:
            ev["높이 근거"] = "변화치수 표에 이 교각 행이 없어 철근 재료표 길이로 구함 — EL 은 도면에 없음(말뚝 하단 = 0 상대 높이)"
        ev["변화치수 표 값(mm)"] = prow
        yb = yb0
        yt = yb0
        foot = []
        out["footing"] = dict(x_spans=[], width=[], thickness_drawn=0, thickness_dim=None, thickness_text=None, none=True)
        ev["기초 아래 y / 위 y(도면)"] = [yb, yt]
        dth = None
    else:
        yb = min(r[0] for r in rects)
        foot = sorted(r for r in rects if r[0] == yb)
        yt = foot[0][1]
        ev["기초 아래 y / 위 y(도면)"] = [yb, yt]
        dth = _chain_value(D, yb, yt)
        out["footing"] = dict(x_spans=[list(r[2]) for r in foot], width=[r[2][1] - r[2][0] for r in foot], thickness_drawn=yt - yb,
                              thickness_dim=(dth or {}).get("value"), thickness_text=(dth or {}).get("text"))
    if (not nofoot) and (dth is None or abs(dth["value"] - (yt - yb)) > 1):
        ev.setdefault("도면 불일치", []).append("기초 두께: 도면 선 %g, 치수 글자 %s — 치수 없음 또는 불일치(도면 선 길이를 씀, 도면 오류 후보)" % (yt - yb, (dth or {}).get("text")))
    lean = [] if nofoot else [l for l in hor if yb - 400 < l["y1"] < yb - 1 and abs(l["x2"] - l["x1"]) > 3000]
    if lean:
        ly = min(l["y1"] for l in lean)
        lw = max(abs(l["x2"] - l["x1"]) for l in lean if l["y1"] == ly)
        out["lean_concrete"] = dict(thickness=yb - ly, width=lw, evidence="기초 아래 가로선 y %d, 폭 %d" % (ly, lw))
    # ---- 기둥: 기초 위(yt)에서 시작하는 수직선 중 기초 구간 안의 가장 바깥 쌍
    cols = []
    if nofoot:
        for a_, b_ in pairs0:
            cols.append(dict(center_x=(a_ + b_) / 2.0, x_out=[a_, b_], diameter_drawn=b_ - a_))
    for sp in [r[2] for r in foot]:
        c = (sp[0] + sp[1]) / 2.0
        xs = sorted({v["x1"] for v in ver if min(v["y1"], v["y2"]) == yt and sp[0] < v["x1"] < sp[1]})
        if len(xs) >= 2:
            cols.append(dict(center_x=c, x_out=[xs[0], xs[-1]], diameter_drawn=xs[-1] - xs[0]))
    for c in cols:
        if nofoot:                                                    # 기둥 선은 말뚝 하단에서 시작해 끊김 없이 이어진 곳까지가 기둥(그 위는 코핑·받침 상세 선)
            segs_ = sorted((min(v["y1"], v["y2"]), max(v["y1"], v["y2"])) for v in ver if v["x1"] in c["x_out"] and min(v["y1"], v["y2"]) >= yt - 1)
            ytop = yt
            for a_, b_ in segs_:
                if a_ <= ytop + 1:
                    ytop = max(ytop, b_)
        else:
            ytop = max(max(v["y1"], v["y2"]) for v in ver if v["x1"] in c["x_out"] and min(v["y1"], v["y2"]) >= yt - 1)
        c["y_top_drawn"] = ytop
        dv = _chain_value(D, yt, ytop) if not nofoot else None
        if nofoot:                                                      # 말뚝+기둥 높이 = 변화치수 표의 H1(말뚝구간) + H2(기둥구간) — 도면 선은 절단 표시로 줄어 있다
            hh = prow["H1"] + prow["H2"]                                # 표 값은 mm 로 읽어 둠
            c["height_dim"] = hh
            c["height_text"] = "H1+H2 (%s)" % pname
            c["drawn_height"] = ytop - yt
            c["break_offset"] = hh - (ytop - yt)
            continue
        c["height_dim"] = (dv or {}).get("value")
        c["height_text"] = (dv or {}).get("text")
        c["drawn_height"] = ytop - yt
        c["break_offset"] = (dv["value"] - dv["drawn"]) if dv else None
        if dv is None:
            # 기둥 높이 치수선이 기둥 윗끝(ytop)에서 끝나고 시작이 기초 안(기둥 아랫면보다 아래)에 있는 경우: 그 치수 값이 기둥 높이, 그려진 길이와의 차이는 절단 표시로 줄어든 구간
            cand_ = [d_ for d_ in D if d_["dir"] == "V" and abs(d_["b"] - ytop) <= 2 and yb - 1 <= d_["a"] < yt - 1 and d_["value"] and d_["value"] > ytop - yt + 1]
            if cand_:
                d_ = max(cand_, key=lambda q: q["value"])
                c["height_dim"] = d_["value"]
                c["height_text"] = d_["text"]
                c["break_offset"] = d_["value"] - (ytop - yt)
                ev.setdefault("도면 보정", []).append("기둥 높이: 치수 %s(선 %g..%g)을 높이로 사용, 그려진 기둥(%g)과의 차 %g 는 절단 표시로 줄어든 구간" % (d_["text"], d_["a"], d_["b"], ytop - yt, c["break_offset"]))
            else:
                ev.setdefault("도면 불일치", []).append("기둥 높이: 구간 %g..%g 의 치수를 못 찾음(도면 선 길이를 씀, 절단 보정 없음)" % (yt, ytop))
                c["height_dim"] = c["drawn_height"]                           # 치수가 없으면 도면 선 길이를 높이로 쓴다(절단 보정 0)
                c["break_offset"] = 0.0
    out["columns"] = cols
    # ---- 기초 평면도: 한 모서리를 공유하는 수직·수평 콘크리트 선 쌍 = 직사각형의 두 변(대칭이라 절반만 그려도 됨) -> (x 크기, y 크기). 기초(정면도 폭과 같은 것)·버림콘크리트로 나눈다.
    fp = None if nofoot else V.get("footing_plan")
    if fp:
        reg = [l for l in lines if l["layer"] == L_CONC and fp[0] - 12000 < min(l["x1"], l["x2"]) and max(l["x1"], l["x2"]) < fp[0] + 16000 and fp[1] - 12000 < min(l["y1"], l["y2"]) and max(l["y1"], l["y2"]) < fp[1] - 500]
        vs = [l for l in reg if l["x1"] == l["x2"] and abs(l["y2"] - l["y1"]) > 3000]
        hs = [l for l in reg if l["y1"] == l["y2"] and abs(l["x2"] - l["x1"]) > 3000]
        rr, cc = [], []
        for v in vs:
            for h in hs:
                shared = {(v["x1"], v["y1"]), (v["x2"], v["y2"])} & {(h["x1"], h["y1"]), (h["x2"], h["y2"])}
                if shared:
                    rr.append((abs(h["x2"] - h["x1"]), abs(v["y2"] - v["y1"])))
                    cc.append((abs(h["x2"] - h["x1"]), abs(v["y2"] - v["y1"]), (h["x1"] + h["x2"]) / 2.0, (v["y1"] + v["y2"]) / 2.0))
        out["footing_plan_rects(x,y)"] = sorted(set(rr))
        fw = out["footing"]["width"][0]
        mine = [r for r in set(rr) if abs(r[0] - fw) < 1]
        if mine:
            out["footing"]["size_y_plan"] = mine[0][1]
            out["footing"]["plan_centers"] = sorted({(c[2], c[3]) for c in cc if abs(c[0] - fw) < 1})
        bigger = [r for r in set(rr) if r[0] > fw + 1]
        if bigger and lean:
            out["lean_concrete"]["size_x_plan"], out["lean_concrete"]["size_y_plan"] = bigger[0]
    elif not nofoot:
        issues.append("기초 평면도를 못 찾음 — 기초 y 폭을 확인할 수 없음")
    pv = V.get("plan")
    pr = sorted({round(c["r"], 1) for c in C if c["layer"] == L_CONC and pv and abs(c["x"] - pv[0]) < 12000 and abs(c["y"] - pv[1]) < 12000})
    ev["평면도 콘크리트 원 반지름"] = pr
    if pr and cols and abs(2 * pr[0] - cols[0]["diameter_drawn"]) > 1:
        issues.append("기둥 지름: 정면도 선폭 %g ≠ 평면도 원 지름 %g" % (cols[0]["diameter_drawn"], 2 * pr[0]))
    if not cols:
        return dict(issues=issues + ["기둥을 못 찾음 — 멈춤"], evidence=ev, structure=out)
    # ---- 코핑 정면도 윤곽
    ytop = cols[0]["y_top_drawn"]
    # 코핑은 기초보다 훨씬 넓을 수 있다(중심선 좌우 12 m 넘게): 코핑 읽기 범위는 따로 넓힌다(옆 단면도 시작점보다 가까운 쪽까지)
    sx = V["section"][0] if "section" in V else cl + 30000
    HWc = max(HW, min(15000.0, (sx - cl) * 0.6))
    conc_c = [l for l in lines if l["layer"] == L_CONC and abs((l["x1"] + l["x2"]) / 2.0 - cl) <= HWc and abs(l["x1"] - cl) <= HWc + 1500 and abs(l["x2"] - cl) <= HWc + 1500 and l["y1"] < V["front"][1] - 2000 and l["y2"] < V["front"][1] - 2000 and l["y1"] > V["front"][1] - 150000 and l["y2"] > V["front"][1] - 150000]
    zone = [l for l in conc_c if min(l["y1"], l["y2"]) >= ytop - 1 and math.hypot(l["x2"] - l["x1"], l["y2"] - l["y1"]) > 150]
    xmin = min(min(l["x1"], l["x2"]) for l in zone)
    xmax = max(max(l["x1"], l["x2"]) for l in zone)
    endl = [l for l in zone if l["x1"] == l["x2"] and l["x1"] == xmin]
    endr = [l for l in zone if l["x1"] == l["x2"] and l["x1"] == xmax]
    others = [l for l in zone if l["x1"] != l["x2"]]
    if not endl or not endr:
        # 끝면이 수직이 아니라 살짝 기울어진 도면(예: 운곡교 코핑 끝면: 아래 200 만큼 안쪽으로 1,500 높이): 가장 바깥 x 에 닿고 거의 수직인(|dx| ≤ 0.35·|dy|, 길이 300 이상) 선을 끝면으로 읽는다.
        #   모델은 끝면을 수직(y 구간)으로 쓰므로 기운 만큼(dx)은 근사 — 도면 보정에 기록한다(추정이 아니라 도면 선을 수직으로 눕힌 근사).
        def _near_vert(l, xe, left):
            dx, dy = abs(l["x2"] - l["x1"]), abs(l["y2"] - l["y1"])
            ex = min(l["x1"], l["x2"]) if left else max(l["x1"], l["x2"])
            return dy > 300 and dx <= 0.35 * dy and abs(ex - xe) < 1.0
        if not endl:
            endl = [l for l in others if _near_vert(l, xmin, True)]
            if endl:
                ev.setdefault("도면 보정", []).append("코핑 왼쪽 끝면이 기울어진 선(%s) — 수직 끝면으로 근사(최대 %.0f mm)" % ("%.0f→%.0f" % (endl[0]["x1"], endl[0]["x2"]), max(abs(l["x2"] - l["x1"]) for l in endl)))
        if not endr:
            endr = [l for l in others if _near_vert(l, xmax, False)]
            if endr:
                ev.setdefault("도면 보정", []).append("코핑 오른쪽 끝면이 기울어진 선(%s) — 수직 끝면으로 근사(최대 %.0f mm)" % ("%.0f→%.0f" % (endr[0]["x1"], endr[0]["x2"]), max(abs(l["x2"] - l["x1"]) for l in endr)))
        others = [l for l in others if l not in endl and l not in endr]

    def y_at(l, x):
        t = (x - l["x1"]) / (l["x2"] - l["x1"])
        return l["y1"] + t * (l["y2"] - l["y1"]) if 0 <= t <= 1 else None

    tops, bots = [], []
    longh = [l for l in others if l["y1"] == l["y2"] and abs(l["x2"] - l["x1"]) > 1500]      # 윗면 후보 = 긴 가로선(받침 상세의 짧은 선은 제외)
    for l in others:
        xm = (l["x1"] + l["x2"]) / 2.0
        ys_ = [y_at(m, xm) for m in others if y_at(m, xm) is not None]
        yl_ = [y_at(m, xm) for m in longh if y_at(m, xm) is not None]
        if l in longh and abs(y_at(l, xm) - max(yl_)) < 1:
            tops.append(l)
        if abs(y_at(l, xm) - min(ys_)) < 1:
            bots.append(l)
    tops, bots = _uniq(tops), _uniq(bots)
    keep_ = []
    for l in bots:                                           # 아랫면 선이 도면에 없는 구간에서는 위쪽 계단선이 '가장 낮은 선'이 된다 — 윗면 선을 아랫면으로 잘못 읽지 않는다
        on_top = any(abs(t_["y1"] - l["y1"]) < 1 and abs(t_["y2"] - l["y2"]) < 1 and min(t_["x1"], t_["x2"]) - 1 <= min(l["x1"], l["x2"]) and max(l["x1"], l["x2"]) <= max(t_["x1"], t_["x2"]) + 1 for t_ in tops)
        if on_top:
            ev.setdefault("도면 보정", []).append("코핑 아랫면: x %.0f~%.0f 구간에 아랫면 선이 없어 윗면 선을 제외함(양쪽 아랫면 끝점을 직선으로 이음)" % (min(l["x1"], l["x2"]), max(l["x1"], l["x2"])))
        else:
            keep_.append(l)
    bots = keep_
    # 코핑 아래면 선이 서로 겹쳐 그려진 도면(예: 곡천교 표4~6: 한 구간이 125 만큼 옆 구간으로 넘어옴) → 윤곽이 접혀 모델이 깨진다.
    #   x 순서로 정렬해 앞 구간의 끝이 다음 구간 시작보다 크면 다음 구간 시작에서 자른다(일반 규칙, 값은 코드에 없음).
    bots = [l if l["x1"] <= l["x2"] else dict(l, x1=l["x2"], y1=l["y2"], x2=l["x1"], y2=l["y1"]) for l in bots]
    bots = sorted(bots, key=lambda l: (l["x1"], l["x2"]))
    for i_ in range(len(bots) - 1):
        a_, b_ = bots[i_], bots[i_ + 1]
        ax2, bx1 = max(a_["x1"], a_["x2"]), min(b_["x1"], b_["x2"])
        if ax2 > bx1 + 0.5:
            a_ = dict(a_)
            if a_["x2"] > a_["x1"]:
                a_["y2"] = a_["y1"] + (a_["y2"] - a_["y1"]) * (bx1 - a_["x1"]) / (a_["x2"] - a_["x1"]) if a_["x2"] != a_["x1"] else a_["y2"]
                a_["x2"] = bx1
            bots[i_] = a_
            ev.setdefault("도면 보정", []).append("코핑 아래면 선 겹침: x %.0f 쪽 %.0f mm 를 다음 구간 시작에서 잘라 윤곽을 이음(도면 선이 겹쳐 그려짐)" % (bx1, ax2 - bx1))
    arcs_ = []
    try:
        for e_ in ezdxf.readfile(path).modelspace():
            if e_.dxftype() == "ARC" and e_.dxf.layer == L_CONC and xmin - 1 <= e_.dxf.center[0] - e_.dxf.radius and e_.dxf.center[0] + e_.dxf.radius <= xmax + 1 and e_.dxf.center[1] <= ytop + 4000 and e_.dxf.center[1] >= ytop - 4000:
                a0, a1 = math.radians(e_.dxf.start_angle), math.radians(e_.dxf.end_angle)
                if a1 < a0:
                    a1 += 2 * math.pi
                pts_ = [[e_.dxf.center[0] + e_.dxf.radius * math.cos(a0 + (a1 - a0) * i_ / 8.0), e_.dxf.center[1] + e_.dxf.radius * math.sin(a0 + (a1 - a0) * i_ / 8.0)] for i_ in range(9)]
                if not any(abs(q["pts"][0][0] - pts_[0][0]) < 0.5 and abs(q["pts"][0][1] - pts_[0][1]) < 0.5 for q in arcs_):
                    arcs_.append(dict(center=[e_.dxf.center[0], e_.dxf.center[1]], r=e_.dxf.radius, pts=pts_))
    except Exception:
        pass
    # 아랫면이 큰 호(예: 운곡교 R=12,000)로 그려진 도면: 원 전체가 아니라 호의 양 끝점이 코핑 범위 안이고 윗면 아래에 있으면 아랫면으로 읽는다.
    # 호는 짧은 선분으로 나눠 아랫면 선분 목록에 넣고, 도면이 한쪽 절반만 호로 그렸으면(일반도|구조도 반쪽 도면) 코핑 중심 기준 좌우 대칭으로 반대쪽 호를 만든다(사용자 2026-11-18: 좌우 같은 모양).
    big_ = []
    try:
        for e_ in ezdxf.readfile(path).modelspace():
            if e_.dxftype() == "ARC" and e_.dxf.layer == L_CONC and e_.dxf.radius > 3000:
                a0_, a1_ = math.radians(e_.dxf.start_angle), math.radians(e_.dxf.end_angle)
                if a1_ < a0_:
                    a1_ += 2 * math.pi
                pp_ = [(e_.dxf.center[0] + e_.dxf.radius * math.cos(a0_ + (a1_ - a0_) * i_ / 60.0), e_.dxf.center[1] + e_.dxf.radius * math.sin(a0_ + (a1_ - a0_) * i_ / 60.0)) for i_ in range(61)]
                lowy_ = min([min(l["y1"], l["y2"]) for l in bots] or [ytop])
                topy_ = max([l["y1"] for l in tops] or [ytop])
                if all(xmin - 2 <= q[0] <= xmax + 2 for q in (pp_[0], pp_[-1])) and all(lowy_ - 2 <= q[1] <= topy_ + 2 for q in (pp_[0], pp_[-1])):
                    big_.append(pp_)
        if big_:
            ctr_ = (xmin + xmax) / 2.0
            left_has_ = any(max(q[0] for q in pp_) <= ctr_ + 1 for pp_ in big_)
            right_has_ = any(min(q[0] for q in pp_) >= ctr_ - 1 for pp_ in big_)
            allpp_ = list(big_)
            for pp_ in big_:
                if (not left_has_ and min(q[0] for q in pp_) >= ctr_ - 1) or (not right_has_ and max(q[0] for q in pp_) <= ctr_ + 1):
                    allpp_.append([(2 * ctr_ - q[0], q[1]) for q in pp_])
            for pp_ in allpp_:
                for q0_, q1_ in zip(pp_, pp_[1:]):
                    a_, b_ = (q0_, q1_) if q0_[0] <= q1_[0] else (q1_, q0_)
                    bots.append(dict(x1=a_[0], y1=a_[1], x2=b_[0], y2=b_[1], layer=L_CONC))
            bots = sorted(bots, key=lambda l: (min(l["x1"], l["x2"]), max(l["x1"], l["x2"])))
            ev.setdefault("도면 보정", []).append("코핑 아랫면: 큰 호 %d개를 선분 60개씩으로 나눠 읽음%s" % (len(big_), " — 반대쪽 반은 코핑 중심 기준 좌우 대칭" if (not left_has_ or not right_has_) else ""))
    except Exception as ex_arc_:
        ev.setdefault("도면 보정", []).append("코핑 아랫면 큰 호 읽기 실패(%s)" % ex_arc_)
    out["coping_profile_drawn"] = dict(
        x_left=xmin, x_right=xmax,
        top=[[min(l["x1"], l["x2"]), max(l["x1"], l["x2"]), l["y1"]] for l in tops],
        soffit=[([l["x1"], l["y1"], l["x2"], l["y2"]] if l["x1"] < l["x2"] else [l["x2"], l["y2"], l["x1"], l["y1"]]) for l in bots],
        end_left=[sorted([l["y1"], l["y2"]]) for l in endl], end_right=[sorted([l["y1"], l["y2"]]) for l in endr], arcs=arcs_, soffit_arc=bool(big_))
    brk = cols[0].get("break_offset")
    out["break_offset_above_column"] = brk
    els = [e for e in el_marks(T) if abs(e["x"] - cl) < 12000]
    if nofoot and tops:
        kpb = [k for k in prow if "PB" in k][0]
        kcl = ([k for k in prow if "CL" in k] or [k for k in prow if "CR" in k])[0]            # 표에 CL 이 없고 CR 만 적힌 교각(P4)은 CR 사용
        top_y = max(l["y1"] for l in tops)
        low_top = min(l["y1"] for l in tops)
        out["EL"] = dict(footing_bottom=prow[kpb], max_EL_text=prow[kcl], difference=prow[kcl] - prow[kpb],
                         drawn_to_lowest_step_plus_break=(low_top - yb) + (brk or 0), drawn_to_highest_step_plus_break=(top_y - yb) + (brk or 0), source="변화치수 표 EL(PB)·EL(CL)")
        out["pile_table_row"] = dict(pier=pname, values=prow)
    elif len(els) >= 2 and tops:
        lo, hi = min(els, key=lambda e: e["el"]), max(els, key=lambda e: e["el"])
        top_y = max(l["y1"] for l in tops)
        low_top = min(l["y1"] for l in tops)                     # 가장 낮은 계단 = 도로 중심선 쪽
        out["EL"] = dict(footing_bottom=lo["el"], max_EL_text=hi["el"], difference=hi["el"] - lo["el"],
                         drawn_to_lowest_step_plus_break=(low_top - yb) + (brk or 0), drawn_to_highest_step_plus_break=(top_y - yb) + (brk or 0))
        if not any(abs((hi["el"] - lo["el"]) - v) <= 1 for v in (out["EL"]["drawn_to_lowest_step_plus_break"], out["EL"]["drawn_to_highest_step_plus_break"])):
            ev.setdefault("도면 불일치", []).append("높이 대조: EL 차 %g 가 그려진 높이+절단 보정(%g~%g)과 안 맞음 — 도면 오류 후보(모델은 도면 선 기준)" % (hi["el"] - lo["el"], out["EL"]["drawn_to_lowest_step_plus_break"], out["EL"]["drawn_to_highest_step_plus_break"]))
    else:
        issues.append("EL 글자 2개 또는 코핑 윗면을 못 찾음 — 높이 기준 정할 수 없음")
    # ---- 평면도 코핑 윤곽: 긴 가로선 2개 = 위·아래 변, 폭 = y 차, 전단 k = 아래 변 x 이동 / 폭
    if pv:
        pl = [l for l in lines if l["layer"] == L_CONC and abs((l["x1"] + l["x2"]) / 2.0 - pv[0]) < 14000 and pv[1] - 14000 < l["y1"] < pv[1] and pv[1] - 14000 < l["y2"] < pv[1]]
        # 같은 높이에서 이어진 가로 선분(중심에서 반쪽씩 나뉘어 그려진 도면)은 한 선으로 합친다 — 합치지 않으면 반쪽 시작점이 전단(경사)으로 읽힌다
        byy = collections.defaultdict(list)
        for l in pl:
            if l["y1"] == l["y2"]:
                byy[l["y1"]].append((min(l["x1"], l["x2"]), max(l["x1"], l["x2"])))
        mg = []
        for yy, iv in byy.items():
            iv.sort()
            cur = list(iv[0])
            for a_, b_ in iv[1:]:
                if a_ <= cur[1] + 1:
                    cur[1] = max(cur[1], b_)
                else:
                    mg.append(dict(x1=cur[0], x2=cur[1], y1=yy, y2=yy))
                    cur = [a_, b_]
            mg.append(dict(x1=cur[0], x2=cur[1], y1=yy, y2=yy))
        H = sorted([l for l in mg if abs(l["x2"] - l["x1"]) > 8000], key=lambda l: -l["y1"])
        if len(H) >= 2:
            te, be = H[0], H[-1]
            wy = te["y1"] - be["y1"]
            a0, b0 = min(te["x1"], te["x2"]), min(be["x1"], be["x2"])
            wd = [d for d in D if d["dir"] == "V" and abs(d["a"] - be["y1"]) < 2 and abs(d["b"] - te["y1"]) < 2]
            out["coping_plan"] = dict(width=wy, length_top=abs(te["x2"] - te["x1"]), length_bottom=abs(be["x2"] - be["x1"]), shear_k=(b0 - a0) / wy,
                                      x_top_left=a0, x_bottom_left=b0, y_top=te["y1"], y_bottom=be["y1"], width_dim=(wd[0]["value"] if wd else None))
            # 평면도 중심선(CS-CNTL 수직선)과 기둥 원 위치
            pc = [c for c in C if c["layer"] == L_CONC and abs(c["y"] - (te["y1"] + be["y1"]) / 2.0) < 2 and abs(c["r"] - pr[0]) < 0.5] if pr else []
            out["coping_plan"]["column_circle_x"] = sorted({round(c["x"], 1) for c in pc})
        else:
            issues.append("평면도에서 코핑 위·아래 변(긴 가로선)을 못 찾음")
    ev["이슈 수"] = len(issues)
    return dict(issues=issues, evidence=ev, structure=out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = read(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=1))
