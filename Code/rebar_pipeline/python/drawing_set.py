# -*- coding: utf-8 -*-
"""도면 세트(폴더의 dxf 여러 장)를 파일 이름이 아니라 도면 안의 내용으로 판별하고 짝짓는다(2026-11-16, 대호지교 시험에서 필요해짐).
읽는 것(모두 도면 안 내용):
  ① 표제란 블록 속성: TB_MTITIL(도면 일련번호) · TB_STITL / TD_DNAME_BOT(부재·교각 묶음) · TD_DNAME_TOP(교량 이름)
  ② 뷰 제목 글자(정면도·평면도·단면 X-X) 와 철근 마크 풍선(INSERT 속성 RB_NO) 수
  ③ 재료표: 같은 열에 쌓인 마크 글자, 숫자 칸 수, '철근재료표' 제목, '번호·형식·직경' 머리글
  ④ 받침 좌표표('교량받침 좌표'+'(전)'), ELEVATION 산출근거도, 말뚝 좌표표
역할(role):
  structure  뷰 제목이 있고 마크 풍선이 3종 이상인 구조·배근 도면(재료표 없음)
  table      재료표(마크가 열로 쌓이고 숫자 칸이 많음)이며 뷰 제목이 거의 없음
  sheet      구조 뷰와 재료표가 한 도면에 같이 있음(곡천교 형식: 교각 1개 시트)
  bearing / elevation_basis / coords(말뚝 좌표표) / detail(그 밖의 상세·일반도)
짝(pairs): 같은 '부재·교각 묶음'(표제란 소제목을 공백·괄호 없이 정규화)을 가진 structure ↔ table.
사용: python drawing_set.py <dxf 폴더>"""
import collections
import glob
import os
import re
import sys

import ezdxf

MARK = re.compile(r"^[A-Z]{1,2}\d{1,2}(-\d)?$")
VIEW = re.compile(r"정면도|평면도|단면\s*도?\s*[A-Z]-[A-Z]|측면도")


def norm_group(s):
    s = re.sub(r"[\s()（）]", "", s or "")
    return s


def _member(group, alltext):
    """부재 종류: 표제란 소제목(없으면 도면 글자)에 두부보·코핑 / 기둥·말뚝 이 있는지 — 도면 안 내용만 본다"""
    g = group or ""
    if re.search(r"두부보|코핑", g):
        return "coping"
    if re.search(r"기둥|말뚝", g):
        return "column"
    if re.search(r"두부보|코핑", alltext) and not re.search(r"기둥|말뚝", alltext):
        return "coping"
    return ""


def read_one(path):
    d = ezdxf.readfile(path)
    msp = d.modelspace()
    texts = []
    balloon = set()
    tb = {}
    for e in msp:
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"):
            s = (e.dxf.text if t == "TEXT" else e.text).replace("\n", " ").strip()
            if s:
                texts.append((e.dxf.insert.x, e.dxf.insert.y, s, e.dxf.layer))
        elif t == "INSERT" and e.attribs:
            at = {a.dxf.tag: a.dxf.text.strip() for a in e.attribs}
            if at.get("RB_NO"):
                balloon.add(at["RB_NO"])
            for k in ("TB_MTITIL", "TB_STITL", "TD_DNAME_TOP", "TD_DNAME_MAIN", "TD_DNAME_BOT"):
                if at.get(k):
                    tb[k] = at[k]
    alltext = " ".join(s for _, _, s, _ in texts)
    cols = collections.defaultdict(list)
    for x, y, s, ly in texts:
        if MARK.match(s):
            cols[round(x, -2)].append(s)
    tabmarks = set()
    for l in cols.values():
        if len(l) >= 6:
            tabmarks |= set(l)
    views = [s for _, _, s, _ in texts if VIEW.search(s) and len(s) < 30]
    nums = sum(1 for _, _, s, _ in texts if re.fullmatch(r"-?\d+(\.\d+)?", s))
    info = dict(file=os.path.basename(path), bridge=tb.get("TD_DNAME_TOP", ""), sheet_no=tb.get("TB_MTITIL") or tb.get("TD_DNAME_MAIN", ""),
                group=tb.get("TB_STITL") or tb.get("TD_DNAME_BOT", ""), balloon=sorted(balloon), tabmarks=sorted(tabmarks), views=views, nums=nums,
                has_table_title=bool(re.search(r"재\s*료\s*표", alltext)), bearing=("교량받침 좌표" in alltext and bool(re.search(r"\(전\)", alltext))),
                elevation_basis=bool(re.search(r"교량받침 ELEVATION 산출근거", alltext)), pile_coords=("말뚝좌표" in alltext),
                change_table=("변화치수" in alltext), member=_member(tb.get("TB_STITL") or tb.get("TD_DNAME_BOT") or "", alltext))
    return info


