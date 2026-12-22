# -*- coding: utf-8 -*-
"""검토 엑셀 일반 생성기(교량·마크 값을 코드에 쓰지 않는다): 점검 json·길이 대조·도면 읽기 결과에서 항목을 자동으로 모은다.
 · draw_model_xlsx : 도면-모델 점검(요약·마크별 대조·결정 필요(이미지·사유·결정 칸)·규칙으로 만든 부분)
 · draw_draw_xlsx  : 도면-도면 확인 요청(시트 내부 직경 불일치·도면 읽기 이슈·표 본수×길이 불일치·시트 간 차이(정보)·마크 누락)
사용자 결정 칸은 드롭다운(OK / 도면 우선 / 만들지 않음 / 수정 지시)과 메모 칸. 업로드하면 decision_apply 가 읽는다."""
import collections
import json
import os
import re
import sys

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XI
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "python"))
import overlay_image as OV  # noqa: E402

THIN = Side(style="thin", color="9ec5a6")
BD = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
HF = PatternFill("solid", fgColor="a8dcb5")
OPTIONS = ["OK(현재 유지)", "도면 우선(표 값 사용)", "도면 우선(그림 값 사용)", "만들지 않음(제외)", "수정 지시(메모에 적음)"]
PROBLEM = ("길이 다름", "본수 다름", "모델에 없음")


def _head(ws, row, cols):
    for i, h in enumerate(cols, 1):
        c = ws.cell(row, i, h)
        c.font = Font(bold=True)
        c.fill = HF
        c.border = BD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _img(ws, row, col0, path, maxw=380):
    if not path or not os.path.exists(path):
        return 0
    im = Image.open(path)
    w0, h0 = im.size
    sc = min(1.0, float(maxw) / w0)
    im = im.resize((int(w0 * sc), int(h0 * sc)))
    tmp = path.replace(".png", "_s.png")
    im.save(tmp)
    xi = XI(tmp)
    xi.anchor = OneCellAnchor(_from=AnchorMarker(col=col0, row=row - 1, colOff=0, rowOff=0), ext=XDRPositiveSize2D(pixels_to_EMU(im.size[0]), pixels_to_EMU(im.size[1])))
    ws.add_image(xi)
    return im.size[1]


