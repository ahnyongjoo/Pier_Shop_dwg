# -*- coding: utf-8 -*-
"""도면 불일치 후보 목록(RULES G48 1단계: 도면대로 그린 결과에서 도면이 틀렸을 수 있는 곳): 길이대조.json 에서 일치하지 않는 마크를 사유와 함께 모은다.
사유 = 사용자 승인 계획된 차이(expected.json planned_fail) / 보류 / 설명 안 되는 차이(기준별 평균차 표기). 손으로 쓴 수치 없음.
사용: python drawing_issue_list.py <길이대조.json> <expected.json> <출력 md> <교각 이름> <작성일>"""
import json
import sys
from pathlib import Path


def main(audit, expected, out, name, date):
    rows = json.loads(Path(audit).read_text(encoding="utf-8"))
    pf = json.loads(Path(expected).read_text(encoding="utf-8")).get("planned_fail", []) if expected and Path(expected).exists() else []
    why = {}
    for x in pf:
        k = (x.get("item_prefix") or x.get("item") or "").split(" ")[0]
        why.setdefault(k, []).append("%s [%s]" % (x.get("reason"), x.get("approved")))
    md = ["# %s — 도면 불일치 후보 (%s)" % (name, date), "",
          "재료표·형상·치수로 도면대로 그린 모델의 형상 길이를 재료표 L 과 비교해 일치하지 않는 마크를 모았다. 간섭·피복 조정은 하지 않은 값이다(G48 1단계).", "",
          "| 마크 | 직경 | 본수(표/모델) | 표 L | 모델 평균 차 | 기준별 평균 차 | 구분 | 사유 |", "|---|---|---|---|---|---|---|---|"]
    n = 0
    for x in rows:
        if x["판정"] == "일치":
            continue
        n += 1
        reason = "; ".join(why.get(x["mark"], [])) or x.get("사유") or ("설명 안 되는 차이 — 도면 표/형상 확인 필요" if x["판정"] in ("길이 다름", "본수 다름") else "")
        md.append("| %s | %s | %s/%s | %s | %s | %s | %s | %s |" % (x["mark"], x["dia"], x["n_table"], x["n_model"], x["L_table"], x.get("dev_mean", ""), x.get("기준별_평균차", ""), x["판정"], reason))
    md += ["", "일치하지 않는 마크 %d개 / 전체 %d개." % (n, len(rows))]
    Path(out).write_text("\n".join(md), encoding="utf-8")
    print("저장:", out, "(%d개)" % n)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:6])
