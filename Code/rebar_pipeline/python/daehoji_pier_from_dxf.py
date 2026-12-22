# -*- coding: utf-8 -*-
"""대호지교 교각도(01)(P1~P2, P10~P12) DXF 에서 '말뚝좌표' 표와 '기둥 및 말뚝 변화치수 TABLE' 을 읽어 교각 구조 데이터(JSON)를 만든다.

좌표가 표에 있는 교각만 만든다(표에 없는 교각은 건너뜀).
구조 규칙(표에서 검증, 5개 교각 모두 성립):
  - EL "CL" = 기둥 윗면 = 코핑 아랫면(z=0 으로 놓은 코핑 윤곽의 가장 낮은 바닥).
  - H = H1 + H2 + 3.0 :  말뚝 H1 (PB ~ 지반고),  기둥 H2 + 3.0 (지반고 ~ CL, '기둥 콘크리트 끊어치기 H=3.0 m'),  코핑 (CL ~ CL+3.186).
  - 좌측·우측 기둥 중심 = 표의 좌측(X,Y)·우측(X,Y). 기둥·말뚝 지름·코핑 로컬 기둥 중심(s, w)·코핑 높이는 코핑구조도에서 읽는다(대호지교: 3,000, s=5,600·18,600, w=1,750, 높이 3,186).
  - 코핑 s 축 = 좌측 기둥 -> 우측 기둥 방향. Rhino 좌표 = 측량 X, Y (m -> mm), Z = 표고(mm).
"""
import json
import math
import re
import sys
import ezdxf

DXF = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교\교각원도\11. (P1~P2, P10~P12)교각도(01).dxf"
COPING_JSON = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_coping_bars.json"
OUT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\Code\rebar_pipeline\data\daehoji_piers.json"

# 기둥 지름·코핑 로컬 기둥 중심은 코핑구조도 평면도의 기둥 윤곽(호)에서 읽는다(RULES G22) — main() 에서 정함
COL_D, S_L, S_R, W_C = None, None, None, None


def mtexts(msp):
    items = []
    for e in msp:
        if e.dxftype() == "MTEXT":
            t = e.text.replace("\\P", " ")
            t = re.sub(r"\\[A-Za-z][^;]*;", "", t)
            t = re.sub(r"[{}]", "", t).strip()
            p = e.dxf.insert
            if t:
                items.append((p.x, p.y, t))
    return items


def nearest(cols, x):
    best = min(cols, key=lambda c: abs(c[0] - x))
    return best[1]


def read_tables(items):
    num = re.compile(r"^-?\d+\.\d+$")
    # 머리글 위치
    hdr_coord_y = [y for x, y, t in items if t == "NO." ]
    # 좌표표: 'X','Y' 머리글이 있는 줄(NO. 와 같은 줄 아래)
    out_c, out_v = {}, {}
    no_rows = sorted([(y, x) for x, y, t in items if t == "NO."], reverse=True)
    if len(no_rows) != 2:
        raise RuntimeError("표 머리글 'NO.' 가 2개가 아님: %d" % len(no_rows))
    (y_c, x_c), (y_v, x_v) = no_rows  # 위쪽이 좌표표, 아래쪽이 변화치수표
    # 좌표표 열: X좌 Y좌 X우 Y우 (머리글 줄 'X','Y' 4개)
    xy_hdr = sorted([(x, t) for x, y, t in items if t in ("X", "Y") and y_c - 600 < y < y_c - 100])
    cols_c = [(xy_hdr[0][0], "XL"), (xy_hdr[1][0], "YL"), (xy_hdr[2][0], "XR"), (xy_hdr[3][0], "YR")]
    # 변화치수표 열
    names = ["H", "H1", "H2", "H3-1", "H3-2", "H3-3", "H4", "H5", "H6", "H7", "지반고(EL.)", 'EL "CL"', 'EL "CR"', 'EL "PB"']
    cols_v = []
    for x, y, t in items:
        if abs(y - y_v) < 50 and t in names:
            cols_v.append((x, t))
    cols_v.sort()
    # 데이터 줄: 같은 y 의 글자 묶음, 첫 칸이 P숫자
    rows = {}
    for x, y, t in items:
        if re.match(r"^P\d+$", t):
            rows.setdefault(round(y / 5), []).append((x, y, t))
    piers_c, piers_v = {}, {}
    for k, lst in rows.items():
        (px, py, name) = lst[0]
        line = [(x, t) for x, y, t in items if abs(y - py) < 8 and num.match(t)]
        if px < x_v + 500 and abs(px - x_v) < 600:  # 변화치수표(NO. 열 x 가 비슷)
            vals = {}
            for x, t in line:
                vals[nearest(cols_v, x)] = float(t)
            piers_v[name] = vals
        elif abs(px - x_c) < 600:
            vals = {}
            for x, t in line:
                vals[nearest(cols_c, x)] = float(t)
            piers_c[name] = vals
    return piers_c, piers_v


