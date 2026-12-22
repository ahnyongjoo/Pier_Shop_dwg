# -*- coding: utf-8 -*-
"""대호지교 도면(교각도 01·16~21) 시트를 한 번씩 크게 PNG 로 그려 둔다(이슈별 도면 이미지를 여기서 잘라 쓴다). 좌표 변환 정보를 json 으로 저장.
사용: python render_sheets.py [출력폴더]  (시트당 1~3분 걸릴 수 있음)"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = "Malgun Gothic"
matplotlib.rcParams["axes.unicode_minus"] = False
import matplotlib.pyplot as plt
import ezdxf
from ezdxf import bbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR

BASE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"
OUT = sys.argv[1] if len(sys.argv) > 1 else r"D:\★Pier 자료\pier_v1\Pier_T_rebar\DOC\04_실행\도면시트_대호지교"
KEYS = ["교각도(01)", "교각도(16)", "교각도(17)", "교각도(18)", "교각도(19)", "교각도(20)", "교각도(21)"]
MM_PER_PX = 6.0  # 1 px = 8 mm (글자 높이 150 mm ≈ 19 px)


def main():
    os.makedirs(OUT, exist_ok=True)
    info = {}
    for key in KEYS:
        f = DR.find_dxf(BASE, key)
        doc = ezdxf.readfile(f)
        msp = doc.modelspace()
        # 도면 틀(테두리) 안만: 가장 큰 사각형 대신 글자·선 전체 extents 사용
        # 이상값(도면에서 멀리 떨어진 객체)을 걸러 실제 도면 범위를 구한다: 객체 대표점의 0.3~99.7 백분위 + 여백
        xs, ys = [], []
        for e in msp:
            t = e.dxftype()
            try:
                if t == "LINE":
                    pts = [e.dxf.start, e.dxf.end]
                elif t in ("INSERT", "MTEXT", "TEXT"):
                    pts = [e.dxf.insert]
                elif t in ("CIRCLE", "ARC"):
                    pts = [e.dxf.center]
                else:
                    continue
            except Exception:
                continue
            for q in pts:
                xs.append(q.x)
                ys.append(q.y)
        xs.sort()
        ys.sort()
        mx, my = xs[len(xs) // 2], ys[len(ys) // 2]  # 중앙값에서 120 m 이상 떨어진 객체만 이상값으로 보고 제외
        keep = [(x, y) for x, y in zip(xs, ys) if abs(x - mx) < 120000.0 and abs(y - my) < 120000.0]
        kx = [k[0] for k in keep]
        ky = [k[1] for k in keep]
        x0, x1 = min(kx) - 1500.0, max(kx) + 1500.0
        y0, y1 = min(ky) - 1500.0, max(ky) + 1500.0
        w, h = (x1 - x0) / MM_PER_PX, (y1 - y0) / MM_PER_PX
        scale = min(1.0, 16000.0 / max(w, h))
        w, h = w * scale, h * scale
        fig = plt.figure(figsize=(w / 100.0, h / 100.0), dpi=100)
        ax = fig.add_axes([0, 0, 1, 1])
        ctx = RenderContext(doc)
        cfg = Configuration(color_policy=ColorPolicy.COLOR, background_policy=BackgroundPolicy.WHITE)
        Frontend(ctx, MatplotlibBackend(ax, adjust_figure=False), config=cfg).draw_layout(msp, finalize=True)
        ax.set_xlim(x0, x1)  # 창 밖 객체는 잘려서 보이지 않는다
        ax.set_ylim(y0, y1)
        ax.set_aspect("auto")
        ax.axis("off")
        p = os.path.join(OUT, key.replace("(", "").replace(")", "") + ".png")
        fig.savefig(p, dpi=100, facecolor="white")
        plt.close(fig)
        info[key] = dict(png=p, x0=x0, y0=y0, x1=x1, y1=y1, w=int(w), h=int(h))
        print("saved", p, int(w), int(h), flush=True)
        json.dump(info, open(os.path.join(OUT, "sheets.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