def _load(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def _checks(pier_dir):
    out = {}
    for f in ("기초철근_점검.json", "기둥철근_점검.json", "기둥띠철근_점검.json", "코핑철근_점검.json"):
        c = _load(os.path.join(pier_dir, f))
        if c:
            out[f] = c
    return out


def _decision_sheet(ws, items, header_row, widths, img_col, status_cols):
    """items: [(번호, 항목, a, b, c, 이미지 경로)] — 사용자 결정 드롭다운·메모 칸 포함"""
    dv = DataValidation(type="list", formula1='"' + ",".join(OPTIONS) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    r = header_row + 1
    for it in items:
        for j, v in enumerate(it[:5], 1):
            c = ws.cell(r, j, v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = BD
        for j in (img_col + 1, img_col + 2):
            ws.cell(r, j).border = BD
        if len(it) > 6 and it[6]:                                   # 항목마다 고유 선택지(예: 커플러 배치)
            dv2 = DataValidation(type="list", formula1='"' + ",".join(it[6]) + '"', allow_blank=True)
            ws.add_data_validation(dv2)
            dv2.add(ws.cell(r, img_col + 1))
        else:
            dv.add(ws.cell(r, img_col + 1))
        ph = _img(ws, r, img_col - 1, it[5]) if it[5] else 0
        longest = max(len(str(v or "")) / max(widths[j] * 0.9, 8) for j, v in enumerate(it[:5])) * 15 + 20
        ws.row_dimensions[r].height = min(409, max(70, ph * 0.75 + 8, longest))
        r += 1
    return r


# ------------------------------------------------------------------ 도면-모델
def draw_model_xlsx(project, piers, out, cache_dir, notes=None, max_images=24):
    """piers: [dict(name, i, la=길이대조 list, dir=교각 폴더, sheet=시트 dxf)]. notes: {마크: {type, reason}} (선택)"""
    notes = notes or {}
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "요약"
    ws0["A1"] = "도면-모델 점검 — %s (자동 생성)" % project
    ws0["A1"].font = Font(bold=True, size=14)
    ws0["A2"] = "원칙: 도면이 최우선, 도면에 없는 것은 정해진 규칙. 모델이 도면과 달라 제가 맞추지 못한 것은 '결정 필요' 시트에 이미지와 사유를 적었으니 사용자 결정 칸을 채워 올려 주세요."
    ws0.merge_cells("A2:G2")
    ws0["A2"].alignment = Alignment(wrap_text=True)
    ws0.row_dimensions[2].height = 36
    _head(ws0, 4, ["교각 시트", "방향·교각", "마크 수", "일치", "설명된 차이", "설명 안 되는 차이", "본수 일치"])
    rows_all = []
    for p in piers:
        la = p["la"]
        ok = sum(1 for r in la if r["판정"] == "일치")
        ex = sum(1 for r in la if r["판정"].startswith(("설명된", "보류", "계획된")))
        nm = sum(1 for r in la if r.get("n_model") == r["n_table"])
        ws0.append(["표%d" % p["i"], p["name"], len(la), ok, ex, len(la) - ok - ex, "%d / %d" % (nm, len(la))])
        for r in la:
            rows_all.append((p, r))
    for col, w in zip("ABCDEFG", [10, 16, 9, 8, 14, 16, 12]):
        ws0.column_dimensions[col].width = w
    # 근거 수준용 가정 모음
    assume = collections.defaultdict(set)
    pier_checks = {}
    for p in piers:
        pier_checks[p["i"]] = _checks(p["dir"])
        for f, c in pier_checks[p["i"]].items():
            for a in c.get("assumptions", []):
                for mk in a.split(":")[0].replace("/", " ").replace(",", " ").split():
                    assume[(p["i"], mk)].add(a[:110])
    ws1 = wb.create_sheet("마크별 대조")
    _head(ws1, 1, ["교각 시트", "방향·교각", "마크", "직경", "표 본수", "모델 본수", "표 L(mm)", "모델 평균 차(mm)", "판정", "근거 수준", "사유 / 가정"])
    for p, r in rows_all:
        mk = r["mark"]
        a = sorted(assume.get((p["i"], mk), []))
        note = r.get("사유") or (notes.get(mk, {}).get("reason") if r["판정"].startswith("설명된") else "") or ("; ".join(a)[:300] if a else "")
        ws1.append([p["i"], p["name"], mk, r["dia"], r["n_table"], r.get("n_model"), r.get("L_table"), r.get("dev_mean"), r["판정"], "규칙·추정 포함" if a else "도면에서 읽음", note])
        st = ws1.cell(ws1.max_row, 9)
        st.fill = PatternFill("solid", fgColor="C3E6CB" if r["판정"] == "일치" else ("FFEB9C" if r["판정"].startswith(("설명된", "보류", "계획된")) else "FFC7CE"))
    for col, w in zip("ABCDEFGHIJK", [8, 12, 7, 7, 8, 8, 10, 12, 22, 14, 90]):
        ws1.column_dimensions[col].width = w
    ws1.freeze_panes = "D2"
    ws1.auto_filter.ref = ws1.dimensions
    # 결정 필요(자동)
    ws2 = wb.create_sheet("결정 필요(도면↔모델 상이)")
    ws2["A1"] = "도면과 모델이 달라 사용자 결정이 필요한 항목 — 이미지와 사유 (자동 수집)"
    ws2["A1"].font = Font(bold=True, size=13)
    _head(ws2, 3, ["번호", "항목(마크)", "도면 값", "모델 값", "사유", "이미지", "사용자 결정", "메모"])
    items, n_img, seq = [], 0, 0
    for p, r in rows_all:
        if r["판정"] not in PROBLEM:
            continue
        seq += 1
        mk = r["mark"]
        img = None
        if n_img < max_images and r["판정"] != "모델에 없음":
            try:
                img = OV.overlay(p["dir"], p["sheet"], [mk], os.path.join(cache_dir, "%s_%s.png" % (p["name"], mk)), "%s %s — 도면 위 모델 겹침" % (p["name"], mk), os.path.join(p["dir"], "이미지캐시"))
                n_img += 1
            except Exception:
                img = None
        a = sorted(assume.get((p["i"], mk), []))
        items.append(("B-%d" % seq, "%s %s (%s)" % (p["name"], mk, r["판정"]), "재료표 본수 %s, L %s mm, 직경 %s" % (r["n_table"], r.get("L_table"), r["dia"]),
                      "모델 본수 %s, 평균 길이 차 %s mm" % (r.get("n_model"), r.get("dev_mean")), (r.get("사유") or "; ".join(a) or "원인을 자동으로 정하지 못함 — 도면과 모델을 비교해 주세요"), img))
    # 커플러 배치(사용자가 고르는 항목): 모델에 커플러가 있으면 맨 앞 줄로 — 기본 = 정면 가운데, 지그재그·넣지 않음 선택
    cpl_ = None
    for p in piers:
        cp_ = os.path.join(p["dir"], "커플러.json")
        if os.path.exists(cp_):
            cpl_ = json.load(open(cp_, encoding="utf-8"))
            break
    if cpl_:
        nn_ = sum(len(json.load(open(os.path.join(q["dir"], "커플러.json"), encoding="utf-8"))["couplers"]) for q in piers if os.path.exists(os.path.join(q["dir"], "커플러.json")))
        items.insert(0, ("C-1", "커플러 배치 (주철근 커플러 %d개, 현재: %s)" % (nn_, {"mid": "6 m 간격(기본)", "zigzag": "지그재그", "none": "없음"}.get(cpl_.get("mode"), cpl_.get("mode"))),
                         "도면 '커플러 규격' 표(직경별 외경·체결후 길이)와 상세도 외곽선", "철근마다 커플러 여러 개(철근 길이 ÷ 6 m + 1), 철근이 커플러 위치에서 나뉨",
                         "도면에 커플러 위치가 없어 기본값(철근을 따라 6 m 간격, 현장에서 위치 조정)으로 넣음. 사용자가 고르면 그대로 다시 만듭니다: '6m 간격(기본)' · '지그재그(커플러마다 위·아래로 번갈아)' · '넣지 않음'", None, ["6m 간격(기본)", "지그재그", "넣지 않음"]))
    seen_issue = set()
    for p in piers:
        for f, c in pier_checks[p["i"]].items():
            for iss in c.get("issues", []):
                key = re.sub(r"\d+", "#", iss)[:80]
                if key in seen_issue:
                    continue
                seen_issue.add(key)
                seq += 1
                mk = re.match(r"^([A-Z]\d{1,2})\b", iss)
                img = None
                if n_img < max_images:
                    try:
                        if mk:
                            img = OV.overlay(p["dir"], p["sheet"], [mk.group(1)], os.path.join(cache_dir, "%s_%s_이슈.png" % (p["name"], mk.group(1))), "%s — %s" % (p["name"], iss[:60]), os.path.join(p["dir"], "이미지캐시"))
                        else:
                            img = OV.sheet_overview(p["sheet"], os.path.join(cache_dir, "%s_시트.png" % p["name"]))
                        n_img += 1
                    except Exception:
                        img = None
                items.append(("B-%d" % seq, "%s: 점검 이슈 (%s)" % (p["name"], f.replace("_점검.json", "")), "도면에서 읽지 못한/맞지 않은 부분", "모델에 반영 못 함(규칙에 따라 만들지 않음)", iss[:400], img))
    if not items:
        items = [("-", "도면과 모델이 달라 결정이 필요한 항목이 없습니다", "", "", "", None)]
    W2 = [8, 30, 36, 36, 56, 60, 24, 24]
    _decision_sheet(ws2, items, 3, W2, 6, None)
    for i, w in enumerate(W2, 1):
        ws2.column_dimensions[chr(64 + i)].width = w
    ws2.freeze_panes = "A4"
    # 규칙으로 만든 부분
    ws3 = wb.create_sheet("규칙으로 만든 부분")
    _head(ws3, 1, ["가정·규칙 내용(앞부분)", "해당 교각 수"])
    cnt = collections.Counter()
    for (i, mk), s_ in assume.items():
        for a in s_:
            cnt[a] += 1
    for a, v in cnt.most_common():
        ws3.append([a, v])
    ws3.column_dimensions["A"].width = 130
    ws3.column_dimensions["B"].width = 14
    wb.save(out)
    return out, len(items)


# ------------------------------------------------------------------ 도면-도면
def draw_draw_xlsx(project, piers, out, cache_dir, max_images=12):
    import drawing_sheet_check as DSC
    import table_generic as TG
    wb = Workbook()
    ws = wb.active
    ws.title = "도면-도면 확인 요청"
    ws["A1"] = "도면-도면 불일치 — 사용자 확인 요청 (%s, 자동 생성)" % project
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = ("도면 안에서 서로 다른 값이 나온 것만 모았습니다. 시트(교각)마다 같은 마크의 직경·형식이 다른 것은 교각별 설계값이라 오류가 아니므로 '정보' 시트에만 적었습니다. "
                "오른쪽 '사용자 결정' 칸에서 고르거나 메모에 적어 올려 주세요(도면이 항상 기준).")
    ws.merge_cells("A2:H2")
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 44
    _head(ws, 4, ["번호", "항목", "도면 값 A (위치)", "도면 값 B (서로 안 맞는 쪽)", "현재 모델 처리", "이미지", "사용자 결정", "메모"])
    items, seq, n_img = [], 0, 0
    info, miss = [], []
    allmarks = set()
    per_sheet = {}
    for p in piers:
        rows = TG.read_rows(p["sheet"])
        per_sheet[p["i"]] = {r["mark"]: r for r in rows}
        allmarks |= set(per_sheet[p["i"]])
    for p in piers:
        ov = None
        # (1) 시트 내부 직경 불일치
        for r in DSC.check(p["sheet"]):
            if r["판정"] == "시트 내부 불일치":
                seq += 1
                if ov is None and n_img < max_images:
                    ov = OV.sheet_overview(p["sheet"], os.path.join(cache_dir, "%s_시트.png" % p["name"]))
                    n_img += 1
                items.append(("A-%d" % seq, "%s %s: 표 직경 ↔ 정면도 풍선 직경" % (p["name"], r["mark"]), "재료표 직경 %s" % r["table"], "풍선 직경 %s" % "/".join(r["balloons"]), "재료표 값으로 모델 생성", ov))
        # (2) 도면 읽기 이슈(구조읽기)
        S = _load(os.path.join(p["dir"], "구조읽기.json"))
        for iss in S.get("issues", []):
            seq += 1
            ov = ov or OV.sheet_overview(p["sheet"], os.path.join(cache_dir, "%s_시트.png" % p["name"]))
            items.append(("A-%d" % seq, "%s: 도면 읽기 이슈" % p["name"], iss[:300], "", "읽을 수 없는 값은 추정하지 않고 규칙에 따름", ov))
        note = S.get("evidence", {}).get("중심선 추정")
        if note:
            seq += 1
            ov = ov or OV.sheet_overview(p["sheet"], os.path.join(cache_dir, "%s_시트.png" % p["name"]))
            items.append(("A-%d" % seq, "%s: 정면도 요소 누락(중심선)" % p["name"], "다른 교각 시트에는 있는 요소가 이 시트에는 없음", note, "도면의 다른 요소로 역추적해 사용", ov))
        # (3) 표 본수×길이 ≠ 총길이
        for mk, r in per_sheet[p["i"]].items():
            if r.get("n") and r.get("L_mm") and r.get("total_m") is not None and abs(r["n"] * r["L_mm"] / 1000.0 - r["total_m"]) > 0.003:
                seq += 1
                ov = ov or OV.sheet_overview(p["sheet"], os.path.join(cache_dir, "%s_시트.png" % p["name"]))
                items.append(("A-%d" % seq, "%s %s: 재료표 본수 × 길이 ≠ 총길이" % (p["name"], mk), "본수 %s × L %s mm = %.3f m" % (r["n"], r["L_mm"], r["n"] * r["L_mm"] / 1000.0), "표의 총길이 %s m" % r["total_m"], "표 L·본수 그대로 사용", ov))
        # 마크 누락
        mm = sorted(allmarks - set(per_sheet[p["i"]]))
        if mm:
            miss.append((p["name"], ", ".join(mm)))
    # 시트 간 차이(정보)
    for mk in sorted(allmarks, key=lambda s: (s[0], int(re.sub(r"\D", "", s) or 0))):
        rr = [(p, per_sheet[p["i"]].get(mk)) for p in piers]
        dia = [str(r["dia"] or "-") if r else "-" for p, r in rr]
        ty = [str(r["type"] or "-") if r else "-" for p, r in rr]
        if len(set(dia)) > 1 or len(set(ty)) > 1:
            info.append((mk, " ".join(dia), " ".join(ty), " ".join(str(r["n"]) if (r and r.get("n") is not None) else "-" for p, r in rr), " ".join("{:,}".format(r["L_mm"]) if (r and r.get("L_mm") is not None) else "-" for p, r in rr)))
    # (4) 도면 사이 숫자 관계 대조(교각마다: 변화치수 표 항등식·철근망 길이·링 개수·좌표 간격, 재료표 L ↔ 형상 길이, 표↔모양 아이콘) — drawing_cross_check.py
    try:
        import drawing_cross_check as DCC
        root_ = os.path.dirname(os.path.dirname(piers[0]["dir"])) if piers else None
        if root_:
            for it_ in DCC.check_project(root_, cache_dir):
                seq += 1
                im_ = it_["이미지"]
                if im_ is None and piers:
                    im_ = OV.sheet_overview(piers[0]["sheet"], os.path.join(cache_dir, "%s_시트.png" % piers[0]["name"])) if n_img < max_images + 6 else None
                    n_img += 1
                items.append(("B-%d" % seq, "%s %s" % (it_["교각"], it_["항목"]), it_["값A"], it_["값B"], it_["처리"], im_))
    except Exception as ex_:
        items.append(("B-0", "도면 사이 숫자 관계 대조를 못 함", str(ex_)[:200], "", "", None))
    if not items:
        items = [("-", "도면 안에서 서로 맞지 않는 항목이 자동 점검에서는 나오지 않았습니다", "", "", "", None)]
    W = [7, 34, 40, 40, 36, 60, 24, 24]
    _decision_sheet(ws, items, 4, W, 6, None)
    for i, w in enumerate(W, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A5"
    wi = wb.create_sheet("정보(시트 간 차이, 오류 아님)")
    _head(wi, 1, ["마크", "직경(시트 순서)", "형식", "본수", "길이 L(mm)"])
    for r in info:
        wi.append(list(r))
    for col, w in zip("ABCDE", [8, 40, 40, 40, 60]):
        wi.column_dimensions[col].width = w
    wm = wb.create_sheet("시트별 마크 누락")
    _head(wm, 1, ["시트", "이 시트에 없는 마크"])
    for r in (miss or [("-", "없음")]):
        wm.append(list(r))
    wm.column_dimensions["A"].width = 18
    wm.column_dimensions["B"].width = 90
    wb.save(out)
    return out, len(items)
