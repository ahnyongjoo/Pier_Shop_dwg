# -*- coding: utf-8 -*-
"""철근 형상 I~VIII 공통 모듈(RULES G20). 코핑 철근 재료표의 '형식 + 치수(A·B·C·D·X1·X2·R)'만으로 길이와 중심선 모양을 만든다.
좌표·개수를 코드에 박지 않고, 어느 코핑 도면이 와도 재료표 행 하나로 철근 한 개의 형상을 만들기 위한 기반이다(배치 위치는 정면도·단면에서 읽는다).
출처: 철근재료표 및 상세 범례(형식 I~VIII, 치수 문자 a·b·c·d·X1·X2·R), 예전 작업 폴더(클로드로 모델그리기\\대호지교 P1)의 형상 노트(C8·C10 VII a630/b4167/c3159/d2331 X1 159°/X2 162°, C12~C18 박스 = 바닥 ⊔ + 뚜껑 ⊓, 겹침 C=510).
국부 좌표: u = 철근 길이 방향, v = 옆(위 +). 단위 mm. 범위 표기(A '1.301~1.056')는 중간값으로 길이를 비교한다.
굽힘 최소 내면반지름: 공통사항 표(data/bend_radius_kds.json, KDS 24 14 21 표 4.5-1) — D16 이하 내면지름 2db, D19 이상 3.5db. 모든 모델링 코드가 이 표 하나를 읽는다(RULES G39).
사용: python rebar_shapes.py   (두 코핑 재료표 전 행의 L 을 공식으로 검증, 어긋나면 종료코드 1)"""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import json
_KDS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "bend_radius_kds.json"), encoding="utf-8"))["by_designation"]
DIA = {"H13": 12.7, "H16": 15.9, "H19": 19.1, "H22": 22.2, "H25": 25.4, "H29": 28.6, "H32": 31.8, "H35": 34.9}  # KS D 3504 공칭직경


def bend_radius(dia, stirrup=False):
    """구부림 최소 내면반지름 — 공통사항 표(data/bend_radius_kds.json, KDS 24 14 21 표 4.5-1: D16 이하 내면지름 2db, D19 이상 3.5db)에서 직경별로 읽는다(RULES G39).
    예전 식(D10~D25 3db 등)은 공통사항 표와 달라 폐기. 표에 없는 직경만 5db 로 안전측 반환."""
    r = _KDS.get(str(int(round(dia))))
    if r:
        return r["min_inner_dia"] / 2.0
    return 5.0 * dia / 2.0


