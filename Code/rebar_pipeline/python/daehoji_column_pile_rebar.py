# -*- coding: utf-8 -*-
"""대호지교 기둥·말뚝 철근망(교각도 18~21) -> 철근 데이터(JSON).

입력: data/daehoji_piers.json (좌표·EL), 교각도(19) 철근 변화치수표(아래 VAR 에 옮김), 재료표(교각도 20·21).
각 교각마다 기둥 2개(좌·우), 기둥마다 한 개의 원형 철근망(말뚝~기둥 연속).
2D 도면으로 정해지지 않아 가정한 값은 ASSUME 에 모아 둔다(보고서 '2D 한계').
"""
import json
import math
import re

PIERS = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_piers.json"
OUT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_column_pile_bars.json"

# 철근 변화치수표(교각도 19): H, H1..H7 (m), N1..N5
# ===== 모든 입력값은 도면(dxf)에서 읽는다(RULES G0). 손으로 넣은 표 값 없음. =====
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drawing_reader as DR
BASE_DIR = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"
_V = DR.read_variation_table(DR.find_dxf(BASE_DIR, "교각도(19)"))
_M = DR.read_material_tables([DR.find_dxf(BASE_DIR, "교각도(20)"), DR.find_dxf(BASE_DIR, "교각도(21)")])
_S = DR.read_section_lines(DR.find_dxf(BASE_DIR, "교각도(18)"))
_RING = DR.read_section_rings(DR.find_dxf(BASE_DIR, "교각도(18)"))
SOURCES = {"변화치수표": DR.find_dxf(BASE_DIR, "교각도(19)"), "재료표": [DR.find_dxf(BASE_DIR, "교각도(20)"), DR.find_dxf(BASE_DIR, "교각도(21)")],
           "단면": DR.find_dxf(BASE_DIR, "교각도(18)")}

VAR = {}
TABLE = {}
for _p, _v in _V.items():
    VAR[_p] = dict(H5=_v["H5"], H6=_v["H6"], H7=_v["H7"], Z=[_v["H1"], _v["H2"], _v["H3"], _v["H4"]],
                   N=[int(_v["N1"]), int(_v["N2"]), int(_v["N3"]), int(_v["N4"])], N5=int(_v["N5"]))
    _t = _M[_p]
    TABLE[_p] = dict(P1=(_t["P1"]["n"], _t["P1"]["L"] / 1000.0), P2=(_t["P2"]["n"], _t["P2"]["L"] / 1000.0),
                     P3=_t["P3"]["n"], P3_1=_t["P3-1"]["n"], P3_2=_t["P3-2"]["n"], P4=_t["P4"]["n"], P5=_t["P5"]["n"], P6=_t["P6"]["n"])
SRC_NOTE = {  # 속성 src: 어느 도면의 어떤 정보로 만들었는지
    "P1": "교각도(20·21) 재료표 P1(S32 I형) · 단면 A-A~E-E 점(바깥 링, 지시선) · 정면도 치수(아랫 250, 윗 1.500)",
    "P2": "교각도(20·21) 재료표 P2(S29 I형) · 단면 점(안쪽 링, 지시선) · 정면도 우측 상세: 윗끝이 P1 보다 400 짧음(아랫끝 같음)",
    "P3": "교각도(20·21) 재료표 P3(II형 H19) · 변화치수표 구간·N · 닫힌 원(커플러 무시)",
    "P3-1": "교각도(20·21) 재료표 P3-1(VI형) · 변화치수표 구간 · 닫힌 원(커플러 무시)",
    "P3-2": "교각도(20·21) 재료표 P3-2(VII형) · 상세 VII 겹친 반원 · 겹침 J = 엑셀 이음장(한계상태)",
    "P4": "교각도(19) 저부철근 상세도 · 재료표 P4(III형)",
    "P5": "교각도(18) 단면 # 자(오프셋 ±500) · 재료표 P5(I형) · 띠철근에 위→아래 걸기",
    "P6": "교각도(19) 저부철근 상세도 · 재료표 P6(V형 U자) · 표 개수 등분",
}
EXT = {}  # 교각별 도면 위치로 늘어난 구간에 더한 띠철근 수
CONFLICTS = []  # 도면끼리 어긋난 값(대장 D-항목). 모델은 재료표 개수를 따른다.
for _p in VAR:
    _n5 = TABLE[_p]["P5"] // 8  # 재료표 P5 개수 = 곳 수 × 4개 × 기둥 2
    if _n5 != VAR[_p]["N5"]:
        CONFLICTS.append("%s: 변화치수표 N5=%d / 재료표 P5 %d개(=%d곳) -> 재료표 따름" % (_p, VAR[_p]["N5"], TABLE[_p]["P5"], _n5))
        VAR[_p]["N5"] = _n5
