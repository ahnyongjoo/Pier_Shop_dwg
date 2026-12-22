# -*- coding: utf-8 -*-
# 한계상태 철근 정착장·이음장 (KDS 24 14 21 4.5.4·4.5.5.3). worktrees\Pier_v1-rebar\src\rebar-model\lap.ts 와 같은 식. 단위 mm·MPa.
# fck·fy·dia 는 호출할 때 넘긴다(피어 디자이너 선택값과 연동). 순수 파이썬이라 Rhino IronPython 에서도 import 된다.
import math


# KS D 3504 공칭지름(엑셀 한계상태 철근 정착장 및 이음장.xlsx 13행과 같음). 키는 호칭(D35 의 35), 계산에는 이 값을 쓴다.
ACTUAL_DIA = {10: 9.53, 13: 12.7, 16: 15.9, 19: 19.1, 22: 22.2, 25: 25.4, 29: 28.6, 32: 31.8, 35: 34.9, 38: 38.1, 41: 41.3, 51: 50.8}


def actual_dia(nominal, exact=False):
    """exact=False(기본): 호칭 지름 그대로(35). 사용자 결정 2026-10-30, 여유를 둔다. exact=True: KS 공칭지름(34.9), 엑셀과 같음."""
    return ACTUAL_DIA.get(int(nominal), nominal) if exact else nominal


def _up10(x):
    return math.ceil(x / 10.0 - 1e-9) * 10


def fctk(fck):
    return 0.21 * (fck + 4) ** (2.0 / 3.0) if fck <= 40 else 2.12 * math.log(1 + (fck + 4) / 10.0)


def bond_strength(fck, dia, top=False):
    eta1 = 0.7 if top else 1.0
    eta2 = 1.0 if dia <= 32 else (132 - dia) / 100.0
    return 0.65 * 2.25 * eta1 * eta2 * fctk(fck)


def basic_anchorage(dia, fck, fy, top=False):
    return (dia / 4.0) * 0.9 * fy / bond_strength(fck, dia, top)


def alpha2(dia, cover, spacing):
    cd = min(cover, (spacing - dia) / 2.0)
    return min(1.0, max(0.7, 1 - 0.15 * (cd - dia) / dia))


def anchorage_length(dia, fck, fy, cover=None, spacing=None, top=False, exact=False):
    """정착길이 l_bd (10 mm 올림). dia 는 호칭(35 등)을 그대로 쓴다(exact=True 면 공칭지름 34.9). cover·spacing 이 없으면 α2=1(안전측)."""
    dia = actual_dia(dia, exact)
    lb = basic_anchorage(dia, fck, fy, top)
    a2 = 1.0 if cover is None or spacing is None else alpha2(dia, cover, spacing)
    return _up10(max(a2 * lb, max(0.3 * lb, 15 * dia, 100)))


# 이음 비율 -> α6 (KDS 24 14 21 표 4.5-5, 중간값 보간). worktrees/.../lap.ts alpha6 와 같음.
ALPHA6 = [(0.25, 1.0), (0.33, 1.15), (0.5, 1.4), (1.0, 1.5)]
# 프로젝트 이음장 정책(사용자 지시): **한계상태설계법 = 같은 단면 이음 비율 50%(α6 1.4)**, **강도설계법 = B급 이음(1.3·l_d)**. 겹침 길이는 lap_by_method() 하나로 구한다.
LAP_RATIO_DEFAULT = 0.5


def alpha6(ratio):
    if ratio <= ALPHA6[0][0]:
        return ALPHA6[0][1]
    for (r0, a0), (r1, a1) in zip(ALPHA6, ALPHA6[1:]):
        if ratio <= r1:
            return a0 + (a1 - a0) * (ratio - r0) / (r1 - r0)
    return ALPHA6[-1][1]


