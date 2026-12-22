# -*- coding: utf-8 -*-
"""의사결정 요청 이슈마다 '도면 이미지(빨간 상자)'와 '모델 이미지'를 만들어 엑셀에서 바로 비교하게 한다(사용자 지시 2026-11-03).
1) render_sheets.py 로 그린 도면 시트 PNG 에서 이슈 위치를 잘라 빨간 상자를 그린다  2) Rhino 에서 모델 장면을 찍는다(rhino/14_issue_shots.py)
3) data/issue_images.json 에 이슈ID -> 이미지 경로를 기록(issues.write_xlsx 가 '이슈별 도면·모델 이미지' 시트에 넣는다).
사용: python make_issue_images.py <모델.3dm>"""
import json
import os
import re
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drawing_reader as DR
import dwg_to_dxf_all as RH

ROOT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar"
SHEETS = os.path.join(ROOT, "DOC", "04_실행", "도면시트_대호지교")
OUT = os.path.join(ROOT, "DOC", "04_실행", "이슈이미지_대호지교")
BASE = os.path.join(ROOT, "심수석님 검토 파일", "대호지교")
MAP = os.path.join(HERE, "..", "data", "issue_images.json")
import tempfile
import shutil
TMP = os.path.join(tempfile.gettempdir(), "dh_shots")
os.makedirs(TMP, exist_ok=True)


def sheets():
    return json.load(open(os.path.join(SHEETS, "sheets.json"), encoding="utf-8"))


def crop(sheet_key, region, boxes, out, max_w=1500):
    """sheet_key 시트에서 region=(x0,y0,x1,y1)(도면 좌표)을 잘라 boxes=[(x0,y0,x1,y1)] 를 빨간 상자로 그린다."""
    S = sheets()[sheet_key]
    im = Image.open(S["png"]).convert("RGB")
    sx = S["w"] / (S["x1"] - S["x0"])
    sy = S["h"] / (S["y1"] - S["y0"])

    def px(x, y):
        return (x - S["x0"]) * sx, (S["y1"] - y) * sy

    ax, ay = px(region[0], region[3])
    bx, by = px(region[2], region[1])
    if bx <= ax + 5 or by <= ay + 5 or ax < -5 or ay < -5 or bx > S["w"] + 5 or by > S["h"] + 5:
        print("영역이 시트 밖:", sheet_key, region, "시트", round(S["x0"]), round(S["y0"]), round(S["x1"]), round(S["y1"]))
        ax, ay, bx, by = max(0, ax), max(0, ay), min(S["w"], bx), min(S["h"], by)
        if bx <= ax + 5 or by <= ay + 5:
            return None
    c = im.crop((int(ax), int(ay), int(bx), int(by)))
    dr = ImageDraw.Draw(c)
    for (x0, y0, x1, y1) in boxes:
        p0 = px(x0, y1)
        p1 = px(x1, y0)
        dr.rectangle([p0[0] - ax, p0[1] - ay, p1[0] - ax, p1[1] - ay], outline=(255, 0, 0), width=4)
    if c.width > max_w:
        c = c.resize((max_w, int(c.height * max_w / c.width)))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    c.save(out)
    return out


def text_pos(key, pat):
    f = DR.find_dxf(BASE, key)
    _, it = DR._mtexts(f)
    return [(x, y, t) for x, y, t in it if re.search(pat, t)]