_T1 = _M["P1"]  # 형상 치수는 교각마다 같다(표에서 확인)
TAB_DIM = _T1
DIA = {k: float(re.sub(r"\D", "", v["dia"])) for k, v in _T1.items()}  # 지름: 재료표 직경(S32, H19 …)
P32_LEG = _T1["P3-2"]["B"]            # 형식 VII 끝 다리
P4_LEG = _T1["P4"]["B"]               # 형식 III 끝 다리
P4_A = _T1["P4"]["A"]                 # 직선 길이
P6_A, P6_B, P6_R = _T1["P6"]["A"], _T1["P6"]["B"], _T1["P6"]["R"]   # 형식 V
P6_WIDTH = P6_B + 2 * P6_R
P5_OFFS = _S["off"]                    # 단면의 P5 선 오프셋(+/-)
P5_LEG1 = _T1["P5"]["A"]               # 한쪽 90° 다리
P5_TAIL = _T1["P5"]["C"] + _T1["P5"]["D"]  # 반대쪽 135° 다리(C+D)
_TOP = DR.read_top_offset(SOURCES["단면"])  # 정면도 1.500 = 철근망 윗끝이 기둥 윗면(CL) 아래로 떨어진 거리(5개 교각에서 PB+250+L = CL-1500 으로 확인)
_AX = DR.read_axial_ends(SOURCES["단면"])  # 정면도 주철근 선: 짧은 쪽·끝·차이(도면에서 읽음, AS-02 확정)
_BOT = DR.read_bottom_cover(SOURCES["단면"])  # 정면도 맨 아래 250 = 철근망 아랫끝이 말뚝 끝(PB) 위로 떨어진 거리  # 정면도 '1.500' 치수(철근망 윗끝 = CL + 이 값)


