# -*- coding: utf-8 -*-
"""대호지교 기둥·말뚝 철근 JSON 이 RULES.md 를 어기지 않았는지 자동 점검한다. 생성 직후 항상 실행.
이전 4개교·이번 대호지교에서 반복된 실수(표 마크 누락, 형상 미반영, 표 숫자 관계 확인 누락, 규칙 위반)를 막는다.
FAIL 이 하나라도 있으면 종료코드 1."""
import json
import math
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import daehoji_column_pile_rebar as G

d = json.load(open(G.OUT, encoding="utf-8"))
fails, warns = [], []
TOL_LEN = {"P1": 2, "P2": 2, "P3": 70, "P3-1": 90, "P3-2": 60, "P4": 2, "P5": 120, "P6": 2}
TAB_L = {"P3": 7949.0, "P3-1": 7949.0, "P3-2": 8804.0, "P4": 2784.0, "P5": 2849.0, "P6": 1776.0}


def length(b):
    k = b["kind"]
    if k == "line":
        return math.dist(b["p0"], b["p1"])
    if k == "poly":
        return sum(math.dist(b["pts"][i], b["pts"][i + 1]) for i in range(len(b["pts"]) - 1))
    if k == "circle":
        return 2 * math.pi * b["r"]
    return (b["a1"] - b["a0"]) * b["r"]


