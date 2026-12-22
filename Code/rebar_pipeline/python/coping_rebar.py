# -*- coding: utf-8 -*-
"""코핑 철근 C1~C28·S1~S4 — 도면에서 읽어 중심선 .3dm 에 추가한다(2026-11-11, 곡천교). 값은 도면(EG-BIM 저장 dxf)·재료표·구조읽기.json 에서만 가져온다.
계열별로 읽는 근거(못 읽는 부분은 규칙으로 두고 점검 파일에 '추정'으로 기록 — 오류는 완성 뒤 대조하며 잡는다)
  1) 긴 종방향 철근(C1~C12, 위·아래 단): 단면도(coping_sections.py)의 단별 점 위치(폭 방향) + 마크 지시 → 폭 방향 위치. 길이 방향 범위·높이: 정면도 풍선 지시선이 닿는 철근 선.
     형상은 재료표 형식(치수와 L 로 길이식을 역산): 직선, 한쪽 갈고리, 양쪽 다리(IV), 꺾임 4구간(VII, 각도 표의 X1·X2).
  2) 수직전단철근 상자(V 형, C13~C19): 정면도 상단 치수 'n@250' 로 간격·개수, 코핑 깊이(정면도 윤곽)와 상자 높이 B 를 맞춰 구간별 마크 배정(개수가 재료표와 같아야 확정).
  3) 그 밖(고리 C20~C25, 폭 방향 타이 C26, 끝 철근 C27·C28, 교좌면 보강 S1~S4): 단면·정면도 점으로 위치가 한 가지로 정해지지 않는 부분은 도면 치수(폭 3,700, 피복 100)와 형상 규칙으로 두고 점검 파일에 '추정' 표시.
좌표: x = 교각 중심선 기준(정면도 x - 중심선), y = 평면 폭 방향, z = EL(기초 아래 기준 높이 + 도면 높이 + 절단 보정). 코핑은 평면 사교이므로 x' = x - k·y (struct_model.py 와 같은 전단).
사용: python coping_rebar.py <구조읽기.json> <교각 dxf> <입력.3dm> <출력.3dm> <점검 json>"""
import rebar_colors as RC
import collections
import json
import os
import math
import re
import sys
from pathlib import Path

import ezdxf
import rhino3dm as R

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import table_generic as TG  # noqa: E402
import cover_enforce as CE  # noqa: E402
import bearing_table as BT  # noqa: E402
import section_marks as SM_  # noqa: E402
import coping_sections as CS  # noqa: E402
import lap_j as LJ  # noqa: E402

KDS = json.loads((HERE.parent / "data" / "bend_radius_kds.json").read_text(encoding="utf-8"))["by_designation"]


def dia_num(s):
    return float("".join(c for c in s if c.isdigit()))


def Rc_of(d):
    return KDS[str(int(round(d)))]["min_center_R"]


def P3(x, y, z):
    return R.Point3d(x, y, z)


def fillet3(pts, Rc):
    """임의 각 꺾임에 반지름 Rc 호를 넣은 중심선 (curve, 길이). pts: (x,y,z) 목록."""
    P = [P3(*p) for p in pts]
    pc = R.PolyCurve()
    cur = P[0]
    total = 0.0
    for i in range(1, len(P) - 1):
        a, p, b = P[i - 1], P[i], P[i + 1]
        u1 = (p.X - a.X, p.Y - a.Y, p.Z - a.Z); l1 = math.sqrt(sum(c * c for c in u1))
        u2 = (b.X - p.X, b.Y - p.Y, b.Z - p.Z); l2 = math.sqrt(sum(c * c for c in u2))
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        u1 = tuple(c / l1 for c in u1); u2 = tuple(c / l2 for c in u2)
        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(u1, u2))))
        th = math.acos(dot)                                    # 꺾임각(편향)
        if th < 1e-4:
            continue
        t = Rc * math.tan(th / 2.0)
        t = min(t, l1 * 0.98, l2 * 0.98)
        Rr = t / math.tan(th / 2.0)
        A_ = P3(p.X - u1[0] * t, p.Y - u1[1] * t, p.Z - u1[2] * t)
        B_ = P3(p.X + u2[0] * t, p.Y + u2[1] * t, p.Z + u2[2] * t)
        n = tuple(u2[k] - dot * u1[k] for k in range(3)); ln = math.sqrt(sum(c * c for c in n))
        n = tuple(c / ln for c in n)
        C_ = (A_.X + n[0] * Rr, A_.Y + n[1] * Rr, A_.Z + n[2] * Rr)
        v = ((A_.X - C_[0]) + (B_.X - C_[0]), (A_.Y - C_[1]) + (B_.Y - C_[1]), (A_.Z - C_[2]) + (B_.Z - C_[2])); lv = math.sqrt(sum(c * c for c in v))
        M_ = P3(C_[0] + v[0] / lv * Rr, C_[1] + v[1] / lv * Rr, C_[2] + v[2] / lv * Rr)
        if A_.DistanceTo(cur) > 1e-6:
            pc.Append(R.LineCurve(cur, A_)); total += A_.DistanceTo(cur)
        arc = R.Arc(A_, M_, B_)
        pc.Append(arc.ToNurbsCurve()); total += arc.Length
        cur = B_
    pc.Append(R.LineCurve(cur, P[-1])); total += cur.DistanceTo(P[-1])
    return pc, total


def fillet_closed(pts, Rc):
    """닫힌 다각형(임의 각)의 모든 꼭짓점에 반지름 Rc 호 -> (PolyCurve, 길이)."""
    P = [P3(*p) for p in pts]
    n = len(P)
    segs = []
    for i in range(n):
        a, p, b = P[i - 1], P[i], P[(i + 1) % n]
        u1 = (p.X - a.X, p.Y - a.Y, p.Z - a.Z); l1 = math.sqrt(sum(c * c for c in u1)); u1 = tuple(c / l1 for c in u1)
        u2 = (b.X - p.X, b.Y - p.Y, b.Z - p.Z); l2 = math.sqrt(sum(c * c for c in u2)); u2 = tuple(c / l2 for c in u2)
        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(u1, u2))))
        th = math.acos(dot)
        t = Rc * math.tan(th / 2.0)
        A_ = P3(p.X - u1[0] * t, p.Y - u1[1] * t, p.Z - u1[2] * t)
        B_ = P3(p.X + u2[0] * t, p.Y + u2[1] * t, p.Z + u2[2] * t)
        nn = tuple(u2[k] - dot * u1[k] for k in range(3)); ln = math.sqrt(sum(c * c for c in nn)); nn = tuple(c / ln for c in nn)
        C_ = (A_.X + nn[0] * Rc, A_.Y + nn[1] * Rc, A_.Z + nn[2] * Rc)
        v = ((A_.X - C_[0]) + (B_.X - C_[0]), (A_.Y - C_[1]) + (B_.Y - C_[1]), (A_.Z - C_[2]) + (B_.Z - C_[2])); lv = math.sqrt(sum(c * c for c in v))
        M_ = P3(C_[0] + v[0] / lv * Rc, C_[1] + v[1] / lv * Rc, C_[2] + v[2] / lv * Rc)
        segs.append((A_, M_, B_))
    pc = R.PolyCurve()
    total = 0.0
    for i in range(n):
        A_, M_, B_ = segs[i]
        prevB = segs[i - 1][2]
        pc.Append(R.LineCurve(prevB, A_)); total += prevB.DistanceTo(A_)
        arc = R.Arc(A_, M_, B_)
        pc.Append(arc.ToNurbsCurve()); total += arc.Length
    return pc, total


def plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


HOLD = {}
_hp = __import__('os').environ.get('COPING_HOLD')
if _hp and __import__('os').path.exists(_hp):
    HOLD = {k: v for k, v in json.loads(open(_hp, encoding='utf-8').read()).items() if not k.startswith('_')}



def hook_arc_bar(P_, sg, Rr, theta, tail):
    """형식 IX(재료표 모양 기호: 직선 a + 양 끝 호(반지름 r, 호 길이 b = r·θ, 보통 135°) + 호 끝 직선 꼬리 c). P_ = [(xa,y,z),(xb,y,z)] 직선의 양 끝.
    호는 평면(x–y)에서 코핑 중심 쪽(sg = ±y 방향)으로 감기고, 꼬리는 막대 쪽으로 되돌아온다."""
    (xa, y, z), (xb, _, _) = P_
    pc = R.PolyCurve()
    total = 0.0

    def pt(cx, cy, ex, t):
        # 중심 (cx, cy), 시작 방향 ex(+1 오른쪽 끝, -1 왼쪽 끝): 점(t) = 중심 + r(ex·sin t, -sg·cos t)
        return (cx + ex * Rr * math.sin(t), cy - sg * Rr * math.cos(t))

    ends = []
    for xe, ex in ((xa, -1.0), (xb, 1.0)):
        cx, cy = xe, y + sg * Rr
        mid = pt(cx, cy, ex, theta / 2.0)
        fin = pt(cx, cy, ex, theta)
        hd = (ex * math.cos(theta), sg * math.sin(theta))                 # 호 끝에서의 진행 방향
        tl = (fin[0] + hd[0] * tail, fin[1] + hd[1] * tail)
        ends.append((P3(xe, y, z), P3(mid[0], mid[1], z), P3(fin[0], fin[1], z), P3(tl[0], tl[1], z)))
    (sA, mA, fA, tA), (sB, mB, fB, tB) = ends
    pc.Append(R.LineCurve(tA, fA)); total += tA.DistanceTo(fA)
    arcA = R.Arc(fA, mA, sA); pc.Append(arcA.ToNurbsCurve()); total += arcA.Length
    pc.Append(R.LineCurve(sA, sB)); total += sA.DistanceTo(sB)
    arcB = R.Arc(sB, mB, fB); pc.Append(arcB.ToNurbsCurve()); total += arcB.Length
    pc.Append(R.LineCurve(fB, tB)); total += fB.DistanceTo(tB)
    return pc, total

