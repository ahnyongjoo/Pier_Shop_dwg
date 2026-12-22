# -*- coding: utf-8 -*-
"""코핑 주철근 다리발 규칙 (2026-10-30 사용자 확정, Ramp-A 수정23). Rhino 8 IronPython(execute_code)에서 실행한다.

규칙 (모든 프로젝트·교량에 공통 — 상세는 coping_leg_rules_README.md):
  1. 끝이 꺾여 코핑 끝면을 따라 붙는 다리발은 같은 y 의 C1 다리발 중심선 위에 놓는다(중심선 거리 0).
     - C1 사이 y 에 있는 철근(C4·C5 등, 피치 절반)은 바로 양옆 C1 다리발 선의 중간 선에 놓는다.
  2. 꺾임 호 반지름과 꼭짓점 거리(도면 a·b·c·e)는 그대로 둔다. 다리발 직선 위치만 옮기고 호를 다시 이어 붙인다.
     끝 꺾임을 새로 만들지 않는다.
  3. 하단 곡선 철근(C6)은 큰 호의 중심이 바깥쪽에 있으면 모서리 호가 큰 호에 외접한다(중심 거리 = R큰호 + R).
  4. C1·C4(긴 다리발)는 아랫끝을 C6 모서리 호가 시작하는 점(C6 다리발 직선 아랫끝)에서 자른다. 양쪽 대칭.
  5. 피복 100(철근 중심선 기준)이 우선. C6 모서리에서 피복이 모자라면 모서리 호 반지름을 키워(2 mm 씩) 처음으로 100 을 넘는 값을 쓴다
     (Ramp-A y ±1,000 오른쪽: R 64.4 → 130.4, 피복 99.11 → 99.98). 그래도 모자라면 숨기지 말고 결과에 넣는다.

사용(서버 execute_code):
    ns = {}
    execfile(r"...\\Code\\tools\\coping_leg_rules.py", ns)
    result = ns["run"](dry=True)            # 시험 실행: 수치만
    result = ns["run"](dry=False)           # 반영(문서를 바꾼다. 저장은 호출한 쪽이 한다)

철근은 객체 이름 P1-RC-C?-y±NNN(중심선 곡선)과 P1-R-C?-y±NNN(파이프)로 찾는다. 이름 머리(P1)가 다르면 run(root="P1완도_모델방") 처럼 주고, 비우면 문서에서 '<머리>-RC-' 이름이 가장 많은 머리를 쓴다.
좌·우 두 조각으로 나뉜 철근(이름 끝 -좌·-우, 옥성교·산외교)은 이 규칙이 다루지 않아 결과에 '건너뜀'으로 남긴다(문서는 바꾸지 않음).
"""
from __future__ import unicode_literals  # 한글 이름(-좌 등)이 결과 문장에 섞여도 IronPython 에서 깨지지 않게

import math
import re
import Rhino
import Rhino.Geometry as rg

RB_DEFAULT = 64.4        # 하단 곡선 철근 모서리 호 반지름(수정22 의 값)
A_C6 = 400.0             # 도면 C6 a·e (모서리 호 접선 길이 포함 꼭짓점 거리)


# ---------------------------------------------------------------- 기본 도구
def find_coping(doc):
    """코핑 구조체(Brep). 'P1::코핑'처럼 단계가 하나인 층 이름에 '코핑'이 들어간 층의 첫 솔리드."""
    for L in doc.Layers:
        fp = L.FullPath
        if fp.count("::") == 1 and u"코핑" in fp:
            for o in doc.Objects.FindByLayer(L):
                g = o.Geometry
                if isinstance(g, rg.Extrusion):
                    g = g.ToBrep()
                if isinstance(g, rg.Brep):
                    return g
    return None


def cover_of(crv, n, brep):
    """곡선 위 n+1 점에서 코핑 표면까지 최소 거리(= 철근 중심선 기준 피복)."""
    m = 1e9
    for q in range(n + 1):
        pt = crv.PointAtNormalizedLength(q / float(n))
        m = min(m, pt.DistanceTo(brep.ClosestPoint(pt)))
    return m


def dist_to(crv, ref, n):
    """crv 위 점들이 ref 곡선에서 떨어진 최대 거리."""
    m = 0.0
    for q in range(n + 1):
        pt = crv.PointAtNormalizedLength(q / float(n))
        ok, t = ref.ClosestPoint(pt)
        m = max(m, pt.DistanceTo(ref.PointAt(t)))
    return m


