# -*- coding: utf-8 -*-
"""기초 철근 층 구성·역할을 params 에서 만들어 expected.G3 에 기록한다(G3 검사가 마크 번호를 코드에 쓰지 않고 이 데이터를 읽는다 — RULES G41).
층 종류: alt = 마크 2개(가장자리·교번 위치는 다리 U 철근, 나머지는 직선), single = 마크 1개, mid = 높이별 중간 철근.
사슬 이름(rows): 축 Y 이고 alt -> Y_BOT, 축 X 이고 alt -> X_BOT, 축 Y 단일 -> Y_250, 축 X 단일 -> X_250 (도면 치수 사슬 이름, expected.G3.rows)."""


def build(params):
    fr = params["footing_rebar"]
    legs = fr["legs"]
    layers = []
    for key, v in fr["layers"].items():
        marks = [m.split()[0] for m in v["marks"].replace(" alternate", "").split("/")]
        axis = v["axis"]
        if "levels" in v:
            layers.append(dict(key=key, marks=marks, axis=axis, kind="mid"))
        elif len(marks) == 2:
            us = [m for m in marks if m in legs and "leg" in legs[m]]
            layers.append(dict(key=key, marks=marks, axis=axis, kind="alt", u=us[0] if us else marks[0], rows=("Y_BOT" if axis == "Y" else "X_BOT")))
        else:
            layers.append(dict(key=key, marks=marks, axis=axis, kind="single", rows=("Y_250" if axis == "Y" else "X_250")))
    return layers, dict(fr["roles"])


def apply(params, expected):
    layers, roles = build(params)
    expected["G3"]["layers"] = layers
    expected["G3"]["roles"] = roles
    return expected
