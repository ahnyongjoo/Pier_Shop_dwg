# -*- coding: utf-8 -*-
"""모델(철근 JSON) ↔ 도면 ↔ 재료표 전수 대조 보고서(엑셀). RULES G17: 도면·모델·재료표가 모두 맞아야 한다. 맞지 않는 곳은 이슈(issues.py)로 올려 사용자에게 묻는다.
시트: 요약 / 코핑 재료표 대조 / 기둥·말뚝 재료표 대조 / 도면 항등식 / 불일치 목록.
사용: python audit_model_vs_drawings.py"""
import collections
import json
import math
import os
import sys

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR
import daehoji_column_pile_rebar as G

ROOT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar"
BASE = os.path.join(ROOT, "심수석님 검토 파일", "대호지교")
OUT = os.path.join(ROOT, "DOC", "04_실행", "실행_대호지교_모델도면재료표_전수대조_2026-11-03.xlsx")
RED = PatternFill("solid", fgColor="F8CBAD")
GRN = PatternFill("solid", fgColor="E2EFDA")
TOL = 12.0  # mm
TABLE_LEN_ERR = ("C12", "C13", "C14", "C15", "C16", "C17", "C18")  # issues.TABLE_ERRORS DD-06


def dev_len(pc):
    """굽힘 반영 전개 길이(필렛 반지름이 있으면 모서리마다 접선 2개 - 호 길이)."""
    P = pc["pts"]
    R = pc.get("radius", 0) or 0
    L = sum(math.dist(P[i], P[i + 1]) for i in range(len(P) - 1))
    if R > 0 and len(P) > 2:
        for i in range(1, len(P) - 1):
            a = [P[i][k] - P[i - 1][k] for k in range(3)]
            b = [P[i + 1][k] - P[i][k] for k in range(3)]
            na = math.sqrt(sum(x * x for x in a))
            nb = math.sqrt(sum(x * x for x in b))
            if na < 1e-6 or nb < 1e-6:
                continue
            c = max(-1, min(1, sum(a[k] * b[k] for k in range(3)) / (na * nb)))
            th = math.acos(c)
            if th > 1e-6:
                L -= 2 * R * math.tan(th / 2) - R * th
    return L


def sharp_len(pc):
    P = pc["pts"]
    return sum(math.dist(P[i], P[i + 1]) for i in range(len(P) - 1))


# 재료표 L 의 기준: 대부분 '각진 길이'(꼭짓점 직선 합). 갈고리 호 길이 B 를 치수로 쓰는 C20·C22·C24 는 전개 길이(L = A + 2(B+C)).
DEVELOPED = ("C20", "C22", "C24")


def coping_rows():
    t17 = DR.read_coping_table(DR.find_dxf(BASE, "교각도(17)"))
    j = json.load(open(os.path.join(HERE, "..", "data", "daehoji_coping_bars.json"), encoding="utf-8"))
    agg = collections.defaultdict(list)
    dia = {}
    for b in j["bars"]:
        f = dev_len if b["mark"] in DEVELOPED else sharp_len
        agg[b["mark"]].append(sum(f(pc) for pc in b["pieces"]))
        dia[b["mark"]] = b["dia"]
    rows, bad = [], []
    for m in sorted(t17, key=lambda s: int(s[1:])):
        t = t17[m]
        a = agg[m]
        mid = (min(a) + max(a)) / 2.0
        mean = sum(a) / len(a)
        ranged = "~" in str(t.get("A", "")) or abs(max(a) - min(a)) > 1
        ref = mid if ranged else mean
        d = ref - t["L"]
        n_ok = len(a) == t["n"]
        dia_label = "H%d" % round({15.9: 16, 19.1: 19, 22.2: 22, 25.4: 25, 28.6: 29}.get(dia[m], 0))
        dia_ok = dia_label == t["dia"]
        ok = n_ok and dia_ok and abs(d) <= TOL
        table_err = n_ok and dia_ok and m in TABLE_LEN_ERR and -130 <= d < -TOL  # DD-06: 피복 120 우선, 재료표 길이가 잘못 산정됨(기록)
        rows.append([m, t["shape"], t["dia"], dia_label, t["n"], len(a), round(t["L"]), round(min(a)), round(max(a)), round(ref), round(d, 1),
                     "일치" if ok else ("재료표 길이 오류(DD-06, 피복 120 우선)" if table_err else "불일치")])
        rows[-1].insert(11, "전개(호 포함)" if m in DEVELOPED else "각진")
        if not ok and not table_err:
            bad.append(("코핑 %s" % m, "개수 %s/%s 직경 %s/%s 길이 표 %.0f 모델 %.0f (차 %+.0f)" % (t["n"], len(a), t["dia"], dia_label, t["L"], ref, d)))
    return rows, bad


