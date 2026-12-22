# -*- coding: utf-8 -*-
"""기초 철근(B 계열) — 도면에서 읽어 .3dm 에 추가한다(2026-11-11, 곡천교 시험). 값은 도면(EG-BIM 저장 dxf)·재료표·data/footing_rules.json 에서만 가져온다.
읽는 것
  - 기초 평면도: 철근 선(층 CS-RBAR-MAJR) 위치 목록 — 상면(윗 절반)·하면(아랫 절반) 글자 '상면/하면' 으로 어느 절반이 어느 면인지 정함, 절반만 그린 대칭 도면이므로 x·y 방향 위치를 중심 기준 거울 연장
  - 마크 풍선(블록 CSBNUM1-ST 의 RB_NO): 풍선이 중심 위쪽이면 상면·아래쪽이면 하면 철근
  - 재료표(table_generic): 직경·본수·길이·치수. 기초 개수로 나눠 기초당 본수. 길이식(L = A + k·B)은 치수와 L 로 역산
  - 마크 ↔ 위치 묶음: 같은 면에서 방향(x·y)별 본수 합이 맞고 직경·형식이 같은 마크끼리(부분합 탐색)
  - 정면도: 가장 바깥 겹의 방향 = 기초 안쪽 폭의 90 % 이상인 가로선이 기초 아래 +150 / 위 -100(규칙값) 높이에 있는 쪽
  - 피복: 도면 글자 '100(상면)' 등
  - B7 형(S 자형 전단 철근): 평면도 EREC 짧은 선(위치 점), B8 형(고리): 정면도 치수 'n@간격=합'
높이: 가장 바깥 겹 중심 = 아래 150 / 위 100(footing_rules.json), 안쪽 겹은 맞닿게(직경 평균 간격). 다리(굽힌 끝)는 안쪽으로, 끝이 피복을 넘으면 다리를 줄이고 점검표에 기록(피복 우선).
사용: python footing_rebar.py <구조읽기.json> <교각 dxf> <구조.3dm> <출력.3dm> <점검 json>"""
import collections
import itertools
import json
import math
import re
import sys
from pathlib import Path

import ezdxf
import rhino3dm as R

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import table_generic as TG  # noqa: E402
import lap_j as LJ  # noqa: E402
import footing_main_bars as FM  # noqa: E402

RULES = json.loads((HERE.parent / "data" / "footing_rules.json").read_text(encoding="utf-8"))
KDS = json.loads((HERE.parent / "data" / "bend_radius_kds.json").read_text(encoding="utf-8"))["by_designation"]
MAJR = "CS-RBAR-MAJR"


class _Pal(dict):
    """직경 번호에서 색을 정한다(직경 문자열을 코드에 쓰지 않음)."""
    def get(self, k, d=None):
        n = int("".join(c for c in str(k) if c.isdigit()) or 0)
        return ((n * 37) % 200 + 50, (n * 91) % 200 + 50, (n * 53) % 200 + 50, 255)


def dia_num(s):
    return float("".join(c for c in s if c.isdigit()))


def center_R(d):
    return KDS[str(int(round(d)))]["min_center_R"]


def plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


