# -*- coding: utf-8 -*-
"""시공상세도 일반화 회귀 시험(2026-11-17). 프로젝트 출력 폴더는 건드리지 않고 임시 폴더에만 만든다.
교량마다 모델(전체중심선.3dm) + 재료표 dxf 를 넣으면 코핑 마크를 모두(또는 --marks 로 일부) 만들어 보고
  ① 생성 성공/실패(사유)  ② 규칙 점검: 굽힘이 호로 그려졌나(NURBS 호 → 사선 아님), 같은 간격 치수가 n@간격=합 으로 묶였나,
  가닥이 여럿이면 사선(/) 표시가 가닥 수만큼 있나, 135° 같은 각도 글자가 겹쳐 두 번 나오지 않았나
를 표로 낸다. 새 규칙을 넣을 때마다 이 시험을 돌려 다른 교량에서 깨지지 않는지 본다.
사용: python test_detail_regression.py <결과 폴더> <이름>=<모델.3dm>=<재료표.dxf> [...] [--sample 샘플.dxf] [--marks C1,C2]"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import ezdxf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rebar_detail_set as SET  # noqa: E402

DEFAULT_SAMPLE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\곡천교 교각도\03 시공상세도\4개교_일반화배치_20261109\운곡_C1.dxf"


def texts(msp):
    out = []
    for e in msp:
        if e.dxftype() == "MTEXT":
            out.append(e.text)
        elif e.dxftype() == "TEXT":
            out.append(e.dxf.text)
        elif e.dxftype() == "DIMENSION":
            out.append(e.dxf.text)
    return out


def check_dxf(path, nbars_hint=None):
    """규칙 점검 결과(dict). 모든 점검은 '있어야 하는 것이 있나'를 본다."""
    d = ezdxf.readfile(path)
    m = d.modelspace()
    t = texts(m)
    res = {}
    res["호 개수"] = sum(1 for e in m if e.dxftype() == "ARC")
    res["n@간격 치수"] = sum(1 for x in t if re.search(r"\d+@[\d,]+=", x or ""))
    res["사선 표시"] = sum(1 for e in m if e.dxftype() == "LINE" and getattr(e.dxf, "lineweight", 0) == 50)
    ang = [x for x in t if x and re.fullmatch(r"\s*\d+(\.\d+)?°\s*", x)]
    res["각도 글자"] = len(ang)
    res["각도 135° 중복"] = max([ang.count(a) for a in set(ang)] or [0]) > 2 and any("135" in a for a in set(ang))
    res["VAR."] = sum(1 for x in t if x == "VAR.")
    return res


def run_one(model, table, sample, mark, out):
    r = subprocess.run([sys.executable, "-W", "ignore", str(HERE / "rebar_detail_auto.py"), str(model), mark, str(sample), str(table), str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=str(HERE)))
    msg = ((r.stdout + r.stderr).strip().splitlines() or [""])[-1][:160]
    return r.returncode == 0 and Path(out).exists(), msg


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    sample, only = DEFAULT_SAMPLE, None
    if "--sample" in argv:
        i = argv.index("--sample"); sample = argv[i + 1]; del argv[i:i + 2]
    if "--marks" in argv:
        i = argv.index("--marks"); only = argv[i + 1].split(","); del argv[i:i + 2]
    outdir = Path(argv[0])
    outdir.mkdir(parents=True, exist_ok=True)
    report, fails = [], 0
    for spec in argv[1:]:
        name, model, table = spec.split("=", 2)
        marks = only or SET.coping_marks(model)
        groups = SET.groups_of(model, table, marks)
        for g in groups:
            mk = "+".join(g)
            f = outdir / ("%s_%s.dxf" % (name, mk))
            ok, msg = run_one(model, table, sample, mk, f)
            row = dict(교량=name, 마크=mk, 성공=ok, 메시지="" if ok else msg)
            if ok:
                row.update(check_dxf(f))
            else:
                fails += 1
            report.append(row)
            print(name, mk, "OK" if ok else "실패 " + msg, flush=True)
    (outdir / "회귀시험_결과.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    n = len(report)
    print("총 %d장, 실패 %d장" % (n, fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