def collect(doc, prefix_rc, prefix_r):
    bars = {}
    pipes = {}
    for o in doc.Objects:
        nm = o.Name or ""
        if nm.startswith(prefix_rc) and isinstance(o.Geometry, rg.Curve):
            bars[nm] = o
        elif nm.startswith(prefix_r) and isinstance(o.Geometry, rg.Brep):
            pipes[nm] = o
    return bars, pipes


def sorted_ends(seg):
    """선분 양끝을 (아래끝, 위끝)으로."""
    a = seg.PointAtStart
    b = seg.PointAtEnd
    if a.Z > b.Z:
        a, b = b, a
    return a, b


def mid_leg_line(segA, segB, y):
    """양옆 C1 다리발 선의 중간 선(y 는 철근 자신의 y)."""
    a0, a1 = sorted_ends(segA)
    b0, b1 = sorted_ends(segB)
    return rg.LineCurve(rg.Point3d((a0.X + b0.X) / 2.0, y, (a0.Z + b0.Z) / 2.0),
                        rg.Point3d((a1.X + b1.X) / 2.0, y, (a1.Z + b1.Z) / 2.0))


def reference_leg(c1_curves, y_value, side, pitch_half):
    """C1 다리발 선: 같은 y 가 있으면 그것, 없으면 양옆 C1 의 중간 선. side 0=왼쪽 1=오른쪽."""
    key = "y%+d" % y_value
    if key in c1_curves:
        g = c1_curves[key]
        return g.SegmentCurve(0) if side == 0 else g.SegmentCurve(g.SegmentCount - 1)
    k1 = "y%+d" % (y_value - pitch_half)
    k2 = "y%+d" % (y_value + pitch_half)
    if k1 not in c1_curves or k2 not in c1_curves:
        return None
    ga = c1_curves[k1]
    gb = c1_curves[k2]
    sa = ga.SegmentCurve(0) if side == 0 else ga.SegmentCurve(ga.SegmentCount - 1)
    sb = gb.SegmentCurve(0) if side == 0 else gb.SegmentCurve(gb.SegmentCount - 1)
    return mid_leg_line(sa, sb, float(y_value))


def make_pipe(doc, crv, radius):
    tol = doc.ModelAbsoluteTolerance
    atol = doc.ModelAngleToleranceRadians
    pp = None
    for fit in (True, False):
        for tl in (tol * 5.0, tol, 0.5):
            if pp is None or len(pp) == 0 or not pp[0].IsValid:
                pp = rg.Brep.CreatePipe(crv, radius, False, rg.PipeCapMode.Flat, fit, tl, atol)
    if not pp or len(pp) == 0 or not pp[0].IsValid:
        return None
    return pp[0]


def replace_bar(doc, bar_obj, pipe_obj, new_curve, note_key, note):
    vol = rg.VolumeMassProperties.Compute(pipe_obj.Geometry).Volume
    radius = math.sqrt(vol / (math.pi * bar_obj.Geometry.GetLength()))
    pipe = make_pipe(doc, new_curve, radius)
    if pipe is None:
        return False
    r1 = doc.Objects.Replace(bar_obj.Id, new_curve, True)
    r2 = doc.Objects.Replace(pipe_obj.Id, pipe, True)
    if not (r1 and r2):
        return False
    o2 = doc.Objects.FindId(bar_obj.Id)
    o2.Attributes.SetUserString(note_key, note)
    o2.CommitChanges()
    return True


# ---------------------------------------------------------------- 모서리 호 계산
def corner_line_line(flat_far, flat_near, leg_line, a_target, R):
    """짧은 다리발(C2·C3·C5): 가로 직선과 다리발 직선 사이 모서리 호.
    flat_far→flat_near 는 가로 철근이 모서리 쪽으로 향하는 방향. leg_line 은 C1 다리발 선.
    다리발은 모서리에서 아래쪽으로 뻗는다. 반환 (T0 다리발 접점, T1 가로 접점, 다리발 끝, 각, 접선길이, V)."""
    pa, pb = sorted_ends(leg_line)
    ul = math.hypot(pb.X - pa.X, pb.Z - pa.Z)
    ux = -(pb.X - pa.X) / ul
    uz = -(pb.Z - pa.Z) / ul
    fx = flat_near.X - flat_far.X
    fz = flat_near.Z - flat_far.Z
    fl = math.hypot(fx, fz)
    fx /= fl
    fz /= fl
    den = fx * uz - fz * ux
    if abs(den) < 1e-9:
        return None
    t = ((pa.X - flat_near.X) * uz - (pa.Z - flat_near.Z) * ux) / den
    vx = flat_near.X + fx * t
    vz = flat_near.Z + fz * t
    theta = math.acos(max(-1.0, min(1.0, fx * ux + fz * uz)))
    tl = R * math.tan(theta / 2.0)
    t1 = rg.Point3d(vx - fx * tl, flat_near.Y, vz - fz * tl)
    t0 = rg.Point3d(vx + ux * tl, pa.Y, vz + uz * tl)
    end = rg.Point3d(vx + ux * a_target, pa.Y, vz + uz * a_target)
    return t0, t1, end, theta, tl, (vx, vz)