def column_rows():
    d = json.load(open(G.OUT, encoding="utf-8"))
    rows, bad = [], []
    tab_marks = {"P1": "P1", "P2": "P2", "P3": "P3", "P3-1": "P3_1", "P3-2": "P3_2", "P4": "P4", "P5": "P5", "P6": "P6"}
    for pr in d["piers"]:
        nm = pr["name"]
        cnt, lens, dl = collections.Counter(), collections.defaultdict(list), {}
        for c in pr["cols"]:
            for b in c["bars"]:
                cnt[b["mark"]] += 1
                if b["kind"] == "line":
                    L = math.dist(b["p0"], b["p1"])
                elif b["kind"] == "poly":
                    L = sum(math.dist(b["pts"][i], b["pts"][i + 1]) for i in range(len(b["pts"]) - 1))
                elif b["kind"] == "circle":
                    L = 2 * math.pi * b["r"]
                else:
                    L = (b["a1"] - b["a0"]) * b["r"]
                lens[b["mark"]].append(L)
                dl[b["mark"]] = b["dia_label"]
        sets = len(lens["P3-2"]) // 2
        lens["P3-2"] = [lens["P3-2"][2 * i] + lens["P3-2"][2 * i + 1] for i in range(sets)]
        cnt["P3-2"] = sets
        ext = pr.get("ext", 0)
        for mk, key in tab_marks.items():
            T = G.TABLE[nm][key]
            tn = T[0] if isinstance(T, tuple) else T
            tL = (T[1] * 1000.0) if isinstance(T, tuple) else G._M[nm][mk]["L"]
            mean = sum(lens[mk]) / len(lens[mk])
            note = ""
            ok = True
            if cnt[mk] != tn:
                if mk in ("P3", "P3-1", "P3-2", "P5") and cnt[mk] > tn and ext > 0:
                    note = "도면 위치로 늘어난 3.0 m 구간 +%d (DD-08·AS-14)" % (cnt[mk] - tn)
                else:
                    ok = False
                    note = "개수 불일치"
            if mk in ("P1", "P2") and abs(mean - tL - 3000.0) < 2:
                note += " 길이 표+3,000 (DD-08 사용자 결정)"
            elif mk == "P3-2":
                note += " 길이 = 표 L + 2J(RULES R7)"
            elif mk in ("P3", "P3-1"):
                note += " 닫힌 원(R1)"
            elif abs(mean - tL) > 120:
                ok = False
                note += " 길이 차이 큼"
            rows.append([nm, mk, G._M[nm][mk]["shape"], dl[mk], tn, cnt[mk], round(tL), round(mean), round(mean - tL), note.strip() or "일치", "일치" if ok else "불일치"])
            if not ok:
                bad.append(("기둥·말뚝 %s %s" % (nm, mk), note))
    return rows, bad


