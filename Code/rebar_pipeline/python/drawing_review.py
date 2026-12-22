# -*- coding: utf-8 -*-
"""도면 전체 검토 (사용자 방침 2026-11-05: "전체 도면을 다 검토하고 비교해서 모델을 만들고, 그다음에 규칙을 따른다" — 코드화).
순서: ① 도면 전체 검토(요소 전수 목록 + 어디서도 읽지 않은 요소) → ② 도면끼리 비교(마크 목록, 호출선·표 대응) → ③ 모델 생성 → ④ 규칙 적용.
이 모듈은 ①②를 한다. 어떤 도면이 들어와도 쓰도록 특정 교량·마크를 코드에 쓰지 않는다.
  - 요소 전수: 도면마다 (층, 종류)별 개수, 글자 분류(마크·치수·주기·제목), 호출선 마크 위치.
  - 읽기 범위: data/reader_coverage.json 에 '읽기 코드가 소비하는 (층, 종류)' 를 선언해 두고, 선언에 없는 (층, 종류) = 읽지 않은 요소로 보고한다.
    새 읽기 코드를 만들면 그 코드가 소비하는 요소를 이 파일에 추가한다(그래야 '읽지 않은 요소' 목록이 줄어든다).
  - 도면 비교: 재료표 마크 <-> 도면(정면도·단면도) 호출선 마크가 서로 대응하는지.
사용: python drawing_review.py <DXF 폴더> <출력 폴더>"""
import collections
import fnmatch
import json
import re
import sys
from pathlib import Path

import ezdxf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
COVER = HERE.parent / "data" / "reader_coverage.json"
MARK_RE = re.compile(r"^[A-Z]{1,2}\d{1,2}(-\d)?$")


def load_coverage():
    return json.loads(COVER.read_text(encoding="utf-8"))["consumed"]


def consumed(layer, etype, cov, role=None):
    for c in cov:
        if etype in c["types"] and any(fnmatch.fnmatch(layer, pat) for pat in c["layers"]) and ("roles" not in c or role in c["roles"]):
            return c["reader"]
    return None


def review(dxf_dir):
    import text_table_reader as TT
    import drawing_reader as DR
    cov = load_coverage()
    out = dict(drawings=[], marks_table=[], marks_views={}, notes=[], unread=[])
    table_marks = set()
    for p in sorted(Path(dxf_dir).glob("*.dxf")):
        if "검토표시" in p.name:
            continue
        msp = ezdxf.readfile(str(p)).modelspace()
        groups = collections.Counter()
        marks = collections.Counter()
        notes = []
        for e in msp:
            t = e.dxftype()
            layer = e.dxf.layer
            groups[(layer, t)] += 1
            if t in ("TEXT", "MTEXT"):
                s = e.dxf.text.strip() if t == "TEXT" else re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", e.text.replace("\\P", " ")).strip()
                if MARK_RE.match(s):
                    marks[s] += 1
                elif s.startswith("※") or re.match(r"^\d+\.", s) or "주" == s[:1]:
                    notes.append(s[:90])
        role = None
        try:
            role = DR.classify_dxf(str(p))
        except Exception:
            pass
        d = dict(file=p.name, role=role, groups={"%s|%s" % k: v for k, v in groups.items()}, marks=dict(marks), notes=notes)
        out["drawings"].append(d)
        if role == "tables_text":
            try:
                table_marks |= {r["mark"] for r in TT.read_tables(str(p))}
            except Exception:
                pass
        else:
            out["marks_views"][p.name] = dict(marks)
        for (layer, t), n in groups.items():
            if consumed(layer, t, cov, role) is None:
                out["unread"].append(dict(file=p.name, layer=layer, type=t, count=n))
        out["notes"] += [(p.name, s) for s in notes]
    out["marks_table"] = sorted(table_marks)
    view_marks = set()
    for v in out["marks_views"].values():
        view_marks |= set(v)
    out["marks_missing_in_views"] = sorted(table_marks - view_marks)
    def _dia_label(m):                       # S16·S29·H25 처럼 직경 표기는 마크가 아니다
        return m[0] in "SH" and m[1:].isdigit() and int(m[1:]) in (10, 13, 16, 19, 22, 25, 29, 32, 35)
    out["marks_not_in_table"] = sorted(m for m in view_marks - table_marks if m[0] in "BCPSU" and not _dia_label(m))
    return out


def write(out, dst, name):
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "도면검토.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    un = collections.defaultdict(int)
    for u in out["unread"]:
        un[(u["layer"], u["type"])] += u["count"]
    md = ["# 도면 전체 검토 — %s" % name, "",
          "순서: ① 도면 전체 검토 → ② 도면끼리 비교 → ③ 모델 생성 → ④ 규칙 적용. 이 문서는 ①②의 결과이다.", "",
          "## 도면별 역할", ""] + ["- %s : %s, 요소 %d개, 호출선·마크 글자 %d종" % (d["file"], d["role"], sum(d["groups"].values()), len(d["marks"])) for d in out["drawings"]]
    md += ["", "## 도면 비교", "", "- 재료표 마크 %d개 중 도면(정면도·단면도 등)에 호출선이 없는 마크: %s" % (len(out["marks_table"]), out["marks_missing_in_views"] or "없음"),
           "- 도면 호출선에는 있는데 재료표에 없는 마크: %s" % (out["marks_not_in_table"] or "없음"), "",
           "## 읽는 코드가 소비하지 않는 요소 (읽지 않은 요소 — 확인 대상)", "", "| 층 | 종류 | 개수 |", "|---|---|---|"]
    for (layer, t), n in sorted(un.items(), key=lambda kv: -kv[1]):
        md.append("| %s | %s | %d |" % (layer, t, n))
    md += ["", "## 도면 주기·번호 문장 (사람이 읽고 규칙으로 옮길 것)", ""] + ["- (%s) %s" % (f[:18], s) for f, s in out["notes"][:60]]
    (dst / "도면검토.md").write_text("\n".join(md), encoding="utf-8")
    return sum(un.values()), len(un)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = review(sys.argv[1])
    n, g = write(o, sys.argv[2], Path(sys.argv[1]).parent.name)
    print("읽지 않은 요소 %d개 (층·종류 %d묶음), 재료표 마크 중 도면 호출선 없음 %s, 재료표에 없는 도면 마크 %s" % (n, g, o["marks_missing_in_views"], o["marks_not_in_table"]))