def corner_line_circle(big, leg_line, a_target, R, corner_ref):
    """하단 곡선 철근(C6): 다리발 선과 큰 호(바깥에 중심) 사이 모서리 호. 다리발은 모서리에서 위쪽으로 뻗는다.
    반환 (다리발 선, 모서리 호, 새 큰 호, 각, 직선길이)."""
    ok, ab = big.TryGetArc()
    if not ok:
        return None
    Cb = ab.Center
    Rb = ab.Radius
    y0 = Cb.Y
    pa, pb = sorted_ends(leg_line)
    ul = math.hypot(pb.X - pa.X, pb.Z - pa.Z)
    u2 = ((pb.X - pa.X) / ul, (pb.Z - pa.Z) / ul)
    n2 = (u2[1], -u2[0])
    if n2[0] * (0.0 - pa.X) < 0:           # 안쪽 = 코핑 중심(x=0) 쪽
        n2 = (-n2[0], -n2[1])
    wx = pa.X + n2[0] * R - Cb.X
    wz = pa.Z + n2[1] * R - Cb.Z
    r = Rb + R                             # 큰 호 중심이 바깥에 있어 외접
    bq = wx * u2[0] + wz * u2[1]
    cq = wx * wx + wz * wz - r * r
    disc = bq * bq - cq
    if disc < 0:
        return None
    sq = math.sqrt(disc)
    best = None
    for s_ in (-bq - sq, -bq + sq):
        fx = pa.X + n2[0] * R + u2[0] * s_
        fz = pa.Z + n2[1] * R + u2[1] * s_
        dd = math.hypot(fx - corner_ref.X, fz - corner_ref.Z)
        if best is None or dd < best[0]:
            best = (dd, fx, fz)
    dd, fx, fz = best
    t0 = rg.Point3d(fx - n2[0] * R, y0, fz - n2[1] * R)
    k = Rb / r
    t1 = rg.Point3d(Cb.X + (fx - Cb.X) * k, y0, Cb.Z + (fz - Cb.Z) * k)
    F = rg.Point3d(fx, y0, fz)
    m = (t0 - F) + (t1 - F)
    m.Unitize()
    a0 = t0 - F
    a1 = t1 - F
    a0.Unitize()
    a1.Unitize()
    theta = math.acos(max(-1.0, min(1.0, a0 * a1)))
    tl = R * math.tan(theta / 2.0)
    leg_len = a_target - tl
    uv = rg.Vector3d(u2[0], 0.0, u2[1])
    # 큰 호가 기울어진 평면(3차원 본)이면 접점을 실제 원 위로, 다리발 y 는 C1 선과 같게
    if big.PointAtStart.DistanceTo(corner_ref) < big.PointAtEnd.DistanceTo(corner_ref):
        cend = big.PointAtStart
        other = big.PointAtEnd
    else:
        cend = big.PointAtEnd
        other = big.PointAtStart
    circ = rg.Circle(ab.Plane, ab.Radius)
    okp, tpar = circ.ClosestParameter(rg.Point3d(t1.X, cend.Y, t1.Z))
    t1c = circ.PointAt(tpar)
    yleg = pa.Y
    t0c = rg.Point3d(t0.X, yleg, t0.Z)
    top = t0 + uv * leg_len
    top = rg.Point3d(top.X, yleg, top.Z)
    midp = F + m * R
    M = rg.Point3d(midp.X, 0.5 * (t0c.Y + t1c.Y), midp.Z)
    fil = rg.Arc(t0c, M, t1c)
    big_new = rg.Arc(t1c, big.PointAtNormalizedLength(0.5), other)
    return rg.LineCurve(t0c, top), fil.ToNurbsCurve(), big_new.ToNurbsCurve(), theta, leg_len


