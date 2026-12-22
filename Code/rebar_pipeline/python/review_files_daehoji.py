# -*- coding: utf-8 -*-
"""대호지교 개별 오류 검토 문서 생성(RULES G36). 형식은 4개교 검토 기록과 같다: <이름>_검토기록_최종.md, <이름>_도면내부_오류_보관.md.
내용은 issues.py(DRAWING_ERRORS·TABLE_ERRORS·KNOWN·ASSUMPTIONS·SEED)와 최신 전수 대조 결과(audit_model_vs_drawings)·모델 파일 정보에서 읽는다 — 손으로 쓴 수치 없음.
사용: python review_files_daehoji.py <출력 폴더> <모델.3dm> <전수대조 xlsx> <완료일(YYYY-MM-DD)>"""
import sys
import time
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import issues as I  # noqa: E402


def main(out, model, audit_xlsx, date):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    model = Path(model)
    mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(model.stat().st_mtime))
    ws = openpyxl.load_workbook(audit_xlsx)["요약"]
    summ = [str(r[0].value) for r in ws.iter_rows() if r[0].value]
    name = "대호지교"
    dec = I.load_decisions()                       # SEED + decisions.json(사용자 결정 기록)
    pending = [a for a in I.ASSUMPTIONS if a[0] not in dec]
    md = ["# 대호지교(P1·P2·P10·P11·P12) 철근 도면↔모델 검토 기록", "",
          "작성 %s · 상태: **최종 모델(수정22) 빌드·전수 대조 완료, 사용자 결정 대기 %d건** · 범위: 모델↔도면↔재료표 (도면 내부 불일치는 `%s_도면내부_오류_보관.md`)" % (date, len(pending), name), "",
          "## 1. 파일",
          "- 모델 `%s` (%.0f MB, 저장 %s)" % (model.name, model.stat().st_size / 1048576, mt),
          "- 엑셀 `대호지교_대조표_도면모델재료표_전수_수정22_%s.xlsx` (요약 / 코핑 재료표 대조 / 기둥·말뚝 재료표 대조 / 도면 항등식 / 불일치 목록)" % date.replace("-", ""),
          "- 함께 보관: 도면오류 한눈에(DD-01~DD-09 캡처), 의사결정 요청, 기둥·말뚝 가정 대장 (각 최신 버전)", "",
          "## 2. 전수 대조 결과 (%s 재실행)" % date] + ["- " + t for t in summ if t.strip() and "불일치는" not in t] + ["",
          "## 3. 도면 오류로 모델이 잘못 생성된 항목 (도면·재료표대로 두고 기록, 다시 묻지 않음 — 사용자 지시 2026-11-03)", "",
          "| 번호 | 모델 처리 | 도면 오류로 인한 모델 차이 |", "|---|---|---|"]
    md += ["| %s | %s | %s |" % (k, v[0], v[1]) for k, v in I.DRAWING_ERRORS.items()]
    md += ["", "## 4. 재료표 길이 오류 — 피복 우선 (사용자 결정 2026-11-04)", "", "| 번호 | 모델 처리 | 재료표 길이 차이 |", "|---|---|---|"]
    md += ["| %s | %s | %s |" % (k, v[0], v[1]) for k, v in I.TABLE_ERRORS.items()]
    md += ["", "## 5. 사용자가 정한 것 (출처)", "", "| 번호 | 결정 | 근거 |", "|---|---|---|"] + ["| %s | %s | %s |" % (k, v[0], v[1]) for k, v in I.SEED.items()]
    md += ["", "## 6. 사용자 결정 대기 (가정 등록 — 등록 없이 가정하지 않음; 결정이 기록된 것은 제외)", "", "| 번호 | 항목 | 도면에 없는 이유 | 현재 모델 처리 | 선택지 |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s | %s | %s |" % (a[0], a[1], a[2], a[3], " / ".join(a[4])) for a in pending]
    md += ["", "## 7. 남은 일", "- 위 6절 결정 대기 항목 확정 후 새 번호로 모델 수정. 일자별 수정 이력·가정 대장 엑셀은 수정19~22 반영 전 버전이다.",
           "- 보류: 커플러(5건)·우마철근(UA1·UM) 방침. 푸시는 하지 않았다."]
    (out / ("%s_검토기록_최종.md" % name)).write_text("\n".join(md), encoding="utf-8")
    inner = ["# 대호지교 — 도면 내부 오류 보관 (사용자가 요청할 때 꺼내서 보고)", "", "모델↔도면 검토 중 발견된 도면끼리 상이·모호한 항목. 모델이 어느 쪽을 따랐는지 함께 기록.", "",
             "| 번호 | 종류 | 내용 | 도면 근거 | 모델 적용 | 선택지 |", "|---|---|---|---|---|---|"]
    inner += ["| %s | %s | %s | %s | %s | %s |" % (k[0], k[1], k[2], k[3], k[4], " / ".join(k[5])) for k in I.KNOWN]
    (out / ("%s_도면내부_오류_보관.md" % name)).write_text("\n".join(inner), encoding="utf-8")
    print("생성:", out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:5])
