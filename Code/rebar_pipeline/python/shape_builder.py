# -*- coding: utf-8 -*-
"""재료표 형상 스케치 + 재료표 치수 -> 철근 중심선(조각 목록)을 만든다 (RULES G47, 사용자 지시 2026-11-05: "도면대로 그리는 것을 코드화").
입력: shape_legend.legend() 의 형식 정의(선분·글자·호·원)와 재료표 한 행(치수 A~E, J, R, 각도).
방법:
  1) 스케치에서 j 글자가 붙은 선분은 겹침 표시(치수선)라 길이에서 제외하고, 위치(어느 변·가운데)만 겹침 자리로 기록한다.
  2) 나머지 선분의 방향은 스케치 그대로, 길이는 글자에 대응하는 표 치수로 바꾼다(스케치는 축척이 아님). 글자 없는 긴 선은 표 A.
  3) 끝점이 맞닿은 선분들을 한 조각으로 잇는다(열린 조각 / 닫힌 고리). 서로 떨어진 선분 묶음은 별개의 철근 조각이다(예: 형식 X = ㄷ + ㄷ + 긴 선 2).
  4) 조각 길이의 합이 재료표 L 과 같아야 한다(J 는 L 에 없음). 호·원이 있는 형식은 이 모듈이 아직 만들지 못하므로 '미지원'으로 멈춘다(추정하지 않음).
출력: {'pieces': [{'pts': [(u,v)...], 'closed': bool, 'labels': [...]}], 'lap': [{'side': ..., 'at': (u,v)}], 'length': 합, 'L_table': 표 L, 'ok': bool}"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import text_table_reader as TT  # noqa: E402

TOL = 1.0


def _dim(row, label):
    """글자 -> 표 치수(mm). 범위 표기(a~b)는 평균(표 L 의 기준)."""
    d = row["dims"].get(label.upper())
    if d is None:
        return None
    if "~" in str(d):
        v = [TT.dim_mm(x) for x in str(d).split("~")]
        return sum(v) / len(v)
    return TT.dim_mm(d)


def build(defn, row):
    if defn.get("arcs") or defn.get("circles"):
        return dict(ok=False, why="호·원이 있는 형식(굽힘 반지름·각도 필요) — 이 모듈은 아직 만들지 못함(멈춤)")
    segs = []
    for (x0, y0, x1, y1, lab) in defn["segs"]:
        lab = [l for l in lab]
        if "j" in lab:                                              # 겹침 표시선: 길이 제외, 자리만 기록
            continue
        segs.append([x0, y0, x1, y1, lab])
    lap = [dict(at=((x0 + x1) / 2.0, (y0 + y1) / 2.0), length=_dim(row, "j")) for (x0, y0, x1, y1, lab) in defn["segs"] if "j" in lab]
    # 길이 지정
    for s in segs:
        if s[4]:
            v = _dim(row, s[4][0])
        else:
            v = _dim(row, "a")                                      # 글자 없는 긴 선 = A
        if v is None:
            return dict(ok=False, why="글자 %s 에 대응하는 표 치수가 없음(멈춤)" % (s[4] or "(없음)"))
        s.append(v)
    # 끝점 연결로 조각 묶기
    pts = lambda s: ((round(s[0] / TOL), round(s[1] / TOL)), (round(s[2] / TOL), round(s[3] / TOL)))
    n = len(segs)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for k in range(i + 1, n):
            if set(pts(segs[i])) & set(pts(segs[k])):
                parent[find(i)] = find(k)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    pieces = []
    for g in groups.values():
        # 순서대로 잇기: 차수 1 인 끝점에서 시작(없으면 닫힌 고리)
        ends = {}
        for i in g:
            for p in pts(segs[i]):
                ends.setdefault(p, []).append(i)
        start = next((p for p, v in ends.items() if len(v) == 1), next(iter(ends)))
        order, cur, used = [], start, set()
        while True:
            nxt = next((i for i in ends[cur] if i not in used), None)
            if nxt is None:
                break
            used.add(nxt)
            a, b = pts(segs[nxt])
            fwd = (a == cur)
            order.append((nxt, fwd))
            cur = b if fwd else a
        closed = (cur == start) and len(order) == len(g) and all(len(v) == 2 for v in ends.values())
        # 스케치 방향 그대로, 길이는 표 치수
        u, v, out = 0.0, 0.0, [(0.0, 0.0)]
        for (i, fwd) in order:
            x0, y0, x1, y1, lab, L = segs[i]
            dx, dy = (x1 - x0, y1 - y0) if fwd else (x0 - x1, y0 - y1)
            nn = math.hypot(dx, dy)
            u, v = u + dx / nn * L, v + dy / nn * L
            out.append((u, v))
        pieces.append(dict(pts=out, closed=bool(closed), labels=[segs[i][4] for i, _ in order]))
    total = sum(math.hypot(p["pts"][k + 1][0] - p["pts"][k][0], p["pts"][k + 1][1] - p["pts"][k][1]) for p in pieces for k in range(len(p["pts"]) - 1))
    return dict(ok=True, pieces=pieces, lap=lap, length=total)


def check_all(table_dxf):
    import shape_legend as SL
    lg = SL.legend(table_dxf)
    res = []
    for r in TT.read_tables(table_dxf):
        L = TT.dim_mm(r["length"])
        defn = lg.get(r["type"])
        if defn is None:
            res.append(dict(mark=r["mark"], type=r["type"], 판정="형식 정의 없음(멈춤)"))
            continue
        b = build(defn, r)
        if not b["ok"]:
            res.append(dict(mark=r["mark"], type=r["type"], 판정="미지원", 사유=b["why"]))
            continue
        st = "형상=표 L" if abs(b["length"] - L) <= 1.5 else "형상 길이 ≠ 표 L"
        res.append(dict(mark=r["mark"], type=r["type"], 판정=st, 형상길이=round(b["length"], 1), L표=L, 조각=len(b["pieces"]), 겹침자리=len(b["lap"])))
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for x in check_all(sys.argv[1]):
        print(x)
