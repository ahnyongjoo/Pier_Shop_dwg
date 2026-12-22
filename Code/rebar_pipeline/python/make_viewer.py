# -*- coding: utf-8 -*-
"""02 모델 폴더(교각_표N 하위 폴더들) -> 웹 뷰어 데이터. 사용: python make_viewer.py <02 모델 폴더> <출력 폴더> [e0 n0]
출력 폴더에 model.json + viewer.html 복사. 받침 좌표가 있으면 실제 좌표로 이동(현장 원점 = 첫 교각 중심을 100 m 로 내린 값), 없으면 국부 좌표 그대로(교각을 옆으로 나란히 놓음).
열기: 앱 서버(app/app_server.py) 또는 그 폴더에서 python -m http.server."""
import glob
import json
import math
import os
import re
import shutil
import sys

import rebar_tubes as RT

sys.stdout.reconfigure(encoding="utf-8")
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
RT.ARC_N = 12
dirs = sorted((d for d in glob.glob(os.path.join(src, "교각_표*")) if os.path.exists(os.path.join(d, "전체중심선.3dm")) and os.path.exists(os.path.join(d, "구조읽기.json"))),
              key=lambda p: (int((re.search(r"표(\d+)", os.path.basename(p)) or re.search(r"(\d+)", os.path.basename(p)) or [0, 0])[1] if re.search(r"(\d+)", os.path.basename(p)) else 0), os.path.basename(p)))
if not dirs:
    print("교각 모델(전체중심선.3dm + 구조읽기.json)이 없습니다:", src)
    sys.exit(1)
e0 = float(sys.argv[3]) if len(sys.argv) > 3 else None
n0 = float(sys.argv[4]) if len(sys.argv) > 4 else None
placed = [d for d in dirs if os.path.exists(os.path.join(d, "받침좌표.json"))]
if placed and e0 is None:
    import place_pier_world as PW
    ce, cn, _, _ = PW.solve(json.load(open(os.path.join(placed[0], "받침좌표.json"), encoding="utf-8")))
    e0, n0 = math.floor(ce / 100.0) * 100.0, math.floor(cn / 100.0) * 100.0
pile_placed = [d for d in dirs if os.path.exists(os.path.join(d, "말뚝좌표.json")) and not os.path.exists(os.path.join(d, "받침좌표.json"))]
if pile_placed and e0 is None:
    q0 = json.load(open(os.path.join(pile_placed[0], "말뚝좌표.json"), encoding="utf-8"))
    e0 = math.floor((q0["left"][1] + q0["right"][1]) / 2.0 / 100.0) * 100.0
    n0 = math.floor((q0["left"][0] + q0["right"][0]) / 2.0 / 100.0) * 100.0
# 말뚝좌표·EL 이 도면에 없는 교각(철근 재료표로만 만든 교각): 좌표가 있는 이웃 교각 사이에 번호 비례로 놓는다 — 추정 위치(이름에 표시, 도면 정보 아님)
known = {}
for d_ in dirs:
    pj_ = os.path.join(d_, "말뚝좌표.json")
    if os.path.exists(pj_):
        q_ = json.load(open(pj_, encoding="utf-8"))
        sj_ = json.load(open(os.path.join(d_, "구조읽기.json"), encoding="utf-8"))
        known[int(re.sub(r"\D", "", q_["pier"]))] = dict(E=(q_["left"][1] + q_["right"][1]) / 2.0, N=(q_["left"][0] + q_["right"][0]) / 2.0,
                                                         ang=math.atan2(q_["right"][0] - q_["left"][0], q_["right"][1] - q_["left"][1]), pb=sj_["structure"]["EL"]["footing_bottom"])
def interp_pier(num):
    lo_ = max([n_ for n_ in known if n_ < num], default=None)
    hi_ = min([n_ for n_ in known if n_ > num], default=None)
    if lo_ is None or hi_ is None:
        return None
    t_ = (num - lo_) / float(hi_ - lo_)
    a_, b_ = known[lo_], known[hi_]
    return dict(E=a_["E"] + t_ * (b_["E"] - a_["E"]), N=a_["N"] + t_ * (b_["N"] - a_["N"]), ang=a_["ang"], pb=a_["pb"] + t_ * (b_["pb"] - a_["pb"]), between=(lo_, hi_))
blocks = []
estimated = {}
for k, d in enumerate(dirs, 1):
    bj = os.path.join(d, "받침좌표.json")
    if os.path.exists(bj) and not os.path.exists(os.path.join(d, "말뚝좌표.json")):
        j = json.load(open(bj, encoding="utf-8"))
        nm = "방향%d_%s" % (j["block_index"] + 1, j["pier"])
        blk = RT.pier_block(d, nm, sides=6, e0=e0, n0=n0)
    elif os.path.exists(os.path.join(d, "말뚝좌표.json")):
        nm = json.load(open(os.path.join(d, "말뚝좌표.json"), encoding="utf-8"))["pier"]          # 도면의 교각 이름(P1·P10 …)
        blk = RT.pier_block(d, nm, sides=6, e0=e0, n0=n0)
        print("  %s: 말뚝좌표 표로 배치" % nm, flush=True)
    elif e0 is not None and known and (lambda sj_: sj_["evidence"].get("변화치수 표 교각"))(json.load(open(os.path.join(d, "구조읽기.json"), encoding="utf-8"))) and interp_pier(int(re.sub(r"\D", "", json.load(open(os.path.join(d, "구조읽기.json"), encoding="utf-8"))["evidence"]["변화치수 표 교각"]))):
        sj_ = json.load(open(os.path.join(d, "구조읽기.json"), encoding="utf-8"))
        pn_ = sj_["evidence"]["변화치수 표 교각"]
        ip_ = interp_pier(int(re.sub(r"\D", "", pn_)))
        nm = "%s(위치·높이 추정)" % pn_
        blk0 = RT.pier_block(d, nm, sides=6)
        blk = (blk0[0], blk0[1], blk0[2], (ip_["ang"], (ip_["E"] - e0) * 1000.0, (ip_["N"] - n0) * 1000.0, (ip_["pb"] - sj_["structure"]["EL"]["footing_bottom"])))
        estimated[pn_] = dict(between="P%d~P%d 사이 번호 비례" % ip_["between"], E=round(ip_["E"], 3), N=round(ip_["N"], 3), PB_EL=round(ip_["pb"], 1))
        print("  %s: 도면에 좌표·EL 없음 — P%d·P%d 사이 번호 비례로 추정 배치" % (nm, ip_["between"][0], ip_["between"][1]), flush=True)
    else:
        nm = "교각%d" % k
        blk = RT.pier_block(d, nm, sides=6)
        # 받침 좌표가 없으면 교각들이 겹치므로 x 방향으로 20 m 간격 이동
        off = (k - 1) * 20000.0
        blk = (blk[0], blk[1], blk[2], (0.0, off, 0.0))
    blocks.append(blk)
    print(nm, len(blk[1]), "철근", flush=True)
if estimated:
    json.dump(estimated, open(os.path.join(out, "추정배치.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(RT.write_viewer_json(blocks, os.path.join(out, "model.json")))
shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "viewer.html"), os.path.join(out, "viewer.html"))
