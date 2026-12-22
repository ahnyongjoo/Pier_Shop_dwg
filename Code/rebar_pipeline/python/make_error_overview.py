# -*- coding: utf-8 -*-
"""'도면 오류로 인한 모델 오류'(issues.DRAWING_ERRORS) 마다 도면 원래 상태(왼쪽)와 모델(오른쪽)을 한 장에 놓고 설명을 붙인 이미지를 만든다(사용자 지시 2026-11-04).
입력: data/issue_images.json (make_issue_images.py 결과). 출력: DOC/04_실행/도면오류_한눈에_대호지교/<ID>_한눈에.png + 엑셀 시트 '도면 오류 한눈에'."""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import issues as IS

ROOT = r"D:\★Pier 자료\pier_v1\Pier_T_rebar"
OUT = os.path.join(ROOT, "DOC", "04_실행", "도면오류_한눈에_대호지교")
MAP = os.path.join(HERE, "..", "data", "issue_images.json")
FONT = r"C:\Windows\Fonts\malgun.ttf"
FONTB = r"C:\Windows\Fonts\malgunbd.ttf"
W = 2400
PAD = 30


def wrap(dr, text, font, width):
    lines, cur = [], ""
    for ch in text:
        if dr.textlength(cur + ch, font=font) > width:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def fit(paths, w, h):
    """이미지 여러 장을 세로로 쌓아 w x h 안에 맞춘다."""
    ims = [Image.open(p).convert("RGB") for p in paths if os.path.exists(p)]
    if not ims:
        return Image.new("RGB", (w, h), (235, 235, 235))
    each = (h - (len(ims) - 1) * 10) // len(ims)
    tiles = []
    for im in ims:
        r = min(w / im.width, each / im.height)
        tiles.append(im.resize((max(1, int(im.width * r)), max(1, int(im.height * r)))))
    canvas = Image.new("RGB", (w, h), (255, 255, 255))
    y = 0
    for t in tiles:
        canvas.paste(t, ((w - t.width) // 2, y))
        y += t.height + 10
    return canvas


def make(i, item, img):
    f = ImageFont.truetype(FONT, 34)
    fb = ImageFont.truetype(FONTB, 44)
    fs = ImageFont.truetype(FONT, 30)
    colw = (W - 3 * PAD) // 2
    imh = 900
    tmp = Image.new("RGB", (W, 10))
    dr = ImageDraw.Draw(tmp)
    tbl = i in IS.TABLE_ERRORS
    usr = i in IS.SEED and i not in IS.DRAWING_ERRORS and not tbl
    if usr:
        v = IS.SEED[i]
        blocks = [("도면이 말하는 것(원래 상태)", item["text"] + "  [근거: " + item["source"] + "]", (20, 90, 160)),
                  ("사용자 결정", v[0], (30, 120, 60)),
                  ("모델", "결정대로 생성(수정20)", (30, 120, 60)),
                  ("처리", "결정(" + v[1] + ")을 따름 — 도면 오류 아님", (90, 90, 90))]
    else:
        cur, wrong = (IS.TABLE_ERRORS if tbl else IS.DRAWING_ERRORS)[i]
    if usr:
        pass
    elif tbl:
        blocks = [("도면이 말하는 것(원래 상태)", item["text"] + "  [근거: " + item["source"] + "]", (20, 90, 160)),
                  ("모델 처리", cur, (30, 120, 60)),
                  ("재료표 길이가 잘못 산정됨", wrong, (190, 40, 40)),
                  ("처리", "피복 120 이 길이보다 우선(사용자 지시 2026-11-04) — 모델은 피복에 맞추고 표와의 차이를 기록", (90, 90, 90))]
    else:
        blocks = [("도면이 말하는 것(원래 상태)", item["text"] + "  [근거: " + item["source"] + "]", (20, 90, 160)),
                  ("그렇게 그리게 된 모델", "도면(재료표)대로 생성: " + cur, (30, 120, 60)),
                  ("그래서 모델에서 틀린 점", wrong, (190, 40, 40)),
                  ("처리", "도면대로 진행·기록(사용자 지시 2026-11-03) — 다시 묻지 않음", (90, 90, 90))]
    th = 0
    wrapped = []
    for head, body, col in blocks:
        ls = wrap(dr, body, f, W - 2 * PAD)
        wrapped.append((head, ls, col))
        th += 52 + len(ls) * 46 + 14
    H = PAD + 70 + 50 + imh + 20 + th + PAD
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 70 + PAD], fill=(40, 40, 40))
    d.text((PAD, PAD // 2), ("%s  재료표 길이 오류(피복 120 우선)" if i in IS.TABLE_ERRORS else ("%s  사용자 결정" if i in IS.SEED and i not in IS.DRAWING_ERRORS else "%s  도면 오류로 인한 모델 오류")) % i, font=fb, fill=(255, 255, 255))
    y = PAD + 70
    d.text((PAD, y), "◀ 도면 원래 상태", font=fs, fill=(20, 90, 160))
    d.text((PAD * 2 + colw, y), "모델(수정20) ▶", font=fs, fill=(30, 120, 60))
    y += 50
    im.paste(fit(img.get("도면", []), colw, imh), (PAD, y))
    im.paste(fit(img.get("모델", []), colw, imh), (PAD * 2 + colw, y))
    d.rectangle([PAD - 2, y - 2, PAD + colw + 2, y + imh + 2], outline=(20, 90, 160), width=3)
    d.rectangle([PAD * 2 + colw - 2, y - 2, PAD * 2 + 2 * colw + 2, y + imh + 2], outline=(30, 120, 60), width=3)
    y += imh + 20
    for head, ls, col in wrapped:
        d.text((PAD, y), "■ " + head, font=fs, fill=col)
        y += 52
        for ln in ls:
            d.text((PAD + 20, y), ln, font=f, fill=(20, 20, 20))
            y += 46
        y += 14
    p = os.path.join(OUT, "%s_한눈에.png" % i)
    im.save(p)
    return p


def main():
    os.makedirs(OUT, exist_ok=True)
    imgs = json.load(open(MAP, encoding="utf-8"))
    byid = {k[0]: dict(text=k[2], source=k[3]) for k in IS.KNOWN}
    made = []
    for i in sorted(set(IS.DRAWING_ERRORS) | set(IS.TABLE_ERRORS) | {"DD-08"}):
        if i not in imgs or i not in byid:
            print("이미지/내용 없음:", i)
            continue
        made.append((i, make(i, byid[i], imgs[i])))
        print("->", made[-1][1])
    # 엑셀 시트
    import openpyxl
    from openpyxl.drawing.image import Image as XImg
    xp = os.path.join(ROOT, "DOC", "04_실행", "실행_대호지교_도면오류_한눈에_DD01-DD09_순서대로.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "도면 오류 한눈에"
    ws.append(["번호", "한눈에(도면 원래 상태 ◀ ▶ 모델)"])
    ws.column_dimensions["A"].width = 9
    ws.column_dimensions["B"].width = 200
    row = 2
    for i, p in made:
        pil = Image.open(p)
        r = 1500.0 / pil.width
        xi = XImg(p)
        xi.width, xi.height = int(pil.width * r), int(pil.height * r)
        ws.cell(row=row, column=1, value=i)
        ws.add_image(xi, "B%d" % row)
        ws.row_dimensions[row].height = xi.height * 0.75 + 6
        row += 1
    wb.save(xp)
    print("->", xp)


if __name__ == "__main__":
    main()