def role_of(i):
    if i["bearing"]:
        return "bearing"
    if i["elevation_basis"]:
        return "elevation_basis"
    n_views = len(i["views"])
    n_bal = len(i["balloon"])
    n_tab = len(i["tabmarks"])
    if n_tab >= 6 and n_views >= 3 and n_bal >= 3:
        return "sheet"
    if n_tab >= 6 and n_views <= 1:
        return "table"
    if n_views >= 3 and n_bal >= 3:
        return "structure"
    if i["pile_coords"]:
        return "coords"
    return "detail"


def analyze(folder):
    infos = [read_one(p) for p in sorted(glob.glob(os.path.join(folder, "*.dxf")))]
    for i in infos:
        i["role"] = role_of(i)
        i["group_key"] = norm_group(i["group"])
    pairs = []
    for s in infos:
        if s["role"] == "structure" and s["group_key"]:
            for t in infos:
                if t["role"] in ("table", "sheet") and t is not s and t["group_key"] == s["group_key"]:
                    pairs.append((s["file"], t["file"], s["group"]))
    return infos, pairs


def review(infos, pairs):
    """도면-도면 검토 1단계: 짝지은 구조도의 마크 풍선과 재료표의 마크가 서로 맞는지(한쪽에만 있는 마크) 도면 내용으로 비교한다."""
    by = {i["file"]: i for i in infos}
    out = []
    for sf, tf, g in pairs:
        s_, t_ = by[sf], by[tf]
        sm, tm = set(s_["balloon"]), set(t_["tabmarks"])
        out.append(dict(group=g, structure=sf, table=tf, structure_marks=len(sm), table_marks=len(tm), only_in_structure=sorted(sm - tm), only_in_table=sorted(tm - sm)))
    # 짝이 없는 구조도·재료표
    paired = {x for sf, tf, _ in pairs for x in (sf, tf)}
    lone = [dict(file=i["file"], role=i["role"], group=i["group"]) for i in infos if i["role"] in ("structure", "table") and i["file"] not in paired]
    return dict(pairs=out, unpaired=lone)


def usage(infos):
    """도면 파악 현황: 도면마다 '무엇을 읽어 쓰는지'와 '아직 읽는 기능이 없는 것'. 지원 여부는 현재 읽기 코드가 있는 항목만 True."""
    out = []
    for i in infos:
        read, unread = [], []
        r, mem = i["role"], i.get("member", "")
        if r == "bearing":
            read.append("받침 좌표표(교각 위치)")
        elif r == "elevation_basis":
            read.append("받침 ELEVATION 산출근거")
        elif r == "coords":
            read.append("정면도·평면도 형상(말뚝·기둥·코핑 윤곽)")
            if i.get("change_table"):
                read.append("기둥 및 말뚝 변화치수 표(교각별 높이·EL)")
            if i.get("pile_coords"):
                unread.append("말뚝 좌표표(교각 배치) — 아직 읽는 기능 없음")
        elif mem == "column":
            unread.append("기둥·말뚝 철근 %s — 아직 읽는 기능 없음" % {"structure": "상세·배근도", "table": "재료표", "sheet": "상세·재료표", "detail": "상세"}.get(r, "도면"))
        elif r == "sheet":
            read.append("구조도 + 재료표(교각 1시트)")
        elif r == "structure":
            read.append("%s 구조·배근도" % ("코핑" if mem == "coping" else "교각"))
        elif r == "table":
            read.append("%s 철근 재료표" % ("코핑" if mem == "coping" else "교각"))
        else:
            read.append("(철근 모델과 무관한 도면)")
        out.append(dict(file=i["file"], sheet_no=i.get("sheet_no", ""), group=i.get("group", ""), read=read, unread=unread))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    infos, pairs = analyze(sys.argv[1])
    for i in infos:
        print("%-46s | 역할 %-15s | 교량 %s | 일련번호 %s | 묶음 %s | 뷰 %d 풍선 %d 표마크 %d" % (i["file"][:46], i["role"], i["bridge"], i["sheet_no"], i["group"], len(i["views"]), len(i["balloon"]), len(i["tabmarks"])))
    print("짝(구조도 ↔ 재료표, 같은 부재·교각 묶음):")
    for a, b, g in pairs:
        print("  ", a[:40], "↔", b[:40], "|", g)