def corner_with_cover(big, leg_line, a_target, R0, corner_ref, brep, min_cover=99.95, step=2.0, r_max=400.0):
    """C6 모서리 호: R0 로 피복(중심선 기준) min_cover 이상이면 그대로, 모자라면 R 을 step 씩 키워 처음으로 넘는 값을 쓴다.
    (다리발은 C1 선 위에 두고, 호가 모서리를 덜 깎게 하는 방식. 규칙 5 의 보강, 2026-10-30 사용자 확정)
    반환 (corner_line_circle 결과, 쓴 R, 모서리 구간 최소 피복) 또는 None."""
    R = R0
    last = None
    while R <= r_max:
        c = corner_line_circle(big, leg_line, a_target, R, corner_ref)
        if c is None:
            return last
        cv = min(cover_of(c[0], 10, brep), cover_of(c[1], 20, brep), cover_of(c[2], 300, brep))
        last = (c, R, cv)
        if cv >= min_cover:
            return last
        R += step
    return last


# ---------------------------------------------------------------- 마크별 적용
def y_of(name, prefix):
    """이름에서 y 위치(정수)를 읽는다: '<prefix>y+125'. 뒤에 글자가 더 붙은 이름(좌·우 두 조각 '-좌' 등)은 이 규칙이
    다루지 않으므로 None(호출 쪽에서 '건너뜀'으로 남긴다)."""
    m = re.match(r"y([+-]?\d+)$", name[len(prefix):])
    return int(m.group(1)) if m else None


def detect_root(doc):
    """객체 이름 머리: '<머리>-RC-' 이름이 가장 많은 머리(예: P1, P1완도_모델방). 없으면 'P1'."""
    cnt = {}
    for o in doc.Objects:
        nm = o.Name or ""
        i = nm.find("-RC-")
        if i > 0:
            cnt[nm[:i]] = cnt.get(nm[:i], 0) + 1
    return max(cnt, key=cnt.get) if cnt else "P1"


def rebuild_c6(g, c1_curves, y_value, pitch_half, a_target, R, brep):
    S = [g.SegmentCurve(i) for i in range(g.SegmentCount)]
    cnt = len(S)
    if cnt != 9:
        return None, "조각 %d (9 아님)" % cnt, None
    legL = reference_leg(c1_curves, y_value, 0, pitch_half)
    legR = reference_leg(c1_curves, y_value, 1, pitch_half)
    if legL is None or legR is None:
        return None, "기준 C1 없음", None
    Lr = corner_with_cover(S[2], legL, a_target, R, S[1].PointAtNormalizedLength(0.5), brep)
    Rr = corner_with_cover(S[cnt - 3], legR, a_target, R, S[cnt - 2].PointAtNormalizedLength(0.5), brep)
    if Lr is None or Rr is None:
        return None, "모서리 호 계산 실패", None
    Lm, RL, cvL = Lr
    Rm, RR, cvR = Rr
    parts = [Lm[0], Lm[1], Lm[2]] + S[3:cnt - 3] + [Rm[2], Rm[1], Rm[0]]
    j = rg.Curve.JoinCurves(parts, 0.2)
    if j is None or len(j) != 1:
        return None, "연결 실패", None
    new = j[0]
    if new.PointAtStart.X > 0:
        new.Reverse()
    return new, "", (RL, RR)


