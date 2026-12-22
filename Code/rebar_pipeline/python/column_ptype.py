# -*- coding: utf-8 -*-
"""광주방향 P1 기둥 철근 P1~P6 — 보이는 대로(사용자 지시 2026-11-04). 좌표: 기둥 중심 (0,0), z = 기초 아래면 0.
도면에서 읽은 값: 기둥 R=1000(단면 C-C 콘크리트 원), 주철근 링 반지름 870(P1)·825(P2)(단면 C-C 점), 띠철근 호 반지름 897.5,
기초 아래 0 ~ 위 2,200 · 기둥 높이 12,226 · 코핑 아래 = 14,426 (정면도 치수 17.426 = 기초 2.2 + 기둥 12.226 + 코핑 3.0..),
P1 위 끝 = 정면도 P1 선 끝(코핑 윗면 531 아래), 아래 끝 = 정면도 선 끝(기초 아래 +640), 띠철근 구간 = 정면도 치수 8@100 / 22@120 / 37@300.
재료표 개수·형식: P1 XIV n46, P2 XVI n46, P3 VI n37, P4 V n9, P5 IX n22, P6 III n36.
단면 C-C 에는 점이 링마다 44개로 읽히지만 표·지시선은 Div.46(= 46) — 표 개수 46 을 따르고 보고(도면 간 상이)."""
import math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import text_table_reader as TT

FT, COL_H = 2200.0, 12226.0
Z_CB = FT + COL_H                     # 코핑 아래(가운데 축)
R1, R2, RH = 870.0, 825.0, 897.5
Z_P1_TOP = Z_CB + 3131.0 - 531.4 - 0  # 코핑 윗면(가운데 축, 깊이 3,131) - 531
Z_P1_BOT = 8755.6 - 8115.6 - 50.0      # 정면도 P1 아랫끝 640 에서 호 시작(a = 16,436 수직)
Z_P2_BOT = 8685.6 - 8115.6


def ring(R, z, n=36, mk="", i=0):
    return [(R * math.cos(2 * math.pi * k / n), R * math.sin(2 * math.pi * k / n), z) for k in range(n + 1)]


def build(rows):
    by = {r["mark"]: r for r in rows}
    bars, log = [], []
    def dia(m): return float(by[m]["dia"][1:])
    # P1: 위 끝 안쪽으로 b, 아래 끝 바깥으로 c (수직 a)
    r = by["P1"]
    a, b, c = (TT.dim_mm(r["dims"][k]) for k in "ABC")
    top = Z_P1_TOP
    bot = top - a
    for k in range(r["n"]):
        t = 2 * math.pi * k / r["n"]
        ux, uy = math.cos(t), math.sin(t)
        x, y = R1 * ux, R1 * uy
        pts = [((R1 - b) * ux, (R1 - b) * uy, top), (x, y, top), (x, y, bot), ((R1 + c) * ux, (R1 + c) * uy, bot)]
        bars.append({"mark": "P1", "dia": dia("P1"), "pts": pts})
    log.append("P1(XIV): %d본, 수직 a=%d, 위 끝 안쪽 b=%d, 아래 끝 바깥 c=%d, z %.0f~%.0f" % (r["n"], a, b, c, bot, top))
    r = by["P2"]
    A = TT.dim_mm(r["dims"]["A"])
    for k in range(r["n"]):
        t = 2 * math.pi * k / r["n"]
        x, y = R2 * math.cos(t), R2 * math.sin(t)
        bars.append({"mark": "P2", "dia": dia("P2"), "pts": [(x, y, Z_P2_BOT), (x, y, Z_P2_BOT + A)]})
    log.append("P2(XVI): %d본 직선 %d, z %.0f~%.0f" % (r["n"], A, Z_P2_BOT, Z_P2_BOT + A))
    # 띠철근: P4 9개 @100 (기초 윗면까지), P5 22개 @120, P3 37개 @300 (코핑 아래 +1,500 근처까지)
    zs = {"P4": [FT - 800 + 100 * k for k in range(by["P4"]["n"])],
          "P5": [FT + 120 * (k + 1) for k in range(by["P5"]["n"])]}
    z5 = max(zs["P5"])
    zs["P3"] = [z5 + 300 * (k + 1) for k in range(by["P3"]["n"])]
    for mk in ("P4", "P5", "P3"):
        assert len(zs[mk]) == by[mk]["n"]
        for z in zs[mk]:
            bars.append({"mark": mk, "dia": dia(mk), "pts": ring(RH, z)})
        log.append("%s(%s): 닫힌 원 R=%.1f %d개 z %.0f~%.0f" % (mk, by[mk]["type"], RH, by[mk]["n"], min(zs[mk]), max(zs[mk])))
    # P6: 1,800 간격 9단 x 4(0·45·90·135°) 지름 방향 직선 A + 양끝 아래 다리 B
    r = by["P6"]
    A, B = TT.dim_mm(r["dims"]["A"]), TT.dim_mm(r["dims"]["B"])
    levels = r["n"] // 4
    z0 = Z_CB + 1500 - 1800 * (levels - 1)    # 맨 윗단 = 철근망 윗끝(코핑 아래 +1,500) 근처, 아래로 1,800 간격
    i = 0
    for lv in range(levels):
        for q in range(4):
            t = math.radians(45 * q)
            ux, uy = math.cos(t), math.sin(t)
            z = z0 + 1800 * lv + q * dia("P6")
            h = A / 2
            bars.append({"mark": "P6", "dia": dia("P6"), "pts": [(-h * ux, -h * uy, z - B), (-h * ux, -h * uy, z), (h * ux, h * uy, z), (h * ux, h * uy, z - B)]})
    log.append("P6(III): %d단 x 4 = %d본, 지름 방향 %d + 다리 %d" % (levels, levels * 4, A, B))
    return bars, log
