# -*- coding: utf-8 -*-
"""도면에 있으나 모델에 없는 요소(drawing_inventory 미반영)를 도면 위에 빨간 상자와 번호로 표시해 PNG 로 만든다.
사용자가 '왜 도면에는 있는데 모델에 없나' 를 눈으로 확인하게 하는 도구(RULES G10 의사결정 자료). 사용: python mark_drawing_issues.py [출력폴더]"""
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = "Malgun Gothic"
matplotlib.rcParams["axes.unicode_minus"] = False
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import ezdxf
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR
import drawing_inventory as INV

OUT_DEFAULT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\DOC\04_실행\도면표기_대호지교"
# 표시할 묶음: (번호, 이름, 도면 키, 찾을 글자 정규식, 상자 여백(가로, 세로))
GROUPS = [
    ("DM-02", "스페이서 SP1·SP2 (집계표·상세)", "교각도(19)", r"SPACER|SP1|SP2|PL-50X4", (3300, 1200)),
    ("DM-01", "스페이서 간격 C.T.C 3,000", "교각도(19)", r"C\.T\.C", (1800, 700)),
    ("DM-03", "철근오름방지공 · 오름방지철판 1.8×1.8×6", "교각도(19)", r"철근오름방지공|오름방지철판|1\.800x1\.800", (3000, 1500)),
    ("DM-04/05", "용접 (4 mm) · 용접 재료표", "교각도(19)", r"용접 재료표|^용 ?접$|\(4mm\)", (2600, 1200)),
]


def render(doc, ax):
    ctx = RenderContext(doc)
    cfg = Configuration(color_policy=ColorPolicy.COLOR, background_policy=BackgroundPolicy.WHITE)
    Frontend(ctx, MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace(), finalize=True)


def positions(doc, pat):
    out = []
    for e in doc.modelspace():
        if e.dxftype() == "MTEXT":
            t = DR._clean(e.text)
            if t and re.search(pat, t):
                h = e.dxf.char_height or 150.0
                out.append((e.dxf.insert.x, e.dxf.insert.y, t, h, e.dxf.get('attachment_point', 1)))
    return out


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else OUT_DEFAULT
    os.makedirs(out_dir, exist_ok=True)
    f = DR.find_dxf(INV.BASE, "교각도(19)")
    doc = ezdxf.readfile(f)
    marks = []
    for gid, name, key, pat, (mx, my) in GROUPS:
        for x, y, t, h, ap in positions(doc, pat):
            w = max(len(t), 3) * h * 0.95 + 2 * h
            # MTEXT 삽입점 기준(1=좌상, 2=상중, 3=우상, 4=좌중, 5=중중 …)으로 글자 상자 계산
            x_left = x - (w / 2 if ap in (2, 5, 8) else w if ap in (3, 6, 9) else 0)
            y_top = y + (h * 0.7 if ap in (4, 5, 6) else h * 1.5 if ap in (7, 8, 9) else 0)
            marks.append((gid, name, x_left + w / 2, y_top - h * 0.7, t, w, h * 2.6))
    xs = [m[2] for m in marks]
    ys = [m[3] for m in marks]
    # 1) 도면 아랫부분 전체(표시 포함)
    x0, x1 = min(xs) - 5000, max(xs) + 7000
    y0, y1 = min(ys) - 3500, max(ys) + 3500
    colors = {"DM-01": "red", "DM-02": "red", "DM-03": "blue", "DM-04/05": "darkorange"}
    fig = plt.figure(figsize=(20, 20 * (y1 - y0) / (x1 - x0)), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    render(doc, ax)
    for gid, name, x, y, t, mx, my in marks:
        ax.add_patch(Rectangle((x - mx / 2, y - my / 2), mx, my, fill=False, ec=colors[gid], lw=2.5))
    seen = set()
    for gid, name, x, y, t, mx, my in marks:
        if gid in seen:
            continue
        seen.add(gid)
        ax.text(x - mx / 2, y + my / 2 + 250, "%s %s" % (gid, name), color=colors[gid], fontsize=15, fontweight="bold",
                bbox=dict(fc="white", ec=colors[gid], lw=1.5, alpha=0.9))
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.axis("off")
    p = os.path.join(out_dir, "교각도19_모델미반영_표시_전체.png")
    fig.savefig(p, facecolor="white")
    print("saved", p)
    plt.close(fig)
    # 2) 묶음별 확대
    for gid, name, key, pat, (mx, my) in GROUPS:
        ms = [m for m in marks if m[0] == gid]
        if not ms:
            continue
        gx = [m[2] for m in ms]
        gy = [m[3] for m in ms]
        a0, a1 = min(gx) - mx, max(gx) + mx
        extra = {"DM-03": 5200, "DM-04/05": 2200, "DM-02": 600, "DM-01": 900}.get(gid, 0)  # 라벨 아래 그림까지 보이게
        b0, b1 = min(gy) - my * 2.2 - extra, max(gy) + my * 2.2
        fig = plt.figure(figsize=(16, max(5, 16 * (b1 - b0) / (a1 - a0))), dpi=100)
        ax = fig.add_axes([0, 0, 1, 1])
        render(doc, ax)
        for m in ms:
            ax.add_patch(Rectangle((m[2] - mx / 2, m[3] - my / 2), mx, my, fill=False, ec=colors[gid], lw=3))
        ax.text(a0 + 100, b1 - 400, "%s  %s" % (gid, name), color=colors[gid], fontsize=20, fontweight="bold")
        ax.set_xlim(a0, a1)
        ax.set_ylim(b0, b1)
        ax.set_aspect("equal")
        ax.axis("off")
        p = os.path.join(out_dir, "%s_%s.png" % (gid.replace("/", "-"), re.sub(r"[^\w가-힣]+", "_", name)[:20]))
        fig.savefig(p, facecolor="white")
        print("saved", p)
        plt.close(fig)


if __name__ == "__main__":
    main()
