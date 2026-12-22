# -*- coding: utf-8 -*-
"""대호지교 기둥·말뚝 도면(교각도 18~21 dxf)에서 모델 입력값을 읽는다. 모델 값은 무조건 도면에서 온다(RULES G0).
 - read_variation_table(dxf19)  : 철근 변화치수표 H, H1~H7, N1~N5 (교각별)
 - read_material_tables(dxf20, dxf21) : 철근재료표 마크별 개수·형식·직경·A~R·길이 (교각별)
 - read_section_lines(dxf18)    : 단면의 P5 선(레이어 CS-RBAR-MAJR) 오프셋·반길이
 - read_section_rings(dxf18)    : 단면 점(CSBSEC1) 두 링 반지름과 점 수
읽지 못하면 예외를 던진다(조용히 기본값을 쓰지 않는다)."""
import math
import os
import re
import ezdxf

BS = chr(92)


def _clean(t):
    t = t.replace(BS + "P", " ")
    t = re.sub(re.escape(BS) + r"[A-Za-z][^;]*;", "", t)
    return re.sub(r"[{}]", "", t).strip()


# 도면 역할(내용으로 구분, 파일 이름·번호에 의존하지 않음 — RULES G22). 기존 호출의 키(교각도(NN))는 역할로 바꿔 찾는다.
ROLE_OF_KEY = {"교각도(01)": "struct", "교각도(18)": "section", "교각도(19)": "variation", "교각도(20)": "tables:0", "교각도(21)": "tables:1",
               "교각도(16)": "coping16", "교각도(17)": "coping17", "코핑구조도": "copingstruct"}
_ROLE_CACHE = {}


def classify_dxf(path):
    """도면 한 장의 역할: struct(구조도·말뚝좌표표) / section(기둥·말뚝 단면·정면도) / variation(변화치수표) / tables(철근재료표) / coping16(코핑 배근도) / coping17(코핑 재료표) / None."""
    key = (path, os.path.getmtime(path))
    if key in _ROLE_CACHE:
        return _ROLE_CACHE[key]
    try:
        _, it = _mtexts(path)
    except Exception:
        _ROLE_CACHE[key] = None
        return None
    txt = [t for x, y, t in it]
    if not txt:  # 코핑구조도는 MTEXT 가 아니라 TEXT 로 제목을 쓴다
        try:
            tt = [e.dxf.text for e in ezdxf.readfile(path).modelspace() if e.dxftype() == "TEXT"]
        except Exception:
            tt = []
        if any(t.replace(" ", "") == "철근재료표" for t in tt):
            _ROLE_CACHE[key] = "tables_text"   # 글자(TEXT)로 그린 재료표(RULES G24)
            return _ROLE_CACHE[key]
        if any("주철근 조립도" in t for t in tt):
            r = "footing" if any("기초 평면도" in t or "기초 조립용" in t for t in tt) else "copingstruct"
            _ROLE_CACHE[key] = r
            return r
    has = lambda k: any(k in t for t in txt)
    n_tab = sum(1 for t in txt if t.startswith("철근재료표("))
    role = None
    if has("말뚝좌표"):
        role = "struct"
    elif n_tab:
        role = "tables"
    elif has("기초 평면도") or has("기초 조립용"):
        role = "footing"          # 기초(푸팅) 배근도 — 코핑·기둥 생성기의 대상이 아님(다른 교량 도면 시험에서 코핑으로 오판하던 것을 분리)
    elif has("단면 A-A") and has("기둥 및"):
        role = "section"
    elif has("단면 A-A") and any("CYCLE" in t for t in txt):
        role = "coping16"
    elif has("두부보"):
        role = "coping17"
    elif has("기둥 및") and sum(1 for t in txt if "1.800" in t) >= 2:
        role = "variation"
    if role is None:  # MTEXT 가 조금 있어도 재료표를 TEXT 로 그린 도면(RULES G24)
        try:
            msp = ezdxf.readfile(path).modelspace()
            if any(e.dxftype() == "TEXT" and e.dxf.text.replace(" ", "").strip() == "철근재료표" for e in msp):
                import text_table_reader as _tt
                if _tt.read_tables(msp):   # 제목만 있는 표준 도면(작성기준 등)은 제외 — 마크 행이 실제로 있어야 함
                    role = "tables_text"
        except Exception:
            pass
    _ROLE_CACHE[key] = role
    return role


