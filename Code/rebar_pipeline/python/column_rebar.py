# -*- coding: utf-8 -*-
"""기둥 주철근(다발) — 도면에서 읽어 중심선 .3dm 에 추가한다(2026-11-11, 곡천교 시험). 값은 도면(EG-BIM 저장 dxf)·재료표에서만.
읽는 것
  - 기둥 단면: 콘크리트 호(반지름 = 기둥 반지름)와 그 안의 철근 점(블록 CSBSEC1, 층 CS-RBAR-MAJR) — 점 반지름 묶음(바깥·안쪽 겹)과 각도, 띠철근 호(층 CS-RBAR-MAJR ARC)의 반지름
  - 마크 풍선(RB_NO)·재료표: 다발을 이루는 마크(풍선 지시선이 두 반지름 점을 모두 가리키는 마크들) — 기둥 주철근 = 직경이 가장 크고 길이가 기둥보다 긴 마크
  - 정면도: 기둥 철근 선(수직 MAJR 선)의 가장 아래 y = 철근 아래 끝 (EL 기준은 구조읽기.json)
형상: 수직 직선 A(재료표 치수 첫 값). 끝 상세(다리·꺾임)는 도면만으로 확정 안 되는 부분을 점검표에 남긴다(추정 금지).
다발 순서: data/column_bundle_rules.json (사용자 결정 전까지 가정값, 점검표에 표시).
사용: python column_rebar.py <구조읽기.json> <교각 dxf> <입력.3dm> <출력.3dm> <점검 json>"""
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
import text_table_reader as TTR  # noqa: E402
import coupler_spec as CPL  # noqa: E402
import shape_icons as SI  # noqa: E402

KDS = json.loads((HERE.parent / "data" / "bend_radius_kds.json").read_text(encoding="utf-8"))["by_designation"]
BRULE = HERE.parent / "data" / "column_bundle_rules.json"


class _Pal(dict):
    """직경 번호에서 색을 정한다(직경 문자열을 코드에 쓰지 않음)."""
    def get(self, k, d=None):
        n = int("".join(c for c in str(k) if c.isdigit()) or 0)
        return ((n * 37) % 200 + 50, (n * 91) % 200 + 50, (n * 53) % 200 + 50, 255)


def dia_num(s):
    return float("".join(c for c in s if c.isdigit()))


def P3(x, y, z):
    return R.Point3d(x, y, z)


