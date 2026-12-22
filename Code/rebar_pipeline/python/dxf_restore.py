# -*- coding: utf-8 -*-
"""선 조각으로 쪼개진 DXF 복원(RULES G25). 변환 과정에서 원·호가 짧은 선들로, 글자가 MTEXT 로 바뀐 DXF 를 읽을 수 있는 모양으로 되돌린다.
  1) 같은 층의 선을 끝점으로 이어 사슬을 만든다(끝점 0.05 mm 격자, 차수 2 인 점만 통과).
  2) 짧은 선(기본 80 mm 미만) ≥ MIN_SEG 개로 된 닫힌 사슬 -> 원 맞춤(반지름 편차 작으면 CIRCLE), 열린 사슬 -> 호 맞춤(ARC).
  3) 나머지 선은 그대로 LINE.   4) MTEXT -> TEXT (서식 코드 제거, 정렬은 부착점에서 가로 정렬로).
원본은 건드리지 않고 새 파일로 쓴다. 맞춤이 안 되는 사슬은 선 그대로 두고 개수를 보고한다(추정으로 메우지 않음).
사용: python dxf_restore.py <원본.dxf> <출력.dxf>"""
import collections
import math
import re
import sys

import ezdxf

SHORT = 80.0
MIN_SEG = 6
G = 20.0   # 끝점 격자(1/G mm)
FIT_TOL = 0.6          # 원 맞춤 허용 편차(mm) - 반지름이 작으면 더 작게
MIN_ARC_SEG = 4
MAX_R = 6000.0


def _clean(t):
    t = t.replace("\\P", " ")
    t = re.sub(r"\\[A-Za-z][^;]*;", "", t)
    return re.sub(r"[{}]", "", t).strip()


def _key(x, y):
    return (round(x * G), round(y * G))


def _fit(pts):
    """점들에 원 맞춤(대수적, 칼만). 반환 (cx, cy, r, 최대 편차)"""
    n = len(pts)
    sx = sum(p[0] for p in pts) / n
    sy = sum(p[1] for p in pts) / n
    u = [(p[0] - sx, p[1] - sy) for p in pts]
    suu = sum(a * a for a, b in u)
    svv = sum(b * b for a, b in u)
    suv = sum(a * b for a, b in u)
    suuu = sum(a ** 3 for a, b in u)
    svvv = sum(b ** 3 for a, b in u)
    suvv = sum(a * b * b for a, b in u)
    svuu = sum(b * a * a for a, b in u)
    det = suu * svv - suv * suv
    if abs(det) < 1e-9:
        return None
    uc = (svv * (suuu + suvv) - suv * (svvv + svuu)) / (2 * det)
    vc = (suu * (svvv + svuu) - suv * (suuu + suvv)) / (2 * det)
    cx, cy = uc + sx, vc + sy
    r = sum(math.hypot(p[0] - cx, p[1] - cy) for p in pts) / n
    dev = max(abs(math.hypot(p[0] - cx, p[1] - cy) - r) for p in pts)
    return cx, cy, r, dev


def chains(segs):
    """segs: [(x0,y0,x1,y1)] -> 사슬 목록(각각 점 목록, 닫힘 여부, 선 인덱스)"""
    adj = collections.defaultdict(list)
    for i, s in enumerate(segs):
        adj[_key(s[0], s[1])].append((i, 0))
        adj[_key(s[2], s[3])].append((i, 1))
    used = set()
    out = []

    def walk(i, end):
        pts, idx = [], [i]
        s = segs[i]
        pts = [(s[0], s[1]), (s[2], s[3])] if end == 1 else [(s[2], s[3]), (s[0], s[1])]
        used.add(i)
        cur = pts[-1]
        while True:
            nb = [(j, e) for j, e in adj[_key(*cur)] if j not in used]
            if len(adj[_key(*cur)]) != 2 or len(nb) != 1:
                break
            j, e = nb[0]
            t = segs[j]
            nxt = (t[2], t[3]) if e == 0 else (t[0], t[1])
            used.add(j)
            idx.append(j)
            pts.append(nxt)
            cur = nxt
        return pts, idx

    # 끝(차수 != 2) 에서 시작하는 열린 사슬 먼저
    for i, s in enumerate(segs):
        if i in used:
            continue
        for end in (0, 1):
            k = _key(s[0], s[1]) if end == 0 else _key(s[2], s[3])
            if len(adj[k]) != 2:
                pts, idx = walk(i, 1 - end)
                out.append((pts, False, idx))
                break
    for i, s in enumerate(segs):  # 남은 것 = 닫힌 고리
        if i not in used:
            pts, idx = walk(i, 1)
            out.append((pts, _key(*pts[0]) == _key(*pts[-1]), idx))
    return out


