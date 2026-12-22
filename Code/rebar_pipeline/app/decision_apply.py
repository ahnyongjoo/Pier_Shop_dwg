# -*- coding: utf-8 -*-
"""사용자 결정(받은 엑셀) → 모델에 반영할 규칙(overrides.json).
자동 반영하는 결정: 'OK…'(현재 유지, 확인만) · '만들지 않음/제외'(해당 마크를 모델에서 뺌).
그 밖의 글(수정 지시)은 저장만 하고 '수정 지시 대기'로 표시한다 — 지시를 규칙 데이터로 옮겨야 적용된다.
마크는 항목 글자에서 읽는다(예: 'C13~C19' 는 C13 … C19 로 펼침)."""
import json
import os
import re


def marks_of(text):
    out = []
    for m in re.finditer(r"([A-Z]{1,2})(\d{1,3})\s*[~∼-]\s*(?:([A-Z]{1,2}))?(\d{1,3})", text):
        a, n0, b, n1 = m.group(1), int(m.group(2)), m.group(3) or m.group(1), int(m.group(4))
        if a == b and n0 <= n1 <= n0 + 40:
            out += ["%s%d" % (a, k) for k in range(n0, n1 + 1)]
    for m in re.finditer(r"\b([A-Z]{1,2}\d{1,3})\b", text):
        out.append(m.group(1))
    seen, res = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res


def classify(decision):
    d = (decision or "").strip()
    if not d:
        return "미결정"
    if d.upper().startswith("OK"):
        return "확인(현재 유지)"
    if "만들지 않음" in d or "제외" in d:
        return "제외"
    return "수정 지시 대기"


def build(decision_jsons):
    """decision_jsons: [read_decisions 결과 dict 들] -> (overrides dict, 보고 행 목록)"""
    exclude, rows = [], []
    cpl_mode = None
    for res in decision_jsons:
        for sh in res.get("sheets", []):
            for r in sh["rows"]:
                if "커플러" in (r["item"] or "") and (r["decision"] or "").strip():
                    dd_ = r["decision"].strip()
                    if "지그재그" in dd_:
                        cpl_mode = "zigzag"
                    elif "넣지" in dd_ or "없음" in dd_ or "만들지" in dd_:
                        cpl_mode = "none"
                    elif "간격" in dd_ or "중앙" in dd_ or "가운데" in dd_ or "기본" in dd_ or dd_.upper().startswith("OK"):
                        cpl_mode = "mid"
                    rows.append(dict(sheet=sh["name"], id=r["id"], item=r["item"], decision=r["decision"], kind="커플러 배치 반영(%s)" % cpl_mode, marks=[]))
                    continue
                kind = classify(r["decision"])
                marks = marks_of(r["item"])
                if kind == "제외":
                    exclude += marks
                rows.append(dict(sheet=sh["name"], id=r["id"], item=r["item"], decision=r["decision"], kind=kind, marks=marks))
    ov = dict(exclude_marks=sorted(set(exclude)), 설명="앱이 받은 결정에서 만든 반영 규칙(자동 생성) — 제외 마크는 모델 생성 때 빠진다")
    if cpl_mode:
        ov["coupler_mode"] = cpl_mode
    return ov, rows


def write_overrides(decide_dir, kinds=("draw-draw", "draw-model")):
    ddir = os.path.join(decide_dir, "결정")
    js = []
    for k in kinds:
        p = os.path.join(ddir, "decisions_%s.json" % k)
        if os.path.exists(p):
            js.append(json.load(open(p, encoding="utf-8")))
    ov, rows = build(js)
    os.makedirs(ddir, exist_ok=True)
    json.dump(ov, open(os.path.join(ddir, "overrides.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(rows, open(os.path.join(ddir, "반영_보고.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return ov, rows
