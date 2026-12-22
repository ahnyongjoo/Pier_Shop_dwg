# -*- coding: utf-8 -*-
"""현장타설말뚝 + 기둥 철근망(원형) 철근 중심선 생성 — 마크 이름·교량 값은 코드에 없다(2026-11-16).
입력(모두 도면에서 읽음):
  - 구조읽기.json(struct_read): 기둥(말뚝) 중심 x, 말뚝 하단 EL, 기둥 윗 EL(말뚝+기둥 높이)
  - 철근 재료표(교각별 행: 형식·직경·개수·A·B·C·D·R·L) + 범례 블록 모양 → pile_roles.roles()
  - 철근 변화치수표: 띠철근 구간 길이·개수(Z·N), H5·H6·H7, 타이 개수 N5
  - 기둥 단면도: 링 반지름·점 수(read_section_rings), 풍선 지시선이 가리키는 링(read_ring_assignment), 타이 선 오프셋(read_section_lines),
    윗끝 오프셋(read_top_offset), 아랫끝 피복(read_bottom_cover), 주철근 끝 차이(read_axial_ends), 타이 간격(read_tie_spacing)
생성 규칙(사용자 확정 규칙을 역할 기반으로 옮김):
  main_outer/main_inner  링 위 단면 점마다 직선 1개(철근망 윗끝 = 기둥 윗면 + 윗끝 오프셋, 아랫끝 = 말뚝 하단 + 아랫끝 피복, 짧은 쪽은 도면 정면도 차이만큼)
  hoop/hoop_overlap      원(이음 틈 B 가 표에 있으면 틈 + 커플러 몸체를 생성, 없으면 닫힌 원) — 변화치수표 구간(Z,N)을 윗끝 H6 아래부터 이어 붙임, 일정 간격으로 겹침 구간 원
  lap_half               표 간격(300 등 큰 간격) 구간 위치마다 겹친 반원 2개(180°+J/R) + 끝 다리 B, 이음 위치는 세트마다 90° 돌림
  tie_hooked             타이: 단면 # 자 직선(오프셋), 양 끝이 띠철근 위에서 바깥으로 넘어 수직 평면에서 아래로 걸림(각도 = 호 길이 B/R 로 표에서 계산, 없으면 90/135)
  bottom_bar             저부철근: 철근망 최하단에 지름 방향, 양 끝 위로 B, 주철근 각도(링 점 수 등분의 처음 4방향)
  spacer_u               피복유지철근: U자, 기둥당 개수 = 표 개수 / 기둥 수, 같은 간격 등분
사용: python pile_column_rebar.py <구조읽기.json> <도면 폴더(복원세트)> <입력 3dm> <출력 3dm> <점검 json>"""
import rebar_colors as RC
import collections
import json
import math
import os
import sys
from pathlib import Path

import rhino3dm as R

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import anchor_len as AL  # noqa: E402
import drawing_reader as DR  # noqa: E402
import pile_roles as PR  # noqa: E402
import shape_from_block as SB  # noqa: E402


def P3(x, y, z):
    return R.Point3d(x, y, z)


def dia_num(s):
    return float("".join(c for c in (s or "0") if c.isdigit()) or 0)


def wrap_end(off, ang_deg, tail, R_hoop, r_wrap, mirror):
    """타이 한쪽 끝(국소 좌표: 직선은 y=off, x 방향, 높이 +r_wrap = 띠철근 바로 위). 직선이 띠철근 중심선(반지름 R_hoop)과 만나는 점 위에서 수직 평면(x–z)으로 띠철근을 넘어
    바깥(+x)으로 ang_deg 만큼 감아 내려가고 tail 만큼 뻗는다(사용자 확정 규칙 2: 위→아래, 바깥). mirror=True 면 왼쪽 끝. 반환 (x, y, dz) 목록, [0] = 직선 끝점."""
    xh = math.sqrt(max(R_hoop * R_hoop - off * off, 0.0))
    pts = []
    n = max(2, int(ang_deg / 10.0))
    for k in range(n + 1):
        phi = math.pi / 2 - math.radians(ang_deg) * k / n
        pts.append((xh + r_wrap * math.cos(phi), off, r_wrap * math.sin(phi)))
    (x0, _, z0), (x1, _, z1) = pts[-2], pts[-1]
    L = math.hypot(x1 - x0, z1 - z0)
    pts.append((x1 + (x1 - x0) / L * tail, off, z1 + (z1 - z0) / L * tail))
    if mirror:
        pts = [(-x, y, z) for x, y, z in pts]
    return pts


RULES = json.loads(Path(os.path.join(HERE, "..", "data", "pile_rebar_rules.json")).read_text(encoding="utf-8"))