def main():
    model = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    pj = json.load(open(os.path.join(HERE, "..", "data", "daehoji_piers.json"), encoding="utf-8"))["piers"]
    P = {p["name"]: p for p in pj}
    bars = {p["name"]: p for p in json.load(open(os.path.join(HERE, "..", "data", "daehoji_column_pile_bars.json"), encoding="utf-8"))["piers"]}

    def colx(nm, side="left"):
        return P[nm][side][0]

    def coly(nm, side="left"):
        return P[nm][side][1]

    def zof(nm, mark):
        for b in bars[nm]["cols"][0]["bars"]:
            if b["mark"] == mark:
                return b["c"][2] if "c" in b else b["pts"][1][2]

    img = {}  # id -> {"도면": [...], "모델": [...]}
    d19 = "교각도(19)"
    d18 = "교각도(18)"
    d20 = "교각도(20)"
    d21 = "교각도(21)"
    d16 = "교각도(16)"
    d17 = "교각도(17)"
    d01 = "교각도(01)"

    def D(i, sheet, region, boxes, tag):
        if "--model-only" in sys.argv:
            img.setdefault(i, {"도면": [], "모델": []})
            return
        pth = crop(sheet, region, boxes, os.path.join(OUT, "%s_도면_%s.png" % (i, tag)))
        img.setdefault(i, {"도면": [], "모델": []})
        if pth:
            img[i]["도면"].append(pth)

    # ---- 도면 이미지 ----
    D("DD-01", d19, (-35500, 9100, -15800, 9700), [(-17200, 9250, -16200, 9560)], "변화치수표N5")
    D("DD-01", d21, (-2400, -3400, 19000, -2400), [(-1700, -3150, 17000, -2650)], "재료표P5")
    D("DD-02", d18, (-12000, 7700, -6500, 9400), [(-9400, 8500, -8300, 9200)], "주기N1")
    hs = text_pos(d01, r"^H$")
    D("DD-03", d19, (-35500, 15300, -15800, 16700), [(-33500, 15900, -32300, 16500)], "철근표H")
    D("DD-03", d01, (hs[0][0] - 3000, hs[0][1] - 9000, hs[0][0] + 20000, hs[0][1] + 1600), [(hs[0][0] - 700, hs[0][1] - 5000, hs[0][0] + 900, hs[0][1] + 400)], "구조H")
    D("DD-04", d17, (-28500, 3300, -1500, 6200), [(-4600, 3400, -1500, 6200)], "표길이C12-C19")
    D("DD-05", d18, (-19800, -6200, -15200, -2600), [(-18300, -5300, -17200, -3800)], "정면도@127")
    D("DD-05", d18, (12400, 5600, 18000, 6600), [(15200, 5700, 17300, 6300)], "단면@140")
    D("DD-06", d16, (-15600, -8400, 11800, -3900), [(-15000, -5500, 9400, -4300)], "코핑정면도_윗변피복")
    D("DD-07", d18, (12300, 5900, 16600, 10100), [(12300, 5900, 16600, 10100)], "단면AA")
    D("DD-09", d17, (-28500, -4300, -13500, -600), [(-28200, -3850, -14000, -950)], "재료표C19-C24")
    D("DD-09", d16, (-15600, -8400, 11800, -3900), [(-15200, -7700, -13000, -4300), (7300, -7700, 9500, -4300)], "코핑정면도_양끝")
    D("DD-08", d18, (-14500, 4000, -6000, 12500), [(-14500, 8200, -6000, 11200)], "정면도_철근망윗끝")
    D("AS-01", d18, (12300, 5900, 18600, 10100), [(12300, 5900, 18600, 10100)], "단면링")
    D("AS-02", d20, (-13500, 4300, -1000, 7700), [(-13500, 4300, -1000, 7700)], "재료표P1P2")
    D("AS-03", d20, (31200, -21800, 37400, -16000), [(31200, -21800, 37400, -16000)], "상세VII")
    D("AS-04", d20, (25200, -21800, 31300, -16000), [(25200, -21800, 31300, -16000)], "상세VI")
    D("AS-06", d19, (3300, 9000, 20800, 17500), [(3300, 9000, 20800, 17500)], "저부철근상세도")
    D("AS-14", d18, (-14500, 4000, -6000, 12500), [(-14500, 4000, -6000, 12500)], "정면도상부구간")
    D("AS-14", d18, (-14500, -21000, -6000, -16000), [(-14500, -21000, -6000, -16000)], "정면도하부구간")

    # ---- 모델 장면 ----
    shots = []

    def M(i, tag, pier, marks, view, box, **kw):
        out = os.path.join(OUT, "%s_모델_%s.png" % (i, tag)).replace("\\", "/")
        tmp = os.path.join(TMP, "shot_%02d.png" % len(shots)).replace("\\", "/")  # IronPython 은 한글 경로에 저장 못 하므로 영문 임시 경로에 찍고 복사
        s = dict(out=tmp, final=out, pier=pier, marks=marks, view=view, box=box)
        s.update(kw)
        shots.append(s)
        img.setdefault(i, {"도면": [], "모델": []})["모델"].append(out)

    def fbox(nm, side, zlo, zhi, half=3200):
        x = colx(nm, side)
        return [x - half, -50, zlo, x + half, 50, zhi]

    def tbox(nm, side, half=1900):
        x, y = colx(nm, side), coly(nm, side)
        return [x - half, y - half, 0, x + half, y + half, 0]

    p1, p11n = P["P1"], P["P11"]
    M("DD-01", "P5곳수_아랫끝", "P11", ["P5", "P1"], "Front", fbox("P11", "left", bars["P11"]["zb"] - 300, bars["P11"]["zb"] + 5600, 4500))
    M("DD-02", "상부구간", "P1", ["P3", "P3-1", "P3-2"], "Front", fbox("P1", "left", p1["el_cl"] - 4000, p1["el_cl"] + 1800, 4500))
    M("DD-03", "기둥상부", "P1", ["P1"], "Front", [p1["left"][0] - 3500, -50, p1["el_cl"] - 13500, p1["left"][0] + 20500, 50, p1["el_cl"] + 2000], concrete=True, coping=True, mode="Ghosted")
    M("DD-04", "P10코핑", "P10", ["P1"], "Front", [P["P10"]["left"][0] - 8000, -50, P["P10"]["el_cl"] - 600, P["P10"]["left"][0] + 6000, 50, P["P10"]["el_cl"] + 3800], coping=True, size=[1500, 800])
    M("DD-05", "링단면", "P1", ["P1", "P2", "P3"], "Top", tbox("P1", "left"), zslice=zof("P1", "P3") or 0)
    M("DD-06", "P10코핑스터럽", "P10", ["P1"], "Front", [P["P10"]["left"][0] - 3000, -50, P["P10"]["el_cl"] + 1500, P["P10"]["left"][0] + 9000, 50, P["P10"]["el_cl"] + 3800], coping=True, size=[1500, 700])
    M("DD-07", "피복단면", "P1", ["P1", "P2", "P3", "P3-2"], "Top", tbox("P1", "left"), concrete=True, mode="Ghosted", zslice=zof("P1", "P3") or 0)
    cm = ["C19", "C20", "C21", "C22", "C23", "C24"]
    x10, y10, z10 = P["P10"]["left"][0], P["P10"]["left"][1], P["P10"]["el_cl"]
    M("DD-09", "P10코핑_띠갈고리_정면", "P10", ["P1"], "Front", [x10 - 3000, -50, z10 - 600, x10 + 9000, 50, z10 + 3800], coping=True, coping_marks=cm, size=[1500, 700], mode="Ghosted")
    M("DD-09", "P10코핑_띠갈고리_평면", "P10", ["P1"], "Top", [x10 - 3000, y10 - 2600, 0, x10 + 9000, y10 + 2600, 0], coping=True, coping_marks=cm, size=[1500, 700], mode="Ghosted")
    M("DD-08", "철근망윗끝", "P1", ["P1", "P2", "P3", "P3-1", "P3-2", "P5"], "Front", fbox("P1", "left", p1["el_cl"] - 2800, p1["el_cl"] + 1800, 4500), concrete=True, coping=True, mode="Ghosted")
    M("AS-01", "링순서", "P1", ["P1", "P2"], "Top", tbox("P1", "left"), zslice=P["P1"]["el_cl"] - 3000)
    M("AS-02", "P1P2아랫끝", "P1", ["P1", "P2"], "Front", fbox("P1", "left", bars["P1"]["zb"] - 300, bars["P1"]["zb"] + 1500, 1700), size=[1400, 700])
    M("AS-03", "P3-2이음", "P1", ["P3-2"], "Top", tbox("P1", "left"), zslice=zof("P1", "P3-2"))
    M("AS-04", "P3-1원", "P1", ["P3-1"], "Top", tbox("P1", "left"), zslice=[b for b in bars["P1"]["cols"][0]["bars"] if b["mark"] == "P3-1"][0]["c"][2])
    M("AS-06", "저부철근", "P1", ["P1", "P2", "P4", "P6"], "Front", fbox("P1", "left", bars["P1"]["zb"] - 300, bars["P1"]["zb"] + 2200, 1900), size=[1400, 800])
    M("AS-14", "연장구간_상부", "P1", ["P3", "P3-1", "P3-2", "P5"], "Front", fbox("P1", "left", p1["el_cl"] - 4300, p1["el_cl"] + 1500, 4500))
    # 중복 이슈: DD-08 은 이미 만든 이미지 사용
    sj = os.path.join(OUT, "shots.json")
    json.dump(shots, open(sj, "w", encoding="utf-8"), ensure_ascii=False)
    if "--crops-only" in sys.argv:  # 모델 이미지는 이미 있음
        json.dump(img, open(MAP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("crops only ->", OUT)
        return
    RH.ensure_server()
    code = "# -*- coding: utf-8 -*-\nMODEL = u\"%s\"\nSHOTS_JSON = u\"%s\"\n" % (model.replace("\\", "/"), sj.replace("\\", "/"))
    code += open(os.path.join(HERE, "..", "rhino", "14_issue_shots.py"), encoding="utf-8").read()
    r = RH.run_code(code)
    print(r.get("status"), r.get("result", r.get("message", "")))
    for s in shots:
        if os.path.exists(s["out"]):
            shutil.copy(s["out"], s["final"])
    json.dump(img, open(MAP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("images ->", OUT, len(img), "issues")


if __name__ == "__main__":
    main()