def num(v):
    """재료표 칸 -> mm. '9.930'(m) -> 9930, '510' -> 510, '1.301~1.056' -> 중간값, '159°' -> 159."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("°", "")
    if "~" in s:
        a, b = s.split("~")
        return (num(a) + num(b)) / 2.0
    x = float(s)
    return x * 1000.0 if (("." in s) and x < 100) else x


def sharp_length(shape, d):
    """형식별 각진(굽힘 반지름 무시) 길이. d = {'A':..,'B':..,...} (mm). VIII 는 호 치수 B 를 그대로 더한 전개 길이."""
    A, B, C, D = (num(d.get(k)) for k in ("A", "B", "C", "D"))
    if shape == "I":
        return A
    if shape == "II":
        return A + B                      # 직선 + 끝 갈고리 다리
    if shape == "III":
        return A + 2.0 * B                # 직선 + 양끝 다리(같은 방향)
    if shape == "IV":
        return A + B + C                  # 직선 + 양끝 다리(길이 다름)
    if shape == "V":
        return 2.0 * A + 2.0 * B + 2.0 * C  # 박스: 바닥 ⊔(폭 A, 다리 B) + 뚜껑 ⊓(폭 A, 다리 C)
    if shape == "VI":
        return 2.0 * A + 2.0 * B          # 닫힌 직사각 고리
    if shape == "VII":
        return A + B + C + D              # 꺾임 4구간(a 수직·b 경사·c 수평·d 경사)
    if shape == "VIII":
        return A + 2.0 * (B + C)          # 직선 + 양끝 135° 갈고리(호 B + 꼬리 C), 전개 길이
    raise ValueError("알 수 없는 형식 %s" % shape)


def local_polyline(shape, d, leg_dir=-1.0):
    """국부 (u, v) 중심선 점 목록(각진). V 는 (바닥, 뚜껑) 두 조각, 나머지는 한 조각. leg_dir: 다리 방향(-1 아래, +1 위)."""
    A, B, C, D = (num(d.get(k)) for k in ("A", "B", "C", "D"))
    if shape == "I":
        return [[(0.0, 0.0), (A, 0.0)]]
    if shape == "II":
        return [[(0.0, 0.0), (A, 0.0), (A, leg_dir * B)]]
    if shape == "III":
        return [[(0.0, leg_dir * B), (0.0, 0.0), (A, 0.0), (A, leg_dir * B)]]
    if shape == "IV":
        return [[(0.0, leg_dir * B), (0.0, 0.0), (A, 0.0), (A, leg_dir * C)]]
    if shape == "V":
        return [[(0.0, B), (0.0, 0.0), (A, 0.0), (A, B)],            # 바닥 ⊔: 다리가 박스 전체 높이(위로)
                [(0.0, B - C), (0.0, B), (A, B), (A, B - C)]]         # 뚜껑 ⊓: 다리 C(아래로), 겹침 C
    if shape == "VI":
        return [[(0.0, 0.0), (A, 0.0), (A, B), (0.0, B), (0.0, 0.0)]]
    if shape == "VII":
        # 주의: 표의 X1·X2 는 정수 각도로 반올림돼 있어 경사 끝점이 도면 점과 최대 약 30 mm 다르다(길이 a+b+c+d 는 정확). 도면 점이 있으면 점을 쓴다.
        x1 = math.radians(180.0 - num(d["X1(º)"]))   # 경사각 = 180° − 안쪽각
        x2 = math.radians(180.0 - num(d["X2(º)"]))
        p0 = (0.0, 0.0)
        p1 = (0.0, -A)
        p2 = (B * math.cos(x1), -A - B * math.sin(x1))
        p3 = (p2[0] + C, p2[1])
        p4 = (p3[0] + D * math.cos(x2), p3[1] + D * math.sin(x2))
        return [[p0, p1, p2, p3, p4]]
    if shape == "VIII":
        return [[(0.0, 0.0), (A, 0.0)]]   # 갈고리는 배치 쪽(방향·반지름)에서 붙인다
    raise ValueError(shape)


def check_tables():
    """두 코핑 재료표(P1~P3 표 / 교각도 17) 전 행의 L 과 공식 길이를 비교한다."""
    import json
    import drawing_reader as DR
    import verify_tables as V
    bad = 0
    t13 = json.load(open(os.path.join(HERE, "..", "data", "daehoji_material_table.json"), encoding="utf-8"))["rows"]
    def dims13(r):
        d = {k: (v[0] + v[1]) / 2.0 for k, v in r["dims"].items()}
        d["X1(º)"], d["X2(º)"] = r.get("x1"), r.get("x2")
        return d
    rows = [("P1~P3 표", r["mark"], r["shape"], dims13(r), float(r["L"])) for r in t13]
    t17 = DR.read_coping_table(DR.find_dxf(V.BASE, "교각도(17)"))
    rows += [("교각도 17", m, r["shape"], {k: r.get(k) for k in ("A", "B", "C", "D", "X1(º)", "X2(º)")}, float(r["L"])) for m, r in t17.items()]
    for src, m, sh, d, L in rows:
        if not any(d.values()):
            print("  (치수 칸이 없어 건너뜀)", src, m)
            continue
        c = sharp_length(sh, d)
        tol = 4.0 if sh == "VIII" else 2.5   # 표 반올림(m 3자리)·VIII 호 치수 반올림
        ok = abs(c - L) <= tol
        if not ok:
            bad += 1
            print("  불일치 %s %s %s: 표 %.0f 공식 %.1f (차 %+.1f)" % (src, m, sh, L, c, c - L))
    print("형상 공식 검증: 행 %d개, 불일치 %d개" % (len(rows), bad))
    return bad


if __name__ == "__main__":
    sys.exit(1 if check_tables() else 0)
