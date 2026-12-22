# -*- coding: utf-8 -*-
"""형상을 읽은 도면(일반도)과 철근을 읽는 도면(배근도)이 서로 다른 도면일 때, 구조읽기.json 의 도면 좌표를 배근도 좌표로 옮긴다(2026-11-16).
두 도면의 정면도에서 코핑 윗면 계단선(가장 높은 수평 선들)을 찾아 같은 모양인지(구간 길이 일치) 확인하고, 중심선 x 차이·윗면 y 차이만큼 평행이동한다.
옮기는 것: 교각 중심선 x, 코핑 윤곽(윗면·아랫면·끝·호), 기둥(말뚝) 윤곽 x·y, 구조 높이 기준(zmap 이 쓰는 yb·yc 차이는 그대로 유지되도록 같이 이동)
못 맞추면(구간 길이가 다르면) 옮기지 않고 이유를 반환한다.
사용: python register_structure.py <구조읽기.json> <배근도 dxf>"""
import json
import sys

import struct_read as S


def top_profile(path):
    T, lines, C = S.load(path)
    V = S.views(T)
    if "front" not in V:
        return None
    fx, fy = V["front"]
    cn = [l for l in lines if l["layer"] == "CS-CNTL" and abs(l["x1"] - l["x2"]) < 1 and abs(l["y1"] - l["y2"]) > 3000]
    cl = min(cn, key=lambda l: abs(l["x1"] - fx))["x1"] if cn else fx
    hl = [l for l in lines if l["layer"] == S.L_CONC and abs(l["y1"] - l["y2"]) < 1 and abs(l["x2"] - l["x1"]) > 1500 and abs((l["x1"] + l["x2"]) / 2 - cl) < 14000 and l["y1"] < fy - 1500]
    if not hl:
        return None
    ymax = max(l["y1"] for l in hl)
    top = sorted((min(l["x1"], l["x2"]) - cl, max(l["x1"], l["x2"]) - cl, l["y1"]) for l in hl if ymax - 600 <= l["y1"] <= ymax)
    return cl, top


def register(struct_json, sheet_dxf, out_json=None, tol=2.0):
    j = json.load(open(struct_json, encoding="utf-8"))
    st = j["structure"]
    ev = j["evidence"]
    cp = st.get("coping_profile_drawn")
    cl0 = ev.get("교각 중심선 x(정면도)")
    if not cp or cl0 is None:
        return dict(ok=False, why="구조읽기.json 에 코핑 윤곽·중심선이 없음")
    top0 = sorted((a - cl0, b - cl0, y) for a, b, y in cp["top"])
    pf = top_profile(sheet_dxf)
    if not pf:
        return dict(ok=False, why="배근도 정면도에서 코핑 윗면 선을 못 찾음")
    cl1, top1 = pf
    if len(top0) != len(top1) or any(abs(a0 - a1) > tol or abs(b0 - b1) > tol for (a0, b0, _), (a1, b1, _) in zip(top0, top1)):
        return dict(ok=False, why="두 도면의 코핑 윗면 계단선 구간이 다름(%s ↔ %s)" % ([(round(a), round(b)) for a, b, _ in top0][:4], [(round(a), round(b)) for a, b, _ in top1][:4]))
    dy0 = [y - top0[0][2] for _, _, y in top0]
    dy1 = [y - top1[0][2] for _, _, y in top1]
    if any(abs(p - q) > tol for p, q in zip(dy0, dy1)):
        return dict(ok=False, why="두 도면의 코핑 윗면 계단 높이 차가 다름")
    dx = cl1 - cl0
    dy = top1[0][2] - top0[0][2]
    # 좌표 이동
    ev["교각 중심선 x(정면도)"] = cl1
    cp["x_left"] += dx
    cp["x_right"] += dx
    cp["top"] = [[a + dx, b + dx, y + dy] for a, b, y in cp["top"]]
    cp["soffit"] = [[x1 + dx, y1 + dy, x2 + dx, y2 + dy] for x1, y1, x2, y2 in cp["soffit"]]
    cp["end_left"] = [[a + dy, b + dy] for a, b in cp["end_left"]]
    cp["end_right"] = [[a + dy, b + dy] for a, b in cp["end_right"]]
    for q in cp.get("arcs", []):
        q["center"] = [q["center"][0] + dx, q["center"][1] + dy]
        q["pts"] = [[p[0] + dx, p[1] + dy] for p in q["pts"]]
    for c in st.get("columns", []):
        c["center_x"] += dx
        c["x_out"] = [x + dx for x in c["x_out"]]
        c["y_top_drawn"] += dy
    yb = ev.get("기초 아래 y / 위 y(도면)")
    if yb:
        ev["기초 아래 y / 위 y(도면)"] = [yb[0] + dy, yb[1] + dy]
    ev["도면 좌표 이동"] = dict(dx=dx, dy=dy, 기준="코핑 윗면 계단선(%d구간)" % len(top0), 배근도=sheet_dxf.replace("\\", "/").split("/")[-1])
    j["issues"] = j.get("issues", [])
    json.dump(j, open(out_json or struct_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return dict(ok=True, dx=dx, dy=dy)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(register(sys.argv[1], sys.argv[2]))