def discover(folder):
    """폴더(하위 포함)의 모든 .dxf 를 내용으로 구분: {역할: [경로(최근 순)]}. 재료표는 표 제목의 가장 작은 교각 번호 순."""
    found = {}
    for dp, _, fs in os.walk(folder):
        for f in fs:
            if f.lower().endswith(".dxf"):
                p = os.path.join(dp, f)
                r = classify_dxf(p)
                if r:
                    found.setdefault(r, []).append(p)
    for r in found:
        found[r].sort(key=lambda p: -os.path.getmtime(p))
    if "tables" in found:
        def first_pier(p):
            _, it = _mtexts(p)
            nums = [int(re.search(r"\(P(\d+)\)", t).group(1)) for x, y, t in it if t.startswith("철근재료표(")]
            return min(nums)
        uniq = {}
        for p in found["tables"]:
            uniq.setdefault(first_pier(p), p)  # 같은 내용의 복사본(하위 폴더)은 가장 최근 것 하나
        found["tables"] = [uniq[k] for k in sorted(uniq)]
    return found


def find_dxf(folder, key):
    """도면 dxf 를 찾는다. key 가 교각도(NN) 형식이면 **내용으로 역할을 판정**해 찾고(파일 이름이 달라도 됨), 못 찾으면 파일명에 key 가 든 .dxf(가장 최근)."""
    role = ROLE_OF_KEY.get(key)
    if role:
        idx = 0
        if ":" in role:
            role, idx = role.split(":")
            idx = int(idx)
        got = discover(folder).get(role, [])
        if len(got) > idx:
            return got[idx]
    best = None
    for dp, _, fs in os.walk(folder):
        for f in fs:
            if f.lower().endswith(".dxf") and key in f:
                p = os.path.join(dp, f)
                if best is None or os.path.getmtime(p) > os.path.getmtime(best):
                    best = p
    if best is None:
        raise FileNotFoundError("도면 dxf 없음: %s (dwg 를 dwg_to_dxf_all.py 로 먼저 변환)" % key)
    return best


def _mtexts(fn):
    doc = ezdxf.readfile(fn)
    out = []
    for e in doc.modelspace():
        if e.dxftype() == "MTEXT":
            t = _clean(e.text)
            if t:
                out.append((e.dxf.insert.x, e.dxf.insert.y, t))
        elif e.dxftype() == "TEXT":                       # EG-BIM 저장본은 글자가 MTEXT 가 아니라 TEXT — 같은 모양(위치, 정리한 글자)으로 함께 읽는다
            t = _clean(e.dxf.text)
            if t:
                out.append((e.dxf.insert.x, e.dxf.insert.y, t))
    return doc, out


def read_variation_table(dxf19):
    _, items = _mtexts(dxf19)
    hdr = [(x, t) for x, y, t in items if t in ("H", "H1", "H2", "H3", "H4", "H5", "H6", "H7", "N1", "N2", "N3", "N4", "N5")]
    # 머리글 줄: 'NO.' 와 같은 y
    no = [(x, y) for x, y, t in items if t == "NO."]
    if not no:
        raise RuntimeError("변화치수표 머리글 NO. 없음")
    x_no, y_no = no[0]
    cols = sorted((x, t) for x, t in [(x, t) for x, y, t in items if abs(y - y_no) < 40 and t in
                  ("H", "H1", "H2", "H3", "H4", "H5", "H6", "H7", "N1", "N2", "N3", "N4", "N5")])
    names = [t for _, t in cols]
    if len(names) != 13:
        raise RuntimeError("변화치수표 열 13개가 아님: %s" % names)
    res = {}
    for x, y, t in items:
        if re.fullmatch(r"P\d+", t) and abs(x - x_no) < 300:
            row = {}
            for xx, yy, tt in items:
                if abs(yy - y) < 40 and re.fullmatch(r"-?\d+(\.\d+)?", tt):
                    cx, cn = min(cols, key=lambda c: abs(c[0] - xx))
                    row[cn] = float(tt)
            res[t] = row
    return res