def rebuild_short(g, c1_curves, y_value, pitch_half):
    """C2·C3·C5 (직선-호-직선-호-직선 5조각). 꼭짓점 거리와 반지름은 원래 값 유지."""
    S = [g.SegmentCurve(i) for i in range(g.SegmentCount)]
    if len(S) != 5:
        return None, "조각 %d (5 아님)" % len(S)
    ok1, a1 = S[1].TryGetArc()
    ok3, a3 = S[3].TryGetArc()
    flat = S[2]
    aL = S[0].GetLength() + a1.Radius * math.tan(a1.Angle / 2.0)
    aR = S[4].GetLength() + a3.Radius * math.tan(a3.Angle / 2.0)
    legL = reference_leg(c1_curves, y_value, 0, pitch_half)
    legR = reference_leg(c1_curves, y_value, 1, pitch_half)
    if legL is None or legR is None:
        return None, "기준 C1 없음"
    cl = corner_line_line(flat.PointAtEnd, flat.PointAtStart, legL, aL, a1.Radius)
    cr = corner_line_line(flat.PointAtStart, flat.PointAtEnd, legR, aR, a3.Radius)
    if cl is None or cr is None:
        return None, "교점 실패"
    T0L, T1L, endL, thL, tlL, VL = cl
    T0R, T1R, endR, thR, tlR, VR = cr
    vL = rg.Point3d(VL[0], T0L.Y, VL[1])
    vR = rg.Point3d(VR[0], T1R.Y, VR[1])
    arcL = rg.Arc(T0L, vL - T0L, T1L)
    arcR = rg.Arc(T1R, vR - T1R, T0R)
    parts = [rg.LineCurve(endL, T0L), arcL.ToNurbsCurve(), rg.LineCurve(T1L, T1R), arcR.ToNurbsCurve(), rg.LineCurve(T0R, endR)]
    j = rg.Curve.JoinCurves(parts, 0.2)
    if j is None or len(j) != 1:
        return None, "연결 실패"
    new = j[0]
    if new.PointAtStart.X > 0:
        new.Reverse()
    return new, ""


def cut_long_leg(g, zl, zr, exact_ends):
    """C1·C4: 아랫끝을 C6 호 시작점 높이에서 자른다. exact_ends=(왼쪽 점, 오른쪽 점)이면 그 점(같은 y 의 C1), 없으면 z 로."""
    S = [g.SegmentCurve(i) for i in range(g.SegmentCount)]
    if len(S) != 5:
        return None, "조각 %d (5 아님)" % len(S)
    s0a = S[0].PointAtStart
    s0b = S[0].PointAtEnd
    s4a = S[4].PointAtStart
    s4b = S[4].PointAtEnd
    if exact_ends is not None:
        newL, newR = exact_ends
    else:
        newL = s0a + (s0b - s0a) * ((zl - s0a.Z) / (s0b.Z - s0a.Z))
        newR = s4b + (s4a - s4b) * ((zr - s4b.Z) / (s4a.Z - s4b.Z))
    parts = [rg.LineCurve(newL, s0b), S[1], S[2], S[3], rg.LineCurve(s4a, newR)]
    j = rg.Curve.JoinCurves(parts, 0.2)
    if j is None or len(j) != 1:
        return None, "연결 실패"
    new = j[0]
    if new.PointAtStart.X > 0:
        new.Reverse()
    return new, ""


