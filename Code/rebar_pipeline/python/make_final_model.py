# -*- coding: utf-8 -*-
"""02 모델 폴더의 교각별 모델(전체중심선.3dm + 구조.3dm)을 뷰어와 같은 좌표 변환(말뚝좌표 표/받침 좌표)으로 한 파일에 합쳐
'02 모델/최종본/<날짜_시각>_전체.3dm' 으로 저장한다(사용자 2026-11-18: 최종본 모델 파일을 자동 저장, 덮어쓰지 않고 날짜별로).
사용: python make_final_model.py <02 모델 폴더> [출력 폴더(기본 <02 모델>/최종본)]"""
import glob
import json
import math
import os
import re
import sys
import time

import rhino3dm as R

import rebar_tubes as RT

sys.stdout.reconfigure(encoding="utf-8")
EMPTY = "00000000-0000-0000-0000-000000000000"


def pier_dirs(src):
    def key(p):
        m = re.search(r"표(\d+)", os.path.basename(p)) or re.search(r"(\d+)", os.path.basename(p))
        return (int(m.group(1)) if m else 0, os.path.basename(p))
    return sorted((d for d in glob.glob(os.path.join(src, "교각_표*")) if os.path.exists(os.path.join(d, "전체중심선.3dm")) and os.path.exists(os.path.join(d, "구조읽기.json"))), key=key)


def origin(dirs):
    """뷰어(make_viewer)와 같은 현장 원점: 첫 교각 중심을 100 m 단위로 내린 값."""
    for d in dirs:
        bj, pj = os.path.join(d, "받침좌표.json"), os.path.join(d, "말뚝좌표.json")
        if os.path.exists(bj):
            import place_pier_world as PW
            ce, cn, _, _ = PW.solve(json.load(open(bj, encoding="utf-8")))
            return math.floor(ce / 100.0) * 100.0, math.floor(cn / 100.0) * 100.0
        if os.path.exists(pj):
            q = json.load(open(pj, encoding="utf-8"))
            return (math.floor((q["left"][1] + q["right"][1]) / 2.0 / 100.0) * 100.0, math.floor((q["left"][0] + q["right"][0]) / 2.0 / 100.0) * 100.0)
    return None, None


def build(src, outdir=None):
    dirs = pier_dirs(src)
    if not dirs:
        raise SystemExit("교각 모델이 없습니다: %s" % src)
    e0, n0 = origin(dirs)
    out = R.File3dm()
    out.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    n_obj = 0
    for k, d in enumerate(dirs, 1):
        pj = os.path.join(d, "말뚝좌표.json")
        bj = os.path.join(d, "받침좌표.json")
        if os.path.exists(pj):
            root = json.load(open(pj, encoding="utf-8"))["pier"]
        elif os.path.exists(bj):
            j = json.load(open(bj, encoding="utf-8"))
            root = "방향%d_%s" % (j["block_index"] + 1, j["pier"])
        else:
            root = "교각%d" % k
        xf = RT.pier_block(d, root, sides=6, concrete=False, e0=e0, n0=n0)[3] if e0 is not None else None
        tf = None
        if xf:
            rot = R.Transform.Rotation(xf[0], R.Vector3d(0, 0, 1), R.Point3d(0, 0, 0))
            tr = R.Transform.Translation(xf[1], xf[2], xf[3] if len(xf) > 3 else 0.0)
            tf = (rot, tr)
        for fn in ("구조.3dm", "전체중심선.3dm"):
            fp = os.path.join(d, fn)
            if not os.path.exists(fp):
                continue
            m = R.File3dm.Read(fp)
            if m is None:
                continue
            off = len(out.Layers)
            for l in m.Layers:
                if str(l.ParentLayerId) == EMPTY:
                    l.Name = root
                out.Layers.Add(l)
            for o in m.Objects:
                g = o.Geometry
                if tf is not None:
                    g.Transform(tf[0])
                    g.Transform(tf[1])
                a = o.Attributes
                a.LayerIndex = a.LayerIndex + off
                out.Objects.Add(g, a)
                n_obj += 1
        print("  %s 합침" % root, flush=True)
    od = outdir or os.path.join(src, "최종본")
    os.makedirs(od, exist_ok=True)
    fp = os.path.join(od, time.strftime("%Y%m%d_%H%M%S") + "_전체.3dm")
    ok = out.Write(fp, 7)
    print("최종본 모델 저장:", fp, "객체", n_obj, "OK" if ok else "실패")
    return fp


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
