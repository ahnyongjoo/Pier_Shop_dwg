# -*- coding: utf-8 -*-
"""한 교각의 시공상세도 한 세트를 만든다(2026-11-17).
 ① 코핑 철근 마크별 시공상세도(rebar_detail_auto) — 입면(XZ) 철근 중 재료표 행(형식·치수·직경·본수·길이)이 같은 마크는 'C2+C3' 처럼 한 장에 합친다
 ② 코핑 전체(정면도·평면도·위치별 단면) ③ 기둥·말뚝 정면도 + 철근이 바뀌는 높이마다 평면 단면(기둥 1·2)
 ④ 목록(md)
마크·교량 이름은 코드에 없다. 사용: python rebar_detail_set.py <모델.3dm> <재료표.dxf> <샘플.dxf> <출력 폴더> <교각 이름>"""
import subprocess
import sys
from pathlib import Path

import rhino3dm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rebar_detail_auto as AUTO  # noqa: E402
import table_generic as TG  # noqa: E402


def coping_marks(model):
    m = rhino3dm.File3dm.Read(str(model))
    lay = {l.Index: l.FullPath for l in m.Layers}
    s = set()
    for o in m.Objects:
        a = o.Attributes
        if lay.get(a.LayerIndex, "").endswith("철근::중심선") and a.GetUserString("member") == "코핑":
            mk = a.GetUserString("mark") or ""
            if mk and not mk.startswith("CPL"):
                s.add(mk)
    return sorted(s, key=lambda t: (t[0], int("".join(c for c in t if c.isdigit()) or 0)))


def groups_of(model, table, marks):
    rows = {r["mark"]: r for r in TG.read_rows(table)}
    plane = {}
    for mk in marks:
        try:
            thin, med, dia = AUTO.plane_of(str(model), mk)
            plane[mk] = thin[0] if len(thin) == 1 else None
        except SystemExit:
            plane[mk] = None
    out, used = [], set()
    for mk in marks:
        if mk in used:
            continue
        g = [mk]
        r = rows.get(mk)
        if r and plane.get(mk) == 1:                              # 입면(XZ) 철근만 합친다
            for m2 in marks:
                if m2 != mk and m2 not in used and plane.get(m2) == 1 and rows.get(m2) \
                        and (r["type"], tuple(r["dims"]), r["dia"], r["n"], r["L_mm"]) == (rows[m2]["type"], tuple(rows[m2]["dims"]), rows[m2]["dia"], rows[m2]["n"], rows[m2]["L_mm"]):
                    g.append(m2)
        used.update(g)
        out.append(g)
    return out


def column_signature(model, column):
    """기둥 하나의 철근 구성(마크·직경·길이·기둥 상단 기준 높이)을 비교용으로 — 두 기둥이 같으면 한 세트로 합친다(사용자 2026-11-17)."""
    import rebar_detail_pier as RP
    bars = RP.read_bars(model, column)
    if not bars:
        return None
    top = max(max(p[2] for p in pts) for _, _, pts in bars)
    sig = []
    for mk, dia, pts in bars:
        import math
        L = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        sig.append((mk, dia, round(L / 2.0), round((max(p[2] for p in pts) - top) / 2.0), round((min(p[2] for p in pts) - top) / 2.0)))
    return sorted(sig)


def run(py, args, tag):
    r = subprocess.run([sys.executable, str(HERE / py)] + [str(a) for a in args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(__import__("os").environ, PYTHONPATH=str(HERE), PYTHONIOENCODING="utf-8"))
    last = ((r.stdout + r.stderr).strip().splitlines() or [""])[-1][:140]
    return r.returncode == 0, last


def main(model, table, sample, outdir, pier):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    marks = coping_marks(model)
    gs = groups_of(model, table, marks)
    lines = ["# %s 시공상세도 목록 (자동 생성)" % pier, "", "## 코핑 철근 마크별"]
    for g in gs:
        name = "+".join(g)
        f = out / ("%s_%s.dxf" % (pier, name))
        ok, msg = run("rebar_detail_auto.py", [model, name, sample, table, f], name)
        lines.append("- %s: %s (%s)" % (name, f.name if ok else "실패", "" if ok else msg))
        print(name, "OK" if ok else "실패 " + msg, flush=True)
    ok, msg = run("rebar_detail_coping_all.py", [model, sample, out / ("%s_코핑" % pier), "--pier", pier], "코핑 전체")
    lines += ["", "## 코핑 전체(정면도·평면도·위치별 단면)", "- %s_코핑_정면도_평면도.dxf · %s_코핑_단면.dxf  %s" % (pier, pier, "" if ok else "실패: " + msg)]
    lines += ["", "## 기둥·말뚝(정면도 + 철근이 바뀌는 높이마다 평면 단면)"]
    try:
        same = column_signature(model, 1) is not None and column_signature(model, 1) == column_signature(model, 2)
    except Exception:
        same = False
    if same:                                                     # 두 기둥의 철근 구성·길이가 같으면 한 세트(이름 "기둥1,2")
        nm_ = "%s_기둥1,2" % pier
        ok, msg = run("rebar_detail_pier.py", [model, 1, sample, out / nm_, "--pier", "%s 기둥1,2 공통" % pier], "기둥1,2")
        lines.append("- 기둥 1,2 (두 기둥 철근 구성·길이 동일 → 한 세트): %s_정면도.dxf · %s_단면.dxf  %s" % (nm_, nm_, "" if ok else "실패: " + msg))
    else:
        for c in (1, 2):
            ok, msg = run("rebar_detail_pier.py", [model, c, sample, out / ("%s_기둥%d" % (pier, c)), "--pier", pier], "기둥%d" % c)
            lines.append("- 기둥 %d: %s_기둥%d_정면도.dxf · %s_기둥%d_단면.dxf  %s" % (c, pier, c, pier, c, "" if ok else "실패: " + msg))
    (out / ("%s_시공상세도_목록.md" % pier)).write_text("\n".join(lines), encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(main(*sys.argv[1:6]))