# ------------------------------------------------------------------ 읽기
def read_all(S, dxf):
    issues, notes = [], []
    msp = ezdxf.readfile(dxf).modelspace()
    fw, T = S["footing"]["width"][0], S["footing"]["thickness_dim"]
    F = len(S["footing"]["x_spans"])
    txt = [(plain(e.dxf.text if e.dxftype() == "TEXT" else e.text), e.dxf.insert[0], e.dxf.insert[1], e.dxf.layer) for e in msp if e.dxftype() in ("TEXT", "MTEXT")]
    lines = []
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer in (MAJR, "CS-RBAR-EREC"):
            a, b = e.dxf.start, e.dxf.end
            lines.append((e.dxf.layer, a[0], a[1], b[0], b[1]))
    # 평면 중심: 철근 선이 가장 많은 기초 평면 사각형
    best = None
    for (cx, cy) in S["footing"]["plan_centers"]:
        n = sum(1 for l in lines if l[0] == MAJR and abs((l[1] + l[3]) / 2 - cx) < fw / 2 + 50 and abs((l[2] + l[4]) / 2 - cy) < fw / 2 + 50)
        if best is None or n > best[0]:
            best = (n, cx, cy)
    cx, cy = best[1], best[2]
    inside = lambda l: abs(l[1] - cx) <= fw / 2 + 50 and abs(l[3] - cx) <= fw / 2 + 50 and abs(l[2] - cy) <= fw / 2 + 50 and abs(l[4] - cy) <= fw / 2 + 50
    P = [l for l in lines if inside(l)]
    # 상면 쪽(윗/아랫 절반)
    top_up = None
    for s, x, y, lay in txt:
        if s == "상면" and abs(x - cx) < fw and abs(y - cy) < fw:
            top_up = (y - cy) > 0
    if top_up is None:
        issues.append("평면도 '상면' 글자를 못 찾음 — 어느 절반이 상면인지 정할 수 없음")
        top_up = True
    sign = 1.0 if top_up else -1.0                          # rel_y*sign > 0 이면 상면 쪽
    cover = None
    for s, x, y, lay in txt:
        m = re.fullmatch(r"(\d+)\((상면|하면)\)", s)
        if m:
            cover = float(m.group(1))
    if cover is None:
        issues.append("피복 글자 '100(상면)' 형식을 못 찾음")
        cover = 100.0
    # 위치 목록
    V = [l for l in P if l[0] == MAJR and abs(l[1] - l[3]) < 1 and abs(l[4] - l[2]) > fw / 4]
    H = [l for l in P if l[0] == MAJR and abs(l[2] - l[4]) < 1 and abs(l[3] - l[1]) > fw / 4]
    Vtop = sorted({round(l[1] - cx, 1) for l in V if (((l[2] + l[4]) / 2 - cy) * sign) > 0})
    Vbot = sorted({round(l[1] - cx, 1) for l in V if (((l[2] + l[4]) / 2 - cy) * sign) < 0})
    Hrel_top = sorted({round((l[2] - cy) * sign, 1) for l in H if (l[2] - cy) * sign > 1})
    Hrel_bot = sorted({round((cy - l[2]) * sign, 1) for l in H if (l[2] - cy) * sign < -1})   # 하면 쪽 위치(중심에서의 거리, 양수)
    Hcenter = any(abs(l[2] - cy) < 1 for l in H)

    def mirrored(vals, center):
        vals = sorted(vals)
        sp = collections.Counter(round(b - a) for a, b in zip(vals, vals[1:])).most_common(1)[0][0] if len(vals) > 1 else None
        inc = center and vals and sp and abs(vals[0] - sp) < 2          # 중심선이 격자에 들어맞으면(첫 위치 = 간격) 중심 위치도 막대
        full = sorted({-v for v in vals} | set(vals) | ({0.0} if inc else set()))
        return full
    xdir_top = mirrored(Hrel_top, Hcenter)                  # x 방향 철근의 y 위치(중심 기준, 상면)
    xdir_bot = mirrored(Hrel_bot, Hcenter)                  # (하면)
    ydir_top, ydir_bot = Vtop, Vbot                         # y 방향 철근의 x 위치(전폭 그려짐)
    groups = {("top", "x"): xdir_top, ("top", "y"): ydir_top, ("bot", "x"): xdir_bot, ("bot", "y"): ydir_bot}
    # 마크 풍선
    bal = []
    for e in msp:
        if e.dxftype() == "INSERT" and e.dxf.name.startswith("CSBNUM1"):
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            if a.get("RB_NO", "").startswith("B"):
                inplan = abs(e.dxf.insert[0] - cx) < fw * 1.5 and abs(e.dxf.insert[1] - cy) < fw * 1.5
                bal.append((a["RB_NO"], (e.dxf.insert[1] - cy) * sign if inplan else None))
    side = {}
    for mk, ry in bal:
        if ry is None:
            side.setdefault(mk, set())
        else:
            side.setdefault(mk, set()).add("top" if ry > 0 else "bot")
    for mk in side:
        if not side[mk]:
            side[mk] = {"any"}                                  # 평면도에 풍선이 없는 마크(전단 철근·고리 등): 면 구분 없음
    # 재료표
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    marks = {}
    for mk, sd in side.items():
        r = rows.get(mk)
        if not r:
            issues.append("마크 %s 가 재료표에 없음" % mk)
            continue
        if len(sd) != 1:
            issues.append("마크 %s 풍선이 상면·하면 양쪽에 있음 %s" % (mk, sd))
        nf = r["n"] / F
        marks[mk] = dict(row=r, layer=sorted(sd)[0], per_footing=nf)
        if nf != int(nf):
            issues.append("마크 %s 본수 %d 가 기초 수 %d 로 나누어지지 않음" % (mk, r["n"], F))
    return dict(issues=issues, notes=notes, cx=cx, cy=cy, fw=fw, T=T, F=F, cover=cover, groups=groups, marks=marks, rows=rows, txt=txt, lines=lines, msp=msp, sign=sign)


def assign(info):
    """면별로 (방향 묶음 본수) <- (같은 직경·형식 마크들의 기초당 본수 합) 부분합 탐색. 반환 {(면,방향): [마크…]}"""
    out, issues = {}, []
    for face in ("top", "bot"):
        ms = [m for m, v in info["marks"].items() if v["layer"] == face and v["row"]["type"] not in ("XI", "VI")]
        ms = sorted(set(ms))
        gx, gy = len(info["groups"][(face, "x")]), len(info["groups"][(face, "y")])
        sols = []
        for k in range(1, len(ms) + 1):
            for sub in itertools.combinations(ms, k):
                rest = [m for m in ms if m not in sub]
                same = lambda s: len({(info["marks"][m]["row"]["dia"], info["marks"][m]["row"]["type"]) for m in s}) <= 1
                if not (same(sub) and same(rest)):
                    continue
                sx = sum(info["marks"][m]["per_footing"] for m in sub)
                sy = sum(info["marks"][m]["per_footing"] for m in rest)
                if sx == gx and sy == gy:
                    sols.append((list(sub), rest))
        if len(sols) != 1:
            issues.append("%s: 마크↔방향 묶음 해가 %d 개(x %d본, y %d본, 마크 %s)" % (face, len(sols), gx, gy, ms))
        if sols:
            out[(face, "x")], out[(face, "y")] = sols[0]
    return out, issues


def leg_info(row):
    """재료표 L 과 치수로 길이식 L = A + k·B 의 k 역산(k=0 직선, 1 한쪽 다리, 2 양쪽 다리)."""
    d = row["dims"]
    if not d:
        return float(row["L_mm"]), 0.0, 0                      # 직선(치수 칸 없음): 길이 = L
    A = d[0]
    if len(d) == 1 or row["type"] == "I":
        return A, 0.0, 0
    B = d[1]
    for k in (0, 1, 2):
        if abs(A + k * B - row["L_mm"]) <= 1.5:
            return A, B, k
    return A, B, None


def outer_dirs(info, S):
    """정면도의 기초 안 철근 선: 폭 90 % 이상인 가로선이 (아래+150 / 위-100) 에 있으면 x 방향이 가장 바깥 겹."""
    yb, yt = S["_yb"], S["_yt"]
    fw = info["fw"]
    res = {}
    wants = {"bot": yb + RULES["bottom_outer_center_from_bottom"], "top": yt - RULES["top_outer_center_from_top"]}
    ys = [round(l[2]) for l in info["lines"] if l[0] == MAJR and abs(l[2] - l[4]) < 1 and abs(l[3] - l[1]) > fw * 0.9 and yb < l[2] < yt]
    for face, w in wants.items():
        res[face] = "x" if any(abs(y - w) <= 2 for y in ys) else None
    return res