def build(struct_json, folder, in3dm, out3dm, chk_json):
    S = json.loads(Path(struct_json).read_text(encoding="utf-8"))
    st = S["structure"]
    ev = S["evidence"]
    cl = ev["교각 중심선 x(정면도)"]
    cols = st["columns"]
    pier = os.environ.get("PIER_NAME") or st.get("pile_table_row", {}).get("pier")
    el_pb = st["EL"]["footing_bottom"]
    col_top = el_pb + cols[0]["height_dim"]                       # 말뚝 하단 + (H1+H2) = 기둥 윗면
    issues, assumptions, deviations = [], [], []
    check = dict(issues=issues, assumptions=assumptions, deviations=deviations, built={})
    d = DR.discover(folder)
    need = ("section", "variation", "tables")
    for k in need:
        if not d.get(k):
            issues.append("기둥·말뚝 %s 도면을 못 찾음 — 기둥·말뚝 철근을 만들지 않음" % {"section": "단면", "variation": "철근 변화치수표", "tables": "재료표"}[k])
    if issues:
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        m = R.File3dm.Read(str(in3dm))
        m.Write(str(out3dm), 7)
        return check
    f18 = d["section"][0]
    f19 = d["variation"][0]
    f_tab = d["tables"]
    var = DR.read_variation_table(f19)
    mt = DR.read_material_tables(f_tab)
    legend = SB.read(f_tab[0])
    if pier not in mt or pier not in var:
        issues.append("교각 %s 의 재료표·변화치수표 행을 못 읽음" % pier)
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        R.File3dm.Read(str(in3dm)).Write(str(out3dm), 7)
        return check
    rows = mt[pier]
    v = var[pier]
    role = PR.roles(rows, legend)
    by_role = {}
    for m_, r_ in role.items():
        by_role.setdefault(r_, []).append(m_)
    mo = (by_role.get("main_outer") or [None])[0]
    mi = (by_role.get("main_inner") or [None])[0]
    pair = (mo, mi) if mo and mi else ("P1", "P2")   # 단면 주철근 풍선 마크 = 재료표 역할의 바깥·안쪽 주철근
    ring = DR.read_section_rings(f18)
    assign = DR.read_ring_assignment(f18, pair)
    ties = DR.read_section_lines(f18)
    top_off = DR.read_top_offset(f18)
    bot_cov = DR.read_bottom_cover(f18)
    ax = DR.read_axial_ends(f18, pair)
    tie_sp = DR.read_tie_spacing(f18)
    n_ax = ring["n"]
    hp = (by_role.get("hoop") or [None])[0]
    ho = (by_role.get("hoop_overlap") or [None])[0]
    lh = (by_role.get("lap_half") or [None])[0]
    th = (by_role.get("tie_hooked") or [None])[0]
    bb = (by_role.get("bottom_bar") or [None])[0]
    sp = (by_role.get("spacer_u") or [None])[0]
    check["roles"] = {m: r for m, r in role.items()}
    DENSE = RULES["dense_gap_mm"]["값"]
    STAG = RULES["lap_stagger_deg"]["값"]
    BB = RULES["bottom_bar"]
    TIE_EXT = RULES["tie_extend_below_mm"]["값"]
    HOOK_A = RULES["hook_right_angle_deg"]["값"]
    check["rules_used"] = {k: RULES[k] for k in ("dense_gap_mm", "lap_stagger_deg", "bottom_bar", "tie_extend_below_mm", "hook_right_angle_deg", "spacer_u")}
    check["drawing_values"] = dict(ring_n=n_ax, r_inner=ring["r_inner"], r_outer=ring["r_outer"], top_offset=top_off, bottom_cover=bot_cov, tie_spacing=tie_sp, axial=ax)
    m3 = R.File3dm.Read(str(in3dm))
    root = next(l for l in m3.Layers if str(l.ParentLayerId) == "00000000-0000-0000-0000-000000000000")

    def layer(path, color=(60, 60, 60, 255)):
        parent = root
        idx = None
        for nm in path:
            ex = next((l for l in m3.Layers if l.Name == nm and l.ParentLayerId == parent.Id), None)
            if ex is None:
                ex = R.Layer()
                ex.Name = nm
                ex.ParentLayerId = parent.Id
                ex.Color = color
                i = m3.Layers.Add(ex)
                ex = m3.Layers[i]
            parent = ex
            idx = ex.Index
        return idx

    cnt = {}

    def add(crv, mk, occ, ci, extra=None, set_unit=True):
        r_ = rows[mk]
        att = R.ObjectAttributes()
        att.LayerIndex = layer(["철근", "중심선"])
        att.Name = "%s-RC-%s-%s" % (root.Name, mk, occ)
        att.SetUserString("id", att.Name)
        for a_, v_ in (("mark", mk), ("dia", r_["dia"]), ("shape", r_["shape"]), ("occurrence", occ), ("host", root.Name + "-CL"), ("design_length", "%.3f" % r_["L"]),
                       ("member", "기둥"), ("column", ci), ("row", role.get(mk, ""))):
            att.SetUserString(a_, str(v_))
        for a_, v_ in (extra or {}).items():
            att.SetUserString(a_, str(v_))
        att.ColorSource = R.ObjectColorSource.ColorFromObject                  # 철근 직경별 색(data/rebar_color_by_dia.json — 사용자 2026-11-17)
        att.ObjectColor = tuple(RC.rgb_for_dia(r_["dia"])) + (255,)
        m3.Objects.Add(crv, att)
        if set_unit:                                                    # 겹친 반원 2개는 한 세트(재료표 1개) — 세트의 첫 조각만 개수에 센다
            cnt[mk] = cnt.get(mk, 0) + 1

    def add_cpl(mk, occ, ci, pts, d):
        """링 이음 커플러 몸체 — 재료표 철근이 아니므로 개수에 세지 않는다(바깥지름 = 철근 지름 × 1.5, 길이 = 이음 틈 B)."""
        att = R.ObjectAttributes()
        att.LayerIndex = layer(["철근", "중심선"])
        att.Name = "%s-RC-%s-C-%s" % (root.Name, mk, occ)
        att.SetUserString("id", att.Name)
        for a_, v_ in (("mark", mk + "-C"), ("dia", "D%d" % round(1.5 * d)), ("shape", "커플러"), ("occurrence", occ), ("host", root.Name + "-CL"), ("member", "기둥"), ("column", ci), ("row", "ring_coupler")):
            att.SetUserString(a_, str(v_))
        att.ColorSource = R.ObjectColorSource.ColorFromObject                  # 커플러는 흰색(사용자 2026-11-18)
        att.ObjectColor = (255, 255, 255, 255)
        m3.Objects.Add(R.PolylineCurve([R.Point3d(*q) for q in pts]), att)

    def fillet_poly(pts, Rc, n=8):
        """꺾임 모서리를 반지름 Rc(중심선) 호로 둥글린다(KDS 굽힘 반지름). 세 점마다 접선점·호 점을 만든다."""
        import math as _m
        out_ = [pts[0]]
        for i_ in range(1, len(pts) - 1):
            p0_, p1_, p2_ = pts[i_ - 1], pts[i_], pts[i_ + 1]
            v1 = [p1_[k] - p0_[k] for k in range(3)]
            v2 = [p2_[k] - p1_[k] for k in range(3)]
            l1 = _m.sqrt(sum(x * x for x in v1))
            l2 = _m.sqrt(sum(x * x for x in v2))
            d1 = [x / l1 for x in v1]
            d2 = [x / l2 for x in v2]
            cosf = max(-1.0, min(1.0, sum(d1[k] * d2[k] for k in range(3))))
            phi = _m.acos(cosf)
            if phi < 1e-6:
                out_.append(p1_)
                continue
            t_ = Rc * _m.tan(phi / 2.0)
            t_ = min(t_, 0.45 * l1, 0.45 * l2)
            Rr = t_ / _m.tan(phi / 2.0)
            a_ = [p1_[k] - d1[k] * t_ for k in range(3)]
            b_ = [p1_[k] + d2[k] * t_ for k in range(3)]
            w = [d2[k] - d1[k] for k in range(3)]
            lw = _m.sqrt(sum(x * x for x in w))
            u_ = [x / lw for x in w]
            c_ = [p1_[k] + u_[k] * Rr / _m.cos(phi / 2.0) for k in range(3)]
            va = [a_[k] - c_[k] for k in range(3)]
            vb = [b_[k] - c_[k] for k in range(3)]
            al = _m.acos(max(-1.0, min(1.0, sum(va[k] * vb[k] for k in range(3)) / (Rr * Rr))))
            for q_ in range(n + 1):
                sfr = q_ / float(n)
                wa = _m.sin((1 - sfr) * al) / _m.sin(al)
                wb = _m.sin(sfr * al) / _m.sin(al)
                out_.append(tuple(c_[k] + wa * va[k] + wb * vb[k] for k in range(3)))
        out_.append(pts[-1])
        return out_

    def poly(pts):
        pl = R.Polyline(len(pts))
        for p in pts:
            pl.Add(*p)
        return R.PolylineCurve(pl)

    # ---- 주철근 높이
    zb = el_pb + bot_cov
    ztop = col_top + top_off
    L_main = ztop - zb
    short_end = ax.get("short_end")
    delta = ax.get("delta", 0.0)
    # 링 배정: 도면 단면 풍선 지시선이 가리키는 링이 우선, 읽지 못하면 지름이 큰 주철근을 바깥 링으로 가정
    rm = DR.read_ring_marks(f18)
    r_main = {}
    for mk_, default_ring in ((mo, "outer"), (mi, "inner")):
        if not mk_:
            continue
        got = rm.get(mk_)
        use = got["ring"] if got else default_ring
        if got and got["ring"] != default_ring:
            deviations.append(dict(mark=mk_, built=got["ring"], table=default_ring, reason="도면 풍선 지시선이 가리키는 링(%s)을 따름(지름 순서 가정과 다름)" % got["ring"]))
        if not got:
            assumptions.append("%s: 도면 풍선 지시선에서 링을 못 읽어 지름 순서로 %s 링에 둠" % (mk_, default_ring))
        r_main[mk_] = ring["r_outer"] if use == "outer" else ring["r_inner"]
    short_mark = mi if (ax.get("short_mark") and rows[mi]["L"] < rows[mo]["L"]) else None
    x_center = [c["center_x"] - cl for c in cols]
    # 주철근 커플러(사용자 2026-11-16: 이전처럼 6 m 간격): 규격(외경 D·체결후 길이 L)은 도면 '커플러 규격(COUPLER SIZE)' 표, 위치는 곡천교와 같은 규칙(coupler_rules.json) —
    #   개수 = 표 길이 ÷ 간격 + 1, 맨 위 커플러는 철근 윗끝 50 앞에서 아래로 6 m 간격(모자라면 5.8 m 까지 줄임), 철근은 커플러 위치에서 나뉨
    cpl_spec, cpl_rules = {}, dict(spacing_mm=6000.0, min_spacing_mm=5800.0, first_stub_mm=300.0)
    try:
        import coupler_spec as CPL
        cpl_spec = CPL.read(f19)
    except Exception as ex_:
        issues.append("커플러 규격을 못 읽음(%s) — 주철근 커플러 없이 만듦" % ex_)
    try:
        cpl_rules = json.loads(Path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "coupler_rules.json")).read_text(encoding="utf-8"))
    except Exception:
        pass
    couplers_ = []
    cpl_clamp_ = []
    for ci, cx in enumerate(x_center, 1):
        for mk, rr in r_main.items():
            if not mk:
                continue
            tabd = (cpl_spec.get("table") or {}).get(int(round(dia_num(rows[mk]["dia"]))))
            use_cpl = bool(tabd) and bool(RULES.get("main_coupler", {}).get("enabled", False))
            for k in range(n_ax):
                a = 2 * math.pi * k / n_ax
                za, zb_ = ztop, zb
                if mk == short_mark and short_end == "top":
                    za -= delta
                elif mk == short_mark and short_end == "bottom":
                    zb_ += delta
                bx, by = cx + rr * math.cos(a), rr * math.sin(a)
                if not use_cpl:
                    add(poly([(bx, by, za), (bx, by, zb_)]), mk, "c%d-%03d" % (ci, k + 1), ci)
                    continue
                Lc = tabd["L"]
                z_first = zb_ + float(cpl_rules.get("first_stub_mm", 300.0))
                K = math.ceil(rows[mk]["L"] / cpl_rules["spacing_mm"]) - 1               # 이음 수 = ceil(L/6 m) − 1 (사용자 2026-12-08)
                if K < 1:
                    add(poly([(bx, by, za), (bx, by, zb_)]), mk, "c%d-%03d" % (ci, k + 1), ci)
                    continue
                sp_ = cpl_rules["spacing_mm"]
                z_top_c = za - 50.0 - Lc
                while z_top_c - (K - 1) * sp_ < z_first and sp_ - 100 >= cpl_rules["min_spacing_mm"]:
                    sp_ -= 100
                zs_ = [z_top_c - (K - 1 - j) * sp_ for j in range(K)]            # 아래→위, 커플러 j 가 차지하는 구간 [zs_, zs_+Lc]
                if zs_[0] < z_first:
                    zs_[0] = z_first
                    cpl_clamp_.append(mk)
                bounds_ = [(zb_, zs_[0])] + [(zs_[j - 1] + Lc, zs_[j]) for j in range(1, K)] + [(zs_[-1] + Lc, za)]
                for j, (z_lo, z_hi) in enumerate(bounds_):
                    add(poly([(bx, by, z_hi), (bx, by, z_lo)]), mk, "c%d-%03d%s" % (ci, k + 1, chr(97 + j)), ci, dict(coupler_mm="%.1f" % (Lc * K)) if j == 0 else None, set_unit=(j == 0))
                for j in range(K):
                    couplers_.append(dict(mark=mk, column=ci, k=k + 1, occ="c%d-%03d" % (ci, k + 1), a=chr(97 + j), b=chr(98 + j), x=round(bx, 2), y=round(by, 2), z=round(zs_[j] + Lc / 2.0, 2), L=Lc, D=tabd["D"], dia=rows[mk]["dia"], par=(k + j) % 2, spacing=sp_))
                    attc = R.ObjectAttributes()
                    attc.LayerIndex = layer(["철근", "중심선"])
                    attc.Name = "%s-CPL-%s-c%d-%03d-%d" % (root.Name, mk, ci, k + 1, j)
                    attc.SetUserString("id", attc.Name)
                    for a_, v_ in (("mark", "CPL"), ("dia", "D%d" % round(tabd["D"])), ("shape", "COUPLER"), ("occurrence", "c%d-%03d-%d" % (ci, k + 1, j)), ("host", root.Name + "-CL"), ("member", "기둥"), ("column", ci), ("coupler_of", mk), ("length_mm", "%.1f" % Lc)):
                        attc.SetUserString(a_, str(v_))
                    attc.ColorSource = R.ObjectColorSource.ColorFromObject
                    attc.ObjectColor = (255, 255, 255, 255)
                    m3.Objects.Add(R.LineCurve(R.Point3d(bx, by, zs_[j]), R.Point3d(bx, by, zs_[j] + Lc)), attc)
    for mk_ in [m_ for m_ in (mo, mi) if m_]:
        fi_ = legend.get(rows[mk_].get("shape"), {})
        only_a_ = not any(rows[mk_].get(k_) for k_ in ("B", "C", "D", "R"))
        if only_a_ and (fi_.get("n_arc", 0) > 0 or fi_.get("n_bend", 0) > 0 or fi_.get("n_line", 0) > 1):
            deviations.append(dict(mark=mk_, built="직선 A=%g" % rows[mk_]["L"], table="모양 아이콘 %s: 선 %d·호 %d·꺾임 %d" % (fi_.get("block", ""), fi_.get("n_line", 0), fi_.get("n_arc", 0), fi_.get("n_bend", 0)),
                                   reason="도면-도면 오류: 재료표는 직선(길이 A만, B·C·R 없음)인데 모양 아이콘은 꺾인 철근(아래 끝 L자·커플러 표시)으로 그려져 있음 — 직선 철근으로 만듦(사용자 2026-11-16), 도면 정정 요청 대상. 도면 '철근 커플러 집계표' 철근당 커플러 수도 6 m 간격 규칙과 다름"))
            check.setdefault("drawing_conflicts", []).append(dict(mark=mk_, kind="재료표 직선 ↔ 모양 아이콘 꺾임", table=dict(shape=rows[mk_].get("shape"), A=rows[mk_].get("A"), L=rows[mk_]["L"]), icon=fi_.get("block")))
    if couplers_:
        Path(os.path.join(os.path.dirname(str(chk_json)), "커플러.json")).write_text(json.dumps(dict(mode="mid", zigzag_mm=float(cpl_rules.get("zigzag_mm", 600.0)), profile=cpl_spec.get("profile") or [], couplers=couplers_), ensure_ascii=False), encoding="utf-8")
        per_ = collections.Counter(c_["mark"] for c_ in couplers_)
        assumptions.append("주철근 커플러 %d개(철근마다 %s개, 6 m 간격 규칙 — 사용자 2026-11-16 '이전처럼 6 m 간격'): 규격 = 도면 커플러 규격 표(외경 D·체결후 길이 L), 철근은 커플러 위치에서 나뉨" % (len(couplers_), {m_: n_ // max(1, (rows[m_]["n"])) for m_, n_ in per_.items()}))
        for m_, n_ in per_.items():
            check.setdefault("couplers", {})[m_] = dict(count=n_, per_bar=n_ // max(1, rows[m_]["n"]))
        if cpl_clamp_:
            deviations.append(dict(mark="커플러", built=len(cpl_clamp_), table="위→아래 6 m 간격", reason="철근이 모자라 맨 아래 커플러를 위로 올린 철근 %d개 — 위치는 현장에서 조정" % len(cpl_clamp_)))
        try:                                                       # 도면 '철근 커플러 집계표'(교각별 1단·2단·띠철근 커플러 개수)와 비교 — 6 m 간격 규칙 결과가 다르면 편차로 기록
            import ezdxf as _ez
            msp_ = _ez.readfile(f19).modelspace()
            T_ = []
            for e_ in msp_:
                if e_.dxftype() in ("TEXT", "MTEXT"):
                    t_ = (e_.dxf.text if e_.dxftype() == "TEXT" else e_.text).replace(chr(10), " ").strip()
                    if t_:
                        T_.append((e_.dxf.insert.x, e_.dxf.insert.y, t_))
            ttl = [t for t in T_ if t[2].replace(" ", "") == "철근커플러집계표"]
            if ttl:
                tx_, ty_ = ttl[0][0], ttl[0][1]
                near_ = [t for t in T_ if abs(t[0] - tx_) < 14000 and -9000 < t[1] - ty_ < 600]
                prow_ = [t for t in near_ if t[2] == pier]
                if prow_:
                    ry_ = prow_[0][1]
                    cells_ = sorted((t[0], t[2]) for t in near_ if abs(t[1] - ry_) < 60 and t[2] != pier)
                    pairs_ = [(cells_[i][1].replace(" ", ""), cells_[i + 1][1]) for i in range(0, len(cells_) - 1, 2)]
                    for dn_, cn_ in pairs_:
                        mk_ = next((m_ for m_ in r_main if m_ and ("D" + str(int(round(dia_num(rows[m_]["dia"]))))) == dn_), None) if r_main else None
                        if mk_ is None:
                            continue
                        try:
                            tot_ = int(cn_.replace(",", ""))
                        except ValueError:
                            continue
                        got_ = check.get("couplers", {}).get(mk_, {}).get("count", 0)
                        check.setdefault("couplers", {}).setdefault(mk_, {})["drawing_summary"] = tot_
                        if got_ != tot_:
                            deviations.append(dict(mark=mk_ + " 커플러", built=got_, table=tot_, reason="도면 '철근 커플러 집계표'(%s %s 개)와 6 m 간격 규칙 결과가 다름(철근당 %.1f개 ↔ %d개) — 사용자 지시로 6 m 간격 유지" % (pier, dn_, tot_ / max(1, rows[mk_]["n"]), got_ // max(1, rows[mk_]["n"]))))
        except Exception as ex_:
            assumptions.append("커플러 집계표 비교 못 함(%s)" % ex_)
    # ---- 띠철근 높이: 변화치수표 구간(Z, N) 을 윗끝 H6 아래부터 이어 붙임
    zones = [(v["H%d" % i] * 1000.0, int(v["N%d" % i])) for i in (1, 2, 3, 4) if v.get("H%d" % i) and v.get("N%d" % i)]
    z0 = ztop - v["H6"] * 1000.0
    zs = []
    for zl, n in zones:
        spc = zl / n
        for i in range(n):
            zs.append((z0 - i * spc, spc))
        z0 -= zl
    last_sp = [s for _, s in zs if s][-1] if zs else 150.0
    while z0 > zb + last_sp * 0.5:                                   # 표 구간이 끝난 곳 아래 ~ 철근망 아랫끝: 마지막 구간 간격으로 계속(표와 도면 위치 차이, 편차로 기록)
        zs.append((z0, last_sp))
        z0 -= last_sp
    zs.append((zb, 0))
    ext = max(0, len(zs) - 1 - sum(n for _, n in zones))
    if ext:
        deviations.append(dict(mark=hp or "", built=ext, table=0, reason="변화치수표 구간이 끝난 곳 아래~철근망 아랫끝에 같은 간격으로 이어 붙인 띠철근 %d개(도면 위치로 정해지는 철근망 길이가 표 구간보다 김)" % ext))
    n_ov = (rows[ho]["n"] // len(cols)) if ho else 0
    idx_dense = [i for i, (z, s_) in enumerate(zs) if 0 < s_ < DENSE]
    pick = set()
    if idx_dense and n_ov:
        step = max(1, len(idx_dense) // n_ov)
        for j in range(n_ov):
            pick.add(idx_dense[min(j * step, len(idx_dense) - 1)])
    big_gap = [i for i, (z, s_) in enumerate(zs) if s_ >= DENSE]
    r_hoop = rows[hp]["R"] if hp else None
    flip = 0
    for ci, cx in enumerate(x_center, 1):
        for i, (z, s_) in enumerate(zs):
            if s_ >= DENSE and lh:
                continue
            mk = ho if (i in pick and ho) else hp
            if not mk:
                continue
            gap_ = rows[mk].get("B") or 0.0
            if gap_ > 0 and r_hoop:
                # 커플러로 이은 링: 재료표 호 길이 A + 이음 B = 원 둘레 → 원이 B(틈)만큼 벌어지고 그 자리에 커플러 몸체가 들어감(사용자 2026-11-16). 이음 위치는 링마다 번갈아 돌림.
                th0 = math.radians(STAG * (i % 2))
                g2 = gap_ / r_hoop / 2.0
                nseg = 72
                a0, a1 = th0 + g2, th0 + 2 * math.pi - g2
                arc_ = [(cx + r_hoop * math.cos(a0 + (a1 - a0) * q / nseg), r_hoop * math.sin(a0 + (a1 - a0) * q / nseg), z) for q in range(nseg + 1)]
                add(poly(arc_), mk, "c%d-z%03d" % (ci, i + 1), ci)
                add_cpl(mk, "c%d-z%03d" % (ci, i + 1), ci, [(cx + r_hoop * math.cos(th0 - g2), r_hoop * math.sin(th0 - g2), z), (cx + r_hoop * math.cos(th0 + g2), r_hoop * math.sin(th0 + g2), z)], dia_num(rows[mk]["dia"]))
            else:
                circ = R.Circle(R.Point3d(cx, 0, z), r_hoop)
                add(circ.ToNurbsCurve(), mk, "c%d-z%03d" % (ci, i + 1), ci)
    # ---- 겹친 반원(큰 간격 구간 위치마다 한 세트)
    if lh:
        rl = rows[lh]
        leg = rl.get("B", 0.0)
        try:
            zones_c = DR.read_concrete_zones(d["struct"][0])
            method = DR.read_design_method(f18)
            fy_ = float(DR.read_materials(f18)["fy"])
            edge_ = col_top + (0.0)                              # 아래 계산용 경계: 코핑 아래 EL − (끊어치기 + H6) 보다 위 = H6 구간 강도(구체), 아래 = 수중콘크리트 강도
            zedge = (col_top + top_off) - zones_c["top_joint"] - v["H6"] * 1000.0 + top_off * 0.0
            have_j = True
        except Exception as ex_:
            issues.append("겹침 길이 계산에 필요한 도면 값(구조도 강도 구간·설계 방법·재료)을 못 읽음(%s) — 겹침 없이 만듦" % ex_)
            have_j = False
        def lap_j(z):
            fck = zones_c["fck_h6"] if z >= zedge else zones_c["fck_h7"]
            return AL.lap_by_method(method, dia_num(rl["dia"]), fck, fy_)
        for ci, cx in enumerate(x_center, 1):
            n32 = 0
            for i in big_gap:
                z = zs[i][0]
                stag = STAG * (n32 % 2)
                n32 += 1
                for k, (c0, c1) in enumerate(((-90.0 + stag, 90.0 + stag), (90.0 + stag, 270.0 + stag))):
                    rr = rl["R"] + dia_num(rl["dia"]) * k
                    jj = lap_j(z) if have_j else 0.0                      # 도면에 J 표기가 없으면 설계기준·엑셀 이음장표로 계산한 J(사용자 규칙 2026-11-16: 한계상태·fck 구간별)
                    ext_deg = math.degrees(jj / rr) / 2.0                 # 양 끝에서 J/2 씩 더 뻗어 이음에서 J 만큼 겹침
                    angs = [math.radians(c0 - ext_deg + (c1 - c0 + 2 * ext_deg) * q / 24.0) for q in range(25)]
                    arc = [(cx + rr * math.cos(t), rr * math.sin(t), z) for t in angs]
                    leg0 = (cx + (rr - leg) * math.cos(angs[0]), (rr - leg) * math.sin(angs[0]), z)
                    leg1 = (cx + (rr - leg) * math.cos(angs[-1]), (rr - leg) * math.sin(angs[-1]), z)
                    add(poly([leg0] + arc + [leg1]), lh, "c%d-z%03d-%d" % (ci, i + 1, k + 1), ci, dict(set_no="c%d-z%03d" % (ci, i + 1), lap_j="%.0f" % jj), set_unit=(k == 0))
    # ---- 타이(양 끝 갈고리): 단면 # 자 직선(오프셋 ±), 띠철근 위에서 바깥으로 감아 아래로
    if th and tie_sp and ties.get("off"):
        rt = rows[th]
        a_len = rt.get("A", 0.0)
        offs = ties["off"]
        n_tie = int(v["N5"])
        while ztop - v["H7"] * 1000.0 - tie_sp * n_tie > zb + TIE_EXT:
            n_tie += 1
        # 갈고리: 한쪽 = 직각(표 A 가 직각 다리 길이), 반대쪽 = 호 길이 C 를 반지름 R 로 나눈 각도(표에서 계산, 135°)에 꼬리 D 를 더한 다리 길이 C+D
        ang_a = HOOK_A
        ang_b = math.degrees(rt["C"] / rt["R"]) if rt.get("C") and rt.get("R") else 135.0
        leg_a = rt.get("A", 0.0)
        leg_b = (rt.get("C", 0.0) + rt.get("D", 0.0))
        r_wrap = dia_num(rt["dia"])
        assumptions.append("%s: 타이 갈고리 — 직각 %.0f° 다리 %g / 반대쪽 %.1f°(호 길이 C÷R) 다리 %g, 띠철근 위에서 바깥으로 넘어 위→아래(사용자 확정 규칙 2)" % (th, ang_a, leg_a, ang_b, leg_b))
        for ci, cx in enumerate(x_center, 1):
            for i in range(n_tie):
                zt = ztop - v["H7"] * 1000.0 - tie_sp * i
                k0 = min(range(len(zs)), key=lambda q: abs(zs[q][0] - zt))
                for orient, kz in (("h", k0), ("v", min(k0 + 1, len(zs) - 1))):
                    z = zs[kz][0]
                    for off in [o * sg for o in offs for sg in (1.0, -1.0)]:
                        right = wrap_end(off, ang_b, leg_b, r_hoop, r_wrap, False)
                        left = wrap_end(off, ang_a, leg_a, r_hoop, r_wrap, True)
                        loc = list(reversed(left)) + right
                        pts = [(cx + x_, y_, z + dz_) if orient == "h" else (cx + y_, x_, z + dz_) for x_, y_, dz_ in loc]
                        add(poly(pts), th, "c%d-t%03d-%s-%d" % (ci, i + 1, orient, int(off) if off == off else 0), ci)
    # ---- 저부철근: 철근망 최하단, 지름 방향 (4방향)
    if bb:
        rb = rows[bb]
        A, leg = rb["A"], rb.get("B", 0.0)
        d_b = dia_num(rb["dia"])
        d_mi = dia_num(rows[mi]["dia"]) if mi else 0.0
        r_lim = ring["r_inner"] - (d_mi + d_b) / 2.0                            # 저부철근 다리는 안쪽 주철근 링의 안쪽에 접한다(주철근 안으로 넣음, 사용자 2026-11-17)
        if A / 2.0 > r_lim:
            deviations.append(dict(mark=bb, built=round(2 * r_lim), table=round(A), reason="표 가로 A 의 절반(%.0f)이 안쪽 주철근 링 안쪽 반지름(%.0f)보다 커서 주철근 밖으로 나감 — 다리가 주철근 안쪽에 접하도록 가로를 줄임(ㄷ형 유지, 다리 B %g)" % (A / 2.0, r_lim, leg)))
            A = 2.0 * r_lim
        for ci, cx in enumerate(x_center, 1):
            for k, ang_ in enumerate(BB["directions_deg"]):
                a = math.radians(ang_)
                z = zb + dia_num(rb["dia"]) / 2.0 + BB["base_up_mm"] + BB["stack_mm"] * k       # 철근망 맨 아래에 붙임(바닥면 = 주철근 아랫끝)
                p0 = (cx - A / 2 * math.cos(a), -A / 2 * math.sin(a), z)
                p1 = (cx + A / 2 * math.cos(a), A / 2 * math.sin(a), z)
                import rebar_shapes as _RS
                Rc_ = _RS.bend_radius(dia_num(rb["dia"])) + dia_num(rb["dia"]) / 2.0                 # KDS 최소 내면반지름 + 철근 반지름 = 중심선 반지름
                add(poly(fillet_poly([(p0[0], p0[1], z + leg), p0, p1, (p1[0], p1[1], z + leg)], Rc_)), bb, "c%d-b%02d" % (ci, k + 1), ci)
    # ---- 피복유지철근: 방사형(상세도 오른쪽 그림) — 중심 쪽에서 바깥으로 가로, 위로 R 꺾임, 주철근 안쪽에 다리 A
    if sp and RULES.get("spacer_radial", {}).get("enabled"):
        rs = rows[sp]
        n_sp = rs["n"] // len(cols)
        Rb_, A_, L_ = rs["R"], rs["A"], rs["L"]
        c_arc = math.pi / 2.0 * Rb_
        r_in = ring["r_inner"]
        d_in = dia_num(rows[mi]["dia"]) if mi else 0.0
        r_leg = r_in - (d_in + dia_num(rs["dia"])) / 2.0                       # 다리 = 안쪽 주철근 링의 안쪽에 접함
        hz = L_ - A_ - c_arc                                                    # 가로 길이(표 L 에서 역산)
        r0 = r_leg - Rb_ - hz
        if r0 < 0:
            deviations.append(dict(mark=sp, built=round(r_leg - Rb_), table=round(hz), reason="방사형 가로 길이를 표 L 에서 역산하면 중심을 넘어감(%.0f) — 중심에서 시작하도록 줄임" % r0))
            r0 = 0.0
        zP6 = zb - RULES["spacer_radial"]["below_bottom_bar_mm"]
        for ci, cx in enumerate(x_center, 1):
            for k in range(n_sp):
                th_ = math.radians((k + 0.5) * 360.0 / n_sp)
                ex, ey = math.cos(th_), math.sin(th_)
                pts = [(cx + r0 * ex, r0 * ey, zP6), (cx + (r_leg - Rb_) * ex, (r_leg - Rb_) * ey, zP6)]
                for q in range(1, 13):
                    t = -math.pi / 2.0 + (math.pi / 2.0) * q / 12.0
                    rr_ = (r_leg - Rb_) + Rb_ * math.cos(t)
                    pts.append((cx + rr_ * ex, rr_ * ey, zP6 + Rb_ + Rb_ * math.sin(t)))
                pts.append((cx + r_leg * ex, r_leg * ey, zP6 + Rb_ + A_))
                add(poly(pts), sp, "c%d-u%02d" % (ci, k + 1), ci)
        assumptions.append("%s: 저면 피복유지철근 — 방사형(상세도 오른쪽 그림). 가로는 저부철근 아랫끝보다 %g 아래(도면 측정), 중심에서 %.0f 떨어진 곳에서 시작해 주철근 안쪽(r %.0f)까지, R%g 로 꺾여 위로 %g, %d개/기둥 45° 간격(반 간격 시작)" % (sp, RULES["spacer_radial"]["below_bottom_bar_mm"], r0, r_leg, Rb_, A_, n_sp))
    elif sp:
        rs = rows[sp]
        n_sp = rs["n"] // len(cols)
        rr = r_main.get(mo, ring["r_outer"])
        for ci, cx in enumerate(x_center, 1):
            for k in range(n_sp):
                th_ = math.radians((k + 0.5) * 360.0 / n_sp)
                half = (rs["B"] + 2 * rs["R"]) / 2.0
                rc = math.sqrt(max(rr ** 2 - half ** 2, 0.0))
                ex, ey, tx, ty = math.cos(th_), math.sin(th_), -math.sin(th_), math.cos(th_)
                loc = [(-half, zb + rs["R"] + rs["A"])]
                for q in range(0, 91, 15):
                    t = math.radians(180 + q)
                    loc.append((-rs["B"] / 2 + rs["R"] * math.cos(t), zb + rs["R"] + rs["R"] * math.sin(t)))
                for q in range(0, 91, 15):
                    t = math.radians(270 + q)
                    loc.append((rs["B"] / 2 + rs["R"] * math.cos(t), zb + rs["R"] + rs["R"] * math.sin(t)))
                loc.append((half, zb + rs["R"] + rs["A"]))
                add(poly([(cx + rc * ex + tt * tx, rc * ey + tt * ty, zz) for tt, zz in loc]), sp, "c%d-u%02d" % (ci, k + 1), ci)
    if bb:
        assumptions.append("%s: 저부철근 위치 — 바닥 높이 철근망 아랫끝 +%g, %g 씩 쌓음, %d방향(%s) — data/pile_rebar_rules.json 의 가정(%s)" % (bb, BB["base_up_mm"], BB["stack_mm"], len(BB["directions_deg"]), BB["directions_deg"], "저부철근 상세도: 맨 아래에 붙음, 지름 방향 가운데서 겹침"))
    # ---- 점검: 재료표 개수와 비교
    for mk, n in cnt.items():
        check["built"][mk] = dict(count=n, table_n=rows[mk]["n"], table_L=rows[mk]["L"], role=role.get(mk))
        if n != rows[mk]["n"]:
            deviations.append(dict(mark=mk, built=n, table=rows[mk]["n"], reason="만든 개수 ≠ 재료표 개수(역할 %s)" % role.get(mk)))
    for mk, r in rows.items():
        if mk not in cnt:
            issues.append("%s(역할 %s): 만들지 못함" % (mk, role.get(mk)))
    m3.Write(str(out3dm), 7)
    Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    return check


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    c = build(*sys.argv[1:6])
    for mk, b in c["built"].items():
        print(mk, b)
    for x in c["issues"]:
        print("이슈:", x)