def read_material_tables(dxf_list):
    """{교각: {마크: dict(n, shape, dia, A, B, C, D, R, L)}} (m 단위는 mm 로 환산)."""
    res = {}
    for fn in dxf_list:
        _, items = _mtexts(fn)
        titles = [(x, y, re.search(r"\((P\d+)\)", t).group(1)) for x, y, t in items if t.startswith("철근재료표(")]
        heads = [(x, y) for x, y, t in items if t.replace(" ", "") == "번호"]
        for tx, ty, pier in titles:
            # 번호 열: 제목 아래(1,800 이내)에 있는 '번 호' 머리글 중, 같은 줄 제목들을 x 순서로 짝지음
            same = sorted(t for t in titles if abs(t[1] - ty) < 60)
            hh = sorted(h for h in heads if 0 < ty - h[1] < 1800)
            hh = [h for h in hh if abs(h[1] - min(q[1] for q in hh)) < 60] if hh else []
            if len(hh) != len(same):
                raise RuntimeError("재료표 머리글·제목 수가 다름: %s" % pier)
            x0 = hh[same.index((tx, ty, pier))][0]
            offs = {"mark": 0, "shape": 1135, "dia": 2158, "n": 3180, "A": 4408, "B": 5737, "C": 6832, "D": 7742, "R": 8785, "L": 10115}
            # 열 위치는 도면마다 다르다 → 머리글 줄에서 읽는다(같은 줄의 '형 식·직 경·개 수·A·B·C·D·R·길 이' 글자 x). 못 읽는 열은 위의 기본값을 쓴다.
            hy_ = hh[same.index((tx, ty, pier))][1]
            names_ = {"형식": "shape", "직경": "dia", "개수": "n", "A": "A", "B": "B", "C": "C", "D": "D", "R": "R", "길이": "L"}
            for xx, yy, tt in items:
                if abs(yy - hy_) < 80 and x0 - 200 < xx < x0 + 11500:
                    k_ = names_.get(tt.replace(" ", ""))
                    if k_ and k_ != "L":
                        offs[k_] = xx - x0
            ly_ = [(xx, yy) for xx, yy, tt in items if tt.replace(" ", "") == "길이" and abs(yy - hy_) < 600 and x0 < xx < x0 + 11500]
            if ly_:
                offs["L"] = ly_[0][0] - x0 - 250                # '길 이' 머리글은 값 칸보다 위·왼쪽에 놓임: 값 열은 머리글 글자 오른쪽 가까이(기본 간격 유지)
            # 이 표 아래쪽 행: 같은 열 x, 제목보다 아래, 다음(아래) 제목 위
            below = [y for x, y, _ in titles if abs(x - tx) < 300 and y < ty]
            ybot = max(below) if below else -1e9
            rows = {}
            for x, y, t in items:
                if abs(x - x0) < 500 and ybot < y < ty and re.fullmatch(r"P\d+(-\d+)?", t):      # 번호 열 폭 안(마크 글자 위치는 도면마다 조금씩 다름)
                    rows[t] = y
            last_dia = None
            for mk, y in sorted(rows.items(), key=lambda kv: -kv[1]):
                def at(col):
                    c = [tt for xx, yy, tt in items if abs(yy - y) < 40 and abs(xx - (x0 + offs[col])) < 380]
                    return c[0] if c else None
                dia = at("dia")
                if dia in (None, '"'):
                    dia = last_dia
                last_dia = dia
                num = lambda v: float(v) if v and re.fullmatch(r"\d+(\.\d+)?", v) else None
                rec = {"n": int(at("n")), "shape": at("shape"), "dia": dia}
                for k in ("A", "B", "C", "D", "R", "L"):
                    v = num(at(k))
                    if v is not None:
                        rec[k] = v * 1000.0 if v < 100 and k in ("A", "B", "C", "D", "R", "L") and "." in at(k) else v
                res.setdefault(pier, {})[mk] = rec
    return res