def read(S, dxf):
    st = S["structure"]
    issues, notes = [], []
    msp = ezdxf.readfile(dxf).modelspace()
    ents = list(msp)
    rad = st["columns"][0]["diameter_drawn"] / 2.0
    # 단면 중심: 콘크리트 호(반지름 rad)별로 철근 점 수를 세어 가장 많은 것
    cands = collections.defaultdict(int)
    dots = []
    for e in ents:
        if e.dxftype() == "INSERT" and e.dxf.layer == "CS-RBAR-MAJR" and e.dxf.name == "CSBSEC1":
            dots.append((e.dxf.insert[0], e.dxf.insert[1]))
    arcs = {(round(e.dxf.center[0]), round(e.dxf.center[1])) for e in ents if e.dxftype() == "ARC" and e.dxf.layer == "CS-CONC-MAJR" and abs(e.dxf.radius - rad) < 0.5}
    best = None
    for (cx, cy) in arcs:
        n = sum(1 for x, y in dots if math.hypot(x - cx, y - cy) < rad)
        if best is None or n > best[0]:
            best = (n, cx, cy)
    if best is None or best[0] == 0:
        return dict(issues=["기둥 단면(콘크리트 호 + 철근 점)을 못 찾음 — 멈춤"])
    n_dots, cx, cy = best
    pts = [(math.hypot(x - cx, y - cy), math.degrees(math.atan2(y - cy, x - cx))) for x, y in dots if math.hypot(x - cx, y - cy) < rad]
    # 반지름 묶음
    rs = sorted(r for r, a in pts)
    groups = []
    for r in rs:
        if groups and r - groups[-1][-1] < 15:
            groups[-1].append(r)
        else:
            groups.append([r])
    ring_r = [sum(g) / len(g) for g in groups]
    ring_n = [len(g) for g in groups]
    # 띠철근 호 반지름(철근 층 ARC)
    hoop_r = sorted({round(e.dxf.radius, 1) for e in ents if e.dxftype() == "ARC" and e.dxf.layer == "CS-RBAR-MAJR" and abs(e.dxf.center[0] - cx) < 2 and abs(e.dxf.center[1] - cy) < 2})
    # 각도(바깥 겹 기준)
    outer = [a for r, a in pts if abs(r - ring_r[-1]) < 15]
    ang = sorted(a % 360.0 for a in outer)
    # 재료표·풍선
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    icons = SI.icon_codes(dxf)                                # 번호 아래 모양 기호(사용자 결정 D3: 형상은 기호를 참조)
    hdr = {}
    for r_ in TTR.read_tables(dxf):                           # 머리글 위치 기준 열(A·B·C·R …) — 마지막으로 읽힌 완전한 행을 사용
        if "R" in r_["dims"] or r_["mark"] not in hdr:
            hdr[r_["mark"]] = r_["dims"]
    bal = {}
    for e in ents:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1"):
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            if abs(e.dxf.insert[0] - cx) < 4000 and abs(e.dxf.insert[1] - cy) < 2500:
                bal[a.get("RB_NO")] = (e.dxf.insert[0], e.dxf.insert[1], a.get("RB_DIA"))
    # 풍선 지시선이 두 겹 점을 모두 가리키는 마크 = 다발 구성 마크
    hit = collections.defaultdict(set)
    for e in ents:
        if e.dxftype() == "LINE":
            for a, b in ((e.dxf.start, e.dxf.end), (e.dxf.end, e.dxf.start)):
                for (x, y) in dots:
                    if math.hypot(a[0] - x, a[1] - y) < 60 and math.hypot(b[0] - cx, b[1] - cy) > rad * 1.3:
                        for mk, (bx, by, dd) in bal.items():
                            if math.hypot(b[0] - bx, b[1] - by) < 700:
                                hit[mk].add(round(min(ring_r, key=lambda q: abs(q - math.hypot(x - cx, y - cy)))))
    bundle = sorted(mk for mk, rr in hit.items() if len(rr) >= len(ring_r) and len(ring_r) >= 2)
    # 안팎 순서: 풍선과 같은 높이의 착지점에서 나온 지시선 끝점(철근 점)의 반지름 = 그 마크가 있는 겹(도면 읽기). 마크마다 한 겹으로 갈릴 때만 씀.
    diml = [(e.dxf.start, e.dxf.end) for e in ents if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML"]
    mark_ring = {}
    for mk in bundle:
        bx, by, dd = bal[mk]
        rs_ = []
        for a, b in diml:
            for (p_, q_) in ((a, b), (b, a)):
                if abs(p_[1] - by) < 5 and abs(p_[0] - bx) < 3500 and abs(q_[1] - p_[1]) > 5:
                    nd_ = min(dots, key=lambda t_: math.hypot(q_[0] - t_[0], q_[1] - t_[1]))                # 끝점에서 가장 가까운 점 하나(두 겹이 45 mm 밖에 안 떨어져 여러 점을 잡으면 안 됨)
                    if math.hypot(q_[0] - nd_[0], q_[1] - nd_[1]) < 60 and math.hypot(nd_[0] - cx, nd_[1] - cy) < rad:
                        rs_.append(round(min(ring_r, key=lambda q: abs(q - math.hypot(nd_[0] - cx, nd_[1] - cy)))))
        if rs_ and len(set(rs_)) == 1:
            mark_ring[mk] = rs_[0]
    order_draw = None
    if bundle and len(mark_ring) == len(bundle) and len(set(mark_ring.values())) == len(bundle):
        order_draw = sorted(bundle, key=lambda m: -mark_ring[m])                  # 바깥(반지름 큰 겹) → 안쪽
    return dict(issues=issues, notes=notes, section_center=(cx, cy), ring_r=ring_r, ring_n=ring_n, hoop_r=hoop_r, angles=ang, bundle=bundle, rows=rows, hdr=hdr, icons=icons, bal=bal, dots=len(dots), order_draw=order_draw, mark_ring=mark_ring)


def fillet(pts, Rc):
    pc = R.PolyCurve()
    cur = pts[0]
    total = 0.0
    for i in range(1, len(pts) - 1):
        a, p, b = pts[i - 1], pts[i], pts[i + 1]
        u1 = (p.X - a.X, p.Y - a.Y, p.Z - a.Z); l1 = math.sqrt(sum(c * c for c in u1)); u1 = tuple(c / l1 for c in u1)
        u2 = (b.X - p.X, b.Y - p.Y, b.Z - p.Z); l2 = math.sqrt(sum(c * c for c in u2)); u2 = tuple(c / l2 for c in u2)
        A_ = P3(p.X - u1[0] * Rc, p.Y - u1[1] * Rc, p.Z - u1[2] * Rc)
        B_ = P3(p.X + u2[0] * Rc, p.Y + u2[1] * Rc, p.Z + u2[2] * Rc)
        C_ = (A_.X + B_.X - p.X, A_.Y + B_.Y - p.Y, A_.Z + B_.Z - p.Z)
        v = (p.X - C_[0], p.Y - C_[1], p.Z - C_[2]); lv = math.sqrt(sum(c * c for c in v))
        M_ = P3(C_[0] + v[0] / lv * Rc, C_[1] + v[1] / lv * Rc, C_[2] + v[2] / lv * Rc)
        if A_.DistanceTo(cur) > 1e-6:
            pc.Append(R.LineCurve(cur, A_)); total += A_.DistanceTo(cur)
        arc = R.Arc(A_, M_, B_)
        pc.Append(arc.ToNurbsCurve()); total += arc.Length
        cur = B_
    pc.Append(R.LineCurve(cur, pts[-1])); total += cur.DistanceTo(pts[-1])
    return pc, total


def build(S, dxf, base3dm, out3dm, chk_json):
    info = read(S, dxf)
    issues = list(info.get("issues", []))
    if "ring_r" not in info:
        Path(chk_json).write_text(json.dumps(dict(issues=issues), ensure_ascii=False, indent=1), encoding="utf-8")
        return dict(issues=issues)
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    yb, yt = S["evidence"]["기초 아래 y / 위 y(도면)"]
    el0 = st["EL"]["footing_bottom"]
    cols = st["columns"]
    rows = info["rows"]
    # 정면도에서 기둥 철근 선(수직 MAJR)의 가장 아래 y: 철근이 그려진 기둥(수직선 수가 가장 많은 쪽)
    msp = ezdxf.readfile(dxf).modelspace()
    best = None
    for c in cols:
        x0, x1 = c["x_out"]
        vs = [e for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-RBAR-MAJR" and abs(e.dxf.start[0] - e.dxf.end[0]) < 1 and x0 - 20 <= e.dxf.start[0] <= x1 + 20 and yb - 5 <= min(e.dxf.start[1], e.dxf.end[1]) and max(e.dxf.start[1], e.dxf.end[1]) <= c["y_top_drawn"] + 3000]
        if best is None or len(vs) > best[0]:
            best = (len(vs), min(min(e.dxf.start[1], e.dxf.end[1]) for e in vs) if vs else None)
    if best is None or best[1] is None:
        issues.append("정면도에서 기둥 철근 선을 못 찾음 — 철근 아래 끝 높이를 정할 수 없음")
        z0 = None
    else:
        z0 = best[1] - yb                                           # 기초 아래 기준 높이
    # 마크: 다발 구성(풍선 지시) 중 직경 최대·길이가 가장 긴 것들
    brules = json.loads(BRULE.read_text(encoding="utf-8")) if BRULE.exists() else {}
    bundle = info["bundle"]
    if not bundle:
        issues.append("다발 구성 마크를 풍선 지시선에서 못 찾음")
    m3 = R.File3dm.Read(str(base3dm))
    root = next(l for l in m3.Layers if str(l.ParentLayerId) == "00000000-0000-0000-0000-000000000000")

    def layer(path, color):
        parent = root
        idx = None
        for nm in path:
            ex = next((l for l in m3.Layers if l.Name == nm and l.ParentLayerId == parent.Id), None)
            if ex is None:
                ex = R.Layer(); ex.Name = nm; ex.ParentLayerId = parent.Id; ex.Color = color
                i = m3.Layers.Add(ex); ex = m3.Layers[i]
            parent = ex
            idx = ex.Index
        return idx
    check = dict(issues=issues, built={}, deviations=[], assumptions=[], section=dict(center=info["section_center"], ring_r=info["ring_r"], ring_n=info["ring_n"], hoop_r=info["hoop_r"], bundle=bundle, z0_above_footing_bottom=z0, dots=info["dots"]))
    if z0 is None or not bundle:
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        return check
    order = info.get("order_draw") or brules.get("outer_to_inner") or sorted(bundle, key=lambda m: -rows[m]["L_mm"])        # 1순위 도면 지시선, 2순위 규칙 파일, 3순위 가정(긴 마크가 바깥)
    if info.get("order_draw"):
        check["assumptions"].append("다발 안팎 순서 %s: 도면 풍선 지시선이 가리키는 겹(반지름 %s)에서 읽음(규칙 파일 값 %s 보다 도면 우선)" % (order, info["mark_ring"], brules.get("outer_to_inner")))
        if brules.get("outer_to_inner") and list(brules["outer_to_inner"]) != order:
            check["deviations"].append(dict(mark=",".join(bundle), built=order, table=brules["outer_to_inner"], reason="규칙 파일(사용자 결정 B-8)의 안팎 순서와 도면 지시선이 다름 — 도면(사용자 2026-11-13 지적) 을 따름"))
    elif not brules.get("outer_to_inner"):
        check["assumptions"].append("다발 안팎 순서 %s: 도면 풍선 지시선이 두 겹 점을 모두 가리켜 확정 못 함 — 재료표 길이가 긴 마크를 바깥으로 가정(data/column_bundle_rules.json 에 outer_to_inner 를 적으면 그 값 사용)" % order)
    # 사용자 규칙(2026-11-13): 기초 안으로 곡선(굽힘 반지름 R + 다리 C)으로 밖으로 꺾이는 철근이 바깥, 직선 철근이 안쪽 — 그래야 서로 간섭하지 않는다.
    #   이 기하 규칙이 도면 지시선·규칙 파일 순서보다 먼저다(다발 마크 중 일부만 밖으로 꺾일 때). 표 머리글의 R·C 열이 있고 호 전개 길이 B = π/2·R 이면 '밖으로 꺾임'.
    def bends_out(mk_):
        hd_ = info["hdr"].get(mk_, {})

        def v_(k_):
            t_ = hd_.get(k_)
            if t_ is None:
                return None
            t_ = t_.replace(",", "")
            try:
                return float(t_) * 1000.0 if "." in t_ else float(t_)
            except ValueError:
                return None
        Rb_, Cl_, B_ = v_("R"), v_("C"), v_("B")
        return bool(Rb_ and Cl_ and B_ and abs(B_ - math.pi / 2 * Rb_) < 3)
    bo_ = {m_: bends_out(m_) for m_ in bundle}
    if any(bo_.values()) and not all(bo_.values()):
        order2 = sorted(order, key=lambda m_: (0 if bo_[m_] else 1, order.index(m_)))
        check["assumptions"].append("다발 안팎 순서 %s: 밖으로 곡선 꺾임 철근(%s)이 바깥, 직선 철근이 안쪽(사용자 규칙 2026-11-13, 간섭 방지)" % (order2, [m_ for m_ in order2 if bo_[m_]]))
        if order2 != order:
            check["deviations"].append(dict(mark=",".join(bundle), built=order2, table=order, reason="도면 지시선·규칙 파일 순서와 다름 — 곡선 꺾임 철근 바깥 규칙을 따름"))
        order = order2
    hoop_r = info["hoop_r"][0] if info["hoop_r"] else None
    d_main = dia_num(rows[order[0]]["dia"])
    # 반지름: 바깥 = 띠철근 안쪽 면 - d/2, 안쪽 = 바깥 - d (맞닿게). 띠철근 호 반지름이 없으면 도면 점 반지름
    ring_draw = info["ring_r"]
    d_hoop = None
    hm = [m for m, r in rows.items() if m.startswith("P") and r["dia"].startswith("H") and m not in bundle]
    if hoop_r and hm:
        d_hoop = dia_num(rows[hm[0]]["dia"])
        r_out = hoop_r - d_hoop / 2.0 - d_main / 2.0
    else:
        r_out = ring_draw[-1]
    rr = {order[0]: r_out}
    for k, mk in enumerate(order[1:], 1):
        rr[mk] = r_out - k * (dia_num(rows[mk]["dia"]) + dia_num(rows[order[k - 1]]["dia"])) / 2.0
    check["section"]["bar_center_R"] = rr
    check["section"]["drawn_ring_R"] = ring_draw
    pal = _Pal()
    # 기초 하부 철근망 위에 얹기: 기둥 철근 아래 끝(호 바닥) 중심 >= 망 윗면 + 자기 반지름 (도면 높이는 철근 지름을 반영하지 않으므로 규칙으로 보정)
    if len(sys.argv) > 6 and Path(sys.argv[6]).exists():
        fchk = json.loads(Path(sys.argv[6]).read_text(encoding="utf-8"))
        lv = fchk.get("levels_z_above_footing_bottom", {})
        bot = [(v, k_) for k_, v in lv.items() if k_.startswith("bot-")]
        if bot:
            fmarks = [m_ for m_, b_ in fchk["built"].items()]
            ld_ = fchk.get("layer_dia", {}).get("bot")
            if ld_:
                d_bot = max(ld_)                                # 기초 점검 파일에 적힌 하부 철근 겹 지름(도면 재료표에서 읽은 값)
            else:
                d_bot = max([dia_num(r_["dia"]) for m_, r_ in rows.items() if m_.startswith("B")] or [0.0])   # 옛 점검 파일: 기초 마크 중 최대 지름
            mat_top = max(v for v, k_ in bot) + d_bot / 2.0
            d_p = dia_num(rows[order[0]]["dia"])
            z_min = mat_top + d_p / 2.0
            if z0 < z_min:
                check.setdefault("adjust", []).append("기둥 철근 아래 끝 높이 %.1f → %.1f (기초 하부 철근망 윗면 %.1f + 반지름)" % (z0, z_min, mat_top))
                z0 = z_min
                check["section"]["z0_above_footing_bottom"] = z0
    # 커플러(사용자 2026-11-13): 도면 '커플러 규격' 표(직경별 외경 D·체결후 길이 L)와 상세도 외곽선으로 커플러를 만들고, 커플러 개수가 적힌 직경의 주철근(다발)에 철근 하나당 하나씩 넣는다.
    #   기본 = 정면 가운데(철근 길이의 중앙), 사용자가 도면-모델 검토에서 '지그재그'(철근마다 위·아래로 번갈아) 또는 '넣지 않음'을 고르면 그대로(overrides.json 의 coupler_mode).
    cpl_spec = {}
    try:
        cpl_spec = CPL.read(dxf)
    except Exception as ex_:
        check["issues"].append("커플러 규격을 못 읽음(%s) — 커플러 없이 만듦" % ex_)
    try:
        cpl_rules = json.loads(Path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "coupler_rules.json")).read_text(encoding="utf-8"))
    except Exception:
        cpl_rules = dict(spacing_mm=6000.0, min_spacing_mm=5800.0, zigzag_mm=600.0)
    z_col_top = el0 + (cols[0]["y_top_drawn"] - S["evidence"]["기초 아래 y / 위 y(도면)"][0]) + (st.get("break_offset_above_column") or 0.0)      # 기둥 윗면(코핑 아랫면 높이) — 커플러가 코핑에 걸리는지 판정
    cpl_mode, cpl_zig = "mid", float(cpl_rules.get("zigzag_mm", 600.0))
    ovp_ = os.environ.get("DECISION_OVERRIDES")
    if ovp_ and os.path.exists(ovp_):
        try:
            ov_ = json.loads(Path(ovp_).read_text(encoding="utf-8"))
            cpl_mode = ov_.get("coupler_mode", cpl_mode)
            cpl_zig = float(ov_.get("coupler_zigzag_mm", cpl_zig))
        except Exception:
            pass
    couplers = []
    cpl_clamp = []
    nloc = len(info["angles"])
    for ci, c in enumerate(cols, 1):
        cxm = c["center_x"] - cl
        for mk in order:
            row = rows[mk]
            d = dia_num(row["dia"])
            Rc = KDS[str(int(round(d)))]["min_center_R"]
            hd = info["hdr"].get(mk, {})
            def hv(k):
                v_ = hd.get(k)
                if v_ is None:
                    return None
                v_ = v_.replace(",", "")
                return float(v_) * 1000.0 if "." in v_ else float(v_)
            A = hv("A") or (row["dims"][0] if row["dims"] else row["L_mm"])
            Rb, Cl = hv("R"), hv("C")                                # 머리글 열: R = 굽힘 반지름, C = 다리 길이 (B = 호 전개 길이 π/2·R)
            icon = info["icons"].get(mk)
            B = row["dims"][1] if len(row["dims"]) > 1 and row["type"] == "IV" and icon not in ("A00",) else 0.0      # 기호가 직선(A00)이면 다리 없음
            for k, a_deg in enumerate(info["angles"], 1):
                a = math.radians(a_deg)
                x, y = cxm + rr[mk] * math.cos(a), rr[mk] * math.sin(a)
                z = el0 + z0
                if Rb and Cl and hv("B") and abs(hv("B") - math.pi / 2 * Rb) < 3:
                    ox, oy = math.cos(a), math.sin(a)                # 아래 끝: 호 R + 다리 C, 바깥쪽(가정)
                    pts = [P3(x + ox * (Rb + Cl), y + oy * (Rb + Cl), z), P3(x, y, z), P3(x, y, z + Rb + A)]
                    crv, ln = fillet(pts, Rb)
                    ln_note = True
                else:
                    pts = [P3(x, y, z), P3(x, y, z + A)]
                    if B:
                        ix, iy = -math.cos(a), -math.sin(a)
                        pts = [P3(x + ix * B, y + iy * B, z), P3(x, y, z), P3(x, y, z + A)]
                        crv, ln = fillet(pts, Rc)
                    else:
                        crv, ln = R.LineCurve(pts[0], pts[1]), A
                tabd = cpl_spec.get("table", {}).get(int(round(d))) if cpl_spec else None
                use_cpl = bool(tabd and tabd.get("주철근") and cpl_mode != "none" and mk in bundle and math.ceil(row["L_mm"] / cpl_rules["spacing_mm"]) - 1 >= 1)   # 이음 수 = ceil(L/6 m) − 1 (사용자 2026-12-08)
                if use_cpl:
                    Lc = tabd["L"]
                    ztop_ = pts[-1].Z
                    bent_ = bool(Rb and Cl and hv("B") and abs(hv("B") - math.pi / 2 * Rb) < 3)
                    z_first = z + max(Rb if bent_ else 0.0, float(cpl_rules.get("first_stub_mm", 300.0)))      # 첫 커플러: 발(굽힘 호)이 끝나는 곳 바로 위(발이 없으면 아래 토막 first_stub_mm)
                    K = math.ceil(row["L_mm"] / cpl_rules["spacing_mm"]) - 1        # 이음 수 = ceil(표 길이 ÷ 6 m) − 1 (사용자 2026-12-08). 도면 '주철근 커플러 개수'와 다르면 편차로 기록
                    sp_ = cpl_rules["spacing_mm"]
                    z_top_c = ztop_ - 50.0 - Lc                                 # 맨 위 커플러: 철근 위 끝(코핑 안쪽) 50 mm 앞 — 여기서 아래로 6 m 간격(위→아래)
                    while z_top_c - (K - 1) * sp_ < z_first and sp_ - 100 >= cpl_rules["min_spacing_mm"]:
                        sp_ -= 100                                              # 아래가 모자라면 간격을 5.8 m 까지 줄임
                    zs_ = [z_top_c - (K - 1 - j) * sp_ for j in range(K)]       # 아래→위 순서로 저장, 커플러 j 가 차지하는 구간 [zs_, zs_+Lc]
                    if zs_[0] < z_first:                                         # 그래도 모자라면 맨 아래 커플러를 첫 위치까지 올림(개수는 도면과 맞춤, 위치는 현장 조정)
                        zs_[0] = z_first
                        cpl_clamp.append(mk)
                    sg_ = 1.0 if ((k + order.index(mk)) % 2 == 0) else -1.0
                    bounds_ = [("lo", None)]
                    lower = list(pts[:-1]) + [P3(x, y, zs_[0])]
                    crv0, ln0 = (fillet(lower, Rb if bent_ else Rc) if len(lower) > 2 else (R.LineCurve(lower[0], lower[1]), lower[0].DistanceTo(lower[1])))
                    segs_ = [(crv0, ln0)]
                    for j in range(1, K):
                        segs_.append((R.LineCurve(P3(x, y, zs_[j - 1] + Lc), P3(x, y, zs_[j])), zs_[j] - zs_[j - 1] - Lc))
                    segs_.append((R.LineCurve(P3(x, y, zs_[-1] + Lc), pts[-1]), ztop_ - zs_[-1] - Lc))
                    for j, (cc_, ln_) in enumerate(segs_):
                        att2 = R.ObjectAttributes()
                        att2.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
                        occ2 = "c%d-%03d%s" % (ci, k, chr(97 + j))
                        att2.Name = "%s-RC-%s-%s" % (root.Name, mk, occ2)
                        att2.SetUserString("id", att2.Name)
                        for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", occ2), ("host", root.Name + "-CL"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기둥"), ("column", ci)):
                            att2.SetUserString(a_, str(v_))
                        if j == 0:
                            att2.SetUserString("coupler_mm", "%.1f" % (Lc * K))        # 커플러들이 차지한 길이(철근 하나당 한 번)
                        m3.Objects.Add(cc_, att2)
                    for j in range(K):
                        zc_ = zs_[j] + Lc / 2.0
                        couplers.append(dict(mark=mk, column=ci, k=k, occ="c%d-%03d" % (ci, k), a=chr(97 + j), b=chr(98 + j), x=round(x, 2), y=round(y, 2), z=round(zc_, 2), L=Lc, D=tabd["D"], dia=row["dia"], par=(k + order.index(mk) + j) % 2, spacing=sp_))
                        attc = R.ObjectAttributes()                              # 라이노 모델용 커플러: 철근 축 위의 짧은 중심선(파이프 = 원통 근사). 뷰어·OBJ 는 상세도 외곽선 회전체를 따로 쓴다.
                        attc.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
                        attc.Name = "%s-CPL-%s-c%d-%03d-%d" % (root.Name, mk, ci, k, j)
                        attc.SetUserString("id", attc.Name)
                        for a_, v_ in (("mark", "CPL"), ("dia", "D%d" % round(tabd["D"])), ("shape", "COUPLER"), ("occurrence", "c%d-%03d-%d" % (ci, k, j)), ("host", root.Name + "-CL"), ("member", "기둥"), ("column", ci), ("coupler_of", mk), ("length_mm", "%.1f" % Lc)):
                            attc.SetUserString(a_, str(v_))
                        m3.Objects.Add(R.LineCurve(P3(x, y, zs_[j]), P3(x, y, zs_[j] + Lc)), attc)
                    b = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], model_L=round(sum(l_ for _, l_ in segs_) + Lc * K, 1), table_n=row["n"]))
                    b["count"] += 1
                    continue
                att = R.ObjectAttributes()
                att.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
                occ = "c%d-%03d" % (ci, k)
                att.Name = "%s-RC-%s-%s" % (root.Name, mk, occ)
                att.SetUserString("id", att.Name)
                for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", occ), ("host", root.Name + "-CL"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기둥"), ("column", ci)):
                    att.SetUserString(a_, str(v_))
                m3.Objects.Add(crv, att)
                b = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], model_L=round(ln, 1), table_n=row["n"]))
                b["count"] += 1
    for mk, b in check["built"].items():
        b["match_count"] = b["count"] == b["table_n"]
        r = rows[mk]
        if abs(b["model_L"] - b["table_L"]) > 2:
            check["deviations"].append(dict(mark=mk, table_L=b["table_L"], model_L=b["model_L"], table_dims=r["dims"], reason="끝 상세(꺾임·다리)가 도면만으로 확정 안 되어 직선 A%s 만 만듦" % (" + 다리 B" if r["type"] == "IV" else "")))
    check["issues"].append("띠철근 P3·P4·십자 보강 P5: 구간(7@150·32@150 …)이 도면에서 절단 표시로 압축돼 높이 구간 배치를 확정하지 못해 이번 판에 만들지 않음")
    if couplers:
        prof = cpl_spec.get("profile") or []
        Path(os.path.join(os.path.dirname(str(chk_json)), "커플러.json")).write_text(json.dumps(dict(mode=cpl_mode, zigzag_mm=cpl_zig, profile=prof, couplers=couplers), ensure_ascii=False), encoding="utf-8")
        check["assumptions"].append("커플러 %d개(주철근 철근마다 간격 규칙으로 여러 개, 배치 = %s%s): 규격은 도면 커플러 규격 표(외경 D·체결후 길이 L), 모양은 상세도 외곽선을 직경별로 늘려 만듦. 철근은 커플러 위치에서 나뉨" % (len(couplers), {"mid": "6 m 간격(기본)", "zigzag": "지그재그", "none": "없음"}.get(cpl_mode, cpl_mode), (" ±%g mm" % cpl_zig) if cpl_mode == "zigzag" else ""))
        check["couplers"] = dict(count=len(couplers), mode=cpl_mode, spec={str(k_): v_ for k_, v_ in cpl_spec.get("table", {}).items() if v_.get("주철근")})
        if cpl_clamp:
            check["deviations"].append(dict(mark="커플러", built=len(cpl_clamp), table="위→아래 6 m 간격", reason="철근이 모자라 맨 아래 커플러를 위로 올린 철근 %d개 — 위치는 현장에서 조정" % len(cpl_clamp)))
        tn_ = [v_.get("주철근") for v_ in cpl_spec.get("table", {}).values() if v_.get("주철근")]
        if tn_ and len(couplers) != int(tn_[0]) and cpl_mode != "none":
            check["deviations"].append(dict(mark="커플러", built=len(couplers), table=int(tn_[0]), reason="도면 '주철근 커플러 개수'와 다름(간격 %g m 규칙 계산 결과 %d개)" % (couplers[0]["spacing"] / 1000.0, len(couplers))))
        else:
            check["assumptions"].append("커플러 개수 %d개 = 도면 '주철근 커플러 개수'와 일치(철근 표 길이 ÷ %g m + 1, 첫 커플러는 철근 아래 발 바로 위)" % (len(couplers), cpl_rules["spacing_mm"] / 1000.0))
    m3.Write(str(out3dm), 7)
    Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    return check


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(build(S, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]), ensure_ascii=False, indent=1))
