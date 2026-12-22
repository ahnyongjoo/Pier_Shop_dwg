# -*- coding: utf-8 -*-
"""수평 루프·링의 겹침 길이 J (RULES G31·G38, 사용자 방침): 도면 재료표에 J 가 없으면 엑셀(한계상태 철근 정착장 및 이음장) 계산값.
fck = 도면 일반 주기의 부위별 값(기초 / 코핑·기둥), fy = 재료표 블록 제목 (SD400)·(SD500), 설계 방법 = 도면 '설계 방법' 글자. 마크 번호·교량 값을 코드에 쓰지 않는다.
사용: lap_J(dxf, 마크, 직경 문자열, 부재) -> (J mm, 근거 글)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import anchor_len as AL  # noqa: E402
import j_rule as JR  # noqa: E402

_CACHE = {}


def lap_J(dxf, mark, dia_str, member):
    if dxf not in _CACHE:
        _CACHE[dxf] = (JR.read_notes(dxf), JR.read_marks_grade(dxf))
    notes, grade = _CACHE[dxf]
    zone = {"기초": "기초", "코핑": "코핑", "기둥·말뚝": "기둥"}.get(member, member)
    cand = [v for k, v in notes["fck"].items() if zone[:2] in k]
    if not cand and len(notes.get("fck_body") or []) == 1:        # 부위별 fck 가 없고 '구체 fck' 하나뿐이면 구체 전체에 같은 값(가정, j_rule 과 같은 규칙)
        cand = [notes["fck_body"][0]]
    if not cand:
        raise SystemExit("도면 fck(%s)를 못 읽음 — 멈춤" % zone)
    fck = cand[0]
    fy = grade.get(mark)
    if fy is None:
        fyc = [v for k, v in notes["fy"].items() if zone[:2] in k]
        fy = fyc[0] if fyc else None
    if fy is None:
        raise SystemExit("도면 fy(%s)를 못 읽음 — 멈춤" % mark)
    d = float("".join(c for c in dia_str if c.isdigit()))
    if notes["method"] is None:                                    # 도면에 설계 방법 표기가 없으면 두 방법을 모두 계산해 큰 값(안전측, j_rule 의 '불확실한 설계값' 방침과 같음) — 가정으로 남긴다
        cs = {m_: float(AL.lap_by_method(m_, d, fck, fy)) for m_ in ("한계상태", "강도설계")}
        m_big = max(cs, key=cs.get)
        return cs[m_big], "설계 방법 표기 없음 — 한계상태·강도설계 중 큰 값(%s) d=%g fck=%g fy=%g (가정)" % (m_big, d, fck, fy)
    J = AL.lap_by_method(notes["method"], d, fck, fy)
    return float(J), "엑셀 한계상태 이음장 d=%g fck=%g fy=%g (%s)" % (d, fck, fy, notes["method"])