# ------------------------------------------------------------------ 형상
def P3(x, y, z):
    return R.Point3d(x, y, z)


def fillet_poly(pts, Rc):
    """직각 꺾임마다 반지름 Rc 호를 넣은 중심선(직선 + 호). pts: 3D 점(Point3d) 목록."""
    pc = R.PolyCurve()
    cur = pts[0]
    n = len(pts)
    total = 0.0
    for i in range(1, n - 1):
        a, p, b = pts[i - 1], pts[i], pts[i + 1]
        u1 = (p.X - a.X, p.Y - a.Y, p.Z - a.Z); l1 = math.sqrt(sum(c * c for c in u1)); u1 = tuple(c / l1 for c in u1)
        u2 = (b.X - p.X, b.Y - p.Y, b.Z - p.Z); l2 = math.sqrt(sum(c * c for c in u2)); u2 = tuple(c / l2 for c in u2)
        A_ = P3(p.X - u1[0] * Rc, p.Y - u1[1] * Rc, p.Z - u1[2] * Rc)
        B_ = P3(p.X + u2[0] * Rc, p.Y + u2[1] * Rc, p.Z + u2[2] * Rc)
        C_ = (A_.X + B_.X - p.X, A_.Y + B_.Y - p.Y, A_.Z + B_.Z - p.Z)               # 직각: 중심 = A + (B - P)
        v = (p.X - C_[0], p.Y - C_[1], p.Z - C_[2]); lv = math.sqrt(sum(c * c for c in v))
        M_ = P3(C_[0] + v[0] / lv * Rc, C_[1] + v[1] / lv * Rc, C_[2] + v[2] / lv * Rc)
        if A_.DistanceTo(cur) > 1e-6:
            pc.Append(R.LineCurve(cur, A_))
            total += A_.DistanceTo(cur)
        arc = R.Arc(A_, M_, B_)
        pc.Append(arc.ToNurbsCurve())                      # rhino3dm 은 ArcCurve 를 직접 못 만들어 정확한 유리 NURBS 호로 둔다
        total += arc.Length
        cur = B_
    pc.Append(R.LineCurve(cur, pts[-1]))
    total += cur.DistanceTo(pts[-1])
    return pc, total


def hook_bar(x, y, z0, A, B, C, Rc):
    """형식 XI 수직 철근(도면 모양 기호 G146 형 = 운곡교 B9 와 같은 형상): 아래 끝 = 90° 꺾임 + 다리 B(방향 dy), 위 끝 = 180° 갈고리(다리와 같은 평면·같은 쪽, 반원 지름 2Rc) + 연장 C(아래로).
    A = 전체 높이(아래 중심선 ~ 위 갈고리 윗점)."""
    pc = R.PolyCurve()
    total = 0.0
    dy = RULES.get("b7_leg_direction_y") or (-1.0 if y > 0 else 1.0)       # 다리 방향: 규칙 파일 값(모두 같은 쪽), 0 이면 기초 중심 쪽 거울
    L0 = P3(x, y + dy * B, z0)
    Ab, Bb = P3(x, y + dy * Rc, z0), P3(x, y, z0 + Rc)
    pc.Append(R.LineCurve(L0, Ab)); total += L0.DistanceTo(Ab)
    mid = P3(x, y + dy * Rc - dy * Rc * math.cos(math.pi / 4), z0 + Rc - Rc * math.sin(math.pi / 4))
    arc = R.Arc(Ab, mid, Bb); pc.Append(arc.ToNurbsCurve()); total += arc.Length
    zc = z0 + A - Rc
    T0 = P3(x, y, zc)
    pc.Append(R.LineCurve(Bb, T0)); total += Bb.DistanceTo(T0)
    # 도면 모양 기호(G146 형: 직선 a + 한쪽 끝 90° 다리 b + 반대쪽 끝 180° 갈고리 + 꼬리 c)는 한 평면 위에 있고, 다리와 갈고리 꼬리가 같은 쪽이다(사용자 2026-11-13).
    #   → 위 갈고리를 다리와 같은 평면(y–z)·같은 쪽(dy)으로 감고 꼬리 c 는 아래로. (이전: 갈고리를 x–z 평면에 둬서 다리와 직각이었음 = 오류)
    top, T1 = P3(x, y + dy * Rc, zc + Rc), P3(x, y + dy * 2 * Rc, zc)
    arc2 = R.Arc(T0, top, T1); pc.Append(arc2.ToNurbsCurve()); total += arc2.Length
    E = P3(x, y + dy * 2 * Rc, zc - C)
    pc.Append(R.LineCurve(T1, E)); total += T1.DistanceTo(E)
    return pc, total


def curve_len(pc):
    return getattr(pc, 'TotalLen', None) or (pc.PointAtStart.DistanceTo(pc.PointAtEnd))