def build(S, dxf, base3dm, out3dm, chk_json):
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    yb, yt = S["evidence"]["기초 아래 y / 위 y(도면)"]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    ytop_col = st["columns"][0]["y_top_drawn"]
    zmap = lambda yd: el0 + (yd - yb) + (brk if yd >= ytop_col - 0.5 else 0.0)
    cp = st["coping_plan"]
    W = cp["width"]
    k_shear = cp["shear_k"]
    prof = st["coping_profile_drawn"]
    cover = 100.0
    try:
        FB = json.loads(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "coping_fallback_rules.json"), encoding="utf-8").read())
    except Exception:
        FB = {}
    msp = ezdxf.readfile(dxf).modelspace()
    ents = list(msp)
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    issues, assumptions, deviations = [], [], []
    # 형식 번호는 도면 세트마다 뜻이 다르다 → 수직전단철근 박스(바닥 ⊔ + 뚜껑 ㄷ)는 형식 번호가 아니라 재료표 길이와 치수의 관계 L = 2A + 2B + 2C(B 는 범위 표기면 가운데 값)로 알아본다(운곡교 C9~C11, 2026-11-18).
    for m_, r_ in rows.items():
        d_ = r_.get("dims") or []
        if m_.startswith("C") and r_["type"] != "V" and len(d_) >= 3 and r_.get("n", 0) > 20 and r_.get("L_mm") and abs(2 * (d_[0] + d_[1] + d_[2]) - r_["L_mm"]) <= 0.015 * r_["L_mm"]:
            assumptions.append("%s: 재료표 형식 %s 이지만 L %g ≈ 2A+2B+2C(= %g)라 수직전단철근 박스(V)로 처리" % (m_, r_["type"], r_["L_mm"], 2 * (d_[0] + d_[1] + d_[2])))
            r_["type"] = "V"
        elif m_.startswith("C") and r_["type"] not in ("V", "VI") and len(d_) >= 3 and r_.get("L_mm") and abs(2 * d_[0] + 2 * d_[1] + 4 * d_[2] - r_["L_mm"]) <= 0.005 * r_["L_mm"] and 0 < d_[2] < d_[1]:
            # 길이가 닫힌 직사각 고리 2A+2B 에 겹침 C 가 양 끝 두 곳(4C)으로 더해진 관계 → 수평 고리(ㄷ 2조각 + 겹침). 겹침 길이는 재료표 C 를 그대로 쓴다(운곡교 C12·C13, 2026-11-18).
            assumptions.append("%s: 재료표 형식 %s 이지만 L %g ≈ 2A+2B+4C(= %g)라 수평 고리(ㄷ 2조각 + 겹침 C=%g)로 처리" % (m_, r_["type"], r_["L_mm"], 2 * d_[0] + 2 * d_[1] + 4 * d_[2], d_[2]))
            r_["type"] = "VI"
            r_["_ovl"] = d_[2]
    check = dict(issues=issues, assumptions=assumptions, deviations=deviations, built=collections.OrderedDict())
    # ---------------------------------------------------- 단면 읽기
    secs = CS.read(dxf, W)
    # 마크별 폭 방향 위치(y 상대, 단면 중심 기준), 단 높이(단면 y)
    mark_y = {}                                              # 마크 -> (단면 이름, 단 y, [y_rel…])
    for nm, v in secs.items():
        if "rows" not in v:
            continue
        x0, x1, ytop, ybot = v["rect"]
        xc = (x0 + x1) / 2.0
        for r in v["rows"]:
            for mk, idx in r["marks"].items():
                rw_ = rows.get(mk)
                if len(r["dots"]) >= 20 or (rw_ and rw_["type"] in ("I", "II", "IV", "VII", "VIII") and rw_["n"] <= 20 and len(idx) == rw_["n"] and len(idx) >= 10):   # 긴 종방향 철근 줄(폭 방향 29점) 또는 점 수가 재료표 본수와 같은 줄(아래 단 14점 등)
                    mark_y.setdefault(mk, []).append((nm, r["y"], [r["dots"][i] - xc for i in idx], ytop, ybot))
    check["section_marks"] = {m: [(a[0], a[1], len(a[2])) for a in v] for m, v in mark_y.items()}
    # ---------------------------------------------------- 정면도 풍선 -> 철근 선
    x_left, x_right = prof["x_left"], prof["x_right"]
    top_y = max(l[2] for l in prof["top"])
    lines = [(e.dxf.layer, e.dxf.start[0], e.dxf.start[1], e.dxf.end[0], e.dxf.end[1]) for e in ents if e.dxftype() == "LINE"]
    leaders = collections.defaultdict(list)
    for l in lines:
        if l[0] == "CS-DIML":
            leaders[(round(l[1]), round(l[2]))].append((l[3], l[4]))
            leaders[(round(l[3]), round(l[4]))].append((l[1], l[2]))
    elev_bars = [l for l in lines if l[0] in ("CS-RBAR-MAJR", "CS-RBAR-EREC") and x_left - 300 <= min(l[1], l[3]) and max(l[1], l[3]) <= x_right + 300 and ytop_col - 2200 <= min(l[2], l[4]) and max(l[2], l[4]) <= top_y + 200]

    def dseg(px, py, l):
        x1, y1, x2, y2 = l[1], l[2], l[3], l[4]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
    ehit = collections.defaultdict(list)                     # 마크 -> 선 목록
    for e in ents:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1") and x_left - 2500 <= e.dxf.insert[0] <= x_right + 2500 and ytop_col - 2500 <= e.dxf.insert[1] <= top_y + 3800:
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            anchors = [(e.dxf.insert[0], e.dxf.insert[1])]
            for v in e.virtual_entities():
                if v.dxftype() == "LINE":
                    anchors += [(v.dxf.start[0], v.dxf.start[1]), (v.dxf.end[0], v.dxf.end[1])]
            for (ax, ay) in anchors:
                for (ex, ey) in leaders.get((round(ax), round(ay)), []):
                    c = min(elev_bars, key=lambda l: dseg(ex, ey, l)) if elev_bars else None
                    if c and dseg(ex, ey, c) < 80:
                        ehit[a["RB_NO"]].append(c)
    check["elevation_hits"] = {m: [[round(v) for v in l[1:]] for l in ls[:3]] for m, ls in ehit.items()}
    m3 = R.File3dm.Read(str(base3dm))
    root = next(l for l in m3.Layers if str(l.ParentLayerId) == "00000000-0000-0000-0000-000000000000")

    def layer(path):
        parent = root
        idx = None
        for nm in path:
            ex = next((l for l in m3.Layers if l.Name == nm and l.ParentLayerId == parent.Id), None)
            if ex is None:
                ex = R.Layer(); ex.Name = nm; ex.ParentLayerId = parent.Id; ex.Color = (60, 60, 60, 255)
                i = m3.Layers.Add(ex); ex = m3.Layers[i]
            parent = ex
            idx = ex.Index
        return idx
    cl_layer = layer(["철근", "중심선"])
    cover_fn = CE.make_cover_fn(S, zmap)

    main_segs = []

    def add(pts, mk, occ, extra=None, closed=False, countit=True, shear=True, custom=None):
        """pts: (u, y, z) — u = 중심선 기준 x. 전단 x' = u - k·y 적용."""
        row = rows[mk]
        d = dia_num(row["dia"])
        P_ = [((u - k_shear * y) if shear else u, y, z) for (u, y, z) in pts]
        trim_mm = 0.0
        if mk in long_marks and not closed:                          # 주철근: 중심 피복(100)을 끝면·옆면·윗면·아랫면에서 지킨다(도면 선이 끝면까지 그려진 경우 끝을 줄임)
            P0_ = [tuple(q) for q in P_]
            P_, trim_mm = CE.push_inside(P_, cover_fn, cover)
            if len(P0_) == 2 and abs(P0_[0][2] - P0_[1][2]) < 0.5 and max(abs(a_[2] - b_[2]) for a_, b_ in zip(P_, P0_)) > 1.0:
                # 수평 직선이 경사 밑면 근처에서 법선 방향으로 밀려 올라가 사선이 되는 것을 막는다(사용자 2026-11-17: C9·C11 이 대각선으로 배치될 수 없음) —
                # 철근은 수평을 유지하고 축 방향으로만 안쪽으로 옮긴다(길이는 표 값 유지, 반대쪽 끝이 피복을 어기면 그만큼 줄임)
                a_, b_ = P0_
                L_ = math.dist(a_, b_)
                d_ = tuple((b_[i] - a_[i]) / L_ for i in range(3))
                def _need(p0_, dd_):
                    t_ = 0.0
                    while t_ < L_ / 2 and cover_fn(tuple(p0_[i] + dd_[i] * t_ for i in range(3))) < cover - 0.5:
                        t_ += 2.0
                    return t_
                nl_ = _need(a_, d_)
                nr_ = _need(b_, tuple(-v for v in d_))
                skip_ = max(nl_, nr_) > 600.0 or nl_ + nr_ > 0.12 * L_        # 많이 밀어야 하는(철근이 경사 밑면에 깊이 걸치는) 경우는 철근을 자르지 않고 원래 방식(법선 방향 보정)을 쓴다 — 중인천교 회귀(2026-11-18)
                if not skip_:
                    a2_ = tuple(a_[i] + d_[i] * nl_ for i in range(3))
                    b2_ = tuple(b_[i] - d_[i] * nr_ for i in range(3))
                    if nl_ > 0 and nr_ == 0:                               # 통째로 안쪽으로 이동(길이 유지), 반대쪽 끝이 피복을 어기지 않을 때만
                        b3_ = tuple(b_[i] + d_[i] * nl_ for i in range(3))
                        if cover_fn(b3_) >= cover - 0.5:
                            b2_ = b3_
                    elif nr_ > 0 and nl_ == 0:
                        a3_ = tuple(a_[i] - d_[i] * nr_ for i in range(3))
                        if cover_fn(a3_) >= cover - 0.5:
                            a2_ = a3_
                    P_ = [a2_, b2_]
                    trim_mm = max(0.0, L_ - math.dist(a2_, b2_))
                    check.setdefault("axis_shift", {}).setdefault(mk, []).append(dict(left=round(nl_), right=round(nr_), trim=round(trim_mm, 1)))
            main_segs.append((mk, d, [tuple(q) for q in P_]))               # 수직전단철근이 감을 주철근 위치(아래 단계에서 씀)
        if custom is not None:
            crv, ln = custom(P_)
        elif closed:
            crv, ln = fillet_closed(P_, Rc_of(d))
        else:
            crv, ln = fillet3(P_, Rc_of(d))
        att = R.ObjectAttributes()
        att.LayerIndex = cl_layer
        att.Name = "%s-RC-%s-%s" % (root.Name, mk, occ)
        att.SetUserString("id", att.Name)
        for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", occ), ("host", root.Name + "-CP"), ("design_length", "%.3f" % row["L_mm"]), ("member", "코핑")):
            att.SetUserString(a_, str(v_))
        for a_, v_ in (extra or {}).items():
            att.SetUserString(a_, str(v_))
        if trim_mm > 0.5:
            att.SetUserString("cover_trim_mm", "%.1f" % trim_mm)
            check.setdefault("cover_trim", {}).setdefault(mk, []).append(round(trim_mm, 1))
        att.ColorSource = R.ObjectColorSource.ColorFromObject                  # 철근 직경별 색(data/rebar_color_by_dia.json — 사용자 2026-11-17)
        att.ObjectColor = tuple(RC.rgb_for_dia(row["dia"])) + (255,)
        m3.Objects.Add(crv, att)
        b = check["built"].setdefault(mk, dict(count=0, table_n=row["n"], table_L=row["L_mm"], model_L=[], _pend=0.0))
        if countit:
            b["count"] += 1
            if len(b["model_L"]) < 2:
                b["model_L"].append(round(ln + b.get("_pend", 0.0), 1))
            b["_sum"] = b.get("_sum", 0.0) + ln + b.get("_pend", 0.0)
            b["_pend"] = 0.0
        else:
            b["_pend"] = b.get("_pend", 0.0) + ln
            if b["model_L"]:
                pass
        return ln

    def top_z(u):
        """코핑 윗면 높이(z): 윗면 계단에서 u(중심선 기준 x)에 해당하는 y -> z."""
        xd = u + cl
        for a, b, yy in prof["top"]:
            if a - 1 <= xd <= b + 1:
                return zmap(yy)
        return zmap(prof["top"][-1][2])

    def soffit_z(u):
        xd = u + cl
        for x1, y1, x2, y2 in prof["soffit"]:
            if x1 - 1 <= xd <= x2 + 1:
                t = 0 if x2 == x1 else (xd - x1) / (x2 - x1)
                return zmap(y1 + t * (y2 - y1))
        return zmap(prof["soffit"][0][1])

    def top_y_at(u):
        xd = u + cl
        for a, b, yy in prof["top"]:
            if a - 1 <= xd <= b + 1:
                return yy
        return prof["top"][-1][2]

    def sof_y_at(u):
        xd = u + cl
        for x1, y1, x2, y2 in prof["soffit"]:
            if x1 - 1 <= xd <= x2 + 1:
                return y1 + (0 if x2 == x1 else (xd - x1) / (x2 - x1)) * (y2 - y1)
        return prof["soffit"][0][1]
    try:
        secv = SM_.read(dxf, lambda u: top_y_at(u) - sof_y_at(u), sof_y_at)
    except Exception as ex_:
        secv = ({}, {})
        issues.append("코핑 단면도 지시선 읽기 실패(%s)" % ex_)
    L_end = (x_right - x_left) / 2.0                         # 반 길이(정면도 끝 ~ 중심선)
    fsh = 1.0                                                  # 수직전단철근 상자: 단면도에서 읽은 실제 폭 방향 범위(사교 평면 안에서 √(1+k²) 만큼 긴 변이 됨)
    fsk = math.sqrt(1.0 + k_shear * k_shear)                   # 수평 루프: 표 B(예: 3,648)는 사교 방향으로 잰 값 = 폭 방향 범위 × √(1+k²) → 피복 100 유지(사용자 D9)
    # ---------------------------------------------------- 1) 종방향 철근
    long_marks = sorted([m for m in rows if m.startswith("C") and rows[m]["type"] in ("I", "II", "IV", "VII", "VIII") and rows[m]["n"] <= 20], key=lambda s_: int(re.sub(r"\D", "", s_)))
    # 폭 방향 격자(29점): 단면의 29점 줄 중 하나
    grid = None
    for nm, v in secs.items():
        if "rows" not in v:
            continue
        x0, x1, _, _ = v["rect"]
        for r_ in v["rows"]:
            if len(r_["dots"]) >= 20:
                grid = [x - (x0 + x1) / 2.0 for x in r_["dots"]]
                break
        if grid:
            break
    if grid is None:
        issues.append("폭 방향 점 격자(29점 줄)를 단면에서 못 찾음")
        grid = []
    # 짝: 같은 형식·치수·직경이고 본수가 1 차이(15/14) -> 번호 낮은 쪽이 격자의 짝수 번째(0,2,…), 높은 쪽이 홀수 번째
    pairs = {}
    num_ = lambda t: int(re.sub(r"\D", "", t))
    for m in long_marks:
        cands = [m2 for m2 in long_marks if num_(m2) > num_(m) and rows[m]["type"] == rows[m2]["type"] and rows[m]["dims"] == rows[m2]["dims"] and rows[m]["dia"] == rows[m2]["dia"] and rows[m]["n"] == rows[m2]["n"] + 1 and m2 not in pairs.values()]
        if cands and not any(b == m for b in pairs.values()):
            pairs[m] = min(cands, key=num_)
    pos = {}
    for m, m2 in pairs.items():
        pos[m] = [grid[i] for i in range(0, len(grid), 2)]
        pos[m2] = [grid[i] for i in range(1, len(grid), 2)]
        if len(pos[m]) != rows[m]["n"] or len(pos[m2]) != rows[m2]["n"]:
            issues.append("%s/%s: 격자 점 수(%d/%d)가 재료표 본수(%d/%d)와 다름" % (m, m2, len(pos[m]), len(pos[m2]), rows[m]["n"], rows[m2]["n"]))
    for m, v in mark_y.items():                               # 단면에서 직접 읽은 위치가 있으면 우선(점 개수가 재료표 본수와 같은 줄만 — 한 풍선이 29점 줄 전체를 가리키는 시트는 짝 격자를 씀)
        if (m in pos or m in long_marks) and v:                # 15/14 짝이 아니어도(같은 줄에 두 마크가 번갈아 놓이는 단면, 본수 10/10 등) 단면 줄에서 읽은 위치를 쓴다
            ok_ = [e_ for e_ in v if len(e_[2]) == rows[m]["n"]]
            if ok_:
                if m not in pos:
                    assumptions.append("%s: 단면 %s 의 점 줄(y %.0f)에서 같은 줄 마크와 번갈아 놓인 위치를 읽음(본수 %d)" % (m, ok_[0][0], ok_[0][1], rows[m]["n"]))
                pos[m] = ok_[0][2]
    # 단면 줄에 풍선이 없는 마크(같은 모양이 중심선 반대쪽 끝에 놓인 짝, 예: 조립도 ①②CYCLE 의 C3·C5·C7·C10): 점 줄의 점 수가 한 줄에 한 마크 분량뿐이므로(27점 = 14+13) 같은 폭 위치를 같이 쓴다.
    # 어느 줄(짝)인지는 같은 조립도에서 두 풍선 지시선이 닿는 철근 선의 높이가 같은 것으로 정한다. 정하지 못하면 만들지 않는다.
    hbars = [l for l in lines if l[0] in ("CS-RBAR-MAJR", "CS-RBAR-EREC") and abs(l[2] - l[4]) < 1 and abs(l[1] - l[3]) > 1500]

    def leader_target_ys(mk_):
        ys_ = []
        for e in ents:
            if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1") and e.attribs and {x.dxf.tag: x.dxf.text for x in e.attribs}.get("RB_NO") == mk_:
                anc = []
                for v in e.virtual_entities():
                    if v.dxftype() == "LINE":
                        anc += [(v.dxf.start.x, v.dxf.start.y), (v.dxf.end.x, v.dxf.end.y)]
                for (ax, ay) in anc:
                    for (ex, ey) in leaders.get((round(ax), round(ay)), []):
                        c = min(hbars, key=lambda l: dseg(ex, ey, l)) if hbars else None
                        ys_.append((e.dxf.insert.x, c[2] if (c and dseg(ex, ey, c) < 80) else ey))   # 가리키는 철근 선이 선분이 아니면(폴리선) 지시선 끝의 높이
        return ys_
    def leader_end_xs(mk_):
        """풍선 지시선 끝점의 x(정면도 범위 안만) — 정면도에서 철근 선을 못 집을 때(폴리선) 왼쪽/오른쪽 끝 판정용."""
        xs_ = []
        for e in ents:
            if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1") and e.attribs and {x.dxf.tag: x.dxf.text for x in e.attribs}.get("RB_NO") == mk_:
                for v in e.virtual_entities():
                    if v.dxftype() == "LINE":
                        for (ax, ay) in ((v.dxf.start.x, v.dxf.start.y), (v.dxf.end.x, v.dxf.end.y)):
                            for (ex, ey) in leaders.get((round(ax), round(ay)), []):
                                if x_left - 500 < ex < x_right + 500:
                                    xs_.append(ex)
        return xs_
    twin_of = {}
    lm_ = [m for m in long_marks if rows[m]["type"] in ("I", "II", "IV", "VII", "VIII")]
    # 소거법: 폭 위치가 아직 없는 마크들이 형식·A 길이·본수가 같고, 풍선이 가리키지 않는 단면 점 줄 중 점 수가 이 마크들의 본수 합과 같은 줄이 하나뿐이면 그 줄을 번호 순으로 번갈아 나눈다
    #   (다른 짝들이 이미 풍선으로 정해진 뒤 남은 줄 = 남은 마크 몫, 운곡교 C3·C6 — 2026-11-18). 가정으로 기록.
    un_all_ = sorted([m for m in lm_ if m not in pos], key=lambda s_: int(re.sub(r"\D", "", s_)))
    grp_ = collections.defaultdict(list)
    for m_ in un_all_:
        grp_[(rows[m_]["type"], (rows[m_]["dims"][0] if rows[m_]["dims"] else None), rows[m_]["n"])].append(m_)
    for _key, un_ in grp_.items():
        if len(un_) < 2:
            continue
        need_ = sum(rows[m]["n"] for m in un_)
        cands_ = []
        for nm_, v_ in secs.items():
            if "rows" not in v_:
                continue
            x0_, x1_, _a, _b = v_["rect"]
            for r_ in v_["rows"]:
                # 풍선 지시선이 남은 마크들에만 닿은 줄(예: C3·C6 풍선이 3개씩) 또는 풍선이 닿지 않은 줄 중 점 수가 본수 합과 같은 줄
                pm_ = set(r_["pointed"])
                if len(r_["dots"]) == need_ and (not pm_ or pm_ <= set(un_) or ((pm_ - set(un_)) <= set(FB.get("elimination_extra_pointed_marks", ["C14"])) and bool(pm_ & set(un_)))):
                    cands_.append((nm_, [x_ - (x0_ + x1_) / 2.0 for x_ in r_["dots"]], r_["y"], _a, _b, 0 if (pm_ & set(un_)) else 1))
        cands_.sort(key=lambda c_: c_[5])                                  # 풍선 지시선이 이 마크들에 닿은 줄을 풍선이 아무 데도 안 닿은 줄보다 먼저
        if cands_:
            k_ = len(un_)
            for i_, m_ in enumerate(un_):
                pos[m_] = cands_[0][1][i_::k_]
                mark_y.setdefault(m_, []).append((cands_[0][0], cands_[0][2], pos[m_], cands_[0][3], cands_[0][4]))      # 단면 높이차로 높이를 정하는 규칙(아래)이 이 줄을 쓰게
            assumptions.append("%s: 단면 %s 의 점 줄(%d점) = 남은 마크 %s 의 본수 합, 풍선 지시선이 이 마크들에 닿음 → 번호 순으로 번갈아 배정(소거법, 확인 대상)" % ("·".join(un_), cands_[0][0], need_, "·".join(un_)))
    for mk in [m for m in lm_ if m not in pos]:
        twins = [m for m in lm_ if m in pos and rows[m]["type"] == rows[mk]["type"] and rows[m]["dims"] == rows[mk]["dims"] and rows[m]["dia"] == rows[mk]["dia"] and rows[m]["n"] == rows[mk]["n"]]
        if not twins:
            continue
        mo = leader_target_ys(mk)
        score = {m: sum(1 for (bx, by) in mo for (tx, ty) in leader_target_ys(m) if abs(tx - bx) < 22000 and abs(ty - by) < 2) for m in twins}
        top_ = max(score.values()) if score else 0
        cand_t = sorted(m for m, v in score.items() if v == top_ and v > 0)       # 풍선이 여러 도면에 있으면 지시선 높이가 가장 많이 일치하는 짝
        if len(cand_t) == 1:
            pos[mk] = pos[cand_t[0]]
            assumptions.append("%s: 단면 줄에 풍선이 없어, 같은 조립도에서 지시선이 같은 높이의 철근 선에 닿는 %s 와 같은 폭 위치를 씀(점 줄의 점 수가 한 마크 분량뿐)" % (mk, cand_t[0]))
            twin_of[mk] = cand_t[0]
    check["long_positions_n"] = {m: len(v) for m, v in pos.items()}
    # 높이: 정면도 선(수평) -> 없으면 같은 형식·치수·본수 마크(거울 짝)의 높이, 같은 단 짝은 단면 단 간격으로
    zrow = {}
    for mk in long_marks:
        hit = [l for l in ehit.get(mk, []) if abs(l[2] - l[4]) < 1]
        if hit:
            zrow[mk] = zmap(hit[0][2])
    for mk in long_marks:
        if mk in zrow:
            continue
        # 같은 짝(15/14)이면 짝의 높이
        mate = next((a for a, b in pairs.items() if b == mk), None) or pairs.get(mk)
        if mate in zrow:
            zrow[mk] = zrow[mate]
            continue
        # 거울 짝: 같은 형식·치수·직경·본수인 다른 마크
        mir = next((m for m in long_marks if m != mk and m in zrow and rows[m]["type"] == rows[mk]["type"] and rows[m]["dims"] == rows[mk]["dims"] and rows[m]["n"] == rows[mk]["n"]), None)
        if mir:
            zrow[mk] = zrow[mir]
            assumptions.append("%s: 정면도 지시선 선이 없어 거울 짝 %s 의 높이를 사용(중심선 대칭 가정)" % (mk, mir))
    # 정면도에서 높이를 못 읽은 마크(예: 곡천교 표1·6 의 C1·C4): 같은 단면의 같은 줄 그림에 함께 나오는 높이를 아는 마크와의 단면 높이차로 정한다(단면은 1:1 mm)
    for mk in long_marks:
        if mk in zrow or mk not in mark_y:
            continue
        for (nm_, y_, _xs, _yt, _yb) in mark_y[mk]:
            ref = [(m2, y2) for m2 in zrow for (n2, y2, _a, _b, _c) in mark_y.get(m2, []) if n2 == nm_ and m2 != mk]
            if ref:
                m2, y2 = ref[0]
                zrow[mk] = zrow[m2] + (y_ - y2)
                assumptions.append("%s: 정면도에서 높이를 못 읽어 %s 와 같은 %s 의 높이차 %g 로 정함(z %.1f)" % (mk, m2, nm_, y_ - y2, zrow[mk]))
                break
    for mk, t in twin_of.items():                              # 짝(같은 높이 철근 선)의 높이를 쓴다
        if mk not in zrow and t in zrow:
            zrow[mk] = zrow[t]
    # 경사 선(VII)·아래 단 높이는 정면도 선의 끝점으로 따로 정하므로 높이 없어도 VII 는 진행
    check["long_z"] = {m: round(z, 1) for m, z in zrow.items()}
    deferred_ = []                                                  # 단면도에 이 마크의 점 줄이 없는 형식 II: '정면도 선 + 풍선 없는 점 줄(점 수 = 재료표 본수)' 경로(아래 others 처리)로 넘긴다(운곡교 C16, 2026-11-18)
    for mk in long_marks:
        row = rows[mk]
        ys = pos.get(mk)
        if ys is None and row["type"] == "II" and row["dims"] and any(abs(l_[2] - l_[4]) < 1 for l_ in ehit.get(mk, [])):
            deferred_.append(mk)
            continue
        if ys is None:
            issues.append("%s: 폭 방향 위치를 도면에서 못 읽음(코핑 단면도에 지시선·점 줄이 없음) — 만들지 않음" % mk)
            continue
        z0 = zrow.get(mk)
        dm = row["dims"]
        typ = row["type"]
        hit = ehit.get(mk, [])
        mirror_of = None
        if not hit:
            mirror_of = next((m for m in long_marks if m != mk and ehit.get(m) and rows[m]["type"] == typ and rows[m]["dims"] == dm and rows[m]["n"] in (row["n"], row["n"] + 1, row["n"] - 1)), None)
            if mirror_of:
                hit = ehit[mirror_of]
        xmin = min([min(l[1], l[3]) for l in hit] or [x_left]) - cl
        is_mirror = bool(mirror_of)
        if typ in ("IV", "I"):
            if z0 is None:
                issues.append("%s: 단 높이(z)를 못 정함" % mk)
                continue
            A = dm[0] if dm else row["L_mm"]
            u0, u1 = -A / 2.0, A / 2.0
            hz_ = [l_ for l_ in ehit.get(mk, []) if abs(l_[2] - l_[4]) < 1 and abs(abs(l_[3] - l_[1]) - A) <= 0.05 * A + 100]
            if not hz_ and not ehit.get(mk):                       # 지시선이 선을 못 집었으면, 길이가 같은 정면도 수평 철근 선이 모양 하나뿐일 때 그 선을 쓴다(가운데 놓인 직선, 사용자 2026-11-17 C11)
                cand_ = {(round(l_[1]), round(l_[3])) for l_ in elev_bars if abs(l_[2] - l_[4]) < 1 and abs(abs(l_[3] - l_[1]) - A) <= 0.02 * A + 20}
                taken_ = {(round(l_[1]), round(l_[3])) for m_ in ehit for l_ in ehit[m_] if abs(l_[2] - l_[4]) < 1}
                free_ = [c_ for c_ in cand_ if c_ not in taken_] or sorted(cand_)
                spans_ = sorted({(min(a_, b_) - cl, max(a_, b_) - cl) for a_, b_ in free_})
                if len(spans_) == 1 and abs((spans_[0][0] + spans_[0][1]) / 2.0) < 0.1 * A:           # 가운데에 놓인 선일 때만(한쪽 끝에서 시작하는 직선은 아래 기존 규칙이 정함 — 중인천교 회귀)
                    hz_ = [("x", spans_[0][0] + cl, 0, spans_[0][1] + cl, 0)]
                    assumptions.append("%s: 풍선 지시선이 선을 집지 못해, 길이 같은 정면도 철근 선이 하나뿐이어서 그 위치를 씀" % mk)
            if hz_:                              # 풍선 지시선이 가리키는 수평선의 길이가 철근 길이와 같으면(가운데에 놓인 아래 단 직선 등) 그 선의 위치를 그대로 쓴다(사용자 2026-11-17 C9·C11)
                l0_ = hz_[0]
                u0 = (l0_[1] + l0_[3]) / 2.0 - cl - A / 2.0
                u1 = u0 + A
                assumptions.append("%s: 길이 %g 직선 — 정면도 선(길이 %g)의 위치 u=%.0f~%.0f 그대로" % (mk, A, abs(l0_[3] - l0_[1]), u0, u1))
            elif A < 0.8 * 2.0 * L_end:                            # 코핑 전체 길이보다 훨씬 짧은 직선 = 가운데에 놓인 게 아니라 한쪽 끝에서 시작(조립도 ② CYCLE 의 C4~C7: 왼쪽 둘·오른쪽 둘, 가운데는 비어 있음 — 사용자 2026-11-17 지적)
                lx_ = [ex_ - cl for ex_ in leader_end_xs(mk)] if not [l_ for l_ in ehit.get(mk, []) if abs(l_[2] - l_[4]) < 1] else []
                if lx_:                                             # 정면도 선을 못 집은 마크: 풍선 지시선 끝이 중심 왼쪽이면 왼쪽 끝
                    left_ = sorted(lx_)[len(lx_) // 2] < 0
                else:
                    left_ = (xmin < -1000) != is_mirror            # 지시선이 가리키는 철근 선이 중심 왼쪽이면 왼쪽 끝, 거울 짝이면 반대쪽
                u0 = -L_end if left_ else L_end - A
                u1 = u0 + A
                assumptions.append("%s: 길이 %g 직선 — 정면도 지시선이 가리키는 선의 위치로 %s 끝에서 시작(가운데 아님)" % (mk, A, "왼쪽" if left_ else "오른쪽"))
            leg = dm[1] if (typ == "IV" and len(dm) > 1) else 0.0
            top_bar = abs(z0 - top_z(0.0)) < abs(z0 - soffit_z(0.0))
            for k, yv in enumerate(ys, 1):
                if leg:
                    sg = -1.0 if top_bar else 1.0
                    pts = [(u0, yv, z0 + sg * leg), (u0, yv, z0), (u1, yv, z0), (u1, yv, z0 + sg * leg)]
                else:
                    pts = [(u0, yv, z0), (u1, yv, z0)]
                add(pts, mk, "y%03d" % k, dict(row="long"))
        elif typ == "VIII":
            # 직선 A + 양 끝 같은 방향 다리 B·C(위쪽 철근은 아래로, 아래쪽 철근은 위로). 길이 방향 위치는 정면도 풍선 지시선이 가리키는 수평 선: 선 길이 = A 이면 그대로,
            # 반쪽 대칭 도면(일반도|구조도)이라 선이 코핑 중심에서 끝까지만 그려져 있으면 반대쪽으로 연장(운곡교 C1~C6, 2026-11-18). 위치를 못 읽으면 가운데 놓는 가정으로 기록.
            if z0 is None:
                issues.append("%s: 단 높이(z)를 못 정함" % mk)
                continue
            A_ = dm[0]
            Bl_ = dm[1] if len(dm) > 1 else 0.0
            Cl_ = dm[2] if len(dm) > 2 else Bl_
            hz8_ = [l_ for l_ in hit if abs(l_[2] - l_[4]) < 1]
            uc8_ = (x_left + x_right) / 2.0 - cl
            if hz8_:
                ul8_, ur8_ = min(hz8_[0][1], hz8_[0][3]) - cl, max(hz8_[0][1], hz8_[0][3]) - cl
                if abs((ur8_ - ul8_) - A_) < 8:
                    u0, u1 = ul8_, ur8_
                elif abs(ul8_ - uc8_) < 15.0:
                    u0, u1 = ur8_ - A_, ur8_
                    assumptions.append("%s: 도면 선 길이 %g ≠ 재료표 A %g — 코핑 중심에서 시작해 오른쪽 끝까지 그려진 선 → 중심 왼쪽으로 %g 연장(반쪽 도면 규칙, 확인 대상)" % (mk, ur8_ - ul8_, A_, A_ - (ur8_ - ul8_)))
                elif abs(ur8_ - uc8_) < 15.0:
                    u0, u1 = ul8_, ul8_ + A_
                    assumptions.append("%s: 도면 선 길이 %g ≠ 재료표 A %g — 코핑 중심에서 끝나는 선 → 오른쪽으로 연장(반쪽 도면 규칙, 확인 대상)" % (mk, ur8_ - ul8_, A_))
                else:
                    u0, u1 = ul8_, ul8_ + A_
                    assumptions.append("%s: 도면 선 길이 %g ≠ 재료표 A %g — 선의 왼쪽 끝에서 표 길이로(연장 방향 가정, 확인 대상)" % (mk, ur8_ - ul8_, A_))
            else:
                u0, u1 = uc8_ - A_ / 2.0, uc8_ + A_ / 2.0
                assumptions.append("%s: 정면도에서 철근 선을 못 집어 코핑 중심(일반도|구조도 점선)을 기준으로 A %g 를 좌우 대칭으로 놓음(같은 조립도의 C1·C2 가 코핑 중심 대칭, 가정·확인 대상)" % (mk, A_))
            top8_ = abs(z0 - top_z(0.0)) < abs(z0 - soffit_z(0.0))
            sg8_ = -1.0 if top8_ else 1.0
            for k, yv in enumerate(ys, 1):
                add([(u0, yv, z0 + sg8_ * Bl_), (u0, yv, z0), (u1, yv, z0), (u1, yv, z0 + sg8_ * Cl_)], mk, "y%03d" % k, dict(row="long-end2"))
        elif typ == "II":
            if z0 is None:
                issues.append("%s: 단 높이(z)를 못 정함" % mk)
                continue
            A, B = dm[0], dm[1]
            top_bar = abs(z0 - top_z(0.0)) < abs(z0 - soffit_z(0.0))
            sg = -1.0 if top_bar else 1.0
            left = (xmin < -1000) != is_mirror                  # 거울 짝이면 반대쪽 끝
            u_s = -L_end if left else L_end
            u_e = u_s + A if left else u_s - A
            # 꺾인 다리(B)가 어느 끝에 있는지는 정면도에서 읽는다: 지시선이 가리키는 수평 선의 양 끝 중, 길이 B 의 짧은 수직선이 붙은 끝(코핑 끝면 쪽 = 바깥, 중심 쪽 = 안쪽).
            #   못 읽으면 예전 가정(안쪽 끝)을 쓰고 가정으로 기록한다.
            leg_outer = None
            for hl_ in [l_ for l_ in hit if abs(l_[2] - l_[4]) < 1]:
                for xe_ in (min(hl_[1], hl_[3]), max(hl_[1], hl_[3])):
                    found_ = any(v_[0] in ("CS-RBAR-MAJR", "CS-RBAR-EREC") and abs(v_[1] - v_[3]) < 1 and abs(v_[1] - xe_) < 3
                                 and abs(abs(v_[2] - v_[4]) - B) <= 0.15 * B + 5 and min(abs(v_[2] - hl_[2]), abs(v_[4] - hl_[2])) < 3 for v_ in lines)
                    if found_:
                        outer_here = abs(xe_ - cl) > abs((hl_[1] + hl_[3]) / 2.0 - cl)          # 이 끝이 중심선에서 더 먼 쪽 = 코핑 끝면 쪽
                        leg_outer = outer_here
                        break
                if leg_outer is not None:
                    break
            if leg_outer is None:
                leg_outer = False
                assumptions.append("%s: 꺾인 다리 %g 가 어느 끝인지 정면도에서 못 읽어 안쪽 끝으로 가정" % (mk, B))
            else:
                check.setdefault("leg_end", {})[mk] = "바깥(코핑 끝면 쪽)" if leg_outer else "안쪽(중심 쪽)"
            for k, yv in enumerate(ys, 1):
                if leg_outer:
                    add([(u_s, yv, z0 + sg * B), (u_s, yv, z0), (u_e, yv, z0)], mk, "y%03d" % k, dict(row="long-end"))
                else:
                    add([(u_s, yv, z0), (u_e, yv, z0), (u_e, yv, z0 + sg * B)], mk, "y%03d" % k, dict(row="long-end"))
        elif typ == "VII":
            dm_ = list(dm)
            if len(dm_) >= 4 and dm_[3] > row["L_mm"] and dm_[3] / 100.0 < row["L_mm"]:      # 소수점 없는 값으로 읽힌 치수(예: 9,885.50 → 988550)
                assumptions.append("%s: 치수 4번째 값 %g 은 소수점이 빠진 값으로 보고 %g 로 읽음(재료표 L %g 이하)" % (mk, dm_[3], dm_[3] / 100.0, row["L_mm"]))
                dm_[3] = dm_[3] / 100.0
            elif len(dm_) == 3:                                    # 재료표에 치수가 3개뿐이면 마지막 직선은 L 에서 역산(도면 값이 없는 것이 아니라 표 칸이 비어 있음 → 가정으로 기록)
                dm_.append(row["L_mm"] - sum(dm_))
                assumptions.append("%s: 재료표 치수가 3개(%s)뿐이라 마지막 직선 구간을 L %g − 합계 = %g 로 역산(가정, 도면 확인 필요)" % (mk, "·".join("%g" % x_ for x_ in dm), row["L_mm"], dm_[3]))
            a, b_, c, dd = dm_[0], dm_[1], dm_[2], dm_[3]
            if prof.get("soffit_arc"):
                # 코핑 아랫면이 큰 호(R)로 그려진 구조체(운곡교 R=12,000): 주철근은 호를 피복(중심 기준)만큼 안쪽으로 옵셋한 곡선을 따라 놓고 양 끝에 수직 다리 a 를 단다(재료표 형상 VII: 다리 a + 호를 따르는 경사·수평 구간).
                # 사용자 지시 2026-11-18: '구조체의 R값에서 옵셋 기능으로 피복을 띄워 철근을 배치'.
                pts_s = sorted({(round(s_[0], 3), round(s_[1], 3)) for s_ in prof["soffit"]} | {(round(s_[2], 3), round(s_[3], 3)) for s_ in prof["soffit"]})
                xlo_, xhi_ = x_left + cover + 30.0, x_right - cover - 30.0
                if z0 is None:
                    z0 = 0.0
                off_ = []
                for i_, (px_, py_) in enumerate(pts_s):
                    qa_, qb_ = pts_s[max(i_ - 1, 0)], pts_s[min(i_ + 1, len(pts_s) - 1)]
                    dx_, dy_ = qb_[0] - qa_[0], qb_[1] - qa_[1]
                    nl_ = math.hypot(dx_, dy_) or 1.0
                    nx_, ny_ = -dy_ / nl_, dx_ / nl_
                    if ny_ < 0:
                        nx_, ny_ = -nx_, -ny_
                    ox_, oy_ = px_ + nx_ * cover, py_ + ny_ * cover
                    if xlo_ <= ox_ <= xhi_:
                        off_.append((ox_, oy_))
                # 선분이 많으면 간격을 성기게(호 60등분 → 약 6칸마다, 현 오차 2 mm 이하), 처음·끝·꺾임은 유지
                keep_ = [off_[0]] + [q_ for i_, q_ in enumerate(off_[1:-1], 1) if i_ % 5 == 0] + [off_[-1]]
                path_ = [(ox_ - cl, zmap(oy_)) for ox_, oy_ in keep_]
                for k, yv in enumerate(ys, 1):
                    pts = [(path_[0][0], yv, path_[0][1] + a)] + [(u_, yv, z_) for u_, z_ in path_] + [(path_[-1][0], yv, path_[-1][1] + a)]
                    add(pts, mk, "y%03d" % k, dict(row="long-curve"))
                plen_ = sum(math.dist(p0_, p1_) for p0_, p1_ in zip(path_, path_[1:])) + 2 * a
                assumptions.append("%s: 코핑 아랫면 호(R)를 피복 %g 만큼 안쪽으로 옵셋한 곡선을 따라 배치, 양 끝 수직 다리 %g(위로). 경로+다리 길이 %.0f ≈ 재료표 L %g" % (mk, cover, a, plen_, row["L_mm"]))
                if abs(plen_ - row["L_mm"]) > 0.02 * row["L_mm"]:
                    deviations.append(dict(mark=mk, built=round(plen_), table=row["L_mm"], reason="호 옵셋 경로 길이가 재료표 L 과 2%% 넘게 다름(끝 다리 방향·굽힘 확인 필요)"))
                continue
            sl = [l for l in hit if abs(l[2] - l[4]) > 1 and abs(l[1] - l[3]) > 100]
            if not sl:                                            # 이 마크의 풍선은 수평선(c 구간)만 가리킨다 — 같은 모양의 반대쪽 짝이 가리키는 경사 선을 거울로 쓴다
                for m2 in long_marks:
                    if m2 != mk and rows[m2]["type"] == typ and rows[m2]["dims"] == dm and rows[m2]["n"] == row["n"]:
                        sl2 = [l for l in ehit.get(m2, []) if abs(l[2] - l[4]) > 1 and abs(l[1] - l[3]) > 100]
                        if sl2:
                            sl, is_mirror = sl2, True
                            assumptions.append("%s: 경사 선(b 구간)은 같은 모양의 반대쪽 짝 %s 의 지시선이 가리키는 선을 중심선 대칭으로 씀" % (mk, m2))
                            break
            if sl:
                l = sl[0]
                z_p1 = zmap(l[2] if l[1] < l[3] else l[4])
                run = abs(l[3] - l[1]); rise = abs(l[4] - l[2])
                th_b = math.atan2(rise, run)
                left_ref = (min(l[1], l[3]) - cl) < 0
            else:
                z_p1 = z0 if z0 is not None else soffit_z(-L_end)
                th_b = math.radians(FB.get("b_angle_deg", 29.0))
                left_ref = True
                assumptions.append("%s: 정면도 경사 선을 못 찾아 b 구간 각도 %g°(data/coping_fallback_rules.json)·시작 높이 코핑 아랫면으로 둠" % (mk, FB.get("b_angle_deg", 29.0)))
            direction = 1.0 if (left_ref != is_mirror) else -1.0
            th_d = math.radians(FB.get("d_angle_deg", 18.0))
            for k, yv in enumerate(ys, 1):
                x_start = -L_end if direction > 0 else L_end
                p0 = (x_start, yv, z_p1 + a)
                p1 = (x_start, yv, z_p1)
                p2 = (x_start + direction * b_ * math.cos(th_b), yv, z_p1 - b_ * math.sin(th_b))
                p3 = (p2[0] + direction * c, yv, p2[2])
                p4 = (p3[0] + direction * dd * math.cos(th_d), yv, p3[2] + dd * math.sin(th_d))
                add([p0, p1, p2, p3, p4], mk, "y%03d" % k, dict(row="long-bent"))
    # ---------------------------------------------------- 2) 수직전단철근 상자 (V)
    box = sorted([m for m in rows if rows[m]["type"] == "V" and m.startswith("C")], key=lambda s: int(re.sub(r"\D", "", s)))
    # 간격·개수: 정면도 위쪽 치수 'n@250=…'
    pitch, nst = None, None
    for e in ents:
        if e.dxftype() == "TEXT":
            m_ = re.fullmatch(r"(\d+)@(\d+)=(\d+\.\d+)", e.dxf.text.strip())
            if m_ and x_left - 500 <= e.dxf.insert[0] <= x_right + 500 and e.dxf.insert[1] > top_y:
                n_, p_ = int(m_.group(1)), int(m_.group(2))
                if p_ >= 200 and n_ > 30:
                    pitch, nst = p_, n_ + 1
    # 간격이 구간마다 다른 수직전단철근(예: 7@300 + 14@150 + 8@300 … 사슬): 위의 균등 간격 읽기로는 재료표 본수가 단 수의 정수배가 안 된다.
    # 이 경우 정면도에 그려진 수직전단철근 수직선의 x 를 단 위치로 쓰고, 치수 사슬(n@간격) 한 줄의 합(n 합 + 1)이 그려진 선 수와 같은 줄을 찾아 구간별로 단을 나눈다.
    chain_seq = None
    sum_n_ = sum(rows[m]["n"] for m in box)
    if box and (not pitch or sum_n_ % nst != 0):
        vx = sorted({round(l[1], 0) for l in lines if l[0] == "CS-RBAR-MAJR" and abs(l[1] - l[3]) < 0.5 and x_left - 300 <= l[1] <= x_right + 300 and abs(l[2] - l[4]) >= 1000 and ytop_col <= min(l[2], l[4]) and max(l[2], l[4]) <= top_y + 200})
        rowsy = collections.defaultdict(list)
        for e in ents:
            if e.dxftype() in ("TEXT", "MTEXT"):
                t_ = (e.dxf.text if e.dxftype() == "TEXT" else e.text).strip()
                m_ = re.fullmatch(r"(\d+)@(\d+)\s*=\s*\d+\.\d+", t_)
                if m_ and x_left - 500 <= e.dxf.insert[0] <= x_right + 500 and e.dxf.insert[1] > top_y:
                    rowsy[round(e.dxf.insert[1], -2)].append((e.dxf.insert[0], int(m_.group(1)), int(m_.group(2))))
        for yy_, segs_ in sorted(rowsy.items(), reverse=True):
            segs_.sort()
            if len(segs_) < 2:
                continue
            rel_ = [0.0]
            for _, n_, p_ in segs_:
                base_ = rel_[-1]
                rel_ += [base_ + (i_ + 1) * p_ for i_ in range(n_)]
            found_ = None
            for x0_ in vx:                                         # 사슬의 모든 단 위치가 그려진 수직전단철근 선과 겹치는 시작점
                if all(any(abs(x0_ + r_ - v_) < 1.5 for v_ in vx) for r_ in rel_):
                    found_ = x0_
                    break
            if found_ is None and len(vx) >= 8:
                # 반쪽 도면(일반도|구조도): 수직전단철근 선이 한쪽 절반에만 그려져 있다 → 그려진 범위 안의 단이 모두 그려진 선과 일치하고 그려진 선이 모두 사슬의 단이면 받아들이고,
                # 그려지지 않은 쪽 단은 같은 사슬로 이어 간다(연속, 사용자 2026-11-18). 일치하는 시작점이 여럿이면 일치 수가 가장 많은 것, 코핑 안에 들어가는 것만.
                best_ = None
                for v0_ in vx:
                    for j_ in range(len(rel_)):
                        x0_ = v0_ - rel_[j_]
                        if x0_ < x_left - 1.5 or x0_ + rel_[-1] > x_right + 1.5:
                            continue
                        lo_, hi_ = min(vx) - 1.5, max(vx) + 1.5
                        inside_ = [r_ for r_ in rel_ if lo_ <= x0_ + r_ <= hi_]
                        ok_ = all(any(abs(x0_ + r_ - v_) < 1.5 for v_ in vx) for r_ in inside_)
                        cov_ = sum(1 for v_ in vx if any(abs(x0_ + r_ - v_) < 1.5 for r_ in rel_))
                        if ok_ and cov_ >= 0.9 * len(vx):
                            if best_ is None or cov_ > best_[0]:
                                best_ = (cov_, x0_, len(inside_))
                if best_:
                    found_ = best_[1]
                    assumptions.append("수직전단철근: 정면도 수직전단철근 선이 한쪽 절반에만 그려져 있어(%d개) 치수 사슬 %s(%d단) 중 그려진 범위의 %d단이 선과 일치 — 나머지 단은 사슬대로 이어 감(반쪽 도면 연속 규칙, 확인 대상)" % (len(vx), "+".join("%d@%d" % (n_, p_) for _, n_, p_ in segs_), len(rel_), best_[2]))
            if found_ is not None:
                chain_seq = [found_ + r_ - cl for r_ in rel_]
                check["stirrup_chain"] = [(n_, p_) for _, n_, p_ in segs_]
                assumptions.append("수직전단철근: 정면도 치수 사슬 %s 의 단 %d개가 그려진 수직전단철근 선과 모두 일치 — 단 위치로 씀(재료표 합 = 단 수 × 단당 본수)" % (check["stirrup_chain"], len(rel_)))
                break
    check["stirrup_dbg"] = dict(vx=(len(vx) if box and "vx" in dir() else None), rows={str(k): [(round(a), b, c) for a, b, c in v] for k, v in (rowsy.items() if "rowsy" in dir() else [])}, xl=x_left, xr=x_right, ytc=ytop_col, ty=top_y)
    check["stirrup_pitch"] = pitch
    check["stirrup_stations"] = len(chain_seq) if chain_seq else nst
    if chain_seq:
        nst = len(chain_seq)
    if box and (pitch or chain_seq):
        per = sum(rows[m]["n"] for m in box) / float(nst)
        check["stirrup_per_station"] = per
        if chain_seq:
            stations = list(chain_seq)
        else:
            # 시작 위치: 양 끝 대칭, 양 끝에서 (전체 길이 - (n-1)·간격)/2
            total_len = x_right - x_left
            start = (total_len - (nst - 1) * pitch) / 2.0
            stations = [-L_end + start + i * pitch for i in range(nst)]
        # 마크별 B(범위 표기 'a~b' = 구간 안에서 선형 변화)를 마크 번호 순서로 왼쪽 -> 오른쪽 연속 구간(개수 = 본수 / 단당 개수)에 배정.
        nb = int(round(per))
        def rng(mk_):
            tk = rows[mk_]["tokens"]
            tok = tk[5] if len(tk) > 5 else None
            def v(t):
                t = t.replace(",", "")
                return float(t) * 1000.0 if "." in t else float(t)
            if tok and "~" in tok:
                p_ = tok.split("~")
                return v(p_[0]), v(p_[1])
            return v(tok), v(tok)
        seq, k_st = [], 0
        zones = []
        for m in box:
            cnt = int(round(rows[m]["n"] / per))
            zones.append((m, k_st, cnt))
            k_st += cnt
        boxes_y = []
        for nm_, v_ in secs.items():
            if "rect" not in v_:
                continue
            x0_, x1_, yt_, yb_ = v_["rect"]
            xc_ = (x0_ + x1_) / 2.0
            hs_ = [(min(l[1], l[3]) - xc_, max(l[1], l[3]) - xc_, l[2]) for l in lines if l[0] == "CS-RBAR-MAJR" and abs(l[2] - l[4]) < 1 and x0_ - 60 <= min(l[1], l[3]) and max(l[1], l[3]) <= x1_ + 60 and yb_ - 80 <= l[2] <= yb_ + 120 and abs(l[3] - l[1]) > 300]
            if len(hs_) == nb:
                boxes_y = sorted((a_, b_) for a_, b_, y_ in hs_)
                break
        check["stirrup_boxes_y"] = boxes_y
        check["stirrup_zones"] = [(m, a_, c_) for m, a_, c_ in zones]
        skip_box_ = k_st != nst
        if skip_box_:
            issues.append("수직전단철근: 마크별 구간 개수 합 %d ≠ 정면도 단 수 %d — 수직전단철근은 만들지 않음" % (k_st, nst))
        depth = [top_z(u) - soffit_z(u) for u in stations]
        Bst = [None] * nst
        errs = []
        for m, a_, c_ in zones:
            if skip_box_:
                break
            lo, hi = rng(m)
            # 방향: 깊이 변화에 맞는 쪽
            def prof_(first, last):
                return [first + (last - first) * (i / max(c_ - 1, 1)) for i in range(c_)]
            p1, p2 = prof_(lo, hi), prof_(hi, lo)
            seg = depth[a_:a_ + c_]
            e1 = sum((x - y) for x, y in zip(seg, p1)) / max(c_, 1)
            e2 = sum((x - y) for x, y in zip(seg, p2)) / max(c_, 1)
            d1 = sum(abs((x - y) - e1) for x, y in zip(seg, p1))
            d2 = sum(abs((x - y) - e2) for x, y in zip(seg, p2))
            use = p1 if d1 <= d2 else p2
            errs.append(round(min(d1, d2) / max(c_, 1), 1))
            for i in range(c_):
                Bst[a_ + i] = (m, use[i])
        check["stirrup_fit_err_per_zone"] = errs
        if skip_box_:
            Bst = []
        built_u = set()
        stirrup_fix = []
        for u, (mk, Bv) in zip(stations, Bst):
            if chain_seq:                                          # 구간 경계의 같은 위치 단은 한 번만(재료표는 두 번 셈)
                if round(u) in built_u:
                    check.setdefault("stirrup_dup_skipped", []).append([round(u), mk])
                    continue
                built_u.add(round(u))
            row = rows[mk]
            A, Cc = row["dims"][0], row["dims"][2]
            dmain = max(dia_num(rows[m_]["dia"]) for m_ in long_marks) if long_marks else 25.0
            zt = top_z(u) - cover + (dmain + dia_num(row["dia"])) / 2.0      # 종방향 철근 바깥으로 감싸기(철근 지름 반영)
            zb = zt - Bv
            zb_tab = zb
            for j in range(nb):
                if len(boxes_y) == nb:
                    y0, y1 = boxes_y[j]                              # 단면도에서 읽은 상자 폭 방향 범위(서로 겹쳐 놓인 3개)
                else:
                    span = W - 2 * cover
                    gap = (span - nb * A) / max(nb - 1, 1) if nb > 1 else 0.0
                    y0 = -W / 2 + cover + j * (A + gap); y1 = y0 + A
                ym, hy = (y0 + y1) / 2.0, (y1 - y0) / fsh / 2.0
                y0e, y1e = ym - hy, ym + hy
                # 길이가 변하는 구간(경사 밑면): 표 길이로 정한 바닥이 주철근보다 높으면 주철근이 상자 밖에 남는다 → 상자 안 가장 낮은 주철근을 감싸도록 바닥을 낮춘다(사용자 2026-11-17, 도면=주철근 위치 기준)
                xq_ = u - k_shear * ym
                zlow_ = None
                for (m_, d_m, P__) in main_segs:
                    for a_, b_ in zip(P__, P__[1:]):
                        if min(a_[0], b_[0]) - 1 <= xq_ <= max(a_[0], b_[0]) + 1 and y0e - 15 <= a_[1] <= y1e + 15 and abs(b_[0] - a_[0]) > 1e-6:
                            zc_ = a_[2] + (b_[2] - a_[2]) * (xq_ - a_[0]) / (b_[0] - a_[0])
                            zlow_ = zc_ - (d_m + dia_num(row["dia"])) / 2.0 if zlow_ is None else min(zlow_, zc_ - (d_m + dia_num(row["dia"])) / 2.0)
                if zlow_ is not None and (zlow_ < zb_tab - 0.5 or (prof.get("soffit_arc") and abs(zlow_ - zb_tab) > 0.5)):
                    # 아랫면이 호인 구조체: 박스 바닥은 표의 선형 길이가 아니라 주철근(호 옵셋 경로)을 감싸는 높이로 — 표 길이가 더 길어도 코핑 밖으로 나가지 않게(사용자 2026-11-18)
                    zb = zlow_
                    stirrup_fix.append((mk, round(u), round(zb_tab - zb, 1)))
                else:
                    zb = zb_tab
                Bv = zt - zb
                add([(u, y0e, zb + Bv), (u, y0e, zb), (u, y1e, zb), (u, y1e, zb + Bv)], mk, "x%d-%d-s1" % (round(u), j + 1), dict(row="stirrup", B="%.1f" % Bv), countit=False)
                add([(u, y0e, zt - Cc), (u, y0e, zt), (u, y1e, zt), (u, y1e, zt - Cc)], mk, "x%d-%d-s2" % (round(u), j + 1), dict(row="stirrup", B="%.1f" % Bv))
        if stirrup_fix:
            by_m_ = {}
            for m_, u_, dz_ in stirrup_fix:
                by_m_.setdefault(m_, []).append(dz_)
            for m_, v_ in by_m_.items():
                deviations.append(dict(mark=m_, built=len(v_), table="표 길이 범위", reason="박스 바닥을 주철근을 감싸는 높이로 맞춤 %d곳(표 길이로 정한 바닥과 최대 %.0f mm 차이, 음수는 표보다 높임)(길이 변화표와 달라짐 — 도면 확인 대상)" % (len(v_), max(v_, key=abs))))
        for m, a_, c_ in zones:
            if c_ * nb != rows[m]["n"]:
                deviations.append(dict(mark=m, built=c_ * nb, table_n=rows[m]["n"], reason="구간 개수와 본수 불일치"))
    elif box:
        issues.append("수직전단철근: 정면도 상단 치수 'n@250=…'(간격·개수)를 못 찾음")
    # ---------------------------------------------------- 코핑 윗면 계단 철근(예: C27·C28): 정면도 풍선 지시선이 가리키는 수평 선 = 계단 윗면 아래 피복만큼 내려온 선
    steps = [(a_ - cl, b_ - cl, zmap(y_)) for a_, b_, y_ in prof["top"]]                      # (u 시작, u 끝, 윗면 z) 왼쪽→오른쪽
    stair = {}
    for mk_ in rows:
        r_ = rows[mk_]
        if not (r_["type"] in ("II", "III") and r_["n"] >= 20 and r_["dims"]):
            continue
        for l_ in ehit.get(mk_, []):
            if abs(l_[2] - l_[4]) < 1:
                u0_, u1_ = min(l_[1], l_[3]) - cl, max(l_[1], l_[3]) - cl
                zl_ = zmap(l_[2])
                for si_, (xa_, xb_, zt_) in enumerate(steps):
                    if abs((zt_ - cover) - zl_) < 6 and xa_ - 500 <= u0_ and u1_ <= xb_ + 500:
                        stair[mk_] = dict(step=si_, il=u0_ - xa_, ir=u1_ - xb_, len=u1_ - u0_)
                        break
            if mk_ in stair:
                break
    check["stair_marks"] = {m_: dict(v_, steps=len(steps)) for m_, v_ in stair.items()}
    # ---------------------------------------------------- 3) 고리·타이·끝 철근·교좌면 보강
    others = [m for m in rows if (m.startswith("C") or m.startswith("S")) and m not in long_marks and m not in box] + [m for m in deferred_ if m not in box]
    others_sorted = sorted(others, key=lambda s: (s[0], int(re.sub(r"\D", "", s))))
    # ---------------------------------------------------- 교좌면 보강(S 마크): 받침대(seat_pedestal.py 가 도면에서 읽어 구조읽기.json 에 넣음) 안의 격자
    #   받침대마다 방향 e1(긴 변 C3)·e2(짧은 변 C6), 철근 위치는 '단면 상세' 치수 사슬(long_bars: e1 축 위치, short_bars: e2 축 위치).
    #   철근 길이 > C6 이면 e1 방향 철근(위치 = short_bars), 아니면 e2 방향 철근(위치 = long_bars). 마크 번호는 코드에 없다.
    peds = S["structure"].get("bearing_pedestals") or []
    seat = None
    seat_rules = {}
    try:
        seat_rules = json.loads(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "seat_rules.json"), encoding="utf-8").read())
    except Exception:
        pass
    if peds:
        smarks = [m_ for m_, r_ in rows.items() if m_[0] == "S" and r_["type"] == "III"]

        def _axis(m_):
            r_ = rows[m_]
            A0 = r_["dims"][0] if r_["dims"] else r_["L_mm"]
            return A0 > max(p_["C6"] for p_ in peds) + 200                    # True = e1 방향 철근

        def _grid(m_, p_):
            if _axis(m_):
                return p_.get("short_bars") or [seat_rules.get("edge", 50) + j * seat_rules.get("pitch", 125) for j in range(int((p_["C6"] - 2 * seat_rules.get("edge", 50)) // seat_rules.get("pitch", 125)) + 1)]
            return p_.get("long_bars") or [seat_rules.get("edge", 50) + j * seat_rules.get("pitch", 125) for j in range(int((p_["C3"] - 2 * seat_rules.get("edge", 50)) // seat_rules.get("pitch", 125)) + 1)]

        # 층 수 = 재료표 본수 ÷ 격자 점 수(도면에 층 수 표기가 없어 본수로 역산), 위에서부터 쌓는 순서는 도면에 없어 가정(ㄷ형 먼저, e1 방향 먼저)
        order = sorted(smarks, key=lambda m_: (0 if rows[m_]["type"] == "III" else 1, 0 if _axis(m_) else 1, int(re.sub(r"\D", "", m_) or 0)))
        layers, levels, acc = {}, {}, 0.0
        # ㄷ형(S1·S2 = 교좌면 보강 철근): 코핑 윗면에서 lift(도면 50) 띄워 먼저(아래) 놓고 그 위에 다음 철근을 얹음, 그 위에 받침 콘크리트(두께 h1). 다리(700)는 코핑 안으로.
        #   직선 철근 = 코핑 윗면 아래 피복에서부터 아래로 쌓음.
        ped_marks = [m_ for m_ in order if rows[m_]["type"] == "III"]
        pacc = float(seat_rules.get("rebar_lift_above_coping", 50.0))
        for m_ in order:
            tot = sum(len(_grid(m_, p_)) for p_ in peds)
            layers[m_] = max(1, int(round(rows[m_]["n"] / float(tot)))) if tot else 1
            d_ = dia_num(rows[m_]["dia"])
            levels[m_] = []
            for _ in range(layers[m_]):
                if rows[m_]["type"] == "III":
                    levels[m_].append(pacc + d_ / 2.0)                          # 받침대 아랫면 위
                    pacc += d_
                else:
                    levels[m_].append(acc + d_ / 2.0)                           # 코핑 윗면 아래 피복 + 위층 지름 합 + 이 층 반지름
                    acc += d_
        th_min = min(p_["z_top"] - p_["z_base"] for p_ in peds)
        if ped_marks and pacc > th_min:
            deviations.append(dict(mark=",".join(ped_marks), built=round(pacc, 1), table=round(th_min, 1), reason="S1·S2 를 코핑 윗면 50 위에 쌓은 맨 윗면(%.1f)이 받침 콘크리트 두께 h1(%.1f)보다 큼 — 도면 치수 그대로 두고 점검 대상" % (pacc, th_min)))
        seat = dict(peds=peds, layers=layers, levels=levels, axis=_axis, grid=_grid)

    def seat_bars(mk):
        row = rows[mk]
        A_ = row["dims"][0] if row["dims"] else row["L_mm"]
        leg = row["dims"][1] if (row["type"] == "III" and len(row["dims"]) > 1) else 0.0
        e1_axis = seat["axis"](mk)
        cnt = 0
        fallback = 0
        for pi_, p_ in enumerate(seat["peds"], 1):
            e1, e2 = p_["e1"], p_["e2"]
            bars = seat["grid"](mk, p_)
            if not (p_.get("long_bars") and p_.get("short_bars")):
                fallback += 1
            ztop_ = top_z(p_["cx"] + k_shear * p_["cy"])
            for li, off in enumerate(seat["levels"][mk]):
                zz = (p_["z_base"] + off) if row["type"] == "III" else ztop_ - cover - off
                for j, t in enumerate(bars):
                    if e1_axis:                                   # e1 방향 철근: e2 축 위치 t(받침대 한쪽 끝 기준), 중심은 받침대 중심
                        s2 = t - p_["C6"] / 2.0
                        c0 = (p_["cx"] + e2[0] * s2, p_["cy"] + e2[1] * s2)
                        d0 = e1
                    else:                                         # e2 방향 철근: e1 축 위치 t
                        s1 = t - p_["C3"] / 2.0
                        c0 = (p_["cx"] + e1[0] * s1, p_["cy"] + e1[1] * s1)
                        d0 = e2
                    a0 = (c0[0] - d0[0] * A_ / 2.0, c0[1] - d0[1] * A_ / 2.0)
                    a1 = (c0[0] + d0[0] * A_ / 2.0, c0[1] + d0[1] * A_ / 2.0)
                    pts = [(a0[0], a0[1], zz), (a1[0], a1[1], zz)] if not leg else [(a0[0], a0[1], zz - leg), (a0[0], a0[1], zz), (a1[0], a1[1], zz), (a1[0], a1[1], zz - leg)]
                    add(pts, mk, "p%d-l%d-%02d" % (pi_, li + 1, j + 1), dict(row="seat", pedestal=pi_, bearings=",".join(str(n_) for n_ in p_["nos"])), shear=False)
                    cnt += 1
        assumptions.append("%s: 교좌면 보강 — 받침대 %d개(받침 두 개씩), 방향 = %s 방향(짝 받침을 잇는 선 기준으로 기울어짐), 위치 = '단면 상세' 치수 사슬%s, 층 수 %d(재료표 본수 ÷ 격자 점 수), %s, 배치 %d개 / 재료표 %d개. 쌓는 순서·층 사이 간격(맞닿음)은 도면에 없어 가정" % (mk, len(seat["peds"]), "긴 변(C3)" if e1_axis else "짧은 변(C6)", "" if not fallback else " (일부 받침대는 맞는 상세가 없어 규칙 파일 값 %d곳)" % fallback, seat["layers"][mk], ("코핑 윗면 위 %g 띄워 받침 콘크리트 안에 배치, 다리 %g 는 코핑 안으로" % (seat_rules.get("rebar_lift_above_coping", 50), leg)) if row["type"] == "III" else ("코핑 윗면 아래 피복 %g" % cover), cnt, row["n"]))
        if cnt != row["n"]:
            deviations.append(dict(mark=mk, built=cnt, table=row["n"], reason="받침대별 격자 점 수 × 층 수 합 ≠ 재료표 본수(도면 치수 사슬과 표의 불일치 또는 받침 종류별 상세 부재)"))

    # ---------------------------------------------------- 가로 고리(VI)·가로 직선(IX) 층 배정 (단면도 점 층 = 고리 하나 + 안쪽 직선 여섯)
    # 단면 점 줄 중 점이 8개(고리 1 + 직선 6) 또는 16개(고리 2 + 직선 12)인 줄이 200 간격으로 층층이 있다. 풍선 지시선이 가리키는 줄의 마크 순서(위 → 아래)대로,
    # 고리 마크의 본수만큼(점 8개 줄 = 1, 16개 줄 = 2) 줄을 차례로 배정한다. 높이는 같은 단면에서 높이를 아는 주철근 줄과의 단면 높이차로 정한다. 폭 위치는 그 줄의 안쪽 점이다.
    side_alloc, side_partner, done_ix, loop_built = {}, {}, set(), {}
    try:
        lmk = [m_ for m_ in others_sorted if rows[m_]["type"] == "VI" and m_[0] == "C"]
        imk = [m_ for m_ in others_sorted if rows[m_]["type"] == "IX" and m_[0] == "C"]

        def _meanA(m_):
            tk_ = rows[m_]["tokens"]
            t_ = tk_[4] if len(tk_) > 4 else None
            f_ = lambda x_: float(x_.replace(",", "")) * (1000.0 if "." in x_ else 1.0)
            if t_ and "~" in t_:
                a_, b_ = [f_(x_) for x_ in t_.split("~")]
                return (a_ + b_) / 2.0
            return f_(t_) if t_ else (rows[m_]["dims"][0] if rows[m_]["dims"] else 0.0)
        pair_ = {}
        for lm_ in lmk:
            c_ = [im_ for im_ in imk if im_ not in pair_.values() and abs(_meanA(im_) - _meanA(lm_)) <= 40 and rows[im_]["dia"] == rows[lm_]["dia"]]
            if c_:
                pair_[lm_] = min(c_, key=lambda im_: abs(_meanA(im_) - _meanA(lm_)))
        best_ = None
        if pair_:
            need_ = sum(rows[m_]["n"] for m_ in pair_)
            for nm_, v_ in secs.items():
                if "rows" not in v_:
                    continue
                refm_ = next((m_ for m_ in zrow if any(e_[0] == nm_ and len(e_[2]) >= 10 for e_ in mark_y.get(m_, []))), None)
                if refm_ is None:
                    continue
                yref_ = next(e_[1] for e_ in mark_y[refm_] if e_[0] == nm_)
                sr_ = [r_ for r_ in v_["rows"] if len(r_["dots"]) in (8, 16)]
                if sum(len(r_["dots"]) // 8 for r_ in sr_) == need_:
                    best_ = (nm_, v_, sr_, refm_, yref_)
                    break
        if best_:
            nm_, v_, sr_, refm_, yref_ = best_
            x0_, x1_, _, _ = v_["rect"]
            xc_ = (x0_ + x1_) / 2.0
            sr_ = sorted(sr_, key=lambda r_: -r_["y"])
            rank_ = {}
            for lm_, im_ in pair_.items():
                idx_ = [i_ for i_, r_ in enumerate(sr_) if lm_ in r_["pointed"] or im_ in r_["pointed"]]
                if not idx_:
                    raise ValueError("풍선 지시선이 가리키는 줄 없음(%s)" % lm_)
                rank_[lm_] = min(idx_)
            cur_ = 0
            for lm_ in sorted(pair_, key=lambda m_: rank_[m_]):
                got_, cap_ = [], 0
                while cur_ < len(sr_) and cap_ < rows[lm_]["n"]:
                    got_.append(sr_[cur_])
                    cap_ += len(sr_[cur_]["dots"]) // 8
                    cur_ += 1
                if cap_ != rows[lm_]["n"]:
                    raise ValueError("줄 수 불일치(%s)" % lm_)
                side_alloc[lm_] = [(zrow[refm_] + (r_["y"] - yref_), sorted(round(x_ - xc_, 1) for x_ in r_["dots"]), len(r_["dots"]) // 8) for r_ in got_]
                side_partner[lm_] = pair_[lm_]
            assumptions.append("가로 고리·직선 층: 단면 %s 의 점 줄(8·16점)을 풍선 지시선 순서대로 배정 — %s (높이 기준 %s)" % (nm_, {m_: len(v) for m_, v in side_alloc.items()}, refm_))
    except Exception as ex_:
        side_alloc, side_partner = {}, {}
        issues.append("가로 고리·직선 층 배정 실패(%s) — 임시 배치" % ex_)
    for mk in others_sorted:
        if mk in done_ix:
            continue
        row = rows[mk]
        if seat and mk[0] == "S" and row["type"] == "III":
            seat_bars(mk)
            continue
        if seat and mk[0] == "S" and row["type"] == "I":
            # 교좌면 보강 철근 도면(단면 상세)에는 ㄷ형 철근(S1·S2 형)만 그려져 있고 직선 철근(S3·S4 형)은 따로 그려져 있지 않음 — 위치 근거가 없어 만들지 않음(추정 금지, 사용자 확인 2026-11-12)
            deviations.append(dict(mark=mk, built=0, table=row["n"], reason="도면에 위치가 그려져 있지 않아 보류(교좌면 보강 철근 도면에는 S1·S2 형만 있음)"))
            assumptions.append("%s: 보류 — 도면에 위치·층이 없어 만들지 않음(재료표 %d개)" % (mk, row["n"]))
            continue
        zoff = (others_sorted.index(mk) - len(others_sorted) / 2.0) * 48.0      # 추정 배치끼리 겹치지 않게 높이를 어긋나게 둠(위치 확정 전 임시 규칙)
        typ = row["type"]
        dm = row["dims"]
        n = row["n"]
        d = dia_num(row["dia"])
        if typ in ("VI", "IX") and mk[0] == "C":
            # 재료표 A = 코핑 길이 방향 길이(범위 표기 'a~b' = 마크 안에서 선형으로 변함), B = 폭 방향 폭(VI). IX 는 같은 길이의 직선 + 양 끝 갈고리 B·C
            tk = row["tokens"]
            tokA = tk[4] if len(tk) > 4 else None

            def tov(t):
                t = t.replace(",", "")
                return float(t) * 1000.0 if "." in t else float(t)
            if tokA and "~" in tokA:
                la, lb = [tov(x) for x in tokA.split("~")]
            else:
                la = lb = tov(tokA) if tokA else dm[0]
            z_mid = (top_z(0.0) + soffit_z(0.0)) / 2.0 + zoff
            long_loop = max(la, lb) > 8000
            cc = [0.0] if long_loop else [c_["center_x"] - cl for c_ in st["columns"]]
            # 수평 고리(VI): 코핑 단면도(B-B·D-D …)의 풍선 지시선 끝 단면점 높이를 읽는다(section_marks.py). 긴 고리 = 높이마다 한 개(단면마다 같은 도면 높이),
            #   짧은 고리 = 단면이 지나는 기둥마다 그 단면의 점 높이. 읽지 못하면 옛 임시 배치(엇갈림 가정).
            ent = None
            if typ == "VI" and mk in side_alloc:
                if long_loop:
                    ent = [(0.0, z_) for z_, dots_, per_ in side_alloc[mk]]
                else:
                    ent = [(c_, z_) for z_, dots_, per_ in side_alloc[mk] for c_ in cc[:per_]] if all(per_ == len(cc) for _, _, per_ in side_alloc[mk]) else None
            elif typ == "VI":
                try:
                    views_, ref_ = secv
                    ents_ = []
                    for v_ in views_.values():
                        if mk in v_["marks"] and v_["u"] is not None:
                            for r_ in v_["marks"][mk]:
                                zd_ = sof_y_at(v_["u"]) + r_
                                ents_.append((v_["u"], zmap(zd_)))
                    if ents_:
                        if long_loop:
                            zs_ = []
                            for _, z_ in sorted(ents_, key=lambda t_: t_[1]):
                                if not zs_ or abs(z_ - zs_[-1]) > 12:
                                    zs_.append(z_)
                            ent = [(0.0, z_) for z_ in zs_]
                        else:
                            seen_ = []
                            for u_, z_ in sorted(ents_):
                                if not any(abs(u_ - a_) < 600 and abs(z_ - b_) < 12 for a_, b_ in seen_):
                                    seen_.append((u_, z_))
                            ent = [(min(cc, key=lambda c_: abs(c_ - u_)), z_) for u_, z_ in seen_]
                except Exception as ex_:
                    issues.append("%s: 단면도 지시선 읽기 실패(%s) — 임시 배치" % (mk, ex_))
                    ent = None
            if ent:
                n_ent = len(ent)
                assumptions.append("%s: 수평 고리 높이·개수를 코핑 단면도 풍선 지시선 끝점에서 읽음 — %d개(재료표 %d개). 길이는 표 범위(%g~%g)를 높이 순서대로 선형 배정" % (mk, n_ent, n, la, lb))
                if n_ent != n:
                    deviations.append(dict(mark=mk, built=n_ent, table=n, reason="단면도 지시선으로 읽은 고리 수 ≠ 재료표 본수(도면에 모든 고리가 지시되지 않음)"))
                n = n_ent
                lens = [la + (lb - la) * (i / max(n - 1, 1)) for i in range(n)]
            else:
                lens = [la + (lb - la) * (i / max(n - 1, 1)) for i in range(n)]
            assumptions.append("%s: %s %d개, 길이 %g~%g(표 범위를 선형으로), %s — 길이 방향 위치는 %s, 높이는 중앙 부근에서 순서대로 엇갈림으로 가정" % (mk, "닫힌 직사각 고리" if typ == "VI" else "직선 + 끝 갈고리(IX)", n, la, lb, ("폭 %g" % dm[1]) if typ == "VI" else "갈고리 %g/%g" % (dm[1], dm[2]), "코핑 중앙(긴 고리)" if long_loop else "기둥 중심마다 번갈아"))
            # 길이 배정(사용자 지적 2026-11-13: 아랫면이 올라가는 끝에서 낮은 고리가 콘크리트 밖으로 나감): 표의 길이 범위(a~b)를 '높이가 낮을수록 짧게'로 배정한다
            #   (코핑 아랫면이 끝으로 갈수록 올라가므로 낮은 고리는 짧아야 아랫면 + 피복 안에 들어간다). 순서는 기둥(자리)마다 높이 순.
            front_ok = False
            if ent and typ == "VI":
                # 정면도의 가로 철근 선(CS-RBAR-MAJR)이 고리 높이마다 그려져 있다 → 길이 방향 범위는 도면 선에서 읽는다(도면이 기준, 사용자 2026-11-13).
                #   선이 코핑 중심까지 이어지면(반쪽만 그려진 긴 고리) 중심 대칭 전체 길이, 중심까지 안 가면(짧은 고리) 왼쪽 선과 그 거울(오른쪽)로 만든다.
                fl_ = [(zmap(l[2]), min(l[1], l[3]) - cl, max(l[1], l[3]) - cl) for l in lines if l[0] == "CS-RBAR-MAJR" and abs(l[2] - l[4]) < 1 and abs(l[3] - l[1]) > 1500 and x_left - 300 <= min(l[1], l[3]) and max(l[1], l[3]) <= x_right + 300]

                def find_(z_):
                    c_ = [t_ for t_ in fl_ if abs(t_[0] - z_) < max(12.0, 1.2 * dia_num(row['dia']))]       # 단면 점 높이와 정면도 선 높이는 철근 지름 정도 어긋날 수 있다(C19 H16 은 16 mm 차이 → 12 mm 허용치에 걸려 선을 못 읽고 '기둥 중심 번갈아' 가정으로 떨어졌음, 사용자 2026-11-17)
                    return min(c_, key=lambda t_: abs(t_[0] - z_)) if c_ else None
                zs_ = sorted({round(z_, 0) for _, z_ in ent})
                diffs_ = [b_ - a_ for a_, b_ in zip(zs_, zs_[1:]) if b_ - a_ >= 200]       # 간격(@250 등): 같은 계열 높이차(짧은 차이는 마지막 점의 어긋남이라 제외)
                pit_ = min(diffs_) if diffs_ else 250.0
                got_ = {}
                for z_ in zs_:
                    t_ = find_(z_)
                    if t_:
                        got_[z_] = t_
                # 읽은 높이가 모자라면 같은 간격(@pit_)의 이웃 높이에 같은 계열 선이 있는지 본다(풍선 지시선이 일부 점만 가리키는 경우)
                tot_ = lambda g_: sum((1 if t_[2] >= -300 else 2) for t_ in g_.values())
                guard_ = 0
                while tot_(got_) < row["n"] and guard_ < 6 and got_:
                    guard_ += 1
                    added_ = False
                    for z_ in sorted(got_):
                        for zc_ in (z_ - pit_, z_ + pit_):
                            if round(zc_, 0) in got_:
                                continue
                            t_ = find_(zc_)
                            ref_ = got_[z_]
                            if t_ and abs(t_[1] - ref_[1]) < 1200 and (t_[2] >= -300) == (ref_[2] >= -300):
                                got_[round(zc_, 0)] = t_
                                added_ = True
                                break
                        if added_:
                            break
                    if not added_:
                        break
                if got_ and tot_(got_) >= 1:
                    ent2_, lens2_ = [], []
                    for z_, (zl_, x0_, x1_) in sorted(got_.items()):
                        if x1_ >= -300:                                            # 중심까지 이어짐 = 긴 고리(중심 대칭)
                            ent2_.append((0.0, zl_)); lens2_.append(2.0 * abs(x0_))
                        else:                                                       # 짧은 고리: 왼쪽 + 거울 오른쪽
                            ent2_.append(((x0_ + x1_) / 2.0, zl_)); lens2_.append(x1_ - x0_)
                            ent2_.append((-(x0_ + x1_) / 2.0, zl_)); lens2_.append(x1_ - x0_)
                    ent, lens, n, front_ok = ent2_, lens2_, len(ent2_), True
                    assumptions.append("%s: 고리 길이 방향 범위를 정면도 가로 철근 선에서 읽음(%d개, 중심까지 이어진 선은 대칭 전체 길이, 아니면 왼쪽 선 + 거울)" % (mk, n))
                    if n != row["n"]:
                        deviations.append(dict(mark=mk, built=n, table=row["n"], reason="정면도 선·지시선으로 읽은 고리 수 ≠ 재료표 본수"))
            if ent and typ == "VI" and not long_loop and not front_ok:
                # 정면도 선을 못 읽은 경우만: 한쪽 기둥 자리 고리 높이를 반대쪽에도 같은 높이로(좌우 대칭), 길이는 표 범위를 높이 순으로(낮을수록 짧게)
                zset_ = sorted({round(z_, 0) for _, z_ in ent})
                mir_ = sorted(cc)
                ent = [(c_, z_) for c_ in mir_ for z_ in zset_]
                m_z = len(zset_)
                lo_, hi_ = min(la, lb), max(la, lb)
                len_by_z = {z_: lo_ + (hi_ - lo_) * (i_ / max(m_z - 1, 1)) for i_, z_ in enumerate(zset_)}
                lens = [len_by_z[round(z_, 0)] for _, z_ in ent]
                n = len(ent)
            elif ent and not front_ok:
                srt_ = sorted(range(len(ent)), key=lambda i_: ent[i_][1])
                lens_sorted = sorted(lens)
                lens = [0.0] * len(ent)
                for rank_, i_ in enumerate(srt_):
                    lens[i_] = lens_sorted[rank_]
            for k_ in range(n):
                u = ent[k_][0] if ent else cc[k_ % len(cc)]
                Lx = lens[k_]
                zz = ent[k_][1] if ent else z_mid + (k_ - (n - 1) / 2.0) * (d + 4.0) * 0.5
                if ent and typ == "VI" and abs(u) > 1000.0:           # 바깥 끝이 경사진 코핑 아랫면 + 피복 밖으로 나가면 길이(표 값)는 그대로 두고 중심 쪽으로 밀어 넣는다(사용자 2026-11-17 C20: 피복을 지키고 끊어져야 함)
                    sgn_ = 1.0 if u > 0 else -1.0
                    u0_ = u
                    for _ in range(int(abs(u0_) // 10)):
                        xo_ = u + sgn_ * Lx / 2.0
                        if soffit_z(xo_) + cover <= zz + 1:
                            break
                        u -= sgn_ * 10.0
                    if abs(u - u0_) > 0.5:
                        deviations.append(dict(mark=mk, built=round(Lx), table="%s~%s" % (la, lb), reason="고리 높이 %.0f 에서 바깥 끝이 코핑 아랫면 + 피복 밖이라 길이는 표대로 두고 중심 쪽으로 %.0f 밀어 넣음(피복 %.0f)" % (zz, abs(u - u0_), cover)))
                if ent and typ == "VI":                               # 양 끝이 코핑 아랫면 + 피복 안에 있는지 점검
                    for ue_ in (u - Lx / 2.0, u + Lx / 2.0):
                        if soffit_z(ue_) + cover > zz + 1:
                            deviations.append(dict(mark=mk, built=round(Lx), table="%s~%s" % (la, lb), reason="고리 높이 %.0f 에서 끝(u=%.0f)이 코핑 아랫면 + 피복(%.0f)보다 낮음 — 표 길이 범위·도면 점 높이 확인" % (zz, ue_, soffit_z(ue_) + cover)))
                            break
                if typ == "VI":
                    Wy = dm[1]
                    hy = Wy / fsk / 2.0
                    Jl, jsrc = (float(row["_ovl"]), "재료표 겹침 C") if row.get("_ovl") else LJ.lap_J(dxf, mk, row["dia"], "코핑")                   # 수평 루프 = 가운데에서 J 만큼 겹치는 ㄷ 2조각(RULES G38), J = 재료표 C 또는 엑셀 계산값
                    if k_ == 0:
                        assumptions.append("%s: 수평 루프를 ㄷ 2조각 + 겹침 J %.0f 로 만듦(%s). 재료표 L(닫힌 사각 2A+2B)과 J 만큼 달라짐 — 설계자 확인 대상(G38)" % (mk, Jl, jsrc))
                    l1 = add([(u + Jl / 2, hy, zz), (u - Lx / 2, hy, zz), (u - Lx / 2, -hy, zz), (u + Jl / 2, -hy, zz)], mk, "k%02d-s1" % (k_ + 1), dict(row="loop", J="%.0f" % Jl), countit=False)
                    add([(u - Jl / 2, -hy, zz), (u + Lx / 2, -hy, zz), (u + Lx / 2, hy, zz), (u - Jl / 2, hy, zz)], mk, "k%02d-s2" % (k_ + 1), dict(row="loop", J="%.0f" % Jl))
                    loop_built.setdefault(mk, []).append((u, zz, Lx))
                else:
                    # IX = 직선 a + 양 끝 호(반지름 r, 호 길이 b = r·θ) + 꼬리 c — 재료표 B·C·R 열과 모양 기호 그대로(사용자 지적 2026-11-13: 직각 다리로 만들면 틀림)
                    bb_, cc_ = (dm[1], dm[2]) if len(dm) > 2 else (0.0, 0.0)
                    rr_ = dm[3] if len(dm) > 3 else 0.0
                    if k_ == 0:
                        deviations.append(dict(mark=mk, built=n, table=n, reason="폭 방향 위치를 균등 배치로 가정함 — 도면 단면 점(면·높이별 CTC)에서 읽도록 바꿔야 함(미완)"))
                    yv = -W / 2 + cover + (W - 2 * cover) * (k_ + 0.5) / n
                    sg = 1.0 if yv < 0 else -1.0
                    if rr_ > 0 and bb_ > 0:
                        th_ = bb_ / rr_
                        reach_ = rr_ * (1 - math.cos(th_)) + cc_ * math.sin(th_) + dia_num(row["dia"])          # 갈고리가 폭 방향으로 뻗는 거리(굽힘 호 + 꼬리)
                        if reach_ > (W - 2 * cover) / n:                                                   # 이웃 철근 간격보다 크면 갈고리가 이웃과 겹침 → 이웃끼리 방향을 번갈아 반대로(일반 규칙, 사용자 2026-11-17)
                            sg = sg * (-1.0 if k_ % 2 else 1.0)
                            if k_ == 0:
                                assumptions.append("%s: 갈고리 뻗음 %.0f > 철근 간격 %.0f 라 이웃 철근과 갈고리 방향을 번갈아 반대로 함" % (mk, reach_, (W - 2 * cover) / n))
                        pts = [(u - Lx / 2 - k_shear * yv, yv, zz), (u + Lx / 2 - k_shear * yv, yv, zz)]
                        add(pts, mk, "k%02d" % (k_ + 1), dict(row="loop-open", hook="평면 안쪽 %.0f°" % math.degrees(th_)), shear=False, custom=lambda P_, sg=sg, rr_=rr_, th_=th_, cc_=cc_: hook_arc_bar(P_, sg, rr_, th_, cc_))
                    else:
                        issues.append("%s: 재료표 R 열을 못 읽어 IX 호를 만들지 못함" % mk)
            if typ == "VI" and mk in side_partner and mk in loop_built:
                # 짝 직선(IX): 고리가 놓인 층마다 안쪽 점(수직전단철근 다리 위치) 여섯 곳에 같은 높이·같은 길이(표 A 차이만큼 짧게)로 놓는다. 위치·층은 단면도 점 줄에서 읽은 값.
                im_ = side_partner[mk]
                rowi_ = rows[im_]
                dmi_ = rowi_["dims"]
                bbi_, cci_ = (dmi_[1], dmi_[2]) if len(dmi_) > 2 else (0.0, 0.0)
                rri_ = dmi_[3] if len(dmi_) > 3 else 0.0
                dA_ = _meanA(mk) - _meanA(im_)
                inner_ = {}
                for z_, dots_, per_ in side_alloc[mk]:
                    uniq_ = sorted({round(x_) for x_ in dots_})
                    inner_[round(z_)] = [x_ for x_ in dots_ if round(x_) in uniq_[1:-1]] if len(uniq_) >= 3 else []
                if rri_ > 0 and bbi_ > 0:
                    thi_ = bbi_ / rri_
                    cnt_ = 0
                    for (u_l, zz_l, Lx_l) in loop_built[mk]:
                        kz_ = min(inner_, key=lambda z_k: abs(z_k - zz_l)) if inner_ else None                  # 고리 높이를 정면도 선에서 읽어 단면 점 높이와 지름 정도 달라도 가장 가까운 층의 점을 쓴다
                        ys_in = sorted(set(inner_.get(kz_, []))) if (kz_ is not None and abs(kz_ - zz_l) <= 30) else []
                        reach_i = rri_ * (1 - math.cos(thi_)) + cci_ * math.sin(thi_) + dia_num(rowi_["dia"])
                        gap_i = min([b_ - a_ for a_, b_ in zip(ys_in, ys_in[1:])] or [1e9])
                        alt_i = reach_i > gap_i                                                          # 갈고리 뻗음이 이웃 간격보다 크면 번갈아 반대 방향(일반 규칙, 사용자 2026-11-17)
                        phase_ = 1.0
                        if alt_i and len(ys_in) > 1:                   # 번갈아 놓되, 가장 가까운 이웃끼리는 서로 '멀어지는' 쪽으로 굽게 위상을 고른다(아래 철근은 −y, 위 철근은 +y) — 서로를 향해 굽으면 갈고리가 부딪힌다(사용자 2026-11-17)
                            def _toward_gap(ph):
                                g_ = [ys_in[i_ + 1] - ys_in[i_] for i_ in range(len(ys_in) - 1)
                                      if (ph * (1 if i_ % 2 == 0 else -1) > 0) and (ph * (1 if (i_ + 1) % 2 == 0 else -1) < 0)]
                                return min(g_) if g_ else 1e9
                            phase_ = 1.0 if _toward_gap(1.0) >= _toward_gap(-1.0) else -1.0
                        for ii_, yv in enumerate(ys_in):
                            cnt_ += 1
                            sg = 1.0 if yv < 0 else -1.0
                            if alt_i:
                                sg = phase_ * (1.0 if ii_ % 2 == 0 else -1.0)
                            Lb_ = Lx_l - dA_
                            pts = [(u_l - Lb_ / 2 - k_shear * yv, yv, zz_l), (u_l + Lb_ / 2 - k_shear * yv, yv, zz_l)]
                            add(pts, im_, "k%02d" % cnt_, dict(row="loop-open", hook="평면 안쪽 %.0f°" % math.degrees(thi_)), shear=False, custom=lambda P_, sg=sg, rr_=rri_, th_=thi_, cc_=cci_: hook_arc_bar(P_, sg, rr_, th_, cc_))
                    done_ix.add(im_)
                    assumptions.append("%s: 고리 %s 와 같은 층마다 안쪽 점 %d곳(단면 점 줄에서 읽음)에 배치, 길이는 고리 길이 − %.0f(표 A 차이), 층 %d, 합 %d개 / 재료표 %d개" % (im_, mk, len(next(iter(inner_.values()), [])), dA_, len(side_alloc[mk]), cnt_, rowi_["n"]))
                    if cnt_ != rowi_["n"]:
                        deviations.append(dict(mark=im_, built=cnt_, table=rowi_["n"], reason="단면 점 줄의 안쪽 점 수 × 층 수 ≠ 재료표 본수"))
                else:
                    issues.append("%s: 재료표 R 열을 못 읽어 IX 호를 만들지 못함" % im_)
        elif typ in ("II", "III") and dm and abs(dm[0] - (W - 2 * cover)) < 0.05 * W:      # 폭 방향 타이: 직선 A 가 코핑 폭 - 2×피복 과 같은 길이
            A, B = dm[0], dm[1]
            z_mid = (top_z(0.0) + soffit_z(0.0)) / 2.0 + zoff
            # 사용자 지적(2026-11-12): 정면도 코핑부의 점 철근(분홍 점, 단면 점 블록 CSBSEC1) = 폭 방향 타이(C26 형). 점 위치(x, 높이)를 그대로 쓴다.
            #   그려진 점만 만든다(그려지지 않은 쪽을 거울로 채우지 않음 → 개수가 재료표와 다르면 점검에 기록).
            tdots = sorted({(round(e_.dxf.insert[0] - cl, 1), round(e_.dxf.insert[1], 1)) for e_ in ents if e_.dxftype() == "INSERT" and e_.dxf.name == "CSBSEC1"
                            and x_left - 100 <= e_.dxf.insert[0] <= x_right + 100 and ytop_col < e_.dxf.insert[1] < top_y + 50})
            completed_dots = 0
            lattice_note = ""
            grid_used_ = False
            # 반쪽 도면(일반도|구조도)의 점 열 이어 가기(tie_grid.py): 풍선 간격 열만 이 마크의 점으로 보고 같은 간격으로 반대쪽까지 이어 개수가 재료표와 같으면 쓴다(운곡교 C14).
            if tdots and len(tdots) < n:
                try:
                    import tie_grid as TGD
                    g_pts_, g_note_ = TGD.grid_points(ents, cl, mk, cover, B, n, ytop_col, top_y)
                except Exception as ex_g_:
                    g_pts_, g_note_ = None, "격자 이어 가기 실패(%s)" % ex_g_
                if g_pts_ and len(g_pts_) == n:
                    tdots = sorted((round(x_, 1), round(y_, 1)) for x_, y_ in g_pts_)
                    grid_used_ = True
                    assumptions.append("%s: %s" % (mk, g_note_))
                elif g_note_:
                    assumptions.append("%s: 격자 이어 가기 시도 — %s%s" % (mk, g_note_, "" if g_pts_ is None else " — 점 %d개 ≠ 재료표 %d개라 쓰지 않음" % (len(g_pts_), n)))
            if tdots and len(tdots) < n:
                # 간소화 도면은 점을 일부 지운 채 그려져 있다(사용자 2026-11-16: 거울이 아니라 '같은 방향으로 진행'). 줄(높이)마다 그려진 점의 간격을 같은 방향으로 이어서 채우고,
                # 이으면 철근이 콘크리트 밖으로 나가는 점(윗면 여유 < ct 또는 아랫면 여유 < cb)은 뺀다. 여유값은 합계가 재료표 본수와 정확히 같아지는 값을 찾아 쓴다(못 찾으면 그려진 점만).
                rows_ = collections.defaultdict(list)
                for ux_, uy_ in tdots:
                    rows_[round(uy_)].append(ux_)
                pitches_ = [min(b_ - a_ for a_, b_ in zip(sorted(v_), sorted(v_)[1:])) for v_ in rows_.values() if len(v_) > 1]
                pit_default = collections.Counter(round(q_) for q_ in pitches_).most_common(1)[0][0] if pitches_ else None
                half_ = max(abs(x_left - cl), abs(x_right - cl))

                def lattice(ct_, cb_):
                    pts_ = set(tdots)
                    for yr_, xs_ in rows_.items():
                        xs_ = sorted(xs_)
                        pit_ = min([b_ - a_ for a_, b_ in zip(xs_, xs_[1:])] or [pit_default or 0.0])
                        if pit_ <= 0:
                            continue
                        yy_ = [uy_ for ux_, uy_ in tdots if round(uy_) == yr_][0]
                        for k_ in range(-40, 41):
                            x_ = round(xs_[0] + k_ * pit_, 1)
                            if x_ < (x_left - cl) + cover or x_ > (x_right - cl) - cover:       # 코핑의 실제 양 끝(피복 안)까지만 — 비대칭 코핑에서 반대쪽 끝을 넘어가지 않게(사용자 2026-11-18, 운곡교 C14)
                                continue
                            sy_ = sof_y_at(x_)
                            if yy_ - sy_ >= cb_ and top_y_at(x_) - yy_ >= ct_:
                                pts_.add((x_, yy_))
                    return pts_
                found_ = None
                for cb_ in [B] + [v_ for v_ in range(int(cover), 800, 10) if v_ != B]:
                    for ct_ in range(int(cover), 800, 10):
                        pts_ = lattice(float(ct_), float(cb_))
                        if len(pts_) == n:
                            found_ = (ct_, cb_, pts_)
                            break
                    if found_:
                        break
                if found_:
                    completed_dots = len(found_[2]) - len(tdots)
                    tdots = sorted(found_[2])
                    lattice_note = "윗면 여유 ≥ %g, 아랫면 여유 ≥ %g (아랫면 = 다리 B 와 같은 값 우선)" % (found_[0], found_[1])
            if tdots:
                # 사용자 지적(2026-11-12): ① 코핑 사교 각도로 돌려서 배치(전단 적용, 길이 A 를 사교 방향으로 유지 → 폭 방향 범위는 A/√(1+k²)),
                #   ② 다리(B) 방향은 아래, 단 다리 끝이 콘크리트 밖(아랫면 − 피복)으로 나가는 철근만 위쪽으로 바꾼다
                yh_ = A / (2.0 * fsk)
                n_up = 0
                for k, (ux_, uy_) in enumerate(tdots):
                    zt_ = zmap(uy_)
                    leg_down = zt_ - B
                    outside = leg_down < soffit_z(ux_) + cover
                    sg_ = 1.0 if outside else -1.0
                    n_up += outside
                    add([(ux_, -yh_, zt_ + sg_ * B), (ux_, -yh_, zt_), (ux_, yh_, zt_), (ux_, yh_, zt_ + sg_ * B)], mk, "d%02d" % (k + 1), dict(row="tie", leg="up" if outside else "down"))
                check["tie_legs"] = dict(down=len(tdots) - n_up, up=n_up)
                check["tie_dots"] = dict(mark=mk, drawn=len(tdots), table_n=n, x_pitch=sorted({round(b_[0] - a_[0]) for a_, b_ in zip(tdots, tdots[1:]) if b_[0] > a_[0]})[:3])
                if grid_used_:
                    pass                                           # 위 tie_grid 가정을 이미 기록함
                elif completed_dots:
                    assumptions.append("%s: 간소화 도면이라 일부 점이 지워져 있음 — 그려진 점 %d개의 줄 간격을 같은 방향으로 이어 %d개를 더해 합계 %d개 = 재료표 본수(일치로 검증). 콘크리트 밖으로 나가는 점은 뺌: %s" % (mk, len(tdots) - completed_dots, completed_dots, len(tdots), lattice_note))
                else:
                    assumptions.append("%s: 정면도 점 %d개(그려진 것만)를 폭 방향 타이로 배치 — 재료표 %d개와 다름(그려지지 않은 쪽 점은 만들지 않음, 사용자 확인 필요)" % (mk, len(tdots), n))
                if len(tdots) != n:
                    deviations.append(dict(mark=mk, built=len(tdots), table=n, reason="정면도에 그려진 점 수 ≠ 재료표 본수(그려지지 않은 쪽 미배치)"))
            else:                                                  # 정면도에 점이 없으면 위치를 알 수 없음 → 균등 배치로 가정하지 않고 만들지 않음(도면이 기준, 사용자 2026-11-13)
                assumptions.append("%s: 폭 방향 타이 %d개 — 정면도 점(도면 간격)을 못 읽어 만들지 않음(균등 배치 가정 안 함)" % (mk, n))
                deviations.append(dict(mark=mk, built=0, table=n, reason="도면 점(간격)을 못 읽어 위치를 정할 수 없음"))
        elif typ in ("II", "III") and n >= 20 and mk in stair:                              # 계단 철근: 윗면 계단마다 한 줄(양쪽 대칭), 위치·길이는 도면 선에서
            A, B = dm[0], dm[1]
            sv = stair[mk]
            nst = len(steps)
            # 계단 철근이 놓이는 계단 수 m = 재료표 본수 ÷ 폭 방향 격자 점 수(곡천교: C27 29/29 = 1계단(왼쪽 끝만, 오른쪽 끝은 주철근이 지나가므로 없음 — 사용자 2026-11-12),
            #   C28 116/29 = 4계단). 도면에 선이 그려진 계단에서 시작해 좌우 대칭 쌍(바깥→안쪽) 순서로 채우고, 다른 마크가 이미 그린 계단은 건너뛴다.
            mg_ = max(len(grid), 1)
            m_cnt = max(1, int(round(n / float(mg_))))
            taken = {st_["step"] for m2_, st_ in stair.items() if m2_ != mk}
            taken |= {nst - 1 - t_ for t_ in list(taken)}
            pj = min(sv["step"], nst - 1 - sv["step"])
            order_pairs = [pj] + [q_ for q_ in range(pj + 1, (nst + 1) // 2)] + [q_ for q_ in range(pj - 1, -1, -1)]
            my_steps = []
            for q_ in order_pairs:
                lo_, hi_ = q_, nst - 1 - q_
                if q_ != pj and (lo_ in taken or hi_ in taken):
                    continue
                need = m_cnt - len(my_steps)
                if need <= 0:
                    break
                cand = [sv["step"]] if (q_ == pj and need == 1) else sorted({lo_, hi_})
                for c_ in cand:
                    if len(my_steps) < m_cnt:
                        my_steps.append(c_)
            ev_ = [g_ for i_, g_ in enumerate(grid) if i_ % 2 == 0]
            od_ = [g_ for i_, g_ in enumerate(grid) if i_ % 2 == 1]
            assumptions.append("%s: 윗면 계단 철근 — 정면도 선(%d번째 계단, 시작 안쪽 %+g·끝 안쪽 %+g, 길이 %g, 윗면 아래 피복 %g)을 계단 %s 에 같은 규칙으로 적용(재료표 %d개 ÷ 격자 %d점 = %d계단, 오른쪽 반은 대칭). 폭 방향 = 단면 격자 %d점 [보류: 계단별 분배는 도면에 없고 본수로 역산]" % (mk, sv["step"] + 1, sv["il"], sv["ir"], sv["len"], cover, [t_ + 1 for t_ in my_steps], n, mg_, len(my_steps), len(grid)))
            k_ = 0
            for si_ in my_steps:
                xa_, xb_, zt_ = steps[si_]
                mirrored = si_ > (nst - 1) / 2.0
                if mirrored:
                    ref = nst - 1 - si_
                    xa0, xb0, _z = steps[ref]
                    u0_, u1_ = -(xb0 + sv["ir"]), -(xa0 + sv["il"])
                    legend = "left"
                else:
                    u0_, u1_ = xa_ + sv["il"], xb_ + sv["ir"]
                    legend = "right"
                ys_ = grid if len(grid) * len(my_steps) == n else (ev_ if my_steps.index(si_) % 2 == 0 else od_)
                zz_ = zt_ - cover
                for yv in ys_:
                    k_ += 1
                    if typ == "III":
                        pts = [(u0_, yv, zz_ - B), (u0_, yv, zz_), (u1_, yv, zz_), (u1_, yv, zz_ - B)]
                    elif legend == "right":
                        pts = [(u0_, yv, zz_), (u1_, yv, zz_), (u1_, yv, zz_ - B)]
                    else:
                        pts = [(u0_, yv, zz_ - B), (u0_, yv, zz_), (u1_, yv, zz_)]
                    add(pts, mk, "s%d-%03d" % (si_ + 1, k_), dict(row="stair", step=si_ + 1))
            continue
        elif typ in ("II", "III") and n >= 20:                                              # 끝 철근(개수 많은 작은 II·III 형)
            A, B = dm[0], dm[1]
            hold = HOLD.get(mk)
            z_bot, z_top0 = soffit_z(0.0) + 100.0, top_z(0.0) - 100.0
            if hold:                                                                            # 보류 항목: 사용자가 말한 수량·간격(data/coping_보류_*.json)
                ns, per, pit_ = hold["stations"], hold["per_station"], hold["pitch"]
                assumptions.append("%s: [보류] 사용자 지정 %d개(= %d 위치 × %d × 끝 %d, @%g) — 재료표 %d개와 다름. %s" % (mk, hold["count"], ns, per, int(hold.get("ends", 1)), pit_, n, hold.get("note", "")))
                check.setdefault("hold", {})[mk] = dict(hold, table_n=n)
                ends = int(hold.get("ends", 1))
                for ei in range(ends):                                                         # 코핑 양 끝(좌·우 대칭)
                    sgn = -1.0 if ei == 0 else 1.0
                    for si in range(ns):
                        yv = (si - (ns - 1) / 2.0) * pit_
                        for j in range(per):
                            zz_ = (z_bot + z_top0) / 2.0 if per == 1 else z_bot + (j + 0.5) * (z_top0 - z_bot) / per
                            u = sgn * (L_end - FB.get("end_bar_inset", 150.0))
                            if ei == 0:
                                u0, u1 = u, u + A
                            else:
                                u0, u1 = u, u - A
                            if typ == "III":
                                pts = [(u0, yv, zz_ + B), (u0, yv, zz_), (u1, yv, zz_), (u1, yv, zz_ + B)]
                            else:
                                pts = [(u0, yv, zz_), (u1, yv, zz_), (u1, yv, zz_ + B)]
                            add(pts, mk, "e%d-k%03d" % (ei + 1, si * per + j + 1), dict(row="end", hold="보류"))
                continue
            # 도면에서 위치(간격·높이)를 못 읽은 끝 철근: 균등 배치로 가정하지 않고 만들지 않음(모든 배치는 도면의 CTC 가 기준, 사용자 2026-11-13)
            assumptions.append("%s: 끝 철근 %d개(%g + %g) — 도면 위치(간격)를 못 읽어 만들지 않음" % (mk, n, A, B))
            deviations.append(dict(mark=mk, built=0, table=n, reason="도면에서 끝 철근 위치(간격)를 못 읽어 만들지 않음"))
        elif typ in ("II", "III") and mk[0] == "C" and dm and (any(abs(l_[2] - l_[4]) < 1 and abs(abs(l_[3] - l_[1]) - dm[0]) < 8 for l_ in ehit.get(mk, [])) or (mk in deferred_ and any(abs(l_[2] - l_[4]) < 1 for l_ in ehit.get(mk, [])))):
            # 긴 직선 + 양 끝 다리(예: C26 형): 정면도 풍선 지시선이 가리키는 수평 선(길이 = A)이 높이·길이 방향 범위, 폭 방향 위치는 풍선 없이 남은 단면 점 줄 중 점 수 = 재료표 본수인 줄
            hl_ = next((l_ for l_ in ehit[mk] if abs(l_[2] - l_[4]) < 1 and abs(abs(l_[3] - l_[1]) - dm[0]) < 8), None)
            zz_ = zmap((hl_ or next(l_ for l_ in ehit[mk] if abs(l_[2] - l_[4]) < 1))[2])
            if hl_ is None:
                # 정면도가 절반만 그린 대칭 도면(일반도|구조도)이면 철근 선이 중심선에서 끝까지만 그려져 있다 → 재료표 A 와의 차이는 중심선을 넘어 반대쪽으로 이어지는 길이로 본다(반쪽 대칭 도면 규칙, 운곡교 C16 2026-11-18).
                hl0_ = next(l_ for l_ in ehit[mk] if abs(l_[2] - l_[4]) < 1)
                ul_, ur_ = min(hl0_[1], hl0_[3]) - cl, max(hl0_[1], hl0_[3]) - cl
                drawn_ = ur_ - ul_
                uc_ = (x_left + x_right) / 2.0 - cl                       # 코핑 중심(일반도|구조도 점선) — 기둥 중심선 cl 과 다를 수 있다(운곡교는 775 오른쪽)
                if abs(ul_ - uc_) < 15.0:
                    u0_, u1_ = ur_ - dm[0], ur_
                    how_ = "중심선에서 시작해 오른쪽 끝까지 그려진 선 → 중심선 왼쪽으로 %g 연장" % (dm[0] - drawn_)
                elif abs(ur_ - uc_) < 15.0:
                    u0_, u1_ = ul_, ul_ + dm[0]
                    how_ = "중심선에서 끝나는 선 → 중심선 오른쪽으로 %g 연장" % (dm[0] - drawn_)
                else:
                    u0_, u1_ = ul_, ul_ + dm[0]
                    how_ = "선의 왼쪽 끝에서 표 길이로(중심선과 닿지 않아 연장 방향 가정)"
                assumptions.append("%s: 도면 선 길이 %g ≠ 재료표 A %g — %s (일반도|구조도 반쪽 도면 규칙, 확인 대상)" % (mk, drawn_, dm[0], how_))
                deviations.append(dict(mark=mk, built=round(dm[0]), table=round(dm[0]), reason="도면 선 길이 %g ≠ 재료표 A %g: 반쪽 대칭 도면으로 보고 %s" % (drawn_, dm[0], how_)))
            else:
                u0_, u1_ = min(hl_[1], hl_[3]) - cl, max(hl_[1], hl_[3]) - cl
            rowc_ = None
            for nm_, v_ in secs.items():
                if "rows" not in v_:
                    continue
                for r_ in v_["rows"]:
                    if len(r_["dots"]) == n and not r_["pointed"]:
                        x0_, x1_, _, _ = v_["rect"]
                        rowc_ = (nm_, [x_ - (x0_ + x1_) / 2.0 for x_ in r_["dots"]])
                        break
                if rowc_:
                    break
            if rowc_ is None:
                assumptions.append("%s: 정면도 선은 읽었으나 폭 방향 점 줄(점 수 %d, 풍선 없음)을 단면도에서 못 찾아 만들지 않음" % (mk, n))
                deviations.append(dict(mark=mk, built=0, table=n, reason="단면도에서 폭 방향 위치 줄을 못 찾음"))
                continue
            B_ = dm[1] if len(dm) > 1 else 0.0
            top_bar_ = abs(zz_ - top_z((u0_ + u1_) / 2.0)) < abs(zz_ - soffit_z((u0_ + u1_) / 2.0))
            sg_ = -1.0 if top_bar_ else 1.0
            for k_, yv in enumerate(sorted(rowc_[1]), 1):
                if typ == "III":
                    pts = [(u0_, yv, zz_ + sg_ * B_), (u0_, yv, zz_), (u1_, yv, zz_), (u1_, yv, zz_ + sg_ * B_)]
                else:
                    pts = [(u0_, yv, zz_), (u1_, yv, zz_), (u1_, yv, zz_ + sg_ * B_)]
                add(pts, mk, "t%03d" % k_, dict(row="long-end"))
            assumptions.append("%s: 정면도 선(길이 %g, z %.1f)과 단면 %s 의 점 줄(%d점, 풍선 없는 줄 = 재료표 본수)로 배치 — 다리 %g %s" % (mk, dm[0], zz_, rowc_[0], n, B_, "아래(콘크리트 안쪽)" if top_bar_ else "위"))
            continue
        else:                                          # S 마크인데 받침 좌표·상세로 위치를 못 읽은 경우: 임의 배치(추정) 대신 만들지 않고 점검에 남김(추정 금지, 2026-11-13)
            assumptions.append("%s: 교좌면 보강 %d개 — 받침 좌표·'단면 상세'를 못 읽어 만들지 않음(보류, 위치 추정 금지)" % (mk, n))
            deviations.append(dict(mark=mk, built=0, table=n, reason="받침 좌표·교좌면 보강 상세를 못 읽어 위치를 정할 수 없음"))
    for mk, b in check["built"].items():
        b.pop("_pend", None)
        b["model_L_mean"] = round(b.pop("_sum", 0.0) / max(b["count"], 1), 1)
        b["match_count"] = (b["count"] == b["table_n"])
    m3.Write(str(out3dm), 7)
    Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return check


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    c = build(S, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
    print(json.dumps({k: c[k] for k in ("issues", "deviations", "built", "stirrup_pitch", "stirrup_stations", "stirrup_station_counts", "stirrup_depth_offset", "long_z") if k in c}, ensure_ascii=False, indent=1, default=str))