def read_section_lines(dxf18):
    """단면(점 112개 클러스터) 안의 P5 선: 반환 {'off': 오프셋 절댓값 목록, 'half': 반길이, 'n': 선 수}."""
    doc = ezdxf.readfile(dxf18)
    msp = doc.modelspace()
    dots = [(e.dxf.insert.x, e.dxf.insert.y) for e in msp if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1"]
    cl = []
    for d in dots:
        for c in cl:
            if math.dist(c[0], d) < 2600:
                c[1].append(d)
                break
        else:
            cl.append([d, [d]])
    cents = []
    for c in cl:
        xs = [p[0] for p in c[1]]
        ys = [p[1] for p in c[1]]
        if len(c[1]) >= 50:
            cents.append(((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, len(c[1])))
    if not cents:
        raise RuntimeError("단면 점 클러스터 없음")
    cx, cy, n = cents[0]
    offs, halves = set(), set()
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-RBAR-MAJR":
            a, b = e.dxf.start, e.dxf.end
            L = math.dist((a.x, a.y), (b.x, b.y))
            if L > 200 and all(abs(p.x - cx) < 1800 and abs(p.y - cy) < 1800 for p in (a, b)):
                if abs(a.y - b.y) < 1e-6:
                    offs.add(round(abs(a.y - cy)))
                    halves.add(round(L / 2))
                elif abs(a.x - b.x) < 1e-6:
                    offs.add(round(abs(a.x - cx)))
                    halves.add(round(L / 2))
    return {"off": sorted(offs), "half": sorted(halves), "center": (cx, cy)}


def read_section_rings(dxf18):
    """단면 점으로 링 반지름(작은/큰)과 링당 점 수."""
    sl = read_section_lines(dxf18)
    cx, cy = sl["center"]
    doc = ezdxf.readfile(dxf18)
    rs = sorted(math.dist((e.dxf.insert.x, e.dxf.insert.y), (cx, cy)) for e in doc.modelspace()
                if e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1" and math.dist((e.dxf.insert.x, e.dxf.insert.y), (cx, cy)) < 1400)
    half = len(rs) // 2
    inner, outer = rs[:half], rs[half:]
    return {"r_inner": sum(inner) / len(inner), "r_outer": sum(outer) / len(outer), "n": half}


def read_top_offset(dxf18):
    """정면도 '1.500' 치수 = 기둥 윗면(CL)에서 철근망 윗끝까지(mm). 정면도의 H6 표시와 같은 줄(세로 1,500 이내)이고 그 왼쪽에 있는 1.xxx 글자.
    (단면의 1.000, P5 간격 1.800 은 이 조건에서 빠진다.)"""
    _, items = _mtexts(dxf18)
    h6 = [(x, y) for x, y, t in items if t == "H6"]
    if not h6:
        raise RuntimeError("정면도 H6 표시 없음")
    hx, hy = h6[0]
    cand = sorted(set(float(t) for x, y, t in items if re.fullmatch(r"1\.\d{3}", t) and x < hx and abs(y - hy) < 1500))
    if len(cand) != 1:
        raise RuntimeError("정면도 1.xxx 치수 후보가 하나가 아님: %s" % cand)
    return cand[0] * 1000.0


def read_design_method(dxf):
    """도면 우측 상단 표의 '설계 방법' 값(한계상태 설계법 / 강도설계법)을 읽는다."""
    _, items = _mtexts(dxf)
    keys = [(x, y) for x, y, t in items if t.replace(" ", "") == "설계방법"]
    if not keys:
        raise RuntimeError("도면에 '설계 방법' 표기 없음")
    kx, ky = keys[0]
    vals = [t for x, y, t in items if abs(y - ky) < 40 and x > kx and ("설계" in t)]
    if not vals:
        raise RuntimeError("'설계 방법' 값을 못 읽음")
    return vals[0].replace(" ", "")


def read_materials(dxf):
    """도면 우측 상단 '재료' 표: 콘크리트 fck(첫 줄 = 벽체·날개벽·접속슬래브, 둘째 줄 = 기초부)와 철근 fy 를 읽는다. 반환 {'fck_wall','fck_found','fy'} (MPa)."""
    _, items = _mtexts(dxf)
    fcks = []
    fy = None
    for x, y, t in items:
        m = re.search(r"fck\s*=\s*(\d+)", t)
        if m:
            fcks.append((-y, int(m.group(1)), t))
        m2 = re.search(r"fy\s*=\s*(\d+)", t)
        if m2:
            fy = int(m2.group(1))
    fcks.sort()
    wall = [v for _, v, t in fcks if "기초" not in t]
    found = [v for _, v, t in fcks if "기초" in t]
    if not wall or not found or fy is None:
        raise RuntimeError("도면 재료 표(fck·fy)를 못 읽음: %s fy=%s" % (fcks, fy))
    return {"fck_wall": float(wall[0]), "fck_found": float(found[0]), "fy": float(fy)}


def read_bottom_cover(dxf18):
    """정면도 맨 아래 치수 '250' = 철근망 아랫끝이 말뚝(콘크리트) 끝에서 떨어진 거리(mm). 정면도 영역(단면 그림 왼쪽)에서 y 가 가장 낮은 숫자 글자."""
    _, items = _mtexts(dxf18)
    h6 = [(x, y) for x, y, t in items if t == "H6"]
    if not h6:
        raise RuntimeError("정면도 H6 표시 없음")
    hx = h6[0][0]
    cand = sorted((y, float(t)) for x, y, t in items if re.fullmatch(r"\d{3,4}", t) and x < hx + 2000)
    if not cand:
        raise RuntimeError("정면도 아랫 치수를 못 찾음")
    return cand[0][1]


def read_ring_assignment(dxf18, marks=("P1", "P2")):
    """단면 주철근 풍선 두 개(marks, 재료표 역할에서 정한 바깥·안쪽 주철근 마크)의 지시선(레이어 CS-DIML)이 가리키는 링을 읽는다.
    지시선 안쪽 끝의 반지름이 어느 링(안쪽/바깥) 점 반지름에 더 가까운지로 정한다. 단면 풍선 = 직경 칸에 간격('@ 140' 등)이 있는 풍선.
    같은 마크 풍선이 여럿이면 단면 중심에 가까운 것부터 지시선이 링에 닿는 첫 풍선을 쓴다.
    반환 {마크1: 'outer'|'inner', 마크2: ..., 'r_마크1': 반지름, 'r_마크2': 반지름}."""
    marks = tuple(marks)
    sl = read_section_lines(dxf18)
    cx, cy = sl["center"]
    rings = read_section_rings(dxf18)
    doc = ezdxf.readfile(dxf18)
    msp = doc.modelspace()
    cand = {}
    for e in msp:
        if e.dxftype() == "INSERT" and e.attribs:
            a = {x.dxf.tag: x.dxf.text for x in e.attribs}
            if a.get("RB_NO") in marks and "@" in a.get("RB_DIA", "") and abs(e.dxf.insert.x - cx) < 4500 and abs(e.dxf.insert.y - cy) < 2500:
                cand.setdefault(a["RB_NO"], []).append((e.dxf.insert.x, e.dxf.insert.y))
    dlines = [(e.dxf.start, e.dxf.end) for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML"]
    out = {}
    for no in marks:
        ends = []
        for bx, by in sorted(cand.get(no, []), key=lambda c: math.hypot(c[0] - cx, c[1] - cy)):
            for a, b in dlines:
                for p, q in ((a, b), (b, a)):  # q 가 풍선 쪽 끝, p 가 링 쪽 끝
                    if math.hypot(q.x - bx, q.y - by) < 30 and math.hypot(p.x - cx, p.y - cy) < 1400:
                        ends.append(math.hypot(p.x - cx, p.y - cy))
            if ends:
                break
        if not ends:
            raise RuntimeError("풍선 %s 의 지시선을 못 찾음" % no)
        r = sum(ends) / len(ends)
        out[no] = "inner" if abs(r - rings["r_inner"]) < abs(r - rings["r_outer"]) else "outer"
        out["r_" + no] = rings["r_inner"] if out[no] == "inner" else rings["r_outer"]
    if out.get(marks[0]) == out.get(marks[1]):
        raise RuntimeError("%s·%s 지시선이 같은 링을 가리킴: %s" % (marks[0], marks[1], out))
    return out


def read_ring_marks(dxf18):
    """단면 풍선(블록이든 분해돼 있든)의 지시선이 가리키는 링을 읽는다 — 마크 이름·직경 글자를 가정하지 않는다.
    단면 중심 반경 4,500·2,500 안의 풍선 중, 지시선(층 CS-DIML) 한쪽 끝이 풍선 위치이고 반대쪽 끝이 중심에서 1,400 안(링 위)에 닿는 것만 쓴다.
    반환 {마크: dict(ring='outer'|'inner', r=링 반지름)} — 링이 하나뿐이거나 읽을 풍선이 없으면 빈 dict."""
    import balloon_reader as BR
    sl = read_section_lines(dxf18)
    cx, cy = sl["center"]
    rings = read_section_rings(dxf18)
    msp = ezdxf.readfile(dxf18).modelspace()
    leaders = [(e.dxf.start, e.dxf.end) for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML"]
    out = {}
    for b in BR.balloons(msp):
        if abs(b["x"] - cx) > 4500 or abs(b["y"] - cy) > 2500:
            continue
        ends = []
        for a, c in leaders:
            for p_, q_ in ((a, c), (c, a)):
                if math.hypot(q_.x - b["x"], q_.y - b["y"]) < 30 and math.hypot(p_.x - cx, p_.y - cy) < 1400:
                    ends.append(math.hypot(p_.x - cx, p_.y - cy))
        if not ends:
            continue
        r = sum(ends) / len(ends)
        ring = "inner" if abs(r - rings["r_inner"]) < abs(r - rings["r_outer"]) else "outer"
        out.setdefault(b["mark"], dict(ring=ring, r=rings["r_inner"] if ring == "inner" else rings["r_outer"]))
    return out


def read_coping_table(dxf):
    """코핑 철근재료표(교각도 17 등): {마크: {n, shape, dia, L, A, B, ..., J}} (치수는 도면 글자 그대로, 길이 L 은 mm)."""
    _, items = _mtexts(dxf)
    heads = {}
    for x, y, t in items:
        tt = t.replace(" ", "")
        if tt in ("번호", "형식", "직경", "개수", "A", "B", "C", "D", "E", "R", "X1(º)", "X2(º)", "J") and y > 12000 and y < 13000:
            heads[tt] = x
    lx = [x for x, y, t in items if t.replace(" ", "") == "길이" and y > 12000]
    if "번호" not in heads or not lx:
        raise RuntimeError("코핑 재료표 머리글을 못 읽음: %s" % list(heads))
    heads["L"] = lx[0]
    out = {}
    last_dia = None  # 직경 칸의 " (같음) 표기는 바로 위 명시된 직경을 이어받는다(표 위→아래 순서)
    rows_sorted = sorted([(x, y, t) for x, y, t in items if re.fullmatch(r"C\d+", t) and abs(x - heads["번호"]) < 200], key=lambda a: -a[1])
    for x, y, t in rows_sorted:
        if True:
            row = {}
            for xx, yy, tt in items:
                if abs(yy - y) < 40 and xx > heads["번호"] + 200:
                    k = min(heads, key=lambda h: abs(heads[h] - xx))
                    if abs(heads[k] - xx) < 900 and k != "번호":
                        row[k] = tt
            dia = row.get("직경")
            if dia in (None, '"'):
                dia = last_dia
            last_dia = dia
            rec = {"n": int(row["개수"]), "shape": row.get("형식"), "dia": dia}
            if row.get("L"):
                rec["L"] = float(row["L"]) * 1000.0
            for k in ("A", "B", "C", "D", "E", "R", "J", "X1(º)", "X2(º)"):
                if k in row:
                    rec[k] = row[k]
            out[t] = rec
    if len(out) < 20:
        raise RuntimeError("코핑 재료표 마크가 %d 개뿐: %s" % (len(out), sorted(out)))
    return out


def read_axial_ends(dxf18, marks=("P1", "P2")):
    """정면도(왼쪽 철근망 그림 + 오른쪽 상세)의 주철근 선(CS-RBAR-MAJR 수직선) 끝 높이를 읽어 길이가 다른 쪽을 찾는다.
    반환 {'long': (ymin, ymax), 'short': (ymin, ymax), 'short_end': 'top'|'bottom', 'delta': 차이(mm), 'short_mark': marks 중 하나}.
    짧은 선이 놓인 x 반폭(≈ 링 반지름)이 어느 링에 가까운지로 마크를 정한다(링 배정 = read_ring_assignment)."""
    sl = read_section_lines(dxf18)
    rings = read_section_rings(dxf18)
    asg = read_ring_assignment(dxf18, marks)
    doc = ezdxf.readfile(dxf18)
    groups = {}
    for e in doc.modelspace():
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-RBAR-MAJR":
            a, b = e.dxf.start, e.dxf.end
            if abs(a.x - b.x) < 1 and abs(a.y - b.y) > 3000:
                groups.setdefault((round(min(a.y, b.y)), round(max(a.y, b.y))), []).append(a.x)
    if len(groups) != 2:
        raise RuntimeError("정면도 주철근 선 길이 그룹이 2개가 아님: %s" % sorted(groups))
    (g_long, xs_long), (g_short, xs_short) = sorted(groups.items(), key=lambda kv: -(kv[0][1] - kv[0][0]))
    if g_long[0] == g_short[0]:
        end, delta = "top", g_long[1] - g_short[1]
    elif g_long[1] == g_short[1]:
        end, delta = "bottom", g_short[0] - g_long[0]
    else:
        raise RuntimeError("짧은 선이 윗끝·아랫끝 어느 한쪽만 다른 것이 아님: %s %s" % (g_long, g_short))
    half = (max(xs_short) - min(xs_short)) / 2.0
    ring = "inner" if abs(half - rings["r_inner"]) < abs(half - rings["r_outer"]) else "outer"
    mark = marks[0] if asg[marks[0]] == ring else marks[1]
    return {"long": g_long, "short": g_short, "short_end": end, "delta": float(delta), "short_mark": mark, "short_half_width": half}


def read_concrete_zones(dxf01):
    """구조도(교각도 01) 정면도의 콘크리트 강도 구간을 읽는다. 위에서부터: 기둥 끊어치기(H=3.0 m)+H6 구간 fck(=구체), H7 수중콘크리트 fck, 맨 아래 수중불분리콘크리트 두께·fck.
    반환 {'top_joint': 3000.0, 'fck_h6': 40.0, 'fck_h7': 24.0, 'plug': 2500.0, 'fck_plug': 24.0, 'fck_body': 40.0}.
    각 fck 글자는 해당 구간 라벨(H6, H7, 2.500) 옆(같은 높이, 가까운 x)에 있는 것을 쓴다."""
    _, it = _mtexts(dxf01)

    def near(label_pat, fck_pat):
        """라벨 글자(H6·H7·2.500) 가까이의 fck 글자 — 라벨마다 가장 가까운 fck 글자 하나를 쓴다(도면마다 글자 높이가 조금씩 달라 같은 높이 조건은 쓰지 않음, 거리 3,500 이내)."""
        labs = [(x, y) for x, y, t in it if re.fullmatch(label_pat, t.strip())]
        out = []
        for lx, ly in labs:
            cand = [(math.hypot(x - lx, y - ly), float(re.search(fck_pat, t).group(1))) for x, y, t in it if re.search(fck_pat, t) and "구체" not in t and 0 < math.hypot(x - lx, y - ly) < 3500]
            if cand:
                out.append(min(cand)[1])
        return sorted(set(out))

    h6 = near(r"H6", r"fck\s*=\s*(\d+)")
    h7 = near(r"H7", r"fck\s*=\s*(\d+)")
    plug = near(r"2\.500", r"fck\s*=\s*(\d+)")
    body = sorted(set(float(m.group(1)) for x, y, t in it for m in [re.search(r"구체\s*fck\s*=\s*(\d+)", t)] if m))
    jt = [float(m.group(1)) for x, y, t in it for m in [re.search(r"H\s*=\s*(\d+\.\d+)\s*m", t)] if m]
    if not jt:                                              # '기둥 콘크리트 끊어치기' 글자와 'H=3.0M' 가 따로 있는 도면: 끊어치기 글자 가까이의 H=값
        lab = [(x, y) for x, y, t in it if "끊어치기" in t]
        if lab:
            c_ = [(math.hypot(x - lab[0][0], y - lab[0][1]), float(m.group(1))) for x, y, t in it for m in [re.search(r"[Hh]\s*=\s*(\d+(?:\.\d+)?)\s*[mM]", t)] if m]
            if c_:
                jt = [min(c_)[1]]
    pl = [float(t) for x, y, t in it if re.fullmatch(r"2\.500", t.strip())]
    for name, v in (("H6 fck", h6), ("H7 fck", h7), ("수중불분리 fck", plug), ("구체 fck", body), ("끊어치기 H", jt), ("수중불분리 두께", pl)):
        if len(v) != 1:
            raise RuntimeError("구조도에서 %s 를 하나로 못 읽음: %s" % (name, v))
    return {"top_joint": jt[0] * 1000.0, "fck_h6": h6[0], "fck_h7": h7[0], "plug": pl[0] * 1000.0, "fck_plug": plug[0], "fck_body": body[0]}


def read_tie_spacing(dxf18):
    """정면도 주기 'N5@1.800=H5' = 타이(P5) 간격(mm). 도면에 없으면 예외(추정 금지)."""
    _, it = _mtexts(dxf18)
    for x, y, t in it:
        m = re.search(r"N5\s*@\s*([\d.]+)\s*=\s*H5", t)
        if m:
            v = float(m.group(1))
            return v * 1000.0 if v < 100 else v
    raise RuntimeError("도면 정면도에서 타이 간격 주기(N5@..=H5)를 못 찾음")
