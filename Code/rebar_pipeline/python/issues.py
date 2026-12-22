# -*- coding: utf-8 -*-
"""이슈 대장·의사결정 관문(gate). 철근 모델링 프로그램 표준(RULES G10):
  도면 전체 검토 -> 재료표·상세로 모델링(가정 금지) -> 도면 간 상이 · 도면-모델 상이 · 가정은 전부 엑셀로 정리하고 사용자에게 묻는다.
이슈 종류: 도면간(도면끼리 다름) / 도면모델(도면에 있는데 모델과 다름·미반영) / 가정(도면에 없어 정해야 하는 값) / 오류(점검 실패).
사용자 결정이 없는 이슈가 하나라도 있으면 model_pipeline.py 는 모델 생성 단계로 가지 않고 멈춘다.
결정 저장: data/decisions.json  { 이슈ID: {"결정": 문장, "일자": ..., "근거": ...} }  — 사용자가 엑셀 '결정' 칸에 적어도 되고(--import) 대화로 정해도 된다."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEC = os.path.join(HERE, "..", "data", "decisions.json")

# ---- 가정 레지스트리: 코드가 도면에 없는 값을 정해야 할 때마다 여기에 등록한다(등록 없이 가정 금지). ----
# (ID, 항목, 도면에 없는 이유, 현재 모델 처리, 선택지)
ASSUMPTIONS = [
    ("AS-03", "P3-2 이음 위치·엇갈림", "도면: 이음 부분이 엇갈리도록 배치 — 각도 없음", "±Y 에서 시작해 세트마다 90° 돌림", ["±Y 고정", "90° 엇갈림", "기타"]),
    ("AS-04", "P3-1(형식 VI) 해석", "원에 커플러 2곳, 표 개수 20", "원 1개로 봄(커플러 무시)", ["원 1개", "반원 2개 이음"]),
    ("AS-06", "P4 저부철근 바닥 높이", "상세도(S=NONE)에 높이 치수 없음", "P1 아랫끝 + 200, 19.5 씩 쌓음", ["+200", "아랫끝 바로 위", "기타"]),
    ("AS-07", "P6 피복유지철근 위치·배치", "표 개수 16/교각, 위치 치수 없음 — 사용자 지시: 개수만큼 같은 CTC 로 분배", "기둥당 8개를 등분(반 간격 시작, 정면 U 4개), 아랫점 = 아랫끝", ["같은 CTC 등분(현재)", "기타"]),
    ("AS-14", "도면 위치로 늘어난 3.0 m 구간의 띠철근·타이 간격", "재료표 구간·타이 곳 수는 표 L 만큼만 있음. 철근망이 도면 위치(PB+250 ~ CL+1.5 m)로 3.0 m 길어짐(DD-08 결정)", "표 구간이 끝난 곳 아래부터 마지막 구간 간격(@300)으로 띠철근, 타이는 1.8 m 간격으로 계속", ["마지막 구간 간격 연장", "표 개수대로(연장 구간 띠철근 없음)", "기타"]),
    ("AS-09", "P3-2 반원 각도와 다리 방향", "상세 VII 각도·다리 방향 치수 없음", "반원 -90~90°/90~270°, 다리는 안쪽 반지름 방향", ["현재값", "기타"]),
]

# 사용자가 이미 정한 것(출처 필수). 이슈 ID -> (결정, 근거)
SEED = {
    "AS-01": ("P1(S32)은 바깥 링, P2(S29)는 안쪽 링 — 도면 단면 A-A 풍선 지시선이 가리키는 링(P1 지시선 끝 r 1,250 → 바깥 1,236.5, P2 지시선 끝 r 1,205 → 안쪽 1,191.5)", "도면에서 읽음(drawing_reader.read_ring_assignment)"),
    "AS-02": ("P2(안쪽 링 S29) 주철근은 P1 보다 윗끝이 400 짧고 아랫끝은 같다 — 정면도 우측 상세의 주철근 선(윗 10,450 / 10,850, 아랫 같음, 반폭 ≈ 안쪽 링)", "도면에서 읽음(drawing_reader.read_axial_ends)"),
    "AS-08": ("콘크리트 설계강도(fck)는 구조도(교각도 01) 정면도 구간 값: 끊어치기 3.0 m + H6 구간 40, 그 아래 H7 수중콘크리트 24, 맨 아래 수중불분리 2.5 m 24 (5개 교각에서 3.0+H6+H7+2.5 = H 확인). 일반 주기의 35/27 은 쓰지 않음", "도면에서 읽음(drawing_reader.read_concrete_zones)"),
    "AS-05": ("P5 갈고리는 띠철근에 위→아래, 바깥으로 건다(수직 평면)", "사용자 지시 2026-11-03"),
    "AS-10": ("P5 한쪽 90°(다리 A 200) 반대쪽 135°(C+D 265) — 재료표 형식 I 치수 그대로", "재료표·상세(도면)"),
    "DM-커플러": ("커플러는 모델링하지 않는다(보류)", "사용자 방침(커플러 보류)"),
    "AS-11": ("기둥 주철근을 감는 띠철근은 커플러·겹침 자리를 무시하고 닫힌 원", "사용자 지시(커플러 보류, RULES R1)"),
    "AS-12": ("도면에 겹침 j 가 없으면 엑셀 이음장(한계상태, 이음 50%)을 쓴다", "사용자 지시 2026-11-03(RULES L6)"),
    "DD-08": ("철근망은 도면 그림대로 코핑 하단(기둥 윗면)에서 1,500 위까지 배근하고 띠철근도 배근, 첫 띠철근 위치는 도면 H6, 첫 타이는 H7", "사용자 지시 2026-11-03"),
    "AS-07": ("P6 는 표 개수만큼 같은 CTC 로 등분해 배치(정면에서 U 4개로 보이도록 반 간격 시작)", "사용자 지시 2026-11-03"),
    "AS-13": ("fck·fy 는 도면 재료 표에서 읽는다", "사용자 지시 2026-11-03(RULES L7)"),
}

# 도면 오류로 모델이 잘못 생성된 항목(사용자 지시 2026-11-03: 도면·재료표대로 두고 '도면 오류로 인한 모델 오류'로 기록, 다시 묻지 않는다). ID -> (모델 처리, 모델이 잘못된 점)
DRAWING_ERRORS = {
    "DD-01": ("재료표 P5 168개(21곳) 따름", "변화치수표 N5=22 표기가 재료표와 달라 P11 에 P5 한 층(8개)이 적게 생성됨"),
    "DD-02": ("변화치수표 구간·N(@150)을 따름", "정면도 주기 N1@300 표기가 표와 달라 주기 문구와 모델 간격이 다름"),
    "DD-03": ("구조 H 는 교각도(01) 값", "교각도(19) 철근표 H 와 3.000 차이 — 끊어치기로 해석"),
    "DD-04": ("P1~P3 코핑 철근 형상(도면 선) 사용", "P10~P12 재료표 길이가 P1~P3 표보다 +8~12 mm 이나 모델은 도면 선 기준이라 표와 ±12 차이"),
    "DD-05": ("재료표 112개(링당 56, 단면 @140) 따름", "정면도 풍선 @127 표기(링당 약 61개)와 모델이 다름 — 정면도 표기 오류로 봄"),
    "DD-07": ("도면 단면 점 위치 그대로", "기둥·말뚝 피복 값이 도면에 없어 확인 불가"),
    "DD-09": ("재료표 A(+45)·B(3,260) 따름", "C19~C24 철근 양끝 피복 97.5(<120): 재료표가 정면도 선·단면 점과 달라 피복 미달·선보다 긴 채로 생성됨"),
}

# 재료표 길이가 잘못 산정된 것 — 피복(중심 120)이 길이보다 우선(RULES G18 단서, 사용자 결정 2026-11-04). 모델은 피복에 맞추고 표와의 길이 차이를 기록한다.
TABLE_ERRORS = {
    "DD-06": ("모델을 스터럽 중심 피복 120에 맞춤(위·아래·바깥 옆)", "재료표 C12~C18 길이가 피복 120 기준보다 길게 산정되어 들어감 — 모델이 표보다 C12·C18 88, C13·C15·C17 105, C14·C16 115 mm 짧음"),
}

# 도면끼리 상이·모호 (사람이 확인한 것). (ID, 종류, 내용, 도면 근거, 현재 처리, 선택지)
KNOWN = [
    ("DD-01", "도면간", "P11 P5 곳 수: 변화치수표 N5=22 / 재료표 P5 168개(=21곳)", "교각도(19)·(21)", "재료표 따름(21곳)", ["재료표 21곳", "변화치수표 22곳"]),
    ("DD-02", "도면간", "교각도(18) 주기 N1@300=H1 / 표 H1÷N1 = 150 / 라벨 H19@150", "교각도(18)·(19)", "표 값(@150) 따름", ["표 150", "주기 300"]),
    ("DD-03", "도면간", "교각도(01) H 와 교각도(19) H 가 3.000 다름(끊어치기 3.0 m 로 해석)", "교각도(01)·(19)", "구조 H 는 01 번 사용", ["해석 맞음", "기타"]),
    ("DD-04", "도면간", "P10~P12 코핑 재료표 길이가 P1~P3 표보다 +8~12 mm (C12~C19, C21, C23)", "교각도(17) / 코핑 재료표", "P1~P3 길이로 모델", ["P1~P3 표", "P10~P12 표(17)"]),
    ("DD-05", "도면간", "정면도 풍선 S32/S29 @127 / 단면 @140 / 재료표 112개(링당 56)", "교각도(18)", "단면 @140(56개) 따름", ["@140", "@127"]),
    ("DD-06", "도면모델", "코핑 스터럽 C12~C18 윗변이 단차 구간에서 중심 피복 96.2 (도면 120)", "교각도(16)·(17)", "피복 120 맞춤(수정20)", ["피복 120 맞춤", "도면 선 유지"]),
    ("DD-08", "도면간", "철근망 윗끝: 재료표 길이로 계산하면 5개 교각 모두 아랫끝(PB+250)에서 L 만큼 올라가 기둥 윗면(CL)보다 1.500 m 아래에서 끝남(구조 H−3.0 = 철근표 H, L = H+1.25). 그러나 정면도 그림은 철근망 해칭이 기둥 윗면 위로 올라가 코핑 안까지 그려져 있음. 철근표 H 와 구조 H 의 3.000 차이는 기둥 끊어치기 3.0 m 와 같음", "교각도(18) 정면도·(19) 표·(01) 표", "표 숫자대로 모델(철근망 윗끝 = CL−1.5 m, 기둥 윗 1.5 m 와 코핑 안은 철근 없음)", ["표 숫자대로(CL−1.5 m)", "그림대로(코핑 안까지, 표 L 보다 3.0 m 김)", "기둥 주철근 별도 구간 있음(표에 없음)"]),
    ("DD-09", "도면간", "코핑 띠·갈고리 철근 C19~C24(H16): 재료표 길이가 정면도 선·단면 점과 안 맞는다. ① 재료표 A 가 정면도에 그려진 철근 선 길이보다 항상 45 mm 길다(철근 양끝 22.5 mm씩 더 나감, 예: C23 표 24.005 / 선 23.960) ② 띠(C19·C21·C23) 폭 B 가 재료표 3,260(→ 코핑 폭 3,500 양쪽 중심 피복 정확히 120)인데 단면 도면의 점 위치는 3,188(피복 156). 둘을 합치면 길이 차이 −234(= 2×45 + 2×72), 갈고리 C20·C22·C24 는 −33", "교각도(16) 정면도·단면 / 교각도(17) 재료표", "도면 선·단면 점 그대로(모델 길이가 재료표보다 짧음)", ["재료표 따름(A +45, B 3,260: 길이 일치, 양끝 피복 97.5)", "도면 선·단면 점 유지(현재)", "B 만 재료표(3,260), 길이 A 는 도면 선"]),
    ("DD-07", "도면", "기둥·말뚝 피복 값이 교각도(18~21)에 없음", "교각도(18~21)", "도면 단면 점 위치 그대로", ["도면 위치 유지", "값 지정"]),
]


def load_decisions():
    d = {}
    for k, (cur, wrong) in DRAWING_ERRORS.items():
        d[k] = {"결정": "[도면 오류로 인한 모델 오류] %s — %s" % (cur, wrong), "근거": "사용자 지시 2026-11-03(도면대로 진행, 기록)", "일자": "2026-11-03"}
    for k, (cur, wrong) in TABLE_ERRORS.items():
        d[k] = {"결정": "[재료표 길이 오류] %s — %s" % (cur, wrong), "근거": "사용자 지시 2026-11-04(피복 120 우선)", "일자": "2026-11-04"}
    if os.path.exists(DEC):
        d.update(json.load(open(DEC, encoding="utf-8")))
    for k, v in SEED.items():
        if v and k not in d:
            d[k] = {"결정": v[0], "근거": v[1], "일자": "2026-11-03"}
    return d


def save_decision(issue_id, text, basis="사용자", date="2026-11-03"):
    d = json.load(open(DEC, encoding="utf-8")) if os.path.exists(DEC) else {}
    d[issue_id] = {"결정": text, "근거": basis, "일자": date}
    json.dump(d, open(DEC, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def collect(conflicts=None, unreflected=None, check_warns=None):
    """모든 이슈를 한 목록으로. 항목: dict(id, kind, text, source, current, options). 같은 사유는 하나로 묶는다."""
    out = []
    for i, kind, text, src, cur, opts in KNOWN:
        out.append(dict(id=i, kind=kind, text=text, source=src, current=cur, options=opts))
    for i, t, why, cur, opts in ASSUMPTIONS:
        out.append(dict(id=i, kind="가정", text="%s — %s" % (t, why), source="도면에 없음", current=cur, options=opts))
    for i, (txt, basis) in sorted(SEED.items()):  # 사용자가 이미 정한 항목도 목록에 보인다(결정됨)
        out.append(dict(id=i, kind="가정(결정됨)", text=txt, source=basis, current=txt, options=["유지"]))
    known_txt = " ".join(k[2] for k in KNOWN)
    for k, t in enumerate(conflicts or []):
        if "N5" in t and "N5" in known_txt:
            continue  # DD-01 과 같은 건
        if "도면 위치" in t:
            continue  # DD-08 로 결정됨
        out.append(dict(id="DD-C%02d" % (k + 1), kind="도면간", text=t, source="생성기 교차 검증", current="재료표 따름", options=["재료표", "변화치수표"]))
    groups = {}
    for t, why in (unreflected or []):
        if "@127" in why:
            continue  # DD-05 와 같은 건
        groups.setdefault(why, []).append(t)
    for k, (why, items) in enumerate(sorted(groups.items())):
        out.append(dict(id="DM-%02d" % (k + 1), kind="도면모델", text="도면에 있으나 모델에 없음: " + ", ".join(items[:6]), source="drawing_inventory", current=why, options=["모델링", "보류", "제외"]))
    for k, t in enumerate(check_warns or []):
        out.append(dict(id="ER-%02d" % (k + 1), kind="오류", text=t, source="check_rules", current="경고", options=["수정", "허용"]))
    return out


def pending(issues, decisions):
    return [i for i in issues if i["id"] not in decisions]


def write_xlsx(issues, decisions, path):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "의사결정 요청"
    ws.append(["번호", "종류", "내용", "도면 근거", "현재 모델 처리", "선택지", "결정(여기에 적으세요)", "근거·일자"])
    for i in issues:
        dec = decisions.get(i["id"])
        ws.append([i["id"], i["kind"], i["text"], i["source"], i["current"], " / ".join(i["options"]),
                   dec["결정"] if dec else "", ("%s %s" % (dec["근거"], dec["일자"])) if dec else ""])
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDE6F2")
    for k, w in enumerate([9, 9, 70, 22, 36, 30, 40, 26]):
        ws.column_dimensions["ABCDEFGH"[k]].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        if not row[6].value:
            for c in row:
                c.fill = PatternFill("solid", fgColor="FFF2CC")
    ws.freeze_panes = "A2"
    we = wb.create_sheet("도면 오류로 잘못 생성된 모델")
    we.append(["번호", "도면 상이·오류 내용", "모델 처리(도면대로)", "모델이 잘못 생성된 점", "근거"])
    byid = {i["id"]: i for i in issues}
    for k, (cur, wrong) in DRAWING_ERRORS.items():
        we.append([k, byid[k]["text"] if k in byid else "", cur, wrong, "사용자 지시 2026-11-03: 도면(재료표)이 틀려서 모델이 잘못 생성돼도 도면대로 두고 기록, 다음 단계로 진행"])
    for k, (cur, wrong) in TABLE_ERRORS.items():
        we.append([k, byid[k]["text"] if k in byid else "", cur, "[재료표 길이 오류] " + wrong, "사용자 지시 2026-11-04: 피복이 가장 중요 — 모델을 피복 120 에 맞추고 재료표 길이가 잘못 산정된 것으로 기록"])
    for c in we[1]:
        c.font = Font(bold=True)
    for k, w in enumerate([8, 70, 34, 60, 40]):
        we.column_dimensions["ABCDE"[k]].width = w
    for row in we.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    add_image_sheet(wb, issues, decisions)
    wb.save(path)


IMG_MAP = os.path.join(HERE, "..", "data", "issue_images.json")


def add_image_sheet(wb, issues, decisions):
    """이슈마다 도면 이미지(빨간 상자)와 모델 이미지를 나란히 넣은 시트. make_issue_images.py 가 만든 data/issue_images.json 을 쓴다."""
    if not os.path.exists(IMG_MAP):
        return
    from openpyxl.drawing.image import Image as XImg
    from openpyxl.styles import Alignment, Font
    m = json.load(open(IMG_MAP, encoding="utf-8"))
    ws = wb.create_sheet("이슈별 도면·모델 이미지")
    ws.append(["번호", "내용 · 현재 모델 처리 · 선택지", "도면(빨간 상자 = 해당 위치)", "모델", "결정"])
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.column_dimensions["A"].width = 9
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 95
    ws.column_dimensions["D"].width = 60
    ws.column_dimensions["E"].width = 26
    by = {i["id"]: i for i in issues}
    row = 2
    for iid in sorted(m, key=lambda k: (k[:2], k)):
        if iid not in by:
            continue
        it = by[iid]
        dd = decisions.get(iid)
        ws.cell(row, 1, iid).font = Font(bold=True)
        ws.cell(row, 2, "%s\n\n현재: %s\n선택지: %s" % (it["text"], it["current"], " / ".join(it["options"]))).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row, 5, dd["결정"] if dd else "").alignment = Alignment(wrap_text=True, vertical="top")
        hmax = 0
        for col, key, wmax in (("C", "도면", 640), ("D", "모델", 380)):
            y = row
            tot = 0
            for pth in m[iid][key]:
                if not os.path.exists(pth):
                    continue
                im = XImg(pth)
                sc = min(1.0, wmax / im.width)
                im.width, im.height = int(im.width * sc), int(im.height * sc)
                im.anchor = "%s%d" % (col, row)
                # 같은 칸에 여러 장이면 세로로 쌓기 위해 행 높이만 합산하고 오프셋은 openpyxl 마커로
                from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
                from openpyxl.drawing.xdr import XDRPositiveSize2D
                from openpyxl.utils.units import pixels_to_EMU
                mk = AnchorMarker(col=ord(col) - 65, colOff=0, row=row - 1, rowOff=pixels_to_EMU(tot))
                im.anchor = OneCellAnchor(_from=mk, ext=XDRPositiveSize2D(pixels_to_EMU(im.width), pixels_to_EMU(im.height)))
                ws.add_image(im)
                tot += im.height + 8
            hmax = max(hmax, tot)
        ws.row_dimensions[row].height = max(120, hmax * 0.75)
        row += 1
    ws.freeze_panes = "A2"


def import_xlsx(path):
    """엑셀 '결정' 칸에 적힌 것을 decisions.json 에 반영."""
    import openpyxl
    ws = openpyxl.load_workbook(path)["의사결정 요청"]
    n = 0
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] and r[6] and str(r[6]).strip():
            save_decision(r[0], str(r[6]).strip(), "엑셀 입력(사용자)")
            n += 1
    return n


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--import":
        print("반영 %d건" % import_xlsx(sys.argv[2]))
