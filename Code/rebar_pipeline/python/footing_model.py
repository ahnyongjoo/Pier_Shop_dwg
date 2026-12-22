# -*- coding: utf-8 -*-
"""기초 철근 모델 작성(RULES G24-n). footing_gen.compute() 결과 + 재료표 -> .3dm (rhino3dm, Rhino 서버 불필요).
  - 지원 형식: 표에서 역산된 길이 공식이 '확정'(행 2개 이상)이고 모양이 직선 + 양끝 같은 방향 다리(A+2B) 또는 직선(A)인 것.
    다리 = 바깥 겹 반대쪽 면(아래 겹은 위로, 위 겹은 아래로) 길이 B. 그 밖의 형식은 만들지 않고 목록으로 보고.
  - 직선 구간마다 원통(파이프) 하나, 중심선은 폴리라인으로 따로. 굽힘 반올림(필렛)은 이 단계에서 하지 않음(꺾인 점에서 원통이 만남).
  - 좌표: 기초 평면 중심 = (0,0), 기초 아래면 z=0 (운곡교 기존 모델 P1-FT 와 맞추려면 이동만 필요).
  - 층: 기초철근::<마크>, 중심선::<마크>.  속성: mark, dia, type, side, spacing, n.
사용: python footing_model.py <도면폴더> <출력.3dm>"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rhino3dm as R
import footing_gen as FG
import shape_from_table as SFT
import text_table_reader as TT
import drawing_reader as DR
import glob
import collections

MODEL = None
LAYER_FN = None


def positions(v, W, H):
    """한 마크의 철근 위치: 방향 가로 = 길이가 x 방향, y 방향으로 n 개 펼침."""
    n = v["n"]
    sp = v["spread"] / (n - 1) if n > 1 else 0.0
    return [-v["spread"] / 2.0 + i * sp for i in range(n)]


def leg_of(r, sol):
    """지원하는 모양인지: 'straight' | 'legs'(A+2B) | None"""
    if sol == {"A": 1}:
        return "straight", 0.0
    if sol == {"A": 1, "B": 2}:
        return "legs", TT.dim_mm(r["dims"].get("B"))
    if sol == {"A": 2, "B": 2}:
        return "ring", TT.dim_mm(r["dims"].get("B"))   # 닫힌 직사각 고리 A x B
    return None, 0.0


def add_cyl(p0, p1, dia, mk, i, j, r, side=""):
    axis = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    ln = math.sqrt(axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2)
    if ln < 1e-6:
        return
    br = R.Brep.CreateFromCylinder(R.Cylinder(R.Circle(R.Point3d(0, 0, 0), dia / 2.0), ln), True, True)
    uz = axis[2] / ln
    ang = math.acos(max(-1.0, min(1.0, uz)))
    if ang > 1e-9:
        rx, ry = -axis[1] / ln, axis[0] / ln
        if math.hypot(rx, ry) < 1e-9:
            rx, ry = 1.0, 0.0
        br.Transform(R.Transform.Rotation(ang, R.Vector3d(rx, ry, 0.0), R.Point3d(0, 0, 0)))
    br.Translate(R.Vector3d(*p0))
    at = R.ObjectAttributes()
    at.Name = "%s-R-%d-%d" % (mk, i, j)
    at.LayerIndex = LAYER_FN("기초철근::" + mk)
    for k_, v_ in (("mark", mk), ("dia", "S%d" % dia), ("type", r["type"]), ("side", side)):
        at.SetUserString(k_, v_)
    MODEL.Objects.AddBrep(br, at)


def build(folder, out):
    res, skipped, info = FG.compute(folder)
    paths = [p for p in sorted(glob.glob(os.path.join(folder, "*.dxf"))) if DR.classify_dxf(p) == "tables_text"]
    rows = []
    for p in paths:
        rows += TT.read_tables(p)
    sol = SFT.solve(rows)
    byrow = {r["mark"]: r for r in rows}
    m = R.File3dm()
    m.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
    layers = {}
    global MODEL, LAYER_FN
    MODEL = m

    def layer(name):
        if name not in layers:
            l = R.Layer()
            l.Name = name
            layers[name] = m.Layers.Add(l)
        return layers[name]

    LAYER_FN = layer
    W, H, T = info["W"], info["H"], info["T"]
    # 기초 윤곽(상자) — 참고용
    box = R.Brep.CreateFromBox(R.Box(R.BoundingBox(R.Point3d(-W / 2, -H / 2, 0), R.Point3d(W / 2, H / 2, T))))
    at = R.ObjectAttributes()
    at.Name = "FT"
    at.LayerIndex = layer("기초")
    m.Objects.AddBrep(box, at)
    rows_d, plan_d, marks_dots, dot_marks, secs = FG.read(folder)
    fb = FG.section_of(secs, min(W, H))[0]
    weak = []
    done, notdone = {}, dict(skipped)
    total = 0
    for mk, v in sorted(res.items(), key=lambda kv: (kv[0][0], int(kv[0][1:]))):
        r = byrow[mk]
        s = sol.get(r["type"])
        kind, B = (None, 0.0)
        if s and (s["verdict"] == "확정" or s["verdict"].startswith("약함")):   # 약함 = 표 행 1개 (직선·다리·고리 세 모양만 허용, 보고에 표시)
            kind, B = leg_of(r, s["solutions"][0])
        if kind is None:
            notdone[mk] = "형식 %s: 길이 공식 %s -> 모양 미지원" % (r["type"], s["verdict"] if s else "없음")
            continue
        if s["verdict"].startswith("약함"):
            weak.append(mk)
        z, A, dia = v["z"], v["A"], v["dia"]
        if kind == "ring":
            own = {d for d in marks_dots[mk] if min(dot_marks[d], key=lambda q: (len(marks_dots[q]), q)) == mk}
            cols = collections.defaultdict(list)
            for f, x, y in own:
                cols[(f, x)].append(y)
            diffs = collections.Counter()
            for ys in cols.values():
                ys = sorted(ys)
                for a_, b_ in zip(ys, ys[1:]):
                    diffs[round((b_ - a_) / 5) * 5] += 1
            if not diffs:
                notdone[mk] = "고리: 세로 점 간격 못 읽음"
                continue
            sp = diffs.most_common(1)[0][0]
            z0 = min(y for f, x, y in own) - fb
            Bd = B
            ax, ay = (A, Bd) if v["dir"] == "가로" else (Bd, A)
            for i in range(v["n"]):
                zz = z0 + i * sp
                rect = [(-ax / 2, -ay / 2), (ax / 2, -ay / 2), (ax / 2, ay / 2), (-ax / 2, ay / 2), (-ax / 2, -ay / 2)]
                pts = [(p[0], p[1], zz) for p in rect]
                pl = R.Polyline(len(pts))
                for p in pts:
                    pl.Add(*p)
                at = R.ObjectAttributes()
                at.Name = "%s-RC-%d" % (mk, i)
                at.LayerIndex = layer("중심선::" + mk)
                for k_, v_ in (("mark", mk), ("dia", "S%d" % dia), ("type", r["type"]), ("n", str(v["n"]))):
                    at.SetUserString(k_, v_)
                m.Objects.AddCurve(pl.ToPolylineCurve(), at)
                for j in range(4):
                    add_cyl(pts[j], pts[j + 1], dia, mk, i, j, r)
            done[mk] = v["n"]
            total += v["n"]
            continue
        zleg = z + B if v["side"] == "아래" else z - B
        for off in positions(v, W, H):
            if v["dir"] == "가로":
                a, b = (-A / 2, off), (A / 2, off)
            else:
                a, b = (off, -A / 2), (off, A / 2)
            pts = [(a[0], a[1], z), (b[0], b[1], z)]
            if kind == "legs":
                pts = [(a[0], a[1], zleg)] + pts + [(b[0], b[1], zleg)]
            pl = R.Polyline(len(pts))
            for p in pts:
                pl.Add(*p)
            crv = pl.ToPolylineCurve()
            for tag, geom_layer in (("RC", "중심선::" + mk),):
                at = R.ObjectAttributes()
                at.Name = "%s-RC-%d" % (mk, done.get(mk, 0))
                at.LayerIndex = layer(geom_layer)
                for k_, v_ in (("mark", mk), ("dia", "S%d" % dia), ("type", r["type"]), ("side", v["side"]), ("n", str(v["n"]))):
                    at.SetUserString(k_, v_)
                m.Objects.AddCurve(crv, at)
            for i in range(len(pts) - 1):
                p0, p1 = R.Point3d(*pts[i]), R.Point3d(*pts[i + 1])
                axis = R.Vector3d(p1.X - p0.X, p1.Y - p0.Y, p1.Z - p0.Z)
                ln = math.sqrt(axis.X ** 2 + axis.Y ** 2 + axis.Z ** 2)
                if ln < 1e-6:
                    continue
                br = R.Brep.CreateFromCylinder(R.Cylinder(R.Circle(R.Point3d(0, 0, 0), dia / 2.0), ln), True, True)
                ux, uy, uz = axis.X / ln, axis.Y / ln, axis.Z / ln
                ang = math.acos(max(-1.0, min(1.0, uz)))
                if ang > 1e-9:
                    rx, ry = -uy, ux   # z축 x 방향
                    if math.hypot(rx, ry) < 1e-9:
                        rx, ry = 1.0, 0.0
                    br.Transform(R.Transform.Rotation(ang, R.Vector3d(rx, ry, 0.0), R.Point3d(0, 0, 0)))
                br.Translate(R.Vector3d(p0.X, p0.Y, p0.Z))
                at = R.ObjectAttributes()
                at.Name = "%s-R-%d-%d" % (mk, done.get(mk, 0), i)
                at.LayerIndex = layer("기초철근::" + mk)
                for k_, v_ in (("mark", mk), ("dia", "S%d" % dia), ("type", r["type"]), ("side", v["side"])):
                    at.SetUserString(k_, v_)
                m.Objects.AddBrep(br, at)
            done[mk] = done.get(mk, 0) + 1
            total += 1
    if not m.Write(out, 7):
        raise SystemExit("모델 저장 실패(파일이 열려 있을 수 있음): %s" % out)
    return done, notdone, total, info, weak


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    done, notdone, total, info, weak = build(sys.argv[1], sys.argv[2])
    print("약함(표 행 1개) 형식으로 만든 마크:", weak)
    print("기초", info)
    print("만든 마크:", {k: v for k, v in done.items()}, "철근 본수", total)
    for k, v in notdone.items():
        print("못 만든 마크", k, v)
