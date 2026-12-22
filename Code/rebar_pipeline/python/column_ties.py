# -*- coding: utf-8 -*-
"""기둥 띠철근(원형, P3·P4 형)·십자 보강(P5 형) — 도면의 높이 방향 치수 사슬에서 단 위치를 읽는다(2026-11-11, 곡천교). 특정 마크·값을 코드에 쓰지 않는다.
읽는 것
  - 제목 글자 '띠철근외측'(띠철근 열)·'크로스타이'(십자 보강 열) 아래의 치수 글자(숫자 / 'n@간격=합')를 그려진 y 순서(위→아래)로 읽는다.
  - 전체 높이 = 두 사슬 중 합이 확정되는 쪽(절단 구간이 없는 사슬)의 합, 또는 두 사슬 옆 전체 치수 글자.
  - 사슬 안에 숨은 구간(절단 표시): 전체 높이 - 읽은 치수 합 = 숨은 구간 길이. 숨은 구간 간격 = 도면 주기(최대 간격, 글자 '300mm 이하')와 재료표 본수(기둥당 단 수)로 정하고, 둘이 같을 때만 확정(다르면 이슈).
  - 띠철근 원 반지름: 기둥 단면의 철근 층 호 반지름(구조 단면). 십자 보강 방향: 단면 안 지름선(중심을 지나는 선)의 각도.
높이 기준 = 기초 아래(구조읽기.json 의 EL). 사슬은 아래에서 위로: 첫 치수 = 기초 아래에서 첫 단까지가 아니라 '시작 간격'으로 쌓는다(그려진 순서 그대로 누적).
사용: python column_ties.py <구조읽기.json> <교각 dxf> <입력.3dm> <출력.3dm> <점검 json>"""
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
from column_rebar import fillet, dia_num, P3, KDS  # noqa: E402


def plain(t):
    return re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", t).strip()


def parse_dim(s):
    """'1.430' -> (1, 1430, 1430) / '32@150=4.800' -> (32, 150, 4800) / '800' -> (1, 800, 800)."""
    s = s.replace(",", "")
    m = re.fullmatch(r"(\d+)@(\d+(?:\.\d+)?)=(\d+(?:\.\d+)?)", s)
    if m:
        n, p, t = int(m.group(1)), float(m.group(2)), float(m.group(3))
        return n, (p * 1000 if "." in m.group(2) else p), (t * 1000 if "." in m.group(3) else t)
    if re.fullmatch(r"\d+(\.\d+)?", s):
        v = float(s) * 1000 if "." in s else float(s)
        return 1, v, v
    return None


def merge_split_dims(texts):
    """치수 글자가 'n@간격' 과 '=합' 두 조각으로 나뉘어 그려진 도면(예: 운곡교 '8@120' + '=960')을 'n@간격=합' 한 글자로 합친다(합 = n × 간격일 때만)."""
    out, used = [], set()
    for i, (s, x, y) in enumerate(texts):
        m = re.fullmatch(r"(\d+)@(\d+(?:\.\d+)?)", s.replace(",", ""))
        if m:
            n, p = int(m.group(1)), m.group(2)
            pv = float(p) * 1000 if "." in p else float(p)
            for j, (s2, x2, y2) in enumerate(texts):
                m2 = re.fullmatch(r"=(\d+(?:\.\d+)?)", s2.replace(",", ""))
                if j in used or not m2 or abs(y2 - y) > 150 or abs(x2 - x) > 700:
                    continue
                tv = float(m2.group(1)) * 1000 if "." in m2.group(1) else float(m2.group(1))
                if abs(tv - n * pv) < 1:
                    out.append(("%s@%s=%s" % (n, p, m2.group(1)), x, (y + y2) / 2.0))
                    used.add(j); used.add(i)
                    break
    keep = [t for i, t in enumerate(texts) if i not in used]
    return keep + out


def chain(msp_texts, head_text, ytop_limit=None):
    """제목 글자 바로 아래, 제목 x 에서 왼쪽 600 이내에 있는 치수 글자를 위→아래로. 제목 자신·숫자 아닌 글자는 제외."""
    msp_texts = merge_split_dims(msp_texts)
    hs = [t for t in msp_texts if t[0] == head_text]
    if not hs:
        return None, []
    hx, hy = hs[0][1], hs[0][2]
    items = []
    for s, x, y in msp_texts:
        if y < hy + 800 and -700 < (x - hx) < 150 and y > hy - 30000 and s != head_text:
            p = parse_dim(s)
            if p:
                items.append((y, s, p))
    items.sort(key=lambda a: -a[0])
    return (hx, hy), items