def main():
    doc = ezdxf.readfile(DXF)
    items = mtexts(doc.modelspace())
    pc, pv = read_tables(items)
    print("좌표표:", sorted(pc), " 변화치수표:", sorted(pv))
    cop = json.load(open(COPING_JSON, encoding="utf-8"))["coping"]
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import drawing_reader as DR
    import coping_reader as CR
    global COL_D, S_L, S_R, W_C
    base = os.path.dirname(os.path.dirname(DXF)) if os.path.basename(os.path.dirname(DXF)) == "교각원도" else os.path.dirname(DXF)
    cmsp = CR.load(DR.find_dxf(base, "코핑구조도"))
    ccols, COL_D = CR.plan_columns(cmsp, CR.read_views(cmsp))
    if len(ccols) != 2 or abs(ccols[0][1] - ccols[1][1]) > 1:
        raise SystemExit("코핑 평면도 기둥 %s — 2주식 교각이 아니거나 w 가 다름(멈춤)" % ccols)
    (S_L, W_C), (S_R, _) = ccols
    COL_SPACING = (S_R - S_L) / 1000.0
    print("기둥(코핑구조도 평면도): 지름 %.0f, s %.0f / %.0f, w %.0f, 중심간격 %.3f" % (COL_D, S_L, S_R, W_C, COL_SPACING))
    COP_H = max(z for s_, z in cop["profile_s_z"])
    piers = []
    for name in sorted(pc, key=lambda s: int(s[1:])):
        if name not in pv:
            print(name, "변화치수표 없음 -> 건너뜀")
            continue
        c, v = pc[name], pv[name]
        XL, YL, XR, YR = c["XL"], c["YL"], c["XR"], c["YR"]
        dx, dy = XR - XL, YR - YL
        dist = math.hypot(dx, dy)
        u = (dx / dist, dy / dist)  # s 방향: 좌측 -> 우측 기둥
        vv = (-u[1], u[0])  # w 방향: u 를 반시계 90도
        H, H1, H2 = v["H"], v["H1"], v["H2"]
        cl, ground, pb = v['EL "CL"'], v["지반고(EL.)"], v['EL "PB"']
        chk = {
            "H=H1+H2+3.0": round(H - (H1 + H2 + 3.0), 4),
            "PB=CL-H": round(pb - (cl - H), 4),
            "기둥 중심간격(코핑 평면도 %.3f)" % COL_SPACING: round(dist - COL_SPACING, 4),
            "지반고=CL-(H2+3.0)": round(ground - (cl - (H2 + 3.0)), 4),
        }
        piers.append({
            "name": name,
            "left": [XL * 1000.0, YL * 1000.0],
            "right": [XR * 1000.0, YR * 1000.0],
            "u": list(u),
            "v": list(vv),
            "azimuth_deg": round(math.degrees(math.atan2(u[1], u[0])), 3),
            "el_cl": cl * 1000.0,
            "el_ground": ground * 1000.0,
            "el_pb": pb * 1000.0,
            "col_dia": COL_D,
            "s_left": S_L, "s_right": S_R, "w_center": W_C,
            "coping_h_center": COP_H,
            "table": v,
            "checks": chk,
        })
        print(name, "방위 %.3f° 검산 %s" % (piers[-1]["azimuth_deg"], chk))
    json.dump({"piers": piers, "coping": cop}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print("->", OUT)


if __name__ == "__main__":
    main()