# 프로젝트 이음장 표준 = 엑셀 '한계상태 철근 정착장 및 이음장.xlsx'(Pier_T_rebar 루트) 의 계산 조건: 피복 100, 철근 간격 150, 철근지름은 KS 공칭(15.9 등),
# 인장 직선·부착조건 '일반(양호)'. 도면에 겹침 길이(j, J 칸)가 없으면 이 조건의 l0 를 쓴다(RULES L6). fck·fy 만 도면 값으로 바꾼다.
EXCEL_COVER, EXCEL_SPACING = 100.0, 150.0
EXCEL_XLSX = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\한계상태 철근 정착장 및 이음장.xlsx"


def lap_length_excel(dia, fck, fy, ratio=LAP_RATIO_DEFAULT, top=False):
    """엑셀과 같은 조건(피복 100·간격 150·KS 공칭지름·인장 직선)의 겹침이음 길이 l0 (mm, 10 mm 올림). dia 는 호칭(16 등)."""
    return lap_length(dia, fck, fy, ratio, cover=EXCEL_COVER, spacing=EXCEL_SPACING, top=top, exact=True)


def verify_against_excel(xlsx=EXCEL_XLSX):
    """엑셀(Calculation 시트)의 이음장 표(인장 50%·100% 이음, 일반·상부)를 이 모듈이 그대로 재현하는지 확인. 반환 (일치 수, 불일치 목록)."""
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, data_only=True)["Calculation"]
    fck, fy = float(ws["G5"].value), float(ws["G6"].value)
    rows = {41: (0.5, False), 42: (0.5, True), 43: (1.0, False), 44: (1.0, True)}
    ok, bad = 0, []
    for col in "EFGHIJKLMNOP":
        nom = int(str(ws[col + "12"].value).replace("D", ""))
        for r, (ratio, top) in rows.items():
            v = ws["%s%d" % (col, r)].value
            if v is None:
                continue
            mine = lap_length_excel(nom, fck, fy, ratio, top)
            if abs(mine - v) < 1e-6:
                ok += 1
            else:
                bad.append("D%d %s%s: 엑셀 %s / 코드 %s" % (nom, int(ratio * 100), "상부" if top else "일반", v, mine))
    return ok, bad


def lap_length(dia, fck, fy, ratio=LAP_RATIO_DEFAULT, cover=None, spacing=None, top=False, exact=False):
    """겹침이음 길이 l_0 = α6·α2·l_b ≥ max(0.3·α6·l_b, 15d, 200), 10 mm 올림. lap.ts lapLength 와 같은 식. 이음 비율 기본 50%."""
    dia = actual_dia(dia, exact)
    a6 = alpha6(ratio)
    lb = basic_anchorage(dia, fck, fy, top)
    a2 = 1.0 if cover is None or spacing is None else alpha2(dia, cover, spacing)
    return _up10(max(a6 * a2 * lb, max(0.3 * a6 * lb, 15 * dia, 200)))


def development_length_strength(dia, fck, fy, exact=False):
    """강도설계법 인장 철근 정착길이 l_d = 0.6·d·fy/√fck (기존 common.ts developmentLength 와 같은 식), 10 mm 올림."""
    dia = actual_dia(dia, exact)
    return _up10(0.6 * dia * fy / math.sqrt(fck))


def lap_length_strength_B(dia, fck, fy, exact=False):
    """강도설계법 B급 이음 = 1.3·l_d ≥ 300 mm, 10 mm 올림."""
    return _up10(max(1.3 * development_length_strength(dia, fck, fy, exact), 300))


def lap_by_method(method, dia, fck, fy, **kw):
    """설계 방법별 겹침 길이. method: '한계상태'(이음 비율 50%, α6 1.4) | '강도설계'(B급 이음 1.3·l_d). 도면의 '설계 방법' 글자로 고른다."""
    if "한계상태" in method:
        return lap_length_excel(dia, fck, fy, **kw)  # 엑셀 조건(피복 100·간격 150, 50% 이음)
    if "강도" in method:
        return lap_length_strength_B(dia, fck, fy)
    raise ValueError("알 수 없는 설계 방법: %s" % method)


if __name__ == "__main__":
    for fck, fy in ((35, 400), (35, 500), (40, 500)):
        print(fck, fy, anchorage_length(35, fck, fy), anchorage_length(35, fck, fy, exact=True))