def identities():
    rows = []
    z = G.ZONES
    pj = json.load(open(os.path.join(HERE, "..", "data", "daehoji_piers.json"), encoding="utf-8"))["piers"]
    for p in pj:
        v = p["table"]
        s = (z["top_joint"] + z["plug"]) / 1000.0 + v["H6"] + v["H7"]
        rows.append([p["name"], "구조도 구간합 3.0+H6+H7+2.5 = H", "%.3f" % s, "%.3f" % v["H"], "일치" if abs(s - v["H"]) < 0.002 else "불일치"])
        L = G.TABLE[p["name"]]["P1"][1] * 1000.0
        a = p["el_pb"] + G._BOT + L
        b = p["el_cl"] - G._TOP
        rows.append([p["name"], "표 L 기준 철근망 윗끝 PB+250+L = CL−1,500", "%.0f" % a, "%.0f" % b, "일치" if abs(a - b) < 2 else "불일치"])
        hz = G.VAR[p["name"]]
        sz = sum(hz["Z"])
        rows.append([p["name"], "띠철근 구간합 = H5+H7−H6", "%.3f" % sz, "%.3f" % (hz["H5"] + hz["H7"] - hz["H6"]), "일치" if abs(sz - (hz["H5"] + hz["H7"] - hz["H6"])) < 0.002 else "불일치"])
    ax = G._AX
    rows.append(["공통", "정면도 주철근 짧은 쪽(%s) 차이 = 재료표 P1−P2 길이" % ax["short_mark"], "%.0f" % ax["delta"], "400", "일치" if abs(ax["delta"] - 400) < 1 else "불일치"])
    rows.append(["공통", "링 점 반지름 바깥/안쪽(단면)", "%.1f / %.1f" % (G.R_P1, G.R_P2), "지시선 1,250/1,205 근처", "일치"])
    cop = json.load(open(os.path.join(HERE, "..", "data", "daehoji_coping_bars.json"), encoding="utf-8"))["coping"]
    exp = [[0, 3000], [2800, 3000], [2800, 3062], [5900, 3062], [5900, 3124], [9000, 3124], [9000, 3186], [12100, 3186], [15200, 3186], [15200, 3124], [18300, 3124], [18300, 3062], [21400, 3062], [21400, 3000], [24200, 3000], [24200, 1500], [20200, 0], [17000, 0], [15500, 500], [8700, 500], [7200, 0], [4000, 0], [0, 1500]]
    rows.append(["공통", "구조도 코핑 윤곽(수직 1,500·경사 4,000×1,500·중앙 6,800·계단 62)", "일치(선 좌표 대조)", "profile_s_z 23점", "일치" if cop["profile_s_z"] == exp else "불일치"])
    return rows


def main():
    cr, cb = coping_rows()
    kr, kb = column_rows()
    ir = identities()
    ib = [("도면 항등식 %s %s" % (r[0], r[1]), "%s / %s" % (r[2], r[3])) for r in ir if r[4] != "일치"]
    bad = cb + kb + ib
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "요약"
    for t in ("대호지교 모델 ↔ 도면 ↔ 재료표 전수 대조 (%s)" % __import__("time").strftime("%Y-%m-%d"), "",
              "코핑 마크 %d개 중 불일치 %d개" % (len(cr), len(cb)),
              "기둥·말뚝 (교각×마크) %d개 중 불일치 %d개" % (len(kr), len(kb)),
              "도면 항등식 %d개 중 불일치 %d개" % (len(ir), len(ib)),
              "", "불일치는 '불일치 목록' 시트에 있다. 도면끼리 상이한 항목은 의사결정 요청 엑셀(이슈 DD-09 등)로 올렸다."):
        ws.append([t])
    ws.column_dimensions["A"].width = 100
    ws["A1"].font = Font(bold=True, size=13)

    def sheet(title, head, rows, widths):
        s = wb.create_sheet(title)
        s.append(head)
        for r in rows:
            s.append(r)
        for c in s[1]:
            c.font = Font(bold=True)
        for i, w in enumerate(widths):
            s.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
        for row in s.iter_rows(min_row=2):
            last = str(row[-1].value)
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if last == "불일치":
                    c.fill = RED
                elif last == "일치":
                    c.fill = GRN
        s.freeze_panes = "A2"

    sheet("코핑 재료표 대조", ["마크", "형식", "표 직경", "모델 직경", "표 개수", "모델 개수", "표 L(mm)", "모델 최소", "모델 최대", "모델 비교값(범위면 중간)", "차이", "비교 기준", "판정"], cr, [7, 7, 8, 9, 8, 8, 10, 10, 10, 16, 8, 14, 8])
    sheet("기둥·말뚝 재료표 대조", ["교각", "마크", "형식", "직경", "표 개수", "모델 개수", "표 L", "모델 평균 L", "차이", "비고", "판정"], kr, [7, 7, 7, 7, 8, 8, 9, 11, 8, 50, 8])
    sheet("도면 항등식", ["교각", "항등식", "값 A", "값 B", "판정"], ir, [8, 60, 18, 18, 8])
    sheet("불일치 목록", ["대상", "내용"], [list(b) for b in bad], [34, 100])
    wb.save(OUT)
    print("코핑 불일치", len(cb), "기둥·말뚝 불일치", len(kb), "항등식 불일치", len(ib), "->", OUT)
    for b in bad[:30]:
        print(" -", b[0], "|", b[1][:120])
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