def build(S, dxf, base3dm, out3dm, chk_json):
    issues, assumptions, deviations = [], [], []
    st = S["structure"]
    cl = S["evidence"]["교각 중심선 x(정면도)"]
    el0 = st["EL"]["footing_bottom"]
    cols = st["columns"]
    msp = ezdxf.readfile(dxf).modelspace()
    texts = [(plain(e.dxf.text if e.dxftype() == "TEXT" else e.text), e.dxf.insert[0], e.dxf.insert[1]) for e in msp if e.dxftype() in ("TEXT", "MTEXT")]
    rows = {r["mark"]: r for r in TG.read_rows(dxf)}
    import rebar_roles as RR_                                              # 띠철근 = 형식 해석표(도면 세트 표준)에서 역할이 'ring' 인 기둥·말뚝 마크 — 형식 번호는 도면 세트마다 달라 코드에 쓰지 않는다
    import text_table_reader as TT_
    _rl = RR_.roles(TT_.read_tables(dxf), {})
    hz_marks = [m for m, r in rows.items() if m.startswith("P") and r["dia"].startswith("H") and _rl.get(m, {}).get("role") == "ring"]
    general_ties = False
    if not hz_marks:
        # 형식 번호·범례 블록으로 링을 못 정하는 도면(예: 운곡교 — 범례가 분해됨): 재료표 행에 반지름 R 칸이 있고 길이가 원둘레(2πR, 겹침 포함)와 맞는 H 철근 = 링(띠철근)
        for m, r in rows.items():
            if not (m.startswith("P") and r["dia"].startswith("H") and (r.get("n") or 0) >= 5):
                continue
            L_ = r["L_mm"]
            if any(300.0 <= v_ <= 2500.0 and 0.95 * 2 * math.pi * v_ <= L_ <= 1.25 * 2 * math.pi * v_ for v_ in (r.get("dims") or [])[1:]):
                hz_marks.append(m)
        if hz_marks:
            general_ties = True
    head_h, ch_h = chain(texts, "띠철근외측")
    def narrow_col(head, title, ch):
        """링 일반 배정 모드: 두 사슬 열(띠철근외측·크로스타이)의 글자가 x 범위에 섞이므로, 제목 x 에 가장 가까운 한 열의 글자만 쓴다(운곡교: 두 열이 600 간격)."""
        if not head or not ch:
            return ch
        mt_ = merge_split_dims(texts)
        cand_x = sorted({round(x_) for s_, x_, y_ in mt_ if parse_dim(s_) and -700 < x_ - head[0] < 150 and head[1] - 30000 < y_ < head[1] + 800})
        if not cand_x:
            return ch
        gx_ = min(cand_x, key=lambda v_: abs(v_ - head[0]))
        out_ = [(y_, s_, parse_dim(s_)) for s_, x_, y_ in mt_ if abs(x_ - gx_) < 150 and parse_dim(s_) and head[1] - 30000 < y_ < head[1] + 800 and s_ != title]
        out_.sort(key=lambda a_: -a_[0])
        return out_
    if general_ties:
        ch_h = narrow_col(head_h, "띠철근외측", ch_h)
    head_t, ch_t = chain(texts, "크로스타이")
    if general_ties:
        ch_t = narrow_col(head_t, "크로스타이", ch_t)
    check = dict(issues=issues, assumptions=assumptions, deviations=deviations, built={})
    if not ch_h or not ch_t:
        issues.append("띠철근외측/크로스타이 치수 사슬을 못 찾음 — 멈춤")
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        return check
    seq_t = [(s, p) for y, s, p in ch_t]
    seq_h = [(s, p) for y, s, p in ch_h]
    check["chain_ties"] = [s for s, p in seq_t]
    check["chain_hoops"] = [s for s, p in seq_h]
    sum_t = sum(p[2] for s, p in seq_t)
    sum_h = sum(p[2] for s, p in seq_h)
    # 전체 높이: 십자 보강 사슬 합(숨은 구간이 없으면) — 사슬 옆 전체 치수 글자와 같은지 확인
    overall_txt = [parse_dim(s)[2] for s, x, y in texts if parse_dim(s) and abs(x - head_t[0]) < 1500 and parse_dim(s)[2] > 20000 and "@" not in s]
    overall = max(overall_txt) if overall_txt else None
    total = sum_t
    if overall is not None and abs(overall - sum_t) > 1:
        # 십자 보강 쪽에도 숨은 구간이 있을 수 있음 — 전체 치수 글자를 따른다
        total = overall
        issues.append("십자 보강 사슬 합 %g ≠ 전체 치수 %g" % (sum_t, overall))
    hidden_h = total - sum_h
    if general_ties:
        hidden_h = 0.0                                # 링 일반 배정: 띠철근 사슬은 기둥 높이만 그리므로 전체 높이와의 차이는 숨은 구간이 아니다
    hidden_t = total - sum_t
    check["overall"] = total
    check["hidden_hoop_zone"] = hidden_h
    check["hidden_tie_zone"] = hidden_t
    # 십자 보강 단 위치: 위→아래 사슬을 아래→위로 뒤집어 누적. '1@v' 단일 값 = 간격, n@p = n 개 간격(단 n+1 개 중 시작 단 포함)
    def levels(seq, pitch_lo_first):
        z, out = 0.0, []
        items = list(reversed(seq))
        for k, (s, (n, p, t)) in enumerate(items):
            if "@" in s:
                if not out:
                    out.append(z)
                for i in range(n):
                    z += p
                    out.append(z)
            else:
                z += t
        return out
    tie_z = levels(seq_t, True)
    # 십자 보강: 첫 단 = 시작 간격들의 합(150+800)
    first = 0.0
    for s, (n, p, t) in reversed(seq_t):
        if "@" in s:
            break
        first += t
    tie_levels = [first + i * 1800.0 for i in range(0)]
    # n@p 항목 하나만 단 위치를 만든다: 첫 단 = first, 이후 p 간격
    tl = []
    for s, (n, p, t) in reversed(seq_t):
        if "@" in s:
            tl = [first + i * p for i in range(n + 1)]
    check["tie_levels"] = tl
    # 띠철근 단 위치: 아래 -> 위 (시작 간격 누적, '@' 구간마다 n 개 간격, 숨은 구간 = 중간)
    items = list(reversed(seq_h))          # 아래 -> 위
    # 숨은 구간 위치: 사슬에서 '@' 구간이 두 덩어리로 나뉘는 곳(위쪽 덩어리·아래쪽 덩어리 사이)
    z = 0.0
    hoop_zones = []                          # (시작 z, 간격, 개수 간격 n, 구분)
    started = False
    seg_idx = [i for i, (s, p) in enumerate(items) if "@" in s]
    first_h = sum(p[2] for s, p in items[:seg_idx[0]]) if seg_idx else 0.0
    # 덩어리: 연속된 '@' 항목들(같은 간격)은 이어짐. 두 번째 덩어리 시작 전에 숨은 구간을 넣는다.
    blocks, cur = [], []
    for i, (s, p) in enumerate(items):
        if "@" in s:
            if cur and (i - cur[-1] != 1):
                blocks.append(cur); cur = []
            cur.append(i)
    if cur:
        blocks.append(cur)
    # 그려진 사슬(위→아래)에서 두 개의 '@' 덩어리 사이에 절단 표시가 있다는 가정이 아니라, 도면 절단선(CS-CUTL)의 y 위치로 숨은 구간 위치를 정한다.
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    cut_ys = sorted({round(min(e.dxf.start[1], e.dxf.end[1])) for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "CS-CUTL"})
    # 사슬 항목의 그려진 y: ch_h 의 y (위→아래). 숨은 구간은 그려진 y 가 절단선 사이에 놓이는 두 항목 사이.
    ys_down = [y for y, s, p in ch_h]               # 위 -> 아래
    hidden_between = None
    # 1순위: 치수선(CS-DIML 세로 선분)의 이음 높이 중 절단선(CS-CUTL)과 겹치는 이음 = 숨은 구간 위치(글자 위치는 치수 구간 중앙이 아니어서 믿지 않음 — 곡천교 표1·3·5·6 에서 확인).
    #   치수선 선분 수가 치수 글자 수와 같을 때만 쓴다.
    dimx = {}
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer == "CS-DIML" and abs(e.dxf.start[0] - e.dxf.end[0]) < 1 and abs(e.dxf.start[0] - head_h[0]) < 900:
            dimx.setdefault(round(e.dxf.start[0]), []).append((max(e.dxf.start[1], e.dxf.end[1]), min(e.dxf.start[1], e.dxf.end[1])))
    for xk, segs in dimx.items():
        segs = sorted(set(segs), reverse=True)
        n_ = len(ch_h)
        if len(segs) < n_:
            continue
        # 치수선 선분 중 치수 글자와 같은 개수의 연속 구간(양끝 연장선 제외)을 값이 가장 많이 맞는 것으로 고른다
        best = max(range(len(segs) - n_ + 1), key=lambda w: sum(1 for (a, b), (y_, s_, p_) in zip(segs[w:w + n_], ch_h) if abs((a - b) - p_[2]) < 5))
        win = segs[best:best + n_]
        if sum(1 for (a, b), (y_, s_, p_) in zip(win, ch_h) if abs((a - b) - p_[2]) < 5) < max(2, n_ // 2):
            continue
        cand = [i for i in range(n_ - 1) if abs(win[i][1] - win[i + 1][0]) < 2 and any(abs(cy - win[i][1]) <= 120 for cy in cut_ys)]
        if len(cand) == 1:
            hidden_between = cand[0]
            check["hidden_between_source"] = "치수선 이음 + 절단선"
            break
    if hidden_between is None:                      # 2순위(옛 방식): 치수 글자 사이에 절단선이 있는 쌍
        for i in range(len(ys_down) - 1):
            hi, lo = ys_down[i], ys_down[i + 1]
            if any(lo - 50 <= cy <= hi + 50 for cy in cut_ys):
                hidden_between = i                      # 위에서 i 번째와 i+1 번째 사이
        check["hidden_between_source"] = "치수 글자 사이 절단선(약한 근거)"
    if hidden_between is None and abs(hidden_h) > 1:
        issues.append("띠철근 사슬에 숨은 구간 %g 가 있으나 절단선 위치로 어느 두 치수 사이인지 못 정함" % hidden_h)
    # 아래 -> 위 순서 재구성
    down = [(s, p) for y, s, p in ch_h]              # 위 -> 아래
    up = list(reversed(down))
    hb_up = None if hidden_between is None else (len(down) - 1 - hidden_between - 1)   # up 에서 hb_up 번째 뒤에 숨은 구간
    z = 0.0
    zones = []                                       # (kind, z0, pitch, n)
    for i, (s, (n, p, t)) in enumerate(up):
        if "@" in s:
            zones.append(("dense", z, p, n))
            z += t
        else:
            zones.append(("gap", z, 0.0, 0))
            z += t
        if hb_up is not None and i == hb_up:
            zones.append(("hidden", z, 0.0, 0))
            z += hidden_h
    check["zones"] = [(k, round(a, 1), p, n) for k, a, p, n in zones]
    # 띠철근 단: 첫 '@' 구간 시작 단부터. 이웃한 dense 구간은 한 점을 공유.
    hoop_z = []
    cur_end = None
    for k, z0, p, n in zones:
        if k == "dense":
            pts = [z0 + i * p for i in range(n + 1)]
            if hoop_z and abs(hoop_z[-1] - pts[0]) < 1:
                pts = pts[1:]
            hoop_z += pts
        elif k == "hidden":
            pass
    # 숨은 구간 안의 단: 간격 s 로 균등. s 는 재료표 본수(기둥당 합)에서 역산 → 도면 주기의 최대 간격과 같아야 확정
    nt = sum(rows[m]["n"] for m in hz_marks) / len(cols)
    n_dense = len(hoop_z)
    need_mid = int(round(nt - n_dense))
    mid = [z for k, z0, p, n in zones if k == "hidden" for z in [z0]]
    note_max = None
    for s_, x, y in texts:
        m = re.search(r"(\d+)\s*mm\s*이하", s_)
        if m and "띠철근" in "".join(t for t, _, _ in texts if abs(_ - x) < 5000 if False) or (m and "300" in s_):
            note_max = float(m.group(1))
    hidden_pitch = None
    if mid and need_mid >= 0 and abs(hidden_h) > 1:
        hidden_pitch = hidden_h / (need_mid + 1)
        check["hidden_pitch_from_table"] = hidden_pitch
        check["hidden_pitch_note_max"] = note_max
        if note_max is not None and abs(hidden_pitch - note_max) > 0.5:
            issues.append("숨은 구간 간격 %.1f (재료표 본수 역산) ≠ 도면 주기 최대 %g" % (hidden_pitch, note_max))
        for k, z0, p, n in zones:
            if k == "hidden":
                for i in range(1, need_mid + 1):
                    hoop_z.append(z0 + i * hidden_pitch)
        hoop_z.sort()
    check["hoops_per_column"] = len(hoop_z)
    check["hoops_table_per_column"] = nt
    if abs(len(hoop_z) - nt) > 0.5:
        issues.append("띠철근 기둥당 %d 단 ≠ 재료표 합 %g" % (len(hoop_z), nt))
    # ----- 모델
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
    # 반지름: 기둥 단면 철근 층 호
    rad = cols[0]["diameter_drawn"] / 2.0
    secs = []
    conc_arcs = {(round(c.dxf.center[0]), round(c.dxf.center[1])) for c in msp if c.dxftype() == "ARC" and c.dxf.layer == "CS-CONC-MAJR" and abs(c.dxf.radius - rad) < 0.5}
    seen = set()
    for e in msp:
        if e.dxftype() == "ARC" and e.dxf.layer == "CS-RBAR-MAJR":
            ctr = (round(e.dxf.center[0]), round(e.dxf.center[1]))
            if ctr in conc_arcs and ctr not in seen:
                seen.add(ctr)
                secs.append((ctr, e.dxf.radius))

    def n_spokes(ctr, r_):
        n = 0
        for e in msp:
            if e.dxftype() == "LINE" and e.dxf.layer == "CS-RBAR-MAJR":
                a, b = e.dxf.start, e.dxf.end
                if abs(math.hypot(a[0] - b[0], a[1] - b[1]) - 2 * r_) < 40 and math.hypot((a[0] + b[0]) / 2 - ctr[0], (a[1] + b[1]) / 2 - ctr[1]) < 5:
                    n += 1
        return n
    sec = max(secs, key=lambda c: n_spokes(*c)) if secs else None
    if sec is None:
        issues.append("기둥 단면의 띠철근 호 반지름을 못 찾음")
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        return check
    (scx, scy), hoop_R = sec
    check["hoop_R_section"] = hoop_R
    import text_table_reader as TTR_
    hr_ = [r_ for r_ in TTR_.read_tables(dxf) if r_["mark"] in hz_marks and r_["dims"].get("R")]
    if hr_:
        hv_ = hr_[0]["dims"]["R"].replace(",", "")
        R_tab = float(hv_) * 1000.0 if "." in hv_ else float(hv_)
        if abs(R_tab - hoop_R) < 5:
            assumptions.append("띠철근 반지름: 표 R %.1f(2πR = %.1f = 표 L) 사용, 단면 호 반지름 %.1f 과 %.1f 차이" % (R_tab, 2 * math.pi * R_tab, hoop_R, R_tab - hoop_R))
            hoop_R = R_tab
    check["hoop_R"] = hoop_R
    # 마크 배분: 띠철근 두 마크(P3·P4 형) — 구간별(dense=앞 마크, hidden=뒤 마크), 개수는 재료표 본수와 비교
    hz_sorted = sorted(hz_marks, key=lambda m: -rows[m]["n"])
    if general_ties:
        hz_sorted = hz_sorted[:1]                             # 아래 두 마크(P3·P4 형) 배정 규칙은 건너뛰고, 구간별 일반 배정(general_ties)을 쓴다
    if not hz_sorted and not general_ties:                      # 도면에서 띠철근 마크를 못 읽음(예: 간격 치수가 분해된 도면) → 추정으로 만들지 않고 기둥 모델을 그대로 넘겨 다음 단계(코핑)가 계속되게 한다
        import shutil
        issues.append("띠철근 마크를 도면에서 못 읽음 — 띠철근을 만들지 않음(추정 금지)")
        shutil.copy(str(base3dm), str(out3dm))
        Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
        return check
    dense_set = set(round(z, 1) for k, z0, p, n in zones if k == "dense" for z in [z0 + i * p for i in range(n + 1)])
    # 구간 경계 단(촘촘 구간의 숨은 구간 쪽 끝 단)을 표 본수에 맞춰 다른 마크로 돌린다 — 어느 경계 단인지 도면에 없어 점검표에 가정으로 기록
    n_dense_all = len(dense_set) * len(cols)
    flip_per_col = 0
    if len(hz_sorted) >= 2:
        flip_per_col = int(round((n_dense_all - rows[hz_sorted[0]]["n"]) / len(cols)))
    boundary = []
    for k_, z0_, p_, n_ in zones:
        if k_ == "hidden":
            below = [z for z in dense_set if z <= z0_ + 0.5]
            above = [z for z in dense_set if z > z0_]
            if below:
                boundary.append(max(below))
            if above:
                boundary.append(min(above))
    flipped = set(round(z, 1) for z in boundary[:max(flip_per_col, 0)])
    if flipped:
        assumptions.append("띠철근 마크 %s 의 구간 경계 단 %s(기둥당 %d 단)을 %s 로 배정 — 표 본수에 맞춘 것, 도면에 어느 단인지 없음" % (hz_sorted[0], sorted(flipped), len(flipped), hz_sorted[1]))

    def mark_of(z):
        if len(hz_sorted) < 2:
            return hz_sorted[0] if hz_sorted else "P?"
        if round(z, 1) in flipped:
            return hz_sorted[1]
        return hz_sorted[0] if round(z, 1) in dense_set else hz_sorted[1]
    # 사용자 결정 D1(2026-11-11): 도면에서 P4 시작점을 알 수 없으므로 P4 도 150 간격으로 깔고, 도면 주기·본수 불일치는 도면 오류로 표기한다.
    #   P3 = 촘촘 구간 단(숨은 구간 쪽 경계 단 제외), P4 = 숨은 구간 시작 단(경계)부터 150 간격으로 기둥당 표 본수만큼
    hoop_levels = []
    if len(hz_sorted) >= 2:
        hid = next((z0_ for k_, z0_, p_, n_ in zones if k_ == "hidden"), None)
        dense_sorted = sorted(dense_set)
        bnd = max([z_ for z_ in dense_sorted if hid is not None and z_ <= hid + 0.5], default=None)
        n3 = int(round(rows[hz_sorted[0]]["n"] / len(cols)))
        n4 = int(round(rows[hz_sorted[1]]["n"] / len(cols)))
        # 사용자 지적(2026-11-11): 도면 치수 사슬에 다른 간격의 구간(예: 44@300=13.200)이 그려져 있으면 그것이 P4 구간 → 도면 그대로 사용(D1 의 150 가정은 쓰지 않음)
        p4zone = [(z0_, p_, n_) for k_, z0_, p_, n_ in zones if k_ == "dense" and p_ > 150.5 and n_ >= 10]
        if len(p4zone) == 1:
            zp, pp, npz = p4zone[0]
            p4 = [zp + pp * i_ for i_ in range(n4)]
            p3 = sorted(z_ for z_ in hoop_z if all(abs(z_ - q_) > 1 for q_ in p4))
            check["P4_pitch_used"] = pp
            check["P4_range"] = [p4[0], p4[-1]] if p4 else None
            if len(p3) != n3:
                issues.append("P4 구간(%g 간격 %d칸)을 도면대로 두면 P3 가 %d 단(표 %d)" % (pp, npz, len(p3), n3))
            assumptions.append("%s: 도면 치수 사슬의 %d@%g 구간을 P4 로 사용(시작 높이 %g, 기둥당 %d단 = 표 본수). 구간 끝 단은 이웃 촘촘 구간(P3)과 공유" % (hz_sorted[1], npz, pp, zp, n4))
        else:
            # 사용자 결정(2026-11-11, 결정필요목록 D1): 전체 치수에서 띠철근외측 치수 사슬을 빼고 남는 부분이 P4 구간. 간격은 P4 풍선 글자('H19 @ 300')에서 읽는다.
            #   못 읽으면(남는 구간 없음·간격 글자 없음) 추정하지 않고 P4 를 만들지 않으며 이슈로 남긴다(NOASSUME).
            p3 = [z_ for z_ in dense_sorted if z_ != bnd] if len(dense_sorted) - 1 == n3 else dense_sorted
            lab = None
            for e_ in msp:
                if e_.dxftype() == "INSERT" and e_.attribs:
                    at_ = {x_.dxf.tag: x_.dxf.text for x_ in e_.attribs}
                    if at_.get("RB_NO") == hz_sorted[1]:
                        m_ = re.search(r"@\s*(\d+)", at_.get("RB_DIA", ""))
                        if m_:
                            lab = float(m_.group(1))
                            break
            p4s = (bnd if bnd is not None else (hid or 0.0))
            if abs(hidden_h) > 1 and lab:
                p4 = [p4s + lab * i_ for i_ in range(n4)]
                check["P4_pitch_used"] = lab
                check["P4_range"] = [p4[0], p4[-1]]
                if abs(lab * n4 - hidden_h) > 1:
                    issues.append("P4 구간 역추적: 남는 구간 %g ≠ 간격 %g × 표 본수 %d = %g" % (hidden_h, lab, n4, lab * n4))
                assumptions.append("%s: 전체 치수 %g − 띠철근외측 사슬 합 = 남는 구간 %g 를 P4 구간으로 보고 풍선 글자 간격 %g 로 기둥당 %d단 배치(사용자 결정, 도면 역추적)" % (hz_sorted[1], total, hidden_h, lab, n4))
            else:
                p4 = []
                issues.append("%s: 도면에서 P4 구간을 못 읽음(남는 구간 %g, 간격 글자 %s) — P4 를 만들지 않음(추정 금지)" % (hz_sorted[1], hidden_h, lab))
        hoop_levels = [(z_, hz_sorted[0]) for z_ in p3] + [(z_, hz_sorted[1]) for z_ in p4]
    else:
        hoop_levels = [(z_, mark_of(z_)) for z_ in hoop_z]
    if general_ties:
        # 링 마크가 셋 이상(또는 형식이 다른) 도면: 치수 사슬의 촘촘 구간(n@간격)마다, 풍선 간격(@)과 비슷하고(±30 %) 기둥당 본수가 n 또는 n+1 에 가까운(±2) 링 마크를 배정한다. 못 맞추면 그 구간은 만들지 않고 이슈로 남긴다.
        bal_pitch = {}
        for e_ in msp:
            if e_.dxftype() == "INSERT" and e_.dxf.name.startswith("CSBNUM1") and e_.attribs:
                at_ = {a_.dxf.tag: a_.dxf.text for a_ in e_.attribs}
                m_ = re.search(r"@\s*([\d.,]+)", at_.get("RB_DIA", ""))
                if at_.get("RB_NO") in hz_marks and m_:
                    try:
                        bal_pitch[at_["RB_NO"]] = float(m_.group(1).replace(",", "").replace(".", "") if re.fullmatch(r"\d\.\d{3}", m_.group(1)) else m_.group(1).replace(",", ""))
                    except ValueError:
                        pass
        used_ = set()
        hoop_levels = []
        zone_marks = []
        for k_, z0_, p_, n_ in zones:
            if k_ != "dense" or p_ <= 0:
                continue
            cand_ = [(abs(rows[m_]["n"] / len(cols) - min(n_, n_ + 1)) if abs(rows[m_]["n"] / len(cols) - n_) <= abs(rows[m_]["n"] / len(cols) - (n_ + 1)) else abs(rows[m_]["n"] / len(cols) - (n_ + 1)), m_) for m_ in hz_marks if m_ not in used_
                     and abs(rows[m_]["n"] / len(cols) - n_) <= 2 or abs(rows[m_]["n"] / len(cols) - (n_ + 1)) <= 2]
            cand_ = [(d_, m_) for d_, m_ in cand_ if m_ not in used_ and (m_ not in bal_pitch or abs(bal_pitch[m_] - p_) <= 0.3 * p_ + 25.0)]
            if not cand_:
                issues.append("띠철근 촘촘 구간(z %g, 간격 %g, %d 간격)에 맞는 링 마크가 없음 — 이 구간은 만들지 않음(도면·재료표 확인)" % (z0_, p_, n_))
                continue
            mk_ = min(cand_)[1]
            used_.add(mk_)
            zone_marks.append((mk_, [z0_ + i_ * p_ for i_ in range(n_ + 1)]))
            assumptions.append("띠철근 %s: 치수 사슬 %d@%g (z %g~) 에 배정 — 풍선 간격 %s, 기둥당 본수 %g" % (mk_, n_, p_, z0_, bal_pitch.get(mk_), rows[mk_]["n"] / len(cols)))
            if abs(bal_pitch.get(mk_, p_) - p_) > 1:
                deviations.append(dict(mark=mk_, built=p_, table=bal_pitch.get(mk_), reason="풍선 간격 @%g ≠ 치수 사슬 간격 @%g — 치수 사슬을 따름(도면 확인 대상)" % (bal_pitch.get(mk_), p_)))
        for m_ in hz_marks:
            if m_ not in used_:
                issues.append("링 마크 %s 는 치수 사슬 구간에 배정하지 못함(만들지 않음)" % m_)
        # 이웃 구간이 끝 단 하나를 공유한다(예: 36@300 의 아래 끝 = 22@120 의 위 끝). 공유 단을 어느 마크로 셀지는 재료표 기둥당 본수와 맞는 쪽으로 정한다(기본 = 낮은 쪽 구간).
        import itertools
        shared_ = []                                          # (인덱스 위 구간, 인덱스 아래 구간, z)
        for i_ in range(len(zone_marks) - 1):
            za_, zb_ = zone_marks[i_][1], zone_marks[i_ + 1][1]
            for z_ in za_:
                if any(abs(z_ - w_) < 1 for w_ in zb_):
                    shared_.append((i_, i_ + 1, z_))
        best_ = None
        for choice_ in itertools.product((0, 1), repeat=len(shared_)):          # 0 = 낮은 쪽 구간이 가짐(기본), 1 = 높은 쪽 구간이 가짐
            cnt_ = {}
            drop_ = {}
            for (ia_, ib_, z_), c_ in zip(shared_, choice_):
                drop_.setdefault(ia_ if c_ else ib_, []).append(z_)
            for k_, (mk2_, zs_) in enumerate(zone_marks):
                cnt_[mk2_] = cnt_.get(mk2_, 0) + len([z_ for z_ in zs_ if all(abs(z_ - d_) > 1 for d_ in drop_.get(k_, []))])
            err_ = sum(abs(cnt_.get(m_, 0) - rows[m_]["n"] / len(cols)) for m_ in hz_marks)
            if best_ is None or err_ < best_[0] - 1e-9:
                best_ = (err_, choice_, drop_)
        if best_ is not None:
            drop_ = best_[2]
            for k_, (mk2_, zs_) in enumerate(zone_marks):
                hoop_levels += [(z_, mk2_) for z_ in zs_ if all(abs(z_ - d_) > 1 for d_ in drop_.get(k_, []))]
            if shared_:
                assumptions.append("띠철근 이웃 구간 공유 단 %d 개: 재료표 기둥당 본수(합)와 맞도록 %s  에 배정(도면에 어느 쪽인지 없음, 본수 오차 합 %g)" % (len(shared_), ",".join("높은 쪽" if c_ else "낮은 쪽" for c_ in best_[1]) + " 구간", best_[0]))
    cnt = {}
    # ---- 띠철근 커플러(사용자 2026-12-08: G37 ‘무시’ 폐기, 도면 ‘띠철근 커플러 개수’를 따른다) ----
    #  개수 = 도면 '커플러 규격(COUPLER SIZE)' 표의 직경별 '띠철근 커플러 개수'(이 모델의 링 전체에 대한 합), 외경 D · 체결후 길이 L 도 같은 표.
    #  배분 = 링을 (기둥, 높이) 순으로 늘어놓고 개수만큼 고르게 건너뛰며 한 링에 하나씩(개수가 링 수보다 많으면 링마다 균등 + 나머지는 앞쪽 링에). 이음 위치는 커플러 순번마다 번갈아 돌림.
    #  링은 커플러 길이 L 만큼 벌어지고 그 자리에 커플러 몸체(흰색, 마크 = 링마크 + '-C', 재료표 철근 아님 → 개수에 세지 않음)가 들어간다.
    try:
        import coupler_spec as CPL_
        cpl_tab = CPL_.read_table(msp)
    except Exception as ex_:
        cpl_tab = {}
        issues.append("커플러 규격을 못 읽음(%s) — 띠철근 커플러 없이 닫힌 원으로 만듦" % ex_)
    ring_items = [(k, z, mk) for k in range(1, len(cols) + 1) for z, mk in hoop_levels]
    cpl_n_ring = {}                                                          # ring_items 인덱스 -> 그 링의 커플러 수
    for dn_ in sorted({dia_num(rows[mk]["dia"]) for _, _, mk in ring_items}):
        idx_ = [i_ for i_, (_, _, mk) in enumerate(ring_items) if dia_num(rows[mk]["dia"]) == dn_]
        N_ = int((cpl_tab.get(int(dn_), {}) or {}).get("띠철근", 0) or 0)
        if N_ <= 0 or not idx_:
            continue
        R_ = len(idx_)
        if N_ <= R_:
            for j_ in range(N_):
                cpl_n_ring[idx_[int((j_ + 0.5) * R_ / N_)]] = 1
        else:
            q_, r_ = divmod(N_, R_)
            for t_, i_ in enumerate(idx_):
                cpl_n_ring[i_] = q_ + (1 if t_ < r_ else 0)
    cpl_made = {}
    cpl_seq = 0
    for ri_, (k, z, mk) in enumerate(ring_items):
        c = cols[k - 1]
        cxm = c["center_x"] - cl
        row = rows[mk]
        d = dia_num(row["dia"])
        occ = "c%d-z%d" % (k, round(z))
        def _att(name_suffix, mark_, dia_, shape_, white=False):
            att = R.ObjectAttributes()
            att.LayerIndex = layer(["철근", "중심선"])
            att.Name = "%s-RC-%s-%s%s" % (root.Name, mark_, occ, name_suffix)
            att.SetUserString("id", att.Name)
            for a_, v_ in (("mark", mark_), ("dia", dia_), ("shape", shape_), ("occurrence", occ), ("host", root.Name + "-CL"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기둥"), ("column", k)):
                att.SetUserString(a_, str(v_))
            if white:
                att.ColorSource = R.ObjectColorSource.ColorFromObject          # 커플러는 흰색
                att.ObjectColor = (255, 255, 255, 255)
            return att
        nc_ = cpl_n_ring.get(ri_, 0)
        spec_ = cpl_tab.get(int(d), {}) if nc_ else {}
        if nc_ and spec_.get("L"):
            Lc_ = float(spec_["L"]); g2_ = Lc_ / hoop_R / 2.0                  # 체결후 길이 L = 호 위 틈(근사: 현 ≈ 호)
            ths_ = sorted((math.radians(90.0 * (cpl_seq + j_)) + 2 * math.pi * j_ / nc_) % (2 * math.pi) for j_ in range(nc_))
            cpl_seq += 1
            nseg_ = 36
            for j_, th_ in enumerate(ths_):
                th_next = ths_[(j_ + 1) % nc_] + (2 * math.pi if j_ == nc_ - 1 else 0.0)
                a0_, a1_ = th_ + g2_, th_next - g2_
                arc_ = [R.Point3d(cxm + hoop_R * math.cos(a0_ + (a1_ - a0_) * q_ / nseg_), hoop_R * math.sin(a0_ + (a1_ - a0_) * q_ / nseg_), el0 + z) for q_ in range(nseg_ + 1)]
                m3.Objects.Add(R.PolylineCurve(arc_), _att("" if j_ == 0 else "-%d" % (j_ + 1), mk, row["dia"], row["type"]))
                if j_ == 0:
                    cnt[mk] = cnt.get(mk, 0) + 1                                 # 한 링은 재료표 1개 — 첫 조각만 센다
                body_ = [R.Point3d(cxm + hoop_R * math.cos(th_ + sg_ * g2_), hoop_R * math.sin(th_ + sg_ * g2_), el0 + z) for sg_ in (-1, 1)]
                m3.Objects.Add(R.PolylineCurve(body_), _att("-C%d" % (j_ + 1), mk + "-C", "D%d" % round(spec_.get("D", 1.5 * d)), "COUPLER", white=True))
                cpl_made[mk] = cpl_made.get(mk, 0) + 1
        else:
            circ = R.Circle(R.Point3d(cxm, 0, el0 + z), hoop_R)
            m3.Objects.Add(circ.ToNurbsCurve(), _att("", mk, row["dia"], row["type"]))
            cnt[mk] = cnt.get(mk, 0) + 1
    _tot_made = sum(cpl_made.values())
    for dn_, v_ in cpl_tab.items():
        if v_.get("띠철근") and any(dia_num(rows[mk]["dia"]) == dn_ for _, _, mk in ring_items):
            if _tot_made != int(v_["띠철근"]):
                deviations.append(dict(mark="띠철근 커플러", built=_tot_made, table=int(v_["띠철근"]), reason="도면 ‘띠철근 커플러 개수’와 다름"))
            else:
                assumptions.append("띠철근 커플러 %d개 = 도면 ‘띠철근 커플러 개수’ D%d 와 일치(링에 고르게 배분, 링은 체결후 길이 L = %g mm 만큼 벌어짐, 커플러 외경 D = %g)" % (_tot_made, dn_, v_.get("L", 0), v_.get("D", 0)))
    check["ring_couplers"] = dict(made=_tot_made, per_mark=cpl_made, table={str(k_): v_.get("띠철근") for k_, v_ in cpl_tab.items() if v_.get("띠철근")})
    for mk in hz_marks:
        row = rows[mk]
        check["built"][mk] = dict(count=cnt.get(mk, 0), table_n=row["n"], match=cnt.get(mk, 0) == row["n"], table_L=row["L_mm"], model_L=round(2 * math.pi * hoop_R, 1))
        if cnt.get(mk, 0) != row["n"]:
            deviations.append(dict(mark=mk, built=cnt.get(mk, 0), table=row["n"], reason="구간(촘촘 150 / 숨은 구간) 경계 단의 마크 배정이 도면에 없어 어긋남"))
    assumptions.append("띠철근 커플러는 도면 ‘띠철근 커플러 개수’대로 생성(G37, 2026-12-08), 커플러 없는 링은 닫힌 원, 모양 차이(P3 VIII / P4 X)는 반영하지 않음. 마크는 구간별(촘촘 150 구간 = 본수 많은 마크, 숨은 구간 = 다른 마크)로 배정")
    # ----- 십자 보강
    tm = [m for m, r in rows.items() if r["dia"].startswith("H") and r["type"] in ("III",) and m.startswith("P") and abs((r["dims"][0] if r["dims"] else 0) - 2 * rad) < 400]
    angs = []
    for e in msp:
        if e.dxftype() == "LINE" and e.dxf.layer in ("CS-RBAR-MAJR", "CS-RBAR-EREC", "CS-CNTL") :
            a, b = e.dxf.start, e.dxf.end
            L = math.hypot(a[0] - b[0], a[1] - b[1])
            if abs(L - 2 * hoop_R) < 40 or abs(L - 2 * rad) < 40:
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                if math.hypot(mx - scx, my - scy) < 5:
                    angs.append(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0, 1))
    angs = sorted(set(angs))
    check["tie_angles"] = angs
    if not tm:
        issues.append("십자 보강 마크를 재료표에서 못 정함")
    elif len(angs) * len(tl) * len(cols) != rows[tm[0]]["n"]:
        issues.append("십자 보강: 각도 %s × 단 %d × 기둥 %d = %d ≠ 재료표 %d" % (angs, len(tl), len(cols), len(angs) * len(tl) * len(cols), rows[tm[0]]["n"]))
    if tm and angs:
        mk = tm[0]
        row = rows[mk]
        A = row["dims"][0]; B = row["dims"][1]
        d = dia_num(row["dia"])
        Rc = KDS[str(int(round(d)))]["min_center_R"]
        n_built = 0
        shifts = []
        d_hoop = max([dia_num(rows[m_]["dia"]) for m_ in hz_marks] or [0.0])
        for k, c in enumerate(cols, 1):
            cxm = c["center_x"] - cl
            for zi, z in enumerate(tl, 1):
                for ia, a_deg in enumerate(angs):
                    a = math.radians(a_deg)
                    ux, uy = math.cos(a), math.sin(a)
                    p0 = (cxm - ux * A / 2, -uy * A / 2); p1 = (cxm + ux * A / 2, uy * A / 2)
                    # 사용자 지시(2026-11-12): 십자 보강(P5)은 띠철근(P3·P4) 위에 걸려야 한다 — 단 위치(도면 치수 사슬)를 가장 가까운 띠철근 단 높이로 맞추고,
                    #   수평부는 그 띠철근 바로 위(맞닿게), 다리(B)는 띠철근 바깥쪽에서 아래로 내려 걸린다(A/2 = 띠철근 반지름 + (두 지름 합)/2 로 도면과 일치).
                    zh_ = min(hoop_z, key=lambda h_: abs(h_ - z)) if hoop_z else z
                    shifts.append(zh_ - z)
                    zz = el0 + zh_ + (d_hoop + d) / 2.0
                    pts = [P3(p0[0], p0[1], zz - B), P3(p0[0], p0[1], zz), P3(p1[0], p1[1], zz), P3(p1[0], p1[1], zz - B)]        # 사용자 지적(2026-11-11): 위로 꺾으면 반대 — 도면 모양 기호(D00)는 몸통 위·다리 아래(┌─┐)
                    crv, ln = fillet(pts, Rc)
                    att = R.ObjectAttributes()
                    att.LayerIndex = layer(["철근", "중심선"])
                    occ = "c%d-z%d-a%d" % (k, zi, round(a_deg))
                    att.Name = "%s-RC-%s-%s" % (root.Name, mk, occ)
                    att.SetUserString("id", att.Name)
                    for a2, v2 in (("mark", mk), ("dia", row["dia"]), ("shape", row["type"]), ("occurrence", occ), ("host", root.Name + "-CL"), ("design_length", "%.3f" % row["L_mm"]), ("member", "기둥"), ("column", k)):
                        att.SetUserString(a2, str(v2))
                    m3.Objects.Add(crv, att)
                    n_built += 1
        check["built"][mk] = dict(count=n_built, table_n=row["n"], match=n_built == row["n"], table_L=row["L_mm"], model_L=round(ln, 1))
        mx_ = max([abs(v_) for v_ in shifts] or [0.0])
        if mx_ > 1:
            deviations.append(dict(mark=mk, built="띠철근 단에 맞춤", table="도면 치수 사슬 단 위치", reason="십자 보강을 가장 가까운 띠철근 단으로 옮겨 걸침(최대 %.0f mm 이동, 도면 사슬 위치는 띠철근 단과 안 맞음)" % mx_))
        assumptions.append("%s: 띠철근 위에 걸침 — 수평부 중심 = 띠철근 중심 + (띠철근 지름 %g + %g)/2, 다리는 바깥에서 아래로" % (mk, d_hoop, d))
        assumptions.append("십자 보강(%s) 양 끝 갈고리 %g 는 같은 방향(아래, 모양 기호 ┌─┐ 방향)으로 가정 — 도면에 갈고리 방향 없음(재료표 형식 III = 직선 + 같은 방향 두 다리)" % (mk, B))
    m3.Write(str(out3dm), 7)
    Path(chk_json).write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    return check


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(build(S, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]), ensure_ascii=False, indent=1))
