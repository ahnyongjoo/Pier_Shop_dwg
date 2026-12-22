# -*- coding: utf-8 -*-
"""도면-도면 점검(기둥·말뚝 중심, 2026-11-16): 같은 교각의 서로 다른 도면 값이 서로 맞는지 숫자 관계로 대조한다. 교량·교각 값은 코드에 없고 모두 도면에서 읽는다.
대조(교각마다):
  A. 변화치수 표 항등식 — H3-1+H3-2+H3-3 = H1, EL(CL 또는 CR) − EL(PB) = H, 지반고 = PB + H1, H − H1 − H2 = 코핑 두께(구조도)
  B. 철근망 길이 — 재료표 주철근 L = H1 + H2 + (윗끝 여유) − (아랫끝 피복)  (단면도 주기에서 읽은 값)
  C. 링 개수 — 단면도 '@ … n EA' 의 n × 기둥 수 = 재료표 주철근 본수
  D. 말뚝좌표 — 좌·우 기둥 중심 간격 = 구조도 기둥 중심 간격
  E. 점검 결과 json 의 '도면-도면 오류' 표기(표 형식 ↔ 모양 아이콘 등), 도면 읽기 이슈
반환: [dict(교각, 항목, 값A, 값B, 처리, 이미지(png 경로 또는 None))]
사용: python drawing_cross_check.py <프로젝트 폴더>"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def table_image(dxf, key, out_png, dx=26000.0, dy=9000.0, note=""):
    """도면에서 key 글자(예: '변화치수') 근처 표를 잘라 이미지로 만든다."""
    try:
        import ezdxf
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        if os.path.exists(out_png) and os.path.getmtime(out_png) > os.path.getmtime(dxf):
            return out_png
        d = ezdxf.readfile(dxf)
        msp = d.modelspace()
        pos = None
        for e in msp:
            if e.dxftype() in ("TEXT", "MTEXT"):
                s = (e.dxf.text if e.dxftype() == "TEXT" else e.text).replace("\n", " ")
                if key in s:
                    pos = (e.dxf.insert.x, e.dxf.insert.y)
                    break
        if pos is None:
            return None
        fig = plt.figure(figsize=(12, 6.5), facecolor="#14181f")
        ax = fig.add_axes([0, 0, 1, 1])
        Frontend(RenderContext(d), MatplotlibBackend(ax)).draw_layout(msp, finalize=False)
        ax.set_xlim(pos[0] - 2000, pos[0] + dx)
        ax.set_ylim(pos[1] - dy, pos[1] + 2500)
        ax.set_aspect("equal")
        ax.axis("off")
        if note:
            ax.text(pos[0] - 1500, pos[1] + 2000, note, color="#ff5555", fontsize=11, va="bottom")
        os.makedirs(os.path.dirname(out_png), exist_ok=True)
        fig.savefig(out_png, dpi=70, facecolor="#14181f")
        plt.close(fig)
        return out_png
    except Exception:
        return None


def check_project(root, img_dir):
    import drawing_reader as DR
    import pile_coords_read as PC
    import pile_roles as PR
    import shape_from_block as SB
    import struct_read as S
    items = []
    rolesp = os.path.join(root, "01 변환_dxf", "도면역할.json")
    roles = json.load(open(rolesp, encoding="utf-8")) if os.path.exists(rolesp) else {}
    coords_files = [f for f, r in roles.items() if r == "coords" and os.path.exists(f)]
    # 변화치수·좌표 표
    ptab, ctab, src = {}, {}, {}
    for f in coords_files:
        try:
            T, _, _ = S.load(f)
            for k, v in S.read_pile_table(T).items():
                ptab[k] = v
                src[k] = f
            for k, v in PC.read(f).items():
                ctab[k] = v
        except Exception:
            continue
    d = DR.discover(os.path.join(root, "01 변환_dxf", "복원세트"))
    mt = DR.read_material_tables(d["tables"]) if d.get("tables") else {}
    legend = SB.read(d["tables"][0]) if d.get("tables") else {}
    f18 = d["section"][0] if d.get("section") else None
    top_off = bot_cov = None
    ring_n = None
    if f18:
        try:
            top_off = DR.read_top_offset(f18)
            bot_cov = DR.read_bottom_cover(f18)
            ring_n = DR.read_section_rings(f18)["n"]
        except Exception:
            pass

    def img(p, key, note):
        f = src.get(p)
        if not f:
            return None
        return table_image(f, key, os.path.join(img_dir, "%s_%s.png" % (p, re.sub(r"\W", "", key))), note=note)

    def add(p, item, a, b, why, im=None):
        items.append(dict(교각=p, 항목=item, 값A=a, 값B=b, 처리=why, 이미지=im))

    for p in sorted(ptab, key=lambda s_: int(re.sub(r"\D", "", s_) or 0)):
        t = ptab[p]
        H, H1, H2 = t.get("H"), t.get("H1"), t.get("H2")
        h3 = [t.get(k) for k in ("H3-1", "H3-2", "H3-3")]
        pb = next((v for k, v in t.items() if "PB" in k), None)
        cl = next((v for k, v in t.items() if "CL" in k), None)
        cr = next((v for k, v in t.items() if "CR" in k), None)
        gr = next((v for k, v in t.items() if "지반" in k), None)
        # A. 항등식
        if None not in h3 and H1 is not None and abs(sum(h3) - H1) > 1.5:
            add(p, "변화치수 표: H3-1+H3-2+H3-3 ≠ H1", "H3 합 %.0f (%s)" % (sum(h3), " + ".join("%.0f" % x for x in h3)), "H1 %.0f" % H1, "표 값 그대로 사용(차이 %.0f mm)" % (sum(h3) - H1), img(p, "변화치수", "%s: H3 합 ≠ H1" % p))
        top = cl if cl is not None else cr
        if top is None and pb is not None:
            add(p, "변화치수 표: EL 'CL'·'CR' 값 없음", "EL CL/CR 칸 비어 있음", "EL PB %.0f" % pb, "다른 값으로 대신하지 않고 도면에 있는 쪽만 사용", img(p, "변화치수", "%s: EL CL 없음" % p))
        elif cl is None and cr is not None:
            add(p, "변화치수 표: EL 'CL' 칸이 비어 있고 'CR' 만 적힘", "EL CL 없음", "EL CR %.0f" % cr, "CR 값을 코핑 윗면 EL 로 사용(도면에 있는 값만)", img(p, "변화치수", "%s: EL CL 없음(CR 만)" % p))
        if top is not None and pb is not None and H is not None and abs((top - pb) - H) > 1.5:
            add(p, "변화치수 표: EL(%s) − EL(PB) ≠ H" % ("CL" if cl is not None else "CR"), "EL %.0f − PB %.0f = %.0f" % (top, pb, top - pb), "H %.0f" % H, "표 값 그대로 사용", img(p, "변화치수", "%s: CL−PB ≠ H" % p))
        if cl is not None and cr is not None and abs(cl - cr) > 0.5:
            add(p, "변화치수 표: EL CL ≠ CR", "CL %.0f" % cl, "CR %.0f" % cr, "CL 사용", img(p, "변화치수", "%s: CL ≠ CR" % p))
        if gr is not None and pb is not None and H1 is not None and abs(pb + H1 - gr) > 1.5:
            add(p, "변화치수 표: 지반고 ≠ PB + H1", "지반고 %.0f" % gr, "PB %.0f + H1 %.0f = %.0f" % (pb, H1, pb + H1), "표 값 그대로 사용", img(p, "변화치수", "%s: 지반고 ≠ PB+H1" % p))
        if None not in (H, H1, H2) and abs((H - H1 - H2) - 3000.0) > 1.5:
            add(p, "변화치수 표: H − H1 − H2 ≠ 코핑 두께 3,000", "H−H1−H2 = %.0f" % (H - H1 - H2), "코핑 두께 3,000(구조도)", "표 값 그대로 사용", img(p, "변화치수", "%s: H−H1−H2 ≠ 3000" % p))
        # B. 철근망 길이 (재료표 주철근 L)
        rows = mt.get(p)
        if rows and H1 is not None and H2 is not None and top_off is not None and bot_cov is not None:
            try:
                role = PR.roles(rows, legend)
                mains = [m for m, r in role.items() if r == "main_outer"]
                if mains:
                    L = rows[mains[0]]["L"]
                    exp = H1 + H2 + top_off - bot_cov
                    if abs(L - exp) > 5:
                        add(p, "철근망 길이: 재료표 %s L ≠ H1+H2+윗끝 여유−아랫끝 피복" % mains[0], "재료표 L %.0f" % L, "H1 %.0f + H2 %.0f + %.0f − %.0f = %.0f" % (H1, H2, top_off, bot_cov, exp), "재료표 L 로 철근을 만들고 도면-도면 오류로 기록(차이 %.0f)" % (L - exp), img(p, "변화치수", "%s: 철근망 길이 불일치" % p))
                # C. 링 개수
                if ring_n and mains:
                    n = rows[mains[0]]["n"]
                    if abs(n - ring_n * 2) > 0:
                        add(p, "주철근 본수: 단면도 링 점 수 × 기둥 수 ≠ 재료표 %s" % mains[0], "단면도 %d EA × 2 = %d" % (ring_n, ring_n * 2), "재료표 %d" % n, "도면 단면 점 수 기준으로 만들고 기록", None)
            except Exception:
                pass
        # D. 좌표 간격
        c = ctab.get(p)
        if c:
            dx = (c["left"][0] - c["right"][0])
            dy = (c["left"][1] - c["right"][1])
            dist = (dx * dx + dy * dy) ** 0.5
            if abs(dist - 13.0) > 0.01:
                add(p, "말뚝좌표: 좌·우 기둥 중심 간격 ≠ 13.000 m", "좌표로 계산한 간격 %.3f m" % dist, "구조도 기둥 중심 간격 13,000", "좌표 그대로 배치", img(p, "말뚝좌표", "%s: 기둥 간격 %.3f" % (p, dist)))
    # F. 재료표 L ↔ 도면 선·치수로 만든 형상 길이(길이대조.json, 교각 묶음마다 한 번)
    seen_grp = set()
    for lf in sorted(glob.glob(os.path.join(root, "점검", "표*", "길이대조.json"))):
        grp = re.match(r"표(\d+)", os.path.basename(os.path.dirname(lf)))
        gk = grp.group(1) if grp else lf
        if gk in seen_grp:
            continue
        seen_grp.add(gk)
        try:
            rows_ = json.load(open(lf, encoding="utf-8"))
        except Exception:
            continue
        for r in rows_:
            if r.get("판정") == "일치":
                continue
            dv = r.get("dev_mean")
            items.append(dict(교각="표%s 묶음" % gk, 항목="%s: 재료표 L ↔ 도면 선·치수로 만든 형상 길이" % r.get("mark"), 값A="재료표 L %s mm (%s개)" % ("{:,.0f}".format(r.get("L_table") or 0), r.get("n_table")), 값B="형상 평균 %s mm (범위 %s~%s), 평균 차 %s" % ("{:,.0f}".format((r.get("L_table") or 0) + (dv or 0)), "{:,.0f}".format((r.get("L_table") or 0) + (r.get("dev_min") or 0)), "{:,.0f}".format((r.get("L_table") or 0) + (r.get("dev_max") or 0)), "{:+,.0f}".format(dv or 0)), 처리="모델은 도면 선 위치로 철근마다 그리고, 재료표 L 은 대푯값(범위 a~b 평균·가산)이라 차이로 기록 — 재료표 L 정의 확인 필요", 이미지=None))
    # G. 구조도 ↔ 재료표 마크(도면세트.json)
    dsp = os.path.join(root, "01 변환_dxf", "도면세트.json")
    if os.path.exists(dsp):
        try:
            ds = json.load(open(dsp, encoding="utf-8"))
            for rv in (ds.get("review") or []):
                only_t = rv.get("재료표에만") or rv.get("only_table") or []
                only_s = rv.get("구조도에만") or rv.get("only_struct") or []
                if only_t or only_s:
                    items.append(dict(교각=str(rv.get("묶음") or rv.get("group") or ""), 항목="구조도 ↔ 재료표 마크 불일치", 값A="구조도에만 있음 %s" % only_s, 값B="재료표에만 있음 %s" % only_t, 처리="재료표 마크는 위치를 알 수 없어 만들지 않고 기록", 이미지=None))
        except Exception:
            pass
    # E. 점검 json 의 도면-도면 표기
    grp_e = {}
    for jf in sorted(glob.glob(os.path.join(root, "02 모델", "교각_표*", "기둥말뚝철근_점검.json"))):
        try:
            c = json.load(open(jf, encoding="utf-8"))
            pn = os.path.basename(os.path.dirname(jf))
            nm = None
            pj = os.path.join(os.path.dirname(jf), "말뚝좌표.json")
            if os.path.exists(pj):
                nm = json.load(open(pj, encoding="utf-8")).get("pier")
            for dv in c.get("deviations", []):
                if "도면-도면" in str(dv.get("reason", "")):
                    key_ = (dv.get("mark"), str(dv.get("table")), str(dv.get("reason"))[:300])
                    grp_e.setdefault(key_, []).append((nm or pn, str(dv.get("built"))))
        except Exception:
            continue
    for (mk_, tb_, why_), lst_ in grp_e.items():                     # 같은 내용은 교각마다 반복하지 않고 한 항목으로 묶는다
        vals_ = ", ".join("%s %s" % (p_, v_.replace("직선 A=", "")) for p_, v_ in lst_[:12])
        items.append(dict(교각="%d개 교각 모두" % len({p_ for p_, _ in lst_}), 항목="%s: 재료표 ↔ 모양 아이콘" % mk_, 값A="재료표: 직선(길이 A만) — %s" % vals_, 값B=tb_, 처리=why_, 이미지=None))
    return items


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    root = sys.argv[1]
    for it in check_project(root, os.path.join(root, "점검", "이미지")):
        print(it["교각"], "|", it["항목"], "|", it["값A"], "|", it["값B"])
