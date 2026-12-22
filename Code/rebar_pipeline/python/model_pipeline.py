# -*- coding: utf-8 -*-
"""철근 모델링 표준 작업 순서(RULES G10). 단계마다 실패하면 멈춘다. 개발자 인계용 진입점.

  0 도면 변환      dwg -> dxf (dwg_to_dxf_all.py)
  1 도면 전체 검토  drawing_inventory.py — 도면의 풍선·표·주기·상세 제목이 전부 등록(반영/부분/보류/미반영)돼야 함
  2 도면 읽기      drawing_reader.py — 변화치수표·재료표·단면·치수·재료(fck, fy)를 도면에서 읽음(손으로 넣은 값 없음, 가정 금지)
  3 이슈 정리      도면 간 상이 · 도면-모델 상이 · 가정을 이슈로 모아 엑셀로 쓴다(issues.py)
  4 의사결정 관문  사용자 결정이 없는 이슈가 있으면 여기서 멈추고 '어떻게 할지' 질문 목록을 출력한다
  5 모델 생성      생성기(JSON) -> Rhino 빌더 -> 점검(check_rules.py, 13_check_model.py)
사용: python model_pipeline.py [--build]   (--build 없이는 0~4 단계만: 점검·질문 목록)"""
import contextlib
import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"
OUT_DIR = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\DOC\04_실행"
XLSX = os.path.join(OUT_DIR, "실행_대호지교_의사결정요청.xlsx")


def stage(n, name):
    print("\n[단계 %d] %s" % (n, name))


def main():
    build = "--build" in sys.argv
    stage(0, "dwg -> dxf 변환")
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "dwg_to_dxf_all.py"), BASE],
                       capture_output=True, text=True, encoding="utf-8")
    out = (r.stdout or r.stderr or "").strip().splitlines()
    print(out[0] if out else "")

    stage(1, "도면 전체 검토(drawing_inventory)")
    import drawing_inventory as INV
    with contextlib.redirect_stdout(io.StringIO()):
        res, unknown = INV.main()
    if unknown:
        print("멈춤: 도면에 아직 검토하지 않은 요소가 있습니다. 도면을 읽고 drawing_inventory.REGISTRY 에 등록한 뒤 다시 실행하세요.")
        for t in unknown:
            print("  미검토:", t[:80])
        return 1
    unref = sorted(set((t, v[1]) for t, v in res.items() if v[0] == "미반영"))
    print("도면 요소 %d개 검토 완료(미검토 0), 모델 미반영 %d개" % (len(res), len(unref)))

    stage(2, "도면에서 입력값 읽기(drawing_reader, 가정 금지) + 재료표 총중량 검산(verify_tables)")
    import verify_tables as VT
    with contextlib.redirect_stdout(io.StringIO()):
        vt_rc = VT.main()
    if vt_rc:
        print("멈춤: 재료표 총중량 검산 실패 — 〃 표기·직경 해석을 확인하세요(verify_tables.py)")
        return 1
    import daehoji_column_pile_rebar as G  # 도면에서 읽지 못하면 여기서 예외로 멈춘다
    print("교각 %s / 설계 방법 %s / 재료 %s" % (", ".join(sorted(G.VAR, key=lambda s: int(s[1:]))), G.DESIGN_METHOD, "fy %s (fck 는 구조도 구간별)" % G.FY_P32))

    stage(2, "경우의 수 판정(rule_cases) — 지원하지 않는 경우면 멈춤(RULES G19)")
    import rule_cases as RC
    with contextlib.redirect_stdout(io.StringIO()) as _buf:
        rc_cases = RC.main()
    _lines = _buf.getvalue().splitlines()
    print(_lines[-1] if _lines else "")
    if rc_cases:
        print("멈춤: 코드가 지원하지 않는 경우가 있습니다. 아래를 이슈로 올려 사용자에게 묻고, 규칙을 추가한 뒤 rule_cases.py 에 등록하세요.")
        print(chr(10).join(l for l in _lines if "미지원" in l))
        return 3

    import rebar_shapes as RS
    with contextlib.redirect_stdout(io.StringIO()) as _sb:
        rs_bad = RS.check_tables()
    print(_sb.getvalue().strip().splitlines()[-1])
    if rs_bad:
        print("멈춤: 코핑 재료표 길이가 형상 공식(rebar_shapes.py)과 안 맞습니다 — 새 형식이거나 표 읽기 오류입니다.")
        return 3

    stage(3, "이슈 정리")
    import issues as IS
    iss = IS.collect(conflicts=G.CONFLICTS, unreflected=unref)
    dec = IS.load_decisions()
    pend = IS.pending(iss, dec)
    IS.write_xlsx(iss, dec, XLSX)
    print("이슈 %d건 (결정됨 %d, 결정 대기 %d) -> %s" % (len(iss), len(iss) - len(pend), len(pend), XLSX))

    stage(4, "의사결정 관문")
    if pend:
        print("멈춤: 사용자 결정이 필요합니다. 엑셀의 노란 줄('결정' 칸)에 적거나 대화로 알려 주세요. 질문 목록:")
        for i in pend:
            print("  [%s/%s] %s | 현재: %s | 선택: %s" % (i["id"], i["kind"], i["text"][:70], i["current"][:30], " / ".join(i["options"])))
        print("결정을 적은 뒤: python issues.py --import \"%s\" 하고 다시 실행" % XLSX)
        return 2
    print("모든 이슈에 결정이 있음")
    if not build:
        print("(--build 로 모델 생성)")
        return 0

    stage(5, "모델 생성·점검")
    subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "daehoji_column_pile_rebar.py")], check=True)
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "check_rules.py")])
    print("이어서 Rhino 빌더(rhino/12_build_column_pile_rebar.py)와 rhino/13_check_model.py 를 rhino_mcp 서버로 실행(README 8절)")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
