# -*- coding: utf-8 -*-
"""TEXT 방식 도면(운곡교형) 읽기 점검(RULES G24): 재료표 복원 + 풍선→철근 연결 + 표 길이 검산.
사용: python footing_check.py <폴더 또는 dxf ...>
  1) 폴더 안 dxf 를 내용으로 분류하고 TEXT 재료표를 가진 파일에서 표를 읽는다.
  2) 모든 dxf 의 TEXT 풍선(글자+원)을 읽어 마크별로 지시선 끝이 철근에 닿는지 센다.
  3) 표 길이 = 형식 공식(rebar_shapes.sharp_length) 검산. 공식이 없는 형식·범위 표기(a~b)는 '검산 안 함'으로 따로 센다.
  4) 표 마크 중 풍선이 없는 것, 풍선 중 표에 없는 것, 철근에 못 닿은 풍선을 목록으로 낸다. 추정으로 메우지 않는다."""
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR
import rebar_shapes as RS
import shape_from_table as SFT
import text_table_reader as TT


def check(paths):
    rows, balloons = [], collections.defaultdict(list)
    for p in paths:
        msp = CR.load(p)
        r = TT.read_tables(msp)
        if r:
            rows += [dict(x, file=os.path.basename(p)) for x in r]
        ents = CR.rebar_entities(msp)
        for mk, hits, pos in CR.balloon_hits_text(msp, ents):
            balloons[mk].append((os.path.basename(p), bool(hits)))
    out = {"rows": rows, "balloons": balloons, "length_ok": [], "length_bad": [], "length_skip": []}
    for x in rows:
        d = {k: v for k, v in x["dims"].items()}
        L = TT.dim_mm(x["length"])
        if any("~" in str(v) for v in d.values()) or x["type"] not in ("I", "II", "III", "IV", "V", "VI", "VII", "VIII"):
            out["length_skip"].append((x["mark"], x["type"], "범위 표기" if any("~" in str(v) for v in d.values()) else "형식 공식 없음"))
            continue
        try:
            calc = RS.sharp_length(x["type"], d)
        except Exception as ex:
            out["length_skip"].append((x["mark"], x["type"], "치수 부족: %s" % ex))
            continue
        (out["length_ok"] if abs(calc - L) <= 3 else out["length_bad"]).append((x["mark"], x["type"], round(calc), round(L)))
    marks = {x["mark"] for x in rows}
    out["no_balloon"] = sorted(marks - set(balloons), key=lambda m: (m[0], int(m[1:])))
    out["balloon_not_in_table"] = sorted(set(balloons) - marks)
    out["unreached"] = sorted(mk for mk, v in balloons.items() if not any(h for f, h in v))
    return out


def type_verdict(o):
    """형식 번호의 뜻은 도면 세트마다 다르다(운곡교 VIII ≠ 대호지교 VIII). 한 형식의 검산 가능한 행이 전부 맞을 때만 '확인', 하나라도 틀리면 '정의 다름'."""
    by = collections.defaultdict(lambda: [0, 0])
    for m, t, c, l in o["length_ok"]:
        by[t][0] += 1
    for m, t, c, l in o["length_bad"]:
        by[t][1] += 1
    return {t: ("확인(공식=대호지교와 같음)" if bad == 0 else "정의 다름 — 이 도면 세트의 이형 철근 상세에서 읽어야 함") for t, (ok, bad) in by.items()}


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    paths = []
    for a in argv or ["."]:
        paths += sorted(glob.glob(os.path.join(a, "*.dxf"))) if os.path.isdir(a) else [a]
    paths = [p for p in paths if "검토표시" not in p]
    o = check(paths)
    print("표 행 %d개 (표 %d개)" % (len(o["rows"]), len({(x["file"], x["table"]) for x in o["rows"]})))
    print("길이 검산: 맞음 %d / 틀림 %d / 검산 안 함 %d" % (len(o["length_ok"]), len(o["length_bad"]), len(o["length_skip"])))
    for t, v in sorted(type_verdict(o).items()):
        print("  형식 %s: %s" % (t, v))
    for b in o["length_bad"]:
        print("  틀림", b)
    for s in o["length_skip"]:
        print("  검산 안 함", s)
    print("표 역산 길이 공식(형식 번호 뜻은 세트마다 달라 표에서 직접 구함):")
    for t, v in sorted(SFT.solve(o["rows"]).items()):
        print("  형식 %s %s: %s" % (t, v["verdict"], [SFT.fmt(x) for x in v["solutions"]][:3] or "-"))
    nb = sum(len(v) for v in o["balloons"].values())
    print("풍선 %d개 (마크 %d종), 철근에 못 닿은 마크: %s" % (nb, len(o["balloons"]), o["unreached"]))
    print("표에는 있는데 풍선 없는 마크:", o["no_balloon"])
    print("풍선은 있는데 표에 없는 마크:", o["balloon_not_in_table"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