# ===== 사용자 확정 규칙(2026-10-30). 바꾸지 말 것 =====
# 규칙 1 [커플러 무시]: 기둥 주철근(P1·P2)을 감는 철근(띠철근 P3·P3-1)은 도면의 커플러·겹침 자리를 무시하고 틈 없이 이어 닫힌 원으로 만든다.
#                       (주철근은 원래 연속). 표 개수는 원 1개 = 1개로 센다.
# 규칙 2 [P5 는 띠철근에 위에서 아래로, 바깥으로 건다] 사용자 확정(2026-11-03): 기둥 원형철근(띠철근)에 거는 갈고리는 무조건 **수직 평면에서
#        위→아래 방향**이다. P5 직선은 띠철근 바로 위(높이 +19)로 와서 띠철근 위를 넘어 **바깥쪽**으로 꺾여 내려간다(옆으로 감지 않는다).
#        한쪽 90° 갈고리(다리 200, 곧장 아래), 반대쪽 135° 갈고리(다리 265, 아래로 향하며 안쪽으로 45° 되돌아옴).
#        갈고리 호의 중심 = 띠철근 중심선 위의 점(직선이 띠철근 반지름 R 과 만나는 점), 호 반지름 = P5 반지름 + 띠철근 반지름 = 19.
#        P5 높이는 가장 가까운 띠철근 높이에 맞추고(직선 높이 = 띠철근 +19), 세로 P5 는 다음 띠철근 높이에 건다(교차 회피).
# 규칙 5 [P3-2 (형식 VII, H16 @300) — 교각도(20) 상세 VII, 교각도(18) 단면]: P3-2 한 세트 = 반원 2개를 위·아래 이음에서 **겹쳐** 만든 링이고
#        반원 끝마다 안쪽 반지름 방향 다리 B(재료표 200) 4개. 반원 하나 = 180° + J/R (J = 겹침 길이). 재료표 A(4.002)는 겹침을 뺀 180° 길이,
#        도면 상세 VII 의 j 는 값이 비어 있어 **H16 이음장**(KDS 24 14 21, Code/tools/anchor_len.py, 이음 비율 50%)을 J 로 쓴다(사용자 지시 2026-11-03).
#        이음 위치는 원이라 어디여도 같아 위·아래(±Y)에 둔다. 겹친 두 호는 H16 지름만큼 반지름을 달리한다. 세트 수 = @300 구간 위치 수(교각당 104).
#        세트 길이 = 2(A+J) + 4B (표 L 8.804 보다 2J 김 → 대장에 기록). fck 는 구조도(교각도 01) 구간 강도(위 3.0 m+H6 = 40, 그 아래 = 24), fy 는 도면 재료 표.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import anchor_len as _AL
DESIGN_METHOD = DR.read_design_method(SOURCES["단면"])  # 도면의 '설계 방법'(한계상태설계법/강도설계법)
ZONES = DR.read_concrete_zones(DR.find_dxf(BASE_DIR, "교각도(01)"))  # 구조도 정면도: 끊어치기 3.0 m·H6 fck 40 / H7 수중콘크리트 fck 24 / 맨 아래 수중불분리 2.5 m fck 24
FY_P32 = float(DR.read_materials(SOURCES["단면"])["fy"])  # 철근 fy 는 도면 일반 주기(재료 표)


def fck_at(z, pr):
    """높이 z 의 콘크리트 설계강도(MPa): 기둥 윗 (끊어치기 3.0 m + 구조도 H6) 구간 = H6 fck(=구체), 그 아래(H7 수중콘크리트, 맨 아래 수중불분리) = 24.
    경계 EL = CL - (끊어치기 + H6). 구조도 값만 쓴다(일반 주기의 35/27 은 이 구조물 구간 강도가 아님)."""
    edge = pr["el_cl"] - ZONES["top_joint"] - pr["table"]["H6"] * 1000.0
    return ZONES["fck_h6"] if z >= edge else ZONES["fck_h7"]


def p32_lap_j(z, pr):
    """P3-2 겹침 J(mm). RULES L6·L7: 설계 방법별 이음장(엑셀 조건), fck 는 구조도 구간 강도(fck_at)."""
    return _AL.lap_by_method(DESIGN_METHOD, 16, fck_at(z, pr), FY_P32)


P32_ARC1 = None  # 아래 P3-2 생성부에서 반지름별로 계산(각 = 180° + J/R)
P32_ARC2 = None
# 규칙 3 [저부철근 P4(형식 III, H19) — 교각도(19) '철근망 최하단 저부철근 상세도']: 철근망 맨 아래에 지름 방향으로 걸치는 직선 A 2,384,
#        양 끝은 위로 200 꺾여(주철근에 용접 4 mm) 주철근을 따라 올라간다. 기둥당 4개(0·45·90·135°, 모두 주철근 각도와 일치), 높이는 서로 19.5 비켜서 쌓는다.
# 규칙 4 [피복유지철근 P6(형식 V, S32)]: 철근망 맨 아래에 U자(바닥 B 74 + 양쪽 1/4 호 R 90, 폭 254) 다리 A 710 이 위로 올라가 주철근에 용접.
#        기둥당 8개, 45° 간격(주철근 각도와 일치), 가장 아래 점 = 철근망 아랫끝(P1 아랫끝). 표 L 1,776 = 2×710 + 74 + 2×141.
P4_BASE_UP = 200.0   # 가정: 다리 끝이 P2 아랫끝(P1 아랫끝 +400)에 닿도록 P4 바닥을 P1 아랫끝 +200 에서 시작
R_P6 = None  # P6 U자의 놓이는 반지름 = 바깥 링(P1, S32) 중심 반지름 R_P1 (아래에서 정함, 도면 단면 점) — 예전 값 1237 은 1236.5 의 반올림
HOOK_ANG_START = 90.0   # 형식 I: 한쪽 끝 90° 갈고리(다리 200)
HOOK_ANG_END = 135.0    # 반대쪽 끝 135° 갈고리(다리 265 = C165 + D100)


