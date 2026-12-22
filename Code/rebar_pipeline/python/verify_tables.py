# -*- coding: utf-8 -*-
"""재료표 검산(RULES G13): 도면에서 읽은 철근재료표(마크·직경·개수·길이)로 총중량을 계산해 도면의 '총 계' 값과 맞는지 확인한다.
〃(같음) 표기 해석 오류(C1·C4·C5 가 H25 로 읽힌 사례)를 총중량 불일치로 잡아낸다. 불일치면 종료코드 1."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR

# 검산할 도면 세트(dxf) 폴더: 환경 변수 REBAR_VERIFY_DIR(대호지교 교각도(17)·(19)~(21) 형식). 비어 있으면 검산을 건너뛴다.
BASE = os.environ.get("REBAR_VERIFY_DIR", "")
UNIT = {"D13": 0.995, "D16": 1.56, "D19": 2.25, "D22": 3.04, "D25": 3.98, "D29": 5.04, "D32": 6.23, "D35": 7.51}  # KS D 3504 단위중량(kg/m, 도면 표와 같음)


def unit(label):
    return UNIT["D" + re.sub(r"\D", "", label)]


def drawing_total(dxf, y_pat=r"^총\s*계$"):
    """'총 계' 줄(겹이음 할증 전)의 총중량(TON) 값을 읽는다."""
    _, it = DR._mtexts(dxf)
    rows = [(x, y) for x, y, t in it if re.fullmatch(y_pat, t.strip()) or t.replace(" ", "") == "총계"]
    if not rows:
        raise RuntimeError("총 계 줄 없음")
    x0, y0 = rows[0]
    vals = sorted((x, float(t)) for x, y, t in it if abs(y - y0) < 40 and re.fullmatch(r"\d+\.\d+", t))
    return vals  # 총길이·총중량·할증 후 총중량 순


def main():
    if not BASE or not os.path.isdir(BASE):
        print("재료표 검산 건너뜀: REBAR_VERIFY_DIR(도면 dxf 폴더)가 없음")
        return 0
    fails = []
    f17 = DR.find_dxf(BASE, "교각도(17)")
    cop = DR.read_coping_table(f17)
    kg = sum(r["n"] * r["L"] / 1000.0 * unit(r["dia"]) for r in cop.values())
    vals = drawing_total(f17)
    ton = [v for x, v in vals][1] if len(vals) > 1 else None
    print("코핑 재료표(17): 계산 총중량 %.1f kg / 도면 총 계 %.3f ton" % (kg, ton or -1))
    if ton is None or abs(kg - ton * 1000.0) > 5.0:
        fails.append("코핑 재료표 총중량 불일치")
    # 기둥·말뚝 재료표(19~21): 표마다 '총 계' 줄이 블록별로 둘 — 두 블록 총중량(TON) 합이 계산값과 같아야 한다
    fl = [DR.find_dxf(BASE, k) for k in ("교각도(19)", "교각도(20)", "교각도(21)")]
    tabs = DR.read_material_tables(fl)
    for f in fl:
        _, it = DR._mtexts(f)
        T = [(x, y, re.search(r"\((P\d+)\)", t).group(1)) for x, y, t in it if t.startswith("철근재료표(")]
        Lb = [(x, y) for x, y, t in it if t.replace(" ", "") == "총계"]
        for tx, ty, p in T:
            below = [y for x, y, _ in T if abs(x - tx) < 300 and y < ty]
            ylo = max(below) if below else -1e9
            labs = [l for l in Lb if ylo < l[1] < ty and abs(l[0] - tx) < 4000]
            tot = 0.0
            for lx, ly in labs:
                v = sorted((x, float(t)) for x, y, t in it if abs(y - ly) < 40 and lx < x < lx + 13000 and re.fullmatch(r"\d+\.\d+", t))
                tot += v[1][1]  # 길이(m) 다음 칸 = 총중량(TON)
            calc = sum(q["n"] * q["L"] / 1000.0 * unit(q["dia"]) for q in tabs[p].values()) / 1000.0
            ok = len(labs) == 2 and abs(calc - tot) < 0.02
            print("기둥·말뚝 재료표 %s: 계산 %.3f / 도면 총 계 합 %.3f ton %s" % (p, calc, tot, "OK" if ok else "불일치"))
            if not ok:
                fails.append("%s 재료표 총중량 불일치" % p)
    print("재료표 검산 %s" % ("실패: " + "; ".join(fails) if fails else "통과"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
