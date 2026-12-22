# -*- coding: utf-8 -*-
"""코핑 철근 JSON -> 코핑 철근 3dm(10b) -> 교각 콘크리트+코핑 철근(11) -> 기둥·말뚝 철근(12) -> 점검(13). Rhino 는 rhino_mcp 서버(포트 9876)로 실행.
사용: python build_model.py <수정번호> <꼬리말>   예) python build_model.py 20 DD06피복120"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dwg_to_dxf_all as RH

ROOT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar"
DATA = os.path.join(ROOT, "Code", "rebar_pipeline", "data").replace("\\", "/")
RHINO = os.path.join(ROOT, "Code", "rebar_pipeline", "rhino")
MODELS = (ROOT + r"\검토파일\대호지교_교각모델").replace("\\", "/")
COPING = (ROOT + r"\검토파일\대호지교_두부보철근").replace("\\", "/")
PIERS = ["P1", "P2", "P10", "P11", "P12"]


def run(script, head):
    code = "# -*- coding: utf-8 -*-\n" + head + "\n" + open(os.path.join(RHINO, script), encoding="utf-8").read()
    r = RH.run_code(code)
    print(script, r.get("status"), r.get("result", r.get("message", "")))
    if r.get("status") != "success":
        raise SystemExit("실패: " + script)
    return r


def main():
    n, tail = sys.argv[1], sys.argv[2]
    day = "20261104"
    cop = "%s/대호지교_두부보_철근모델_P1-P3_P5-P8공통_%s_%s.3dm" % (COPING, tail, day)
    base = "%s/대호지교_교각모델_코핑철근5개_표준층체계_수정%s_%s.3dm" % (MODELS, n, day)
    out = "%s/대호지교_교각모델_수정%s_%s_P1_P2_P10_P11_P12_%s.3dm" % (MODELS, n, tail, day)
    RH.ensure_server()
    run("10b_build_coping_f3.py", 'JSON_PATH = u"%s/daehoji_coping_bars.json"\nOUT_3DM = u"%s"' % (DATA, cop))
    run("11_build_piers.py", 'PIERS_JSON = u"%s/daehoji_piers.json"\nSTD_JSON = u"%s/layer_standard.json"\nMETA_JSON = u"%s/build_meta.json"\nOUT_3DM = u"%s"\nREBAR_3DM = u"%s"\nREBAR_PIERS = %r'
        % (DATA, DATA, DATA, base, cop, PIERS))
    run("12_build_column_pile_rebar.py", 'BARS_JSON = u"%s/daehoji_column_pile_bars.json"\nSTD_JSON = u"%s/layer_standard.json"\nSRC_3DM = u"%s"\nOUT_3DM = u"%s"' % (DATA, DATA, base, out))
    r = RH.run_code('# -*- coding: utf-8 -*-\nFN = u"%s"\nSTDJ = u"%s/layer_standard.json"\n' % (out, DATA) + open(os.path.join(RHINO, "13_check_model.py"), encoding="utf-8").read())
    print("13_check", str(r.get("result", r.get("message", "")))[:600])
    print("모델 ->", out)


if __name__ == "__main__":
    main()