def wrap_end(off, ang_deg, tail, R, r_wrap, mirror):
    """P5 한쪽 끝(국소 좌표: 직선은 y=off, x 방향, 높이 +r_wrap(띠철근 바로 위)). 직선이 띠철근 중심선(반지름 R)과 만나는 점 위에서
    수직 평면(x-z)으로 띠철근을 넘어 바깥(+x)으로 ang_deg 만큼 감아 내려가고 tail 만큼 뻗는다. mirror=True 면 왼쪽 끝.
    반환: (x, y, dz) 목록, [0] = 직선 끝점(띠철근 바로 위)."""
    xh = math.sqrt(R * R - off * off)
    pts = []
    n = max(2, int(ang_deg / 10.0))
    for k in range(n + 1):
        phi = math.pi / 2 - math.radians(ang_deg) * k / n  # 위(90°)에서 시계 방향(바깥→아래)
        pts.append((xh + r_wrap * math.cos(phi), off, r_wrap * math.sin(phi)))
    (x0, _, z0), (x1, _, z1) = pts[-2], pts[-1]
    L = math.hypot(x1 - x0, z1 - z0)
    pts.append((x1 + (x1 - x0) / L * tail, off, z1 + (z1 - z0) / L * tail))
    if mirror:
        pts = [(-x, y, z) for x, y, z in pts]
    return pts


N_AX = _RING["n"]  # 링당 주철근 수(단면 점)
_ASSIGN = DR.read_ring_assignment(SOURCES["단면"])  # 도면 단면 풍선 지시선이 가리키는 링(P1=S32 -> 바깥, P2=S29 -> 안쪽)
R_P1 = _ASSIGN["r_P1"]  # S32 중심 반지름(단면 점)
R_P2 = _ASSIGN["r_P2"]  # S29
R_P6 = R_P1
_TIE_SP = DR.read_tie_spacing(SOURCES["단면"])  # 도면 정면도 주기 N5@1.800=H5 (타이 간격, 읽지 못하면 멈춤)
R_HOOP = TAB_DIM["P3"]["R"]  # P3 R (재료표)
GAP = 34.0  # 커플러 자리: 호 끝이 위·아래 중심에서 각각 34 떨어짐

ASSUME = {
    "철근망 윗끝": "EL CL + 1,500 (정면도 '1.500' 치수). 아랫끝 = 윗끝 - 주철근 길이(H5+H7)",
    "P2 주철근": "표에서 P1 보다 0.4 m 짧음 -> 윗끝 맞추고 아랫끝을 0.4 m 올림",
    "띠철근 위치": "구간 H1~H4 를 윗끝에서 H6 아래부터 이어 붙임(구간합 = H5+H7-H6 로 5개 교각 확인), 간격 = 구간길이/N, 마지막 +1 개는 아랫끝",
    "P3-2": "규칙 5: @300 구간 위치마다 1세트 = 겹친 반원 2개(각 180°+J/R) + 끝 다리 B 4개. J = H16 이음장(설계 방법별, fck 는 구조도 구간 강도: 위 40 / 아래 24, 도면 j 값 없음). 위·아래=±Y 가정",
    "P3-1": "@150 구간 중 일정 간격으로 P3 대신 P3-1(표 개수만큼)",
    "P5": "규칙 2: 도면 단면 # 자(오프셋 ±500) 직선, 양 끝은 띠철근 위에서 바깥으로 넘어 수직 평면에서 아래로 건다(호 반지름 19, 한쪽 90° 다리 200, 반대쪽 135° 다리 265). 높이는 가까운 띠철근에 맞추고 직선은 띠철근 +19, 세로 P5 는 다음 띠철근",
    "띠철근 커플러": "규칙 1: P3·P3-1 은 커플러·겹침 자리를 무시하고 닫힌 원(틈 없음)",
    "P4": "규칙 3: 저부철근 — 맨 아래 지름 방향 4개(0·45·90·135°), 양 끝 위로 200. 바닥 높이는 P1 아랫끝 +200(가정), 19.5 씩 쌓음",
    "P6": "규칙 4: 피복유지철근 U자(폭 254, 다리 710) 기둥당 8개 45° 간격. 용접(4 mm)은 모델링 안 함",
    "이음·겹침": "P3 겹침 65 mm 와 커플러·스페이서·저부철근은 모델 제외(커플러 보류)",
}


