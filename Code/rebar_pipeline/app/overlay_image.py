# -*- coding: utf-8 -*-
"""도면(dxf) 위에 모델 철근 중심선을 겹친 그림을 만든다(일반 코드: 교량·마크 값을 쓰지 않는다).
배경(도면)은 (시트, 부재)마다 한 번만 그려 PNG 로 저장해 두고(캐시), 마크마다 그 위에 중심선만 그린다 → 두 번째부터 빠르다.
좌표: 도면 y = yb + (z − el0) − (끊김 보정 brk, 기둥 끝 위쪽), 도면 x = 중심선 x + 국부 x (+ 코핑이면 사교 k·y 로 u 환산)."""
import json
import math
import os
import sys

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "python"))
import rebar_tubes as RT  # noqa: E402
import rhino3dm as R  # noqa: E402

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
MEMBER_BY_PREFIX = {"B": "기초", "C": "코핑", "P": "기둥", "S": "코핑", "U": "기초"}
COLS = ["#e8590c", "#1971c2", "#2f9e44", "#ae3ec9", "#f08c00", "#0c8599", "#c2255c", "#5c940d"]


def region(S, member):
    """부재별 도면 영역(상대 x: 중심선 기준, 상대 y: 기초 아래 yb 기준)"""
    st = S["structure"]
    cl = S["evidence"]["기초 아래 y / 위 y(도면)"]
    yb, yt = cl
    cx = S["evidence"]["교각 중심선 x(정면도)"]
    if member == "기초":
        spans = st["footing"]["x_spans"]
        x0, x1 = min(a for a, b in spans) - cx, max(b for a, b in spans) - cx
        return x0 - 600, x1 + 600, -300, (yt - yb) + 500
    if member == "코핑":
        pr = st["coping_profile_drawn"]
        ys = [p[1] for p in pr["soffit"]] + [p[3] for p in pr["soffit"]] + [t[2] for t in pr["top"]]
        return pr["x_left"] - cx - 1200, pr["x_right"] - cx + 1200, min(ys) - yb - 400, max(ys) - yb + 900
    cols = st["columns"]
    ytop = cols[0]["y_top_drawn"]
    x0, x1 = min(c["x_out"][0] for c in cols) - cx, max(c["x_out"][1] for c in cols) - cx
    return x0 - 1500, x1 + 1500, (yt - yb) - 300, (ytop - yb) + 400


def background(dxf, S, member, cache_png):
    x0, x1, y0, y1 = region(S, member)
    cx = S["evidence"]["교각 중심선 x(정면도)"]
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    ext = [cx + x0, cx + x1, yb + y0, yb + y1]
    if os.path.exists(cache_png) and os.path.getmtime(cache_png) > os.path.getmtime(dxf):
        return ext
    d = ezdxf.readfile(dxf)
    fig = plt.figure(figsize=(15, 8), facecolor="#14181f")
    ax = fig.add_axes([0, 0, 1, 1])
    Frontend(RenderContext(d), MatplotlibBackend(ax)).draw_layout(d.modelspace(), finalize=False)
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_aspect("equal")
    ax.axis("off")
    os.makedirs(os.path.dirname(cache_png), exist_ok=True)
    fig.savefig(cache_png, dpi=70, facecolor="#14181f")
    plt.close(fig)
    return ext


def overlay(pier_dir, dxf, marks, out_png, title="", cache_dir=None):
    S = json.load(open(os.path.join(pier_dir, "구조읽기.json"), encoding="utf-8"))
    st = S["structure"]
    cx = S["evidence"]["교각 중심선 x(정면도)"]
    yb = S["evidence"]["기초 아래 y / 위 y(도면)"][0]
    el0 = st["EL"]["footing_bottom"]
    brk = st["break_offset_above_column"] or 0.0
    ytop_col = st["columns"][0]["y_top_drawn"]
    k = st["coping_plan"]["shear_k"]
    member = MEMBER_BY_PREFIX.get(marks[0][0], "코핑")
    cache_dir = cache_dir or os.path.join(pier_dir, "이미지캐시")
    stem = os.path.splitext(os.path.basename(dxf))[0]
    bgp = os.path.join(cache_dir, "%s_%s.png" % (stem, member))
    ext = background(dxf, S, member, bgp)
    m = R.File3dm.Read(os.path.join(pier_dir, "전체중심선.3dm"))
    lay = {l.Index: l.FullPath for l in m.Layers}
    fig = plt.figure(figsize=(13, 7), facecolor="#14181f")
    ax = fig.add_axes([0.01, 0.01, 0.98, 0.92])
    ax.imshow(np.asarray(Image.open(bgp)), extent=ext, aspect="equal", origin="upper")
    seen = {}
    for o in m.Objects:
        a = o.Attributes
        mk = a.GetUserString("mark")
        if mk not in marks or not lay[a.LayerIndex].endswith("철근::중심선"):
            continue
        try:
            pts = RT.sample(o.Geometry)
        except Exception:
            continue
        X, Y = [], []
        for x, y, z in pts:
            u = x + (k * y if member == "코핑" else 0.0)
            y1 = yb + (z - el0)
            if y1 >= ytop_col - 0.5:
                y1 -= brk
            X.append(cx + u)
            Y.append(y1)
        c = COLS[marks.index(mk) % len(COLS)]
        ax.plot(X, Y, color=c, lw=1.4, alpha=.95, label=mk if mk not in seen else None)
        seen[mk] = 1
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.legend(facecolor="#20262f", labelcolor="w", ncol=6, loc="upper center", fontsize=9)
    fig.suptitle(title or "도면(흰·자주 선) 위에 모델 철근 중심선(색) 겹침", color="w", fontsize=11)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=70, facecolor="#14181f")
    plt.close(fig)
    return out_png


def sheet_overview(dxf, out_png):
    if os.path.exists(out_png) and os.path.getmtime(out_png) > os.path.getmtime(dxf):
        return out_png
    d = ezdxf.readfile(dxf)
    fig = plt.figure(figsize=(14, 9), facecolor="#14181f")
    ax = fig.add_axes([0, 0, 1, 1])
    Frontend(RenderContext(d), MatplotlibBackend(ax)).draw_layout(d.modelspace(), finalize=False)
    ax.set_aspect("equal")
    ax.axis("off")
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=60, facecolor="#14181f")
    plt.close(fig)
    return out_png