MARK_RE = re.compile(r"^[A-Z]{1,3}\d{1,3}(-\d{1,2})?$")
DIA_RE = re.compile(r"^[A-Z]{1,2}\d{2}$")


def synthesize_balloons(doc):
    """분해된 철근 번호 풍선(원 + 안의 마크 글자 + 옆 직경 글자 + '@간격' 글자 + 밑줄 선)을 속성 있는 블록 CSBNUM1-ST(RB_NO, RB_DIA)로 합성한다.
    뒤쪽 읽기 코드(drawing_set·coping_sections·section_marks)는 풍선을 이 블록의 속성으로만 읽으므로, 합성하면 코드를 바꾸지 않고 읽힌다.
    삽입점 = 밑줄의 왼쪽 끝 = 지시선이 닿는 점. 이미 속성 있는 풍선 블록이 많은 도면(곡천교·중인천교·대호지교)은 건드리지 않는다(2026-11-17, 운곡교 형식)."""
    msp = doc.modelspace()
    have = sum(1 for e in msp if e.dxftype() == "INSERT" and e.attribs and any(a.dxf.tag == "RB_NO" for a in e.attribs))
    if have >= 5:
        return 0
    texts = [(e.dxf.insert.x, e.dxf.insert.y, e.dxf.text.strip(), e.dxf.height) for e in msp if e.dxftype() == "TEXT"]
    hlines = []
    for e in msp:
        if e.dxftype() == "LINE" and abs(e.dxf.start.y - e.dxf.end.y) < 1.0 and abs(e.dxf.start.x - e.dxf.end.x) > 300:
            hlines.append((min(e.dxf.start.x, e.dxf.end.x), max(e.dxf.start.x, e.dxf.end.x), e.dxf.start.y, e.dxf.layer))
    made = 0
    if "CSBNUM1-ST" not in doc.blocks:
        blk = doc.blocks.new("CSBNUM1-ST")
        blk.add_line((0, 0), (1, 0))
    seen = set()
    for c in [e for e in msp if e.dxftype() == "CIRCLE"]:
        r = c.dxf.radius
        if not (60.0 <= r <= 600.0):
            continue
        cx, cy = c.dxf.center.x, c.dxf.center.y
        mk = [t for t in texts if abs(t[0] - cx) < r * 1.2 and abs(t[1] - cy) < r * 1.2 and MARK_RE.match(t[2])]
        if not mk:
            continue
        mark = mk[0][2]
        under = [h for h in hlines if h[0] <= cx + r * 1.2 and h[1] >= cx and -r * 1.9 < h[2] - cy < -r * 0.3 and h[0] > cx - r * 2.5]
        if not under:
            continue
        ul = min(under, key=lambda h: abs(h[2] - (cy - r * 1.05)))
        x0, y0 = ul[0], ul[2]
        right = [t for t in texts if cx < t[0] < ul[1] + r and y0 - 2 * r < t[1] < y0 + 3.0 * r]
        dia = [t for t in right if DIA_RE.match(t[2])]
        if not dia:
            continue
        d0 = min(dia, key=lambda t: abs(t[0] - cx))
        at = [t for t in right if t[2].startswith("@") and abs(t[1] - d0[1]) < r * 1.2 and t[0] > d0[0]]
        at_s = ""
        if at:
            a0 = min(at, key=lambda t: t[0] - d0[0])
            at_s = " @ " + a0[2].lstrip("@").strip()
        key = (round(x0), round(y0), mark)
        if key in seen:
            continue
        seen.add(key)
        # 지시선은 밑줄의 왼쪽·오른쪽 어느 끝에서나 시작할 수 있다(운곡교 C7 은 오른쪽 끝) → 블록의 선(길이 1)을 밑줄 길이만큼 늘려 두 끝이 모두 지시선 붙는 점으로 읽히게 한다(2026-11-18)
        ins = msp.add_blockref("CSBNUM1-ST", (x0, y0), dxfattribs={"layer": c.dxf.layer, "xscale": max(1.0, ul[1] - ul[0])})
        ins.add_attrib("RB_NO", mark, (x0, y0), dxfattribs={"height": 100, "layer": c.dxf.layer})
        ins.add_attrib("RB_DIA", d0[2] + at_s, (x0, y0), dxfattribs={"height": 100, "layer": c.dxf.layer})
        made += 1
    return made