def build(S, dxf, base3dm, out3dm, chk_json):
    info = read_all(S["structure"], dxf)
    issues = list(info["issues"])
    yb, yt = S["evidence"]["기초 아래 y / 위 y(도면)"]
    S["_yb"], S["_yt"] = yb, yt
    asg, iss2 = assign(info)
    new_read = None
    if iss2 or not asg:
        # 기존 부분합 배분이 해를 못 찾는 도면(한 위치에 직경이 다른 여러 겹): 풍선 지시선 읽기(footing_main_bars, 2026-11-18)로 대체
        F_ = info["F"]
        rows_ = {m: r for m, r in info["rows"].items() if m.startswith("B")}
        nper_ = {m: r["n"] / F_ for m, r in rows_.items()}
        iss_new, ass_new, dev_new = [], [], []
        try:
            new_read = FM.read_main(info, S, S["structure"]["footing"]["x_spans"], yb, yt, rows_, nper_, iss_new, ass_new, dev_new)
        except Exception as ex_:
            import traceback as _tb
            _tl = [l_.strip() for l_ in _tb.format_exc().splitlines() if "File" in l_][-1:] 
            iss_new.append("풍선 지시선 읽기 실패(%s, %s) — 기존 방식 결과만 사용" % (ex_, " ".join(_tl)[-90:]))
            new_read = None
        if new_read is not None:
            issues = [i_ for i_ in issues if "풍선이 상면·하면 양쪽" not in i_]
            asg = {}
            issues += iss_new
        else:
            issues += iss2 + iss_new
        pre_assume, pre_dev = (ass_new, dev_new) if new_read is not None else ([], [])
    else:
        issues += iss2
        pre_assume, pre_dev = [], []
    outer = outer_dirs(info, S)
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    el0 = S["structure"]["EL"]["footing_bottom"]
    T, cover, fw = info["T"], info["cover"], info["fw"]
    m3 = R.File3dm.Read(str(base3dm))
    # 층: P1::철근::기초::<마크>
    root = next(l for l in m3.Layers if str(l.ParentLayerId) == "00000000-0000-0000-0000-000000000000")

    def layer(path_names, color):
        parent = root
        idx = None
        for nm in path_names:
            ex = next((l for l in m3.Layers if l.Name == nm and l.ParentLayerId == parent.Id), None)
            if ex is None:
                ex = R.Layer(); ex.Name = nm; ex.ParentLayerId = parent.Id; ex.Color = color
                i = m3.Layers.Add(ex); ex = m3.Layers[i]
            parent = ex
            idx = ex.Index
        return idx
    def add_cl(crv, mk, row, occ, extra=None, member="기초"):
        """기존 모델 규칙: 중심선 = <루트>::철근::중심선 층, 이름 <루트>-RC-<마크>-<발생>, 속성 id·mark·dia·shape·occurrence·host·design_length·member."""
        att = R.ObjectAttributes()
        att.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
        att.Name = "%s-RC-%s-%s" % (root.Name, mk, occ)
        att.SetUserString("id", att.Name)
        for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", occ), ("host", root.Name + "-FT"), ("design_length", "%.3f" % row["L_mm"]), ("member", member)):
            att.SetUserString(a_, str(v_))
        for a_, v_ in (extra or {}).items():
            att.SetUserString(a_, str(v_))
        m3.Objects.Add(crv, att)
    pal = _Pal()
    layer(["철근"], (80, 80, 80, 255)); layer(["철근", "중심선"], (60, 60, 60, 255))
    check = dict(issues=[], deviations=[], built=collections.OrderedDict(), assumptions=[])
    check["assumptions"] += pre_assume
    check["deviations"] += pre_dev
    spans = S["structure"]["footing"]["x_spans"]
    centers_x = [((a + b) / 2.0 - cl) for a, b in spans]
    n_added = collections.Counter()
    # --- 층 높이(바닥 기준 z). 사용자 규칙(2026-11-12): ㄷ형(다리 있는) 철근이 주철근 → 바깥 겹에서 피복을 지키고, 직선 철근은 그 안쪽(위)에 깐다.
    #     ㄷ형끼리·직선끼리면 직경이 큰 쪽이 주철근. 직경까지 같으면 정면도에서 읽은 바깥 방향(outer_dirs)을 따른다. 높이 = 피복 + 주철근 반지름(피복 우선).
    zlev = {}
    layer_rule = {}
    for face in ("bot", "top"):
        gx_, gy_ = asg.get((face, "x")), asg.get((face, "y"))
        if not gx_ or not gy_:
            continue

        def score(mks_):
            legs = [dia_num(info["marks"][m]["row"]["dia"]) for m in mks_ if leg_info(info["marks"][m]["row"])[2]]
            alld = [dia_num(info["marks"][m]["row"]["dia"]) for m in mks_]
            return (1 if legs else 0, max(legs) if legs else max(alld))
        sx_, sy_ = score(gx_), score(gy_)
        if sx_ != sy_:
            od = "x" if sx_ > sy_ else "y"
            why = "ㄷ형·큰 직경이 주철근(x %s, y %s)" % (sx_, sy_)
        else:
            od = outer.get(face)
            if od is None:
                issues.append("%s 면 가장 바깥 겹 방향을 정면도에서 못 찾음 — x 방향을 바깥으로 둠(확인 필요)" % face)
                od = "x"
            why = "ㄷ형 여부·직경이 같아 정면도 바깥 방향을 따름"
        idr = "y" if od == "x" else "x"
        mo = asg.get((face, od)); mi = asg.get((face, idr))
        do = max(dia_num(info["marks"][m]["row"]["dia"]) for m in mo); di = max(dia_num(info["marks"][m]["row"]["dia"]) for m in mi)
        if face == "bot":
            zo = cover + do / 2.0; zi = zo + (do + di) / 2.0
        else:
            zo = T - cover - do / 2.0; zi = zo - (do + di) / 2.0
        zlev[(face, od)], zlev[(face, idr)] = zo, zi
        check.setdefault("layer_dia", {})[face] = [do, di]                       # 겹별 지름(기둥 철근이 하부 철근망 위에 얹힐 때 씀)
        layer_rule["%s 바깥=%s" % (face, od)] = why
        drawn = outer.get(face)
        if drawn is not None and drawn != od:
            check["deviations"].append(dict(mark="%s면 겹 순서" % face, built=od, table=drawn, reason="사용자 규칙(ㄷ형·큰 직경이 주철근, 피복 우선)과 정면도 바깥 방향이 다름 — 규칙을 따름"))
    check["layer_rule"] = layer_rule
    check["levels_z_above_footing_bottom"] = {"%s-%s" % k: v for k, v in zlev.items()}
    for (face, dr), mks in asg.items():
        pos = info["groups"][(face, dr)]
        # 마크 교대 배분: 본수 많은 마크부터 번갈아(같은 직경·형식·길이식)
        order = sorted(mks, key=lambda m: -info["marks"][m]["per_footing"])
        seq = []
        cnt = {m: info["marks"][m]["per_footing"] for m in order}
        left = dict(cnt)
        while any(v > 0 for v in left.values()):
            for m in order:
                if left[m] > 0:
                    seq.append(m); left[m] -= 1
        if len(order) > 1:
            check["assumptions"].append("%s %s 방향: 마크 %s 를 위치 순서대로 교대 배치(도면 풍선이 가리키는 개별 위치 미확정)" % (face, dr, order))
        z = zlev.get((face, dr))
        if z is None:
            continue
        for fi, cxm in enumerate(centers_x, 1):
            for k, p in enumerate(pos):
                mk = seq[k % len(seq)] if len(order) > 1 else order[0]
                if len(order) > 1:
                    mk = seq[k] if k < len(seq) else order[-1]
                row = info["marks"][mk]["row"]
                A, B, kk = leg_info(row)
                d = dia_num(row["dia"])
                Rc = center_R(d)
                # 다리: 안쪽(상면 아래로, 하면 위로), 끝이 피복을 넘지 않게
                Bu = B
                if kk:
                    room = (z - cover) if face == "top" else ((T - cover) - z)
                    if B > room:
                        check["deviations"].append(dict(mark=mk, footing=fi, pos=p, table_leg=B, used_leg=room, reason="다리 끝이 피복 %g 를 넘어 줄임" % cover))
                        Bu = room
                sgn = -1.0 if face == "top" else 1.0
                if dr == "x":
                    p0, p1 = (cxm - A / 2.0, p), (cxm + A / 2.0, p)
                    P_ = [P3(p0[0], p0[1], el0 + z + sgn * Bu), P3(p0[0], p0[1], el0 + z), P3(p1[0], p1[1], el0 + z), P3(p1[0], p1[1], el0 + z + sgn * Bu)] if kk else [P3(p0[0], p0[1], el0 + z), P3(p1[0], p1[1], el0 + z)]
                else:
                    p0, p1 = (cxm + p, -A / 2.0), (cxm + p, A / 2.0)
                    P_ = [P3(p0[0], p0[1], el0 + z + sgn * Bu), P3(p0[0], p0[1], el0 + z), P3(p1[0], p1[1], el0 + z), P3(p1[0], p1[1], el0 + z + sgn * Bu)] if kk else [P3(p0[0], p0[1], el0 + z), P3(p1[0], p1[1], el0 + z)]
                crv, ln = fillet_poly(P_, Rc) if kk else (R.LineCurve(P_[0], P_[1]), P_[0].DistanceTo(P_[1]))
                add_cl(crv, mk, row, "f%d-%s%03d" % (fi, dr, k + 1), dict(face=face, dir=dr, footing=fi))
                n_added[mk] += 1
                b = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], lens=[]))
                b["count"] += 1
                if len(b["lens"]) < 2:
                    b["lens"].append(round(ln, 1))
    # --- 풍선 지시선 읽기 결과(FM)로 만드는 주철근·중간 철근·고리
    if new_read is not None:
        Tn = T
        botz = []
        for b in new_read["bars"]:
            mk = b["mark"]
            row = info["rows"][mk]
            A, B, kk = leg_info(row)
            d = dia_num(row["dia"]); Rc = center_R(d); z = b["z"]; r_ = d / 2.0
            face = b["face"]
            if face == "bot":
                sgn, room = 1.0, (Tn - cover - r_) - z
            elif face == "top":
                sgn, room = -1.0, z - (cover + r_)
            else:
                sgn = 1.0 if z < Tn / 2.0 else -1.0
                room = ((Tn - cover - r_) - z) if sgn > 0 else (z - (cover + r_))
            Bu = B
            if kk and B > room:
                check["deviations"].append(dict(mark=mk, table_leg=B, used_leg=round(room, 1), z=round(z, 1), reason="다리 끝이 피복 %g 를 넘어 줄임(철근 반지름 포함)" % cover))
                Bu = room
            if kk and face == "mid":
                check["assumptions"].append("%s: 중간 높이 철근 다리 방향은 도면에서 읽히지 않아 기초 중간 높이(T/2) 쪽으로 둠(가정)" % mk) if not any(a_.startswith(mk + ": 중간 높이 철근 다리") for a_ in check["assumptions"]) else None
            for fi, cxm in enumerate(centers_x, 1):
                for k, p in enumerate(b["pos"]):
                    if b["dir"] == "x":
                        p0, p1 = (cxm - A / 2.0, p), (cxm + A / 2.0, p)
                    else:
                        p0, p1 = (cxm + p, -A / 2.0), (cxm + p, A / 2.0)
                    zz = el0 + z
                    P_ = [P3(p0[0], p0[1], zz + sgn * Bu), P3(p0[0], p0[1], zz), P3(p1[0], p1[1], zz), P3(p1[0], p1[1], zz + sgn * Bu)] if kk else [P3(p0[0], p0[1], zz), P3(p1[0], p1[1], zz)]
                    crv, ln = fillet_poly(P_, Rc) if kk else (R.LineCurve(P_[0], P_[1]), P_[0].DistanceTo(P_[1]))
                    add_cl(crv, mk, row, "f%d-%s-z%d-%03d" % (fi, b["dir"], round(b["z"]), k + 1), dict(face=face, dir=b["dir"], footing=fi, z_above_bottom=round(z, 1)))
                    n_added[mk] += 1
                    bb = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], lens=[]))
                    bb["count"] += 1
                    if len(bb["lens"]) < 2:
                        bb["lens"].append(round(ln, 1))
            if face == "bot":
                botz.append((z, d))
            check.setdefault("levels_z_above_footing_bottom", {})["%s-%s-%s-z%d" % (face, mk, b["dir"], round(z))] = round(z, 1)
        if botz:
            zt, dt = max(botz)
            check["levels_z_above_footing_bottom"] = {k_: v_ for k_, v_ in check["levels_z_above_footing_bottom"].items() if not k_.startswith("bot-")}
            check["levels_z_above_footing_bottom"]["bot-top"] = round(zt, 1)
            check.setdefault("layer_dia", {})["bot"] = [dt]
        for rg in new_read["rings"]:
            mk = rg["mark"]
            row = info["rows"][mk]
            d = dia_num(row["dia"]); Rr = center_R(d)
            for fi, cxm in enumerate(centers_x, 1):
                for k, z in enumerate(rg["z"]):
                    Jl, jsrc = LJ.lap_J(dxf, mk, row["dia"], "기초")
                    if k == 0 and fi == 1:
                        check["assumptions"].append("%s: 고리를 ㄷ 2조각 + 겹침 J %.0f 로 만듦(%s). 재료표 L(=2(A+B)) 과 J 만큼 달라짐 — 설계자 확인 대상" % (mk, Jl, jsrc))
                    hx, hy = rg["hx"], rg["hy"]
                    p1, l1_ = fillet_poly([P3(cxm + Jl / 2, hy, el0 + z), P3(cxm - hx, hy, el0 + z), P3(cxm - hx, -hy, el0 + z), P3(cxm + Jl / 2, -hy, el0 + z)], Rr)
                    p2, l2_ = fillet_poly([P3(cxm - Jl / 2, -hy, el0 + z), P3(cxm + hx, -hy, el0 + z), P3(cxm + hx, hy, el0 + z), P3(cxm - Jl / 2, hy, el0 + z)], Rr)
                    for ps, pcv, ln_ in (("s1", p1, l1_), ("s2", p2, l2_)):
                        att = R.ObjectAttributes()
                        att.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
                        att.Name = "%s-RC-%s-%s" % (root.Name, mk, "f%d-%03d-%s" % (fi, k + 1, ps))
                        att.SetUserString("id", att.Name)
                        for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", "f%d-%03d-%s" % (fi, k + 1, ps)), ("host", root.Name + "-FT"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기초"), ("footing", fi), ("J", "%.0f" % Jl)):
                            att.SetUserString(a_, str(v_))
                        m3.Objects.Add(pcv, att)
                        b_ = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], lens=[]))
                        if ps == "s1":
                            b_["count"] += 1
                            b_["_pend"] = ln_
                        elif len(b_["lens"]) < 2:
                            b_["lens"].append(round(b_.get("_pend", 0) + ln_, 1))
    # --- B7 형(S 자형 전단 철근): 평면도 EREC 짧은 선 = 위치. 형식 XI = 수직 A + 갈고리 B + C
    shear = [mk for mk, v in info["marks"].items() if v["row"]["type"] == "XI"]
    for mk in shear:
        row = info["marks"][mk]["row"]
        pts = [(round(l[1] - info["cx"], 1), round(((l[2] + l[4]) / 2.0 - info["cy"]), 1)) for l in info["lines"] if l[0] == "CS-RBAR-EREC" and abs(l[1] - l[3]) < 1 and abs(abs(l[4] - l[2]) - 50) < 1
               and abs(l[1] - info["cx"]) <= fw / 2 and abs((l[2] + l[4]) / 2 - info["cy"]) <= fw / 2]
        pts = sorted(set(pts))
        # 줄 배열 규칙(사용자 2026-11-13: 하나 걸러·CTC): 평면도에 한쪽 절반만 그려져 있으면, 줄 간격(CTC)은 그려진 줄의 간격을 전체에 균등하게 쓰고(중심 양쪽 p/2),
        #   줄의 x 위치 집합(실선 줄·점선 줄)은 줄 순서대로 계속 번갈아 놓는다 — 중심을 넘어서도 이어서(거울로 접어 같은 집합이 맞닿지 않게).
        #   양쪽이 모두 그려져 있으면 그려진 그대로 쓴다.
        ys_d = sorted({round(y, 1) for _, y in pts})
        neg_, pos_ = [y for y in ys_d if y < 0], [y for y in ys_d if y > 0]
        half_ = (bool(neg_) != bool(pos_))
        if half_ and len(ys_d) >= 2:
            near_first = sorted(ys_d, key=abs)                                          # 중심에서 가까운 줄부터
            sgn_ = -1.0 if neg_ else 1.0
            pitch_ = sorted(abs(b_ - a_) for a_, b_ in zip(near_first, near_first[1:]))[len(near_first) // 2 - 0]
            xs_row = {y: tuple(sorted(x for x, yy in pts if round(yy, 1) == y)) for y in near_first}
            phases_ = []
            for y in near_first:
                if xs_row[y] not in phases_:
                    phases_.append(xs_row[y])
            n_half = len(near_first)
            new_full = set()
            for k_, y in enumerate(near_first):                                          # 그려진 쪽: 줄 위치는 균등 CTC, x 집합은 그려진 그대로
                for x in xs_row[y]:
                    new_full.add((x, round(sgn_ * (pitch_ / 2.0 + pitch_ * k_), 1)))
            for k_ in range(n_half):                                                    # 반대쪽: 중심 가까운 줄부터 번갈아 이어서(그려진 쪽 가장 가까운 줄과 다른 집합부터)
                ph_ = phases_[(k_ + 1) % len(phases_)] if len(phases_) > 1 else phases_[0]
                for x in ph_:
                    new_full.add((x, round(-sgn_ * (pitch_ / 2.0 + pitch_ * k_), 1)))
            off_ = abs(near_first[0]) - pitch_ / 2.0
            if abs(off_) > 1:
                check["deviations"].append(dict(mark=mk, built="줄 간격 균등 %g(중심 대칭)" % pitch_, table="도면 첫 줄이 중심에서 %.1f" % abs(near_first[0]), reason="도면 줄 위치가 균등 CTC 대칭 배열과 %.1f mm 어긋남 — CTC 균등 규칙을 따름(도면 중심선·줄 간격 읽기 한계)" % abs(off_)))
            full = sorted(new_full)
        else:
            full = set(pts)
            for x, y in pts:
                full.add((x, -y))
            full = sorted(full)
        # 사용자 지적(2026-11-12): 줄마다 실선·점선 위치가 번갈아 CTC 의 반만큼 엇갈리는 '지그재그'가 도면 그대로다(이전 D7 의 '앞=실선 위치, 뒤=점선 위치'로 모든 줄을 같은 x 에 둔 것은 도면 읽기 오류).
        #   위치는 평면도 짧은 선(줄마다 x 집합이 번갈아 달라짐)을 그대로 쓰고(절반 도면은 y 거울), 정면도 실선·점선 x 집합과 대조해 점검만 한다.
        c1 = (spans[0][0] + spans[0][1]) / 2.0
        xsets = collections.defaultdict(set)
        for l_ in info["msp"]:
            if l_.dxftype() == "LINE" and l_.dxf.layer == "CS-RBAR-EREC":
                mx, my = (l_.dxf.start[0] + l_.dxf.end[0]) / 2.0, (l_.dxf.start[1] + l_.dxf.end[1]) / 2.0
                if spans[0][0] <= mx <= spans[0][1] and yb <= my <= yt and abs(l_.dxf.start[0] - l_.dxf.end[0]) + abs(l_.dxf.start[1] - l_.dxf.end[1]) > 20:
                    xsets[((l_.dxf.linetype or "").upper(), round(my))].add(round(mx - c1))
        big = {k: vs for k, vs in xsets.items() if len(vs) >= 10}
        solid = sorted({v for k, vs in big.items() if k[0] in ("CONTINUOUS", "BYLAYER") for v in vs})
        hidden = sorted({v for k, vs in big.items() if "HIDDEN" in k[0] or "DASH" in k[0] for v in vs})
        rows_x = collections.defaultdict(set)
        for x_, y_ in full:
            rows_x[round(y_)].add(round(x_))
        phases = sorted({min(v) for v in rows_x.values()})
        zig = len(phases) >= 2
        check["assumptions"].append("%s: 위치 = 평면도 짧은 선 %d개(줄 %d개 × 줄마다 x 집합이 번갈아 %s) — 정면도 실선 %d개·점선 %d개(반 피치 엇갈림)와 대조%s" % (
            mk, len(full), len(rows_x), ("지그재그: 줄 시작 x 가 %s" % phases[:3]) if zig else "엇갈림 없음", len(solid), len(hidden),
            "" if (solid and hidden and len(solid) == len(hidden) == max(len(v) for v in rows_x.values())) else " (개수 불일치 — 확인 필요)"))
        if not zig:
            issues.append("%s: 평면도 줄이 지그재그가 아님(줄 시작 x %s) — 도면 확인 필요" % (mk, phases))
        A, B, C = row["dims"][0], row["dims"][1], row["dims"][2]
        d = dia_num(row["dia"])
        nf = int(info["marks"][mk]["per_footing"])
        if len(full) != nf:
            issues.append("%s: 평면 위치 %d 개 ≠ 기초당 본수 %d" % (mk, len(full), nf))
        for fi, cxm in enumerate(centers_x, 1):
            for k, (x, y) in enumerate(full):
                z0 = cover
                crv, ln = hook_bar(cxm + x, y, el0 + z0, A, B, C, center_R(d))      # 아래 90° 다리(B) + 위 180° 갈고리(연장 C)  — 사용자 결정 D7
                add_cl(crv, mk, row, "f%d-%03d" % (fi, k + 1), dict(footing=fi))
                n_added[mk] += 1
                b = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], lens=[]))
                b["count"] += 1
                if len(b["lens"]) < 2:
                    b["lens"].append(round(ln, 1))
        check["assumptions"].append("%s: 모양 = 운곡교 B9 와 같은 형상(사용자 결정 D7): 아래 90° 다리 B(모두 같은 방향, 규칙 파일 b7_leg_direction_y) + 위 180° 갈고리 C(다리와 같은 평면·같은 쪽, 도면 모양 기호 G146 형 + 사용자 2026-11-13). 다리 방향은 사용자 규칙, 높이(피복 %g ~ +%g)" % (mk, cover, A))
    # --- B8 형(고리 VI): 정면도 치수 'n@간격=합' 의 위치로 높이 정함
    ringm = [mk for mk, v in info["marks"].items() if v["row"]["type"] == "VI"]
    for mk in ringm:
        row = info["marks"][mk]["row"]
        side_ = row["dims"][0]
        zs = None
        for s, x, y, lay in info["txt"]:
            m = re.fullmatch(r"(\d+)@(\d+)=([\d.]+)", s)
            if m and yb - 100 < y < yt + 100 and lay == "CS-DIMT":
                n_, pit = int(m.group(1)), int(m.group(2))
                # 이 글자를 가진 수직 치수선의 시작 y
                cand = [l for l in info["msp"] if l.dxftype() == "LINE" and l.dxf.layer == "CS-DIML" and abs(l.dxf.start[0] - l.dxf.end[0]) < 1 and abs(abs(l.dxf.start[1] - l.dxf.end[1]) - n_ * pit) < 2 and abs(l.dxf.start[0] - x) < 800 and yb - 5 <= min(l.dxf.start[1], l.dxf.end[1]) and max(l.dxf.start[1], l.dxf.end[1]) <= yt + 5]
                if cand:
                    y0 = min(cand[0].dxf.start[1], cand[0].dxf.end[1])
                    zs = [y0 - yb + i * pit for i in range(n_ + 1)]
        nf = info["marks"][mk]["per_footing"]
        if zs is None or len(zs) != nf:
            # 'n@간격=합' 치수가 없는 시트(예: 곡천교 표1·3·5·6): 풍선 지시선이 가리키는 정면도 단면 점(CSBSEC1)의 높이를 쓴다 — 간격 글자('@ 300')를 균등 간격으로 읽지 않는다
            #   (점이 450·750·1350·1650 처럼 300·600·300 간격이라 균등 @300 이면 틀림). 기초 왼쪽 가장자리 쪽 같은 x 열의 점이 기초당 본수와 같을 때만 사용.
            fl = S["structure"]["footing"]["x_spans"][0][0]
            cols_ = collections.defaultdict(list)
            for e_ in info["msp"]:
                if e_.dxftype() == "INSERT" and e_.dxf.name == "CSBSEC1" and abs(e_.dxf.insert[0] - fl) < 400 and yb + 200 < e_.dxf.insert[1] < yt - 200:
                    cols_[round(e_.dxf.insert[0])].append(round(e_.dxf.insert[1] - yb, 1))
            cand = [sorted(v) for k_, v in cols_.items() if len(v) == nf]
            if cand:
                zs = cand[0]
                check["assumptions"].append("%s: 정면도 치수가 없어 링 높이를 정면도 점 %d 개의 높이로 읽음: %s (간격 글자의 균등 배치가 아님)" % (mk, nf, zs))
        src_ = "치수 n@간격=합" if (zs is not None and not any(a_.startswith(mk + ": 정면도 치수가 없어") for a_ in check["assumptions"])) else "정면도 점(CSBSEC1)"
        if zs is None or len(zs) != nf:
            issues.append("%s: 정면도 치수 'n@간격=합' 으로 고리 높이를 못 정함(%s 개, 기초당 %g 본)" % (mk, None if zs is None else len(zs), nf))
            continue
        # 읽은 위치 = 도면 그대로, 개수 = 기초당 본수(재료표)와 맞는지 확인해 기록. 간격이 균등이 아니면(예 300·600·300) 그대로 둔다.
        gaps_ = [round(b_ - a_) for a_, b_ in zip(zs, zs[1:])]
        check.setdefault("ring_levels", {})[mk] = dict(z=[round(z_, 1) for z_ in zs], source=src_, per_footing=nf, table_total=row["n"], count_match=(len(zs) * len(centers_x) == row["n"]), gaps=gaps_)
        d = dia_num(row["dia"])
        for fi, cxm in enumerate(centers_x, 1):
            for k, z in enumerate(zs):
                h = side_ / 2.0
                Jl, jsrc = LJ.lap_J(dxf, mk, row["dia"], "기초")                    # 링 = 가운데에서 J 만큼 겹치는 ㄷ 2조각(RULES G38), J = 엑셀 계산값
                if k == 0 and fi == 1:
                    check["assumptions"].append("%s: 링을 ㄷ 2조각 + 겹침 J %.0f 로 만듦(%s). 재료표 L 과 J 만큼 달라짐 — 설계자 확인 대상" % (mk, Jl, jsrc))
                Rr = center_R(d)
                p1, l1_ = fillet_poly([P3(cxm + Jl / 2, h, el0 + z), P3(cxm - h, h, el0 + z), P3(cxm - h, -h, el0 + z), P3(cxm + Jl / 2, -h, el0 + z)], Rr)
                p2, l2_ = fillet_poly([P3(cxm - Jl / 2, -h, el0 + z), P3(cxm + h, -h, el0 + z), P3(cxm + h, h, el0 + z), P3(cxm - Jl / 2, h, el0 + z)], Rr)
                for ps, pcv, ln_ in (("s1", p1, l1_), ("s2", p2, l2_)):
                    att = R.ObjectAttributes()
                    att.LayerIndex = layer(["철근", "중심선"], (60, 60, 60, 255))
                    att.Name = "%s-RC-%s-%s" % (root.Name, mk, "f%d-%03d-%s" % (fi, k + 1, ps))
                    att.SetUserString("id", att.Name)
                    for a_, v_ in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", "f%d-%03d-%s" % (fi, k + 1, ps)), ("host", root.Name + "-FT"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기초"), ("footing", fi), ("J", "%.0f" % Jl)):
                        att.SetUserString(a_, str(v_))
                    m3.Objects.Add(pcv, att)
                    b = check["built"].setdefault(mk, dict(count=0, table_L=row["L_mm"], lens=[]))
                    if ps == "s1":
                        b["count"] += 1
                        b["_pend"] = ln_
                    else:
                        if len(b["lens"]) < 2:
                            b["lens"].append(round(b.get("_pend", 0) + ln_, 1))
    check["issues"] = issues
    for mk, b in check["built"].items():
        v = info["marks"][mk]
        b["expected_count"] = int(v["per_footing"] * info["F"])
        b["match_count"] = b["count"] == b["expected_count"]
    m3.Write(str(out3dm), 7)
    Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    return check


def first_a_for_ring(corners, Rc, z):
    """닫힌 고리의 마지막 직선 끝 = 첫 모서리 호의 시작점."""
    a_, p_, b_ = corners[-1], corners[0], corners[1]
    u1 = (p_[0] - a_[0], p_[1] - a_[1]); l1 = math.hypot(*u1); u1 = (u1[0] / l1, u1[1] / l1)
    return P3(p_[0] - u1[0] * Rc, p_[1] - u1[1] * Rc, z)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    c = build(S, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
    print(json.dumps(c, ensure_ascii=False, indent=1))