# ---------------------------------------------------------------- 실행
def run(dry=True, c6="C6", align=("C2", "C3", "C4", "C5"), cut=("C1", "C4"), pitch_half=125, a_c6=A_C6, rb=RB_DEFAULT, doc=None, root=None):
    d = doc if doc is not None else Rhino.RhinoDoc.ActiveDoc
    R = root or detect_root(d)
    RC = R + "-RC-"
    RP = R + "-R-"
    brep = find_coping(d)
    out = []
    if brep is None:
        return "코핑 구조체를 찾지 못함"
    bars = {}
    pipes = {}
    for mk in sorted(set((c6, "C1") + tuple(align) + tuple(cut))):
        b, p = collect(d, RC + "%s-y" % mk, RP + "%s-y" % mk)
        bars[mk] = b
        pipes[mk] = p
    c1_curves = {}
    for nm, o in bars["C1"].items():
        y = y_of(nm, RC + "C1-")
        if y is None:
            out.append("%s 건너뜀: 이름 형식 미지원(좌·우 조각 등)" % nm)
            continue
        c1_curves["y%+d" % y] = o.Geometry
    done = 0
    changed = 0
    # 1) C6
    for nm in sorted(bars[c6].keys()):
        o = bars[c6][nm]
        g = o.Geometry
        y = y_of(nm, RC + "%s-" % c6)
        if y is None:
            out.append("%s 건너뜀: 이름 형식 미지원(좌·우 조각 등)" % nm)
            continue
        new, why, radii = rebuild_c6(g, c1_curves, y, pitch_half, a_c6, rb, brep)
        if new is None:
            out.append("%s 건너뜀: %s" % (nm, why))
            continue
        dl = new.GetLength() - g.GetLength()
        cv = cover_of(new, 400, brep)
        extra = ""
        if radii[0] > rb + 0.01 or radii[1] > rb + 0.01:
            extra = "  모서리 R 키움 L %.1f R %.1f" % radii
        out.append("%s %.1f -> %.1f (%+.1f) 최소피복 %.1f%s" % (nm, g.GetLength(), new.GetLength(), dl, cv, extra))
        if abs(dl) > 0.5:
            changed += 1
        if not dry:
            if replace_bar(d, o, pipes[c6][nm.replace(RC, RP, 1)], new, "rule_leg", u"코핑 다리발 규칙: C1 선 위로 맞춤"):
                done += 1
    # 2) 다리발을 C1 선(또는 양옆 C1 중간 선)에 맞춤: C2·C3·C4·C5. 꺾임 반지름·꼭짓점 거리(b)는 원래 값 유지
    for mk in align:
        for nm in sorted(bars[mk].keys()):
            o = bars[mk][nm]
            g = o.Geometry
            y = y_of(nm, RC + "%s-" % mk)
            if y is None:
                out.append("%s 건너뜀: 이름 형식 미지원(좌·우 조각 등)" % nm)
                continue
            new, why = rebuild_short(g, c1_curves, y, pitch_half)
            if new is None:
                out.append("%s 건너뜀: %s" % (nm, why))
                continue
            dl = new.GetLength() - g.GetLength()
            cv = cover_of(new, 400, brep)
            out.append("%s %.1f -> %.1f (%+.1f) 최소피복 %.1f" % (nm, g.GetLength(), new.GetLength(), dl, cv))
            if abs(dl) > 0.5:
                changed += 1
            if not dry:
                if replace_bar(d, o, pipes[mk][nm.replace(RC, RP, 1)], new, "rule_leg", u"코핑 다리발 규칙: C1 선 위로 맞춤"):
                    done += 1
    # 3) 긴 다리발(C1·C4): C6 호 시작점에서 자름 (C6 가 먼저 바뀐 뒤의 값을 쓴다)
    c6_curves = {}
    for nm, o in (bars[c6] if dry else dict((n, d.Objects.FindId(ob.Id)) for n, ob in bars[c6].items())).items():
        y = y_of(nm, RC + "%s-" % c6)
        if y is not None:
            c6_curves["y%+d" % y] = o.Geometry
    for mk in cut:
        for nm in sorted(bars[mk].keys()):
            o = bars[mk][nm]
            g = o.Geometry if dry else d.Objects.FindId(o.Id).Geometry
            y = y_of(nm, RC + "%s-" % mk)
            if y is None:
                out.append("%s 건너뜀: 이름 형식 미지원(좌·우 조각 등)" % nm)
                continue
            key = "y%+d" % y
            if key in c6_curves:
                c6g = c6_curves[key]
                tl_ = c6g.SegmentCurve(0).PointAtEnd
                tr_ = c6g.SegmentCurve(c6g.SegmentCount - 1).PointAtStart
                zl, zr, ex = tl_.Z, tr_.Z, (tl_, tr_)
            else:
                k1 = "y%+d" % (y - pitch_half)
                k2 = "y%+d" % (y + pitch_half)
                if k1 not in c6_curves or k2 not in c6_curves:
                    out.append("%s 건너뜀: 기준 C6 없음" % nm)
                    continue
                a1 = c6_curves[k1].SegmentCurve(0).PointAtEnd
                b1 = c6_curves[k2].SegmentCurve(0).PointAtEnd
                a2 = c6_curves[k1].SegmentCurve(c6_curves[k1].SegmentCount - 1).PointAtStart
                b2 = c6_curves[k2].SegmentCurve(c6_curves[k2].SegmentCount - 1).PointAtStart
                zl, zr, ex = 0.5 * (a1.Z + b1.Z), 0.5 * (a2.Z + b2.Z), None
            new, why = cut_long_leg(g, zl, zr, ex)
            if new is None:
                out.append("%s 건너뜀: %s" % (nm, why))
                continue
            dl = new.GetLength() - g.GetLength()
            out.append("%s %.1f -> %.1f (%+.1f)" % (nm, g.GetLength(), new.GetLength(), dl))
            if abs(dl) > 0.5:
                changed += 1
            if not dry:
                if replace_bar(d, o, pipes[mk][nm.replace(RC, RP, 1)], new, "rule_cut", u"코핑 다리발 규칙: C6 호 시작점에서 자름"):
                    done += 1
    out.insert(0, "dry=%s 처리=%d 길이가 바뀐 본=%d" % (dry, done, changed))
    return "\n".join(out)