def main():
    pj = json.load(open(PIERS, encoding="utf-8"))
    out = []
    for pr in pj["piers"]:
        nm = pr["name"]
        if nm not in VAR:
            continue
        v = VAR[nm]
        zcl = pr["el_cl"]
        L1 = TABLE[nm]["P1"][1] * 1000.0
        L2 = TABLE[nm]["P2"][1] * 1000.0
        zb0 = pr["el_pb"] + _BOT          # 도면: 아랫끝 = 말뚝 끝(PB) + 250 (정면도 맨 아래 치수)
        top = zcl + _TOP                  # 사용자 결정 DD-08(2026-11-03): 도면 그림대로 코핑 하단(기둥 윗면)에서 1.500 위까지 배근
        Lm = top - zb0                    # 도면 위치로 정해지는 주철근 길이
        _s = (ZONES["top_joint"] + ZONES["plug"]) / 1000.0 + pr["table"]["H6"] + pr["table"]["H7"]
        if abs(_s - pr["table"]["H"]) > 0.002:
            CONFLICTS.append("%s: 구조도 구간합 3.0+H6+H7+2.5 = %.3f / H %.3f 가 다름" % (nm, _s, pr["table"]["H"]))
        d_tab = L1 - L2  # 재료표의 P1·P2 길이 차이
        if _AX["short_mark"] != "P2" or abs(_AX["delta"] - d_tab) > 1.0:
            CONFLICTS.append("%s: 정면도 짧은 주철근 %s %.0f / 재료표 P2 가 %.0f 짧음" % (nm, _AX["short_mark"], _AX["delta"], d_tab))
        L1m, L2m = Lm, Lm - _AX["delta"]  # 도면: 짧은 주철근(P2)은 %s 끝이 delta 만큼 짧다
        CONFLICTS.append("%s: 철근 길이 도면 위치(PB+%d ~ CL+%d) = %.0f / 재료표 L %.0f (+%.0f) -> 사용자 결정 DD-08: 도면 위치대로" % (nm, _BOT, _TOP, Lm, L1, Lm - L1))
        cols = []
        for side, (X, Y) in (("L", pr["left"]), ("R", pr["right"])):
            bars = []

            def add(mark, kind, dia, **kw):
                d = dict(id="%s-%s-%s-%d" % (nm, side, mark, len(bars)), mark=mark, kind=kind, dia=dia)
                mm = _M[nm][mark]  # 속성(샘플 표준 11종 중 재료표에서 오는 값): 직경 표기·형식·표 길이
                d.update(dia_label=mm["dia"], shape=mm["shape"], design_length=mm["L"], src=SRC_NOTE[mark])
                d.update(kw)
                bars.append(d)

            for k in range(N_AX):
                a = 2 * math.pi * k / N_AX
                add("P1", "line", DIA["P1"], p0=[X + R_P1 * math.cos(a), Y + R_P1 * math.sin(a), top],
                    p1=[X + R_P1 * math.cos(a), Y + R_P1 * math.sin(a), top - L1m])
                z2a = top - (_AX["delta"] if _AX["short_end"] == "top" else 0.0)
                z2b = zb0 + (_AX["delta"] if _AX["short_end"] == "bottom" else 0.0)
                add("P2", "line", DIA["P2"], p0=[X + R_P2 * math.cos(a), Y + R_P2 * math.sin(a), z2a],
                    p1=[X + R_P2 * math.cos(a), Y + R_P2 * math.sin(a), z2b])
            # 띠철근 위치
            zs = []
            z0 = top - v["H6"] * 1000.0  # 구간합 = 주철근 길이 - H6 (5개 교각 검증) -> 첫 띠철근은 윗끝에서 H6 아래
            for zl, n in zip(v["Z"], v["N"]):
                if n <= 0:
                    continue
                sp = zl * 1000.0 / n
                for i in range(n):
                    zs.append((z0 - i * sp, sp))
                z0 -= zl * 1000.0
            # 표 구간이 끝난 곳(= top - 표 L) 아래 ~ 철근망 아랫끝(zb0): 도면 위치로 늘어난 구간은 마지막 구간 간격으로 계속 배근한다(가정 AS-14, 의사결정 요청)
            last_sp = [s for _, s in zs if s][-1] if any(s for _, s in zs) else 150.0
            n_ext = 0
            while z0 > zb0 + last_sp * 0.5:  # 표 구간이 끝난 자리(다음 구간 첫 띠철근 자리 = z0)부터 같은 간격으로 이어 붙임(간격이 두 배로 벌어지지 않게)
                zs.append((z0, last_sp))
                z0 -= last_sp
                n_ext += 1
            EXT[nm] = n_ext
            zs.append((zb0, 0))
            n_p31 = TABLE[nm]["P3_1"] // 2
            idx150 = [i for i, (z, sp) in enumerate(zs) if 0 < sp < 200]
            pick = set()
            if idx150 and n_p31:
                step = max(1, len(idx150) // n_p31)
                for j in range(n_p31):
                    pick.add(idx150[min(j * step, len(idx150) - 1)])
            flip = 0
            n32 = 0
            for i, (z, sp) in enumerate(zs):
                if sp >= 200:
                    # 규칙 5: P3-2 한 세트 = 겹친 반원 2개(각 180°+J/R) + 끝 다리 B 4개
                    stag = 90.0 * (n32 % 2)  # 도면 주기: 원형 띠철근의 이음 부분이 엇갈리도록 배치 -> 세트마다 이음 위치를 90° 돌림
                    n32 += 1
                    for k, (c0, c1) in enumerate(((-90.0 + stag, 90.0 + stag), (90.0 + stag, 270.0 + stag))):
                        rr = _T1["P3-2"]["R"] + DIA["P3-2"] * k
                        jj = p32_lap_j(z, pr)
                        ext = math.degrees(jj / rr) / 2.0  # 양 끝에서 J/2 씩 더 뻗어 이음에서 J 만큼 겹침
                        angs = [math.radians(c0 - ext + (c1 - c0 + 2 * ext) * q / 24.0) for q in range(25)]
                        arc = [[X + rr * math.cos(t), Y + rr * math.sin(t), z] for t in angs]
                        leg0 = [X + (rr - P32_LEG) * math.cos(angs[0]), Y + (rr - P32_LEG) * math.sin(angs[0]), z]
                        leg1 = [X + (rr - P32_LEG) * math.cos(angs[-1]), Y + (rr - P32_LEG) * math.sin(angs[-1]), z]
                        add("P3-2", "poly", DIA["P3-2"], pts=[leg0] + arc + [leg1], rad=0.0, lap_j=jj)
                else:
                    # 규칙 1: 커플러·겹침 자리 무시, 닫힌 원 (P3-1 도 원 1개)
                    add("P3-1" if i in pick else "P3", "circle", DIA["P3"], c=[X, Y, z], r=R_HOOP)
            # P5(형식 I): 단면 # 자(오프셋 ±500) 의 직선이 양 끝에서 띠철근을 감는다(규칙 2).
            # 가로 P5 는 가장 가까운 띠철근 높이, 세로 P5 는 그 다음 띠철근 높이에 건다(교차 회피).
            n_tie = v["N5"]
            while top - v["H7"] * 1000.0 - _TIE_SP * n_tie > zb0 + 300.0:  # 늘어난 구간에도 1.8 m 간격으로 계속(AS-14)
                n_tie += 1
            for i in range(n_tie):
                zt = top - v["H7"] * 1000.0 - _TIE_SP * i  # 도면: 첫 타이는 윗끝에서 H7 아래, 이후 1.800 간격
                k0 = min(range(len(zs)), key=lambda q: abs(zs[q][0] - zt))
                k1 = k0 + 1 if k0 + 1 < len(zs) else k0 - 1
                for orient, kz in (("h", k0), ("v", k1)):
                    z = zs[kz][0]
                    for off in [q * sg for q in P5_OFFS for sg in (1.0, -1.0)]:
                        right = wrap_end(off, HOOK_ANG_END, P5_TAIL, R_HOOP, DIA["P5"], False)
                        left = wrap_end(off, HOOK_ANG_START, P5_LEG1, R_HOOP, DIA["P5"], True)
                        loc = list(reversed(left)) + right
                        if orient == "h":
                            pts = [[X + x, Y + y, z + dz] for x, y, dz in loc]
                        else:
                            pts = [[X + y, Y + x, z + dz] for x, y, dz in loc]
                        add("P5", "poly", DIA["P5"], pts=pts, rad=0.0)
            zb = zb0  # 철근망 아랫끝
            # P4(규칙 3)
            for k, ang in enumerate((0, 45, 90, 135)):
                a = math.radians(ang)
                z = zb + P4_BASE_UP + 19.5 * k
                p0 = [X - (P4_A / 2.0) * math.cos(a), Y - (P4_A / 2.0) * math.sin(a), z]
                p1 = [X + (P4_A / 2.0) * math.cos(a), Y + (P4_A / 2.0) * math.sin(a), z]
                add("P4", "poly", DIA["P4"], pts=[[p0[0], p0[1], z + P4_LEG], p0, p1, [p1[0], p1[1], z + P4_LEG]], rad=57.0)
            # P6(규칙 4)
            half = P6_WIDTH / 2.0
            rr = math.sqrt(R_P6 ** 2 - half ** 2)
            n_p6 = TABLE[nm]["P6"] // 2  # 표 개수(교각당) / 기둥 2 = 기둥당 개수
            for k in range(n_p6):
                th = math.radians((k + 0.5) * 360.0 / n_p6)  # 같은 CTC 로 등분, 반 간격 시작 -> 정면에서 U자 4개로 보이는 도면 상세와 같음
                ex, ey = math.cos(th), math.sin(th)
                tx, ty = -math.sin(th), math.cos(th)
                loc = [(-half, zb + P6_R + P6_A)]
                for q in range(0, 91, 15):  # 왼쪽 1/4 호: 중심 (-B/2, zb+R), 180° -> 270°
                    t = math.radians(180 + q)
                    loc.append((-P6_B / 2 + P6_R * math.cos(t), zb + P6_R + P6_R * math.sin(t)))
                for q in range(0, 91, 15):  # 오른쪽 1/4 호: 중심 (+B/2, zb+R), 270° -> 360°
                    t = math.radians(270 + q)
                    loc.append((P6_B / 2 + P6_R * math.cos(t), zb + P6_R + P6_R * math.sin(t)))
                loc.append((half, zb + P6_R + P6_A))
                pts = [[X + rr * ex + tt * tx, Y + rr * ey + tt * ty, zz] for tt, zz in loc]
                add("P6", "poly", DIA["P6"], pts=pts, rad=0.0)
            cols.append(dict(side=side, bars=bars))
        out.append(dict(name=nm, zcl=zcl, zpb=pr["el_pb"], zg=pr["el_ground"], top=top, zb=zb0, ext=EXT.get(nm, 0), cols=cols))
        cnt = {}
        for c in cols:
            for b in c["bars"]:
                cnt[b["mark"]] = cnt.get(b["mark"], 0) + 1
        print(nm, cnt, "표:", {k: (t if not isinstance(t, tuple) else t[0]) for k, t in TABLE[nm].items()})
    json.dump(dict(piers=out, assume=ASSUME), open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    for c in CONFLICTS:
        print("도면 불일치:", c)
    print("->", OUT)


if __name__ == "__main__":
    main()