def synthesize_section_dots(doc):
    """단면의 철근 점이 블록(CSBSEC1)이 아니라 작은 원(CIRCLE)으로 분해된 도면: 철근 층의 작은 원마다 CSBSEC1 삽입을 합성한다(위치 = 원 중심).
    이미 CSBSEC1 삽입이 있는 도면은 건드리지 않는다. 읽기 코드(단면 점·링 반지름)는 CSBSEC1 삽입점으로 읽는다(2026-11-17)."""
    msp = doc.modelspace()
    if any(e.dxftype() == "INSERT" and e.dxf.name == "CSBSEC1" for e in msp):
        return 0
    dots = [e for e in msp if e.dxftype() == "CIRCLE" and 8.0 <= e.dxf.radius <= 80.0 and "RBAR" in e.dxf.layer.upper()]
    if len(dots) < 8:
        return 0
    if "CSBSEC1" not in doc.blocks:
        blk = doc.blocks.new("CSBSEC1")
        blk.add_circle((0, 0), 1.0)
    for e in dots:
        msp.add_blockref("CSBSEC1", (e.dxf.center.x, e.dxf.center.y), dxfattribs={"layer": e.dxf.layer})
    return len(dots)


def restore(src, dst):
    doc = ezdxf.readfile(src)
    msp = doc.modelspace()
    by_layer = collections.defaultdict(list)
    other = []
    for e in msp:
        t = e.dxftype()
        if t == "LINE":
            by_layer[e.dxf.layer].append((e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y))
        else:
            other.append(e)
    out = ezdxf.new("R2010")
    out.header["$DWGCODEPAGE"] = "ANSI_949"
    for l in doc.layers:
        if l.dxf.name not in out.layers:
            out.layers.add(l.dxf.name, color=l.dxf.color)
    om = out.modelspace()
    stat = collections.Counter()
    for layer, segs in by_layer.items():
        for pts, closed, idx in chains(segs):
            ss = [segs[i] for i in idx]
            lens = [math.hypot(s[2] - s[0], s[3] - s[1]) for s in ss]
            # 짧은 선이 이어진 구간(run)마다 호/원 맞춤. 긴 선과 섞인 사슬(직선-호-직선)도 호만 떼어 낸다.
            runs, cur = [], []
            for k, L in enumerate(lens):
                if L < SHORT:
                    cur.append(k)
                else:
                    if cur:
                        runs.append(cur)
                    cur = []
            if cur:
                runs.append(cur)
            arc_idx = set()
            if closed and len(ss) >= MIN_SEG and max(lens) < SHORT:
                f = _fit(pts[:-1])
                if f and f[2] < MAX_R and f[3] <= max(0.05, min(FIT_TOL, 0.03 * f[2])):
                    om.add_circle((f[0], f[1]), f[2], dxfattribs={"layer": layer})
                    stat["원"] += 1
                    continue
            for run in runs:
                if len(run) < MIN_ARC_SEG:
                    continue
                rp = [pts[run[0]]] + [pts[k + 1] for k in run]
                f = _fit(rp)
                if not f or f[2] >= MAX_R or f[3] > max(0.05, min(FIT_TOL, 0.03 * f[2])):
                    continue
                cx, cy, r, dev = f
                a0 = math.degrees(math.atan2(rp[0][1] - cy, rp[0][0] - cx))
                a1 = math.degrees(math.atan2(rp[-1][1] - cy, rp[-1][0] - cx))
                am = math.degrees(math.atan2(rp[len(rp) // 2][1] - cy, rp[len(rp) // 2][0] - cx))
                ccw = ((am - a0) % 360) < ((a1 - a0) % 360)
                s_, e_ = (a0, a1) if ccw else (a1, a0)
                om.add_arc((cx, cy), r, s_ % 360, e_ % 360, dxfattribs={"layer": layer})
                stat["호"] += 1
                arc_idx.update(run)
            for k, s in enumerate(ss):
                if k not in arc_idx:
                    om.add_line((s[0], s[1]), (s[2], s[3]), dxfattribs={"layer": layer})
                    stat["선"] += 1
            for run in runs:
                if len(run) >= MIN_SEG and not (set(run) <= arc_idx):
                    stat["맞춤 실패 사슬"] += 1
    for e in other:
        t = e.dxftype()
        if t == "MTEXT":
            ap = e.dxf.get("attachment_point", 1)
            h = {1: 0, 4: 0, 7: 0, 2: 1, 5: 1, 8: 1, 3: 2, 6: 2, 9: 2}.get(ap, 0)
            p = e.dxf.insert
            tx = om.add_text(_clean(e.text), dxfattribs={"layer": e.dxf.layer, "height": e.dxf.get("char_height", 100) or 100})
            if h:
                tx.dxf.halign = h
                tx.dxf.align_point = (p.x, p.y)
            tx.dxf.insert = (p.x, p.y)
            stat["글자"] += 1
    synthesize_section_dots(out)
    nb_ = synthesize_balloons(out)
    if nb_:
        print("   분해된 풍선 %d개를 속성 있는 블록으로 합성" % nb_)
    out.saveas(dst)
    return stat


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(dict(restore(sys.argv[1], sys.argv[2])))