for pr in d["piers"]:
    nm = pr["name"]
    v = G.VAR[nm]
    T = G.TABLE[nm]
    # C1 표 마크 누락 금지 (P6 제외했던 실수)
    cnt, ln = {}, {}
    for c in pr["cols"]:
        for b in c["bars"]:
            cnt[b["mark"]] = cnt.get(b["mark"], 0) + 1
            ln.setdefault(b["mark"], []).append(length(b))
    if "P3-2" in cnt:  # 규칙 5: 한 세트 = 반원 2개
        cnt["P3-2"] //= 2
        h = len(ln["P3-2"]) // 2
        ln["P3-2"] = [ln["P3-2"][2 * i] + ln["P3-2"][2 * i + 1] for i in range(h)]
        js = [b["lap_j"] for c in pr["cols"] for b in c["bars"] if b["mark"] == "P3-2"]
        TAB_L["P3-2"] = 8804.0 + 2 * sum(js) / len(js)  # 규칙 5: 표 L + 2J(J 는 위치별 fck 에 따라 다름)
    for key, mk in (("P1", "P1"), ("P2", "P2"), ("P3", "P3"), ("P3_1", "P3-1"), ("P3_2", "P3-2"), ("P4", "P4"), ("P5", "P5"), ("P6", "P6")):
        want = T[key][0] if isinstance(T[key], tuple) else T[key]
        got = cnt.get(mk, 0)
        if got == 0:
            fails.append("%s %s: 표에 %d개 있는데 모델에 없음(누락 금지)" % (nm, mk, want))
        elif got > want and mk in ("P3", "P3-1", "P3-2", "P5") and pr.get("ext", 0) > 0:
            warns.append("%s %s: 개수 표 %d / 모델 %d (도면 위치로 늘어난 구간 +%d)" % (nm, mk, want, got, got - want))
        elif got != want:
            fails.append("%s %s: 개수 표 %d / 모델 %d" % (nm, mk, want, got))
        else:
            tl = (T[key][1] * 1000.0) if isinstance(T[key], tuple) else TAB_L[mk]
            m = sum(ln[mk]) / len(ln[mk])
            if abs(m - tl) > TOL_LEN[mk]:
                warns.append("%s %s: 길이 표 %.0f / 모델 %.0f (%+.0f)" % (nm, mk, tl, m, m - tl))
    # R5 표 숫자 관계: 구간합 = H5 + H7 - H6
    sz = sum(v["Z"])
    if abs((sz - v["H5"]) - (v["H7"] - v["H6"])) > 0.002:
        fails.append("%s: 구간합 관계(H5+H7-H6) 불일치" % nm)
    for c in pr["cols"]:
        bars = c["bars"]
        ax = [b for b in bars if b["mark"] == "P1"][0]
        zb = ax["p1"][2]
        hz = [(b["c"][2] if "c" in b else b["pts"][1][2]) for b in bars if b["mark"] in ("P3", "P3-1", "P3-2")]
        if abs(min(hz) - zb) > 1.0:
            fails.append("%s %s: 마지막 띠철근이 주철근 아랫끝과 다름(R5)" % (nm, c["side"]))
        # R6 철근망 위치: 아랫끝 = PB + 도면 아래 치수(250), 윗끝 = CL - 도면 정면도 치수(1500)
        if abs(zb - (pr["zpb"] + G._BOT)) > 1.0:
            fails.append("%s %s: 철근망 아랫끝이 PB+%d 가 아님(R6)" % (nm, c["side"], G._BOT))
        if abs(pr["top"] - (pr["zcl"] + G._TOP)) > 1.0:
            fails.append("%s %s: 철근망 윗끝이 CL+%d 가 아님(R6)" % (nm, c["side"], G._TOP))
        # 띠철근 간격 균일: 인접 높이 차이는 표 구간 간격(150/300)과 같아야 한다(구간 경계·연장 구간에서 벌어지지 않음)
        zl = sorted(set(round((b["c"][2] if "c" in b else b["pts"][1][2]), 1) for b in bars if b["mark"] in ("P3", "P3-1", "P3-2")), reverse=True)
        gaps = [round(zl[i] - zl[i + 1], 1) for i in range(len(zl) - 1)]
        big = [g for g in gaps if g > 301.0]
        if big:
            fails.append("%s %s: 띠철근 간격이 300 을 넘는 곳 %s (띠철근 간격 균일)" % (nm, c["side"], big[:3]))
        # AS-02(도면 확정): 정면도 짧은 주철근(P2)은 윗끝이 delta 짧고 아랫끝은 P1 과 같다
        a1 = [b for b in bars if b["mark"] == "P1"][0]
        a2 = [b for b in bars if b["mark"] == "P2"][0]
        dz = G._AX["delta"]
        if G._AX["short_end"] == "top":
            if abs(a2["p0"][2] - (a1["p0"][2] - dz)) > 1.0 or abs(a2["p1"][2] - a1["p1"][2]) > 1.0:
                fails.append("%s %s: P2 가 도면(윗끝 %.0f 짧고 아랫끝 같음)과 다름" % (nm, c["side"], dz))
        # R1 닫힌 원
        if any(b["kind"] == "arc" and b["mark"] in ("P3", "P3-1") for b in bars):
            fails.append("%s %s: P3·P3-1 이 호(틈)로 모델링됨(R1 위반)" % (nm, c["side"]))
        # R2 P5 끝이 띠철근 위
        cx = sum(b["c"][0] for b in bars if b["kind"] == "circle") / max(1, sum(1 for b in bars if b["kind"] == "circle"))
        cy = sum(b["c"][1] for b in bars if b["kind"] == "circle") / max(1, sum(1 for b in bars if b["kind"] == "circle"))
        zhoop = set(round(z, 1) for z in hz)
        for b in [q for q in bars if q["mark"] == "P5"]:
            pts = b["pts"]
            zc = max(p[2] for p in pts)  # 직선(띠철근 +19)
            if round(zc - 19.0, 1) not in zhoop:
                fails.append("%s %s P5: 직선 높이가 띠철근+19 가 아님(R2)" % (nm, c["side"]))
                break
            # 양 끝 다리는 직선보다 아래(위에서 아래로 건다)
            if pts[0][2] > zc - 150 or pts[-1][2] > zc - 150:
                fails.append("%s %s P5: 갈고리가 아래로 향하지 않음(R2, 위→아래)" % (nm, c["side"]))
                break
            # 갈고리 호가 띠철근 반지름 바깥(R_HOOP 이상)을 지나야 함(바깥으로 건다)
            rmax = max(math.hypot(p[0] - cx, p[1] - cy) for p in pts)
            if rmax < G.R_HOOP + 10:
                fails.append("%s %s P5: 갈고리가 띠철근 바깥으로 넘어가지 않음(R2)" % (nm, c["side"]))
                break
        # R3 P4 다리 위로
        for b in [q for q in bars if q["mark"] == "P4"]:
            if b["pts"][0][2] <= b["pts"][1][2]:
                fails.append("%s P4: 다리가 위로 향하지 않음(R3)" % nm)
                break
for cf in G.CONFLICTS:
    warns.append("도면 불일치(대장 D-1): " + cf)
print("점검 교각:", ", ".join(p["name"] for p in d["piers"]))
for w in warns:
    print("WARN", w)
for f in fails:
    print("FAIL", f)
print("결과:", "FAIL %d건" % len(fails) if fails else "모두 통과", "(길이 경고 %d건)" % len(warns))
sys.exit(1 if fails else 0)
