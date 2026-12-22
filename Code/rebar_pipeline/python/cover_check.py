# -*- coding: utf-8 -*-
"""주철근 중심 피복 점검(RULES G40, 사용자 방침 2026-11-05): 피복은 도면에서 읽고, 기준은 주철근에 맞춘다 — 전단철근·갈고리철근은 그 주철근에 걸려서 들어가기 때문이다.
  1) 도면 읽기: 단면(기초·코핑)과 평면도 옆 치수 글자(CS-DIMT, 50~300 mm 정수)를 위치별(왼쪽/오른쪽/위/아래)로 모은다 = 도면 피복 치수.
  2) 모델 측정: 앱 게이트(G2·G3·G4)가 기록한 '철근 표면 → 콘크리트 표면' 최소 피복 + 철근 반지름(호칭 지름/2, 앱 파이프 반지름) = 철근 중심선 피복.
  3) 판정: 주철근(재료표 + 형식 해석표에서 도출 = rebar_roles.roles, 마크 번호 없음)의 중심 피복이 기준(기본 100) 이상인지. 미달은 목록으로 낸다.
  4) 걸림 관계: 전단철근·루프·띠철근·갈고리 철근이 걸려 들어가는 주철근(같은 부재의 가장 굵은 주철근)과 h = (자기 지름 + 주철근 지름)/2 를 마크별로 표시.
사용: python cover_check.py <게이트 폴더> <재료표 dxf> <일반도(1) dxf> [--json 출력] [--min 100] [--member-len '{"기초":9350,"코핑":12400,"기둥·말뚝":12227}']"""
import collections
import json
import re
import sys
from pathlib import Path

import ezdxf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coping_reader as CR  # noqa: E402
import text_table_reader as TT  # noqa: E402

import rebar_roles as RR  # noqa: E402


def drawing_cover_dims(dxf1):
    """단면·평면도 옆 치수 글자(50~300 정수)를 단면별·위치별로 모은다."""
    msp = ezdxf.readfile(dxf1).modelspace()
    txt = [(e.dxf.text.strip(), e.dxf.insert.x, e.dxf.insert.y) for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == "CS-DIMT"]
    out = []
    for c in CR.conc_components(msp):
        b = c["bbox"]
        if (b[2] - b[0]) < 1500 or (b[3] - b[1]) < 1000:
            continue
        pos = collections.defaultdict(list)
        for t, x, y in txt:
            if re.fullmatch(r"\d{2,3}", t) and 50 <= int(t) <= 300 and b[0] - 3500 <= x <= b[2] + 1500 and b[1] - 1800 <= y <= b[3] + 1800:
                side = ("왼쪽" if x < b[0] else "오른쪽" if x > b[2] else "안쪽") + ("·아래" if y < b[1] else "·위" if y > b[3] else "")
                pos[side].append(int(t))
        if pos:
            out.append({"bbox": [round(v) for v in b], "dims": {k: sorted(collections.Counter(v).items()) for k, v in pos.items()}})
    return out


def run(gdir, table_dxf, dxf1, minimum=100.0, member_len=None):
    """주철근·걸림 관계는 재료표 + 형식 해석표(data/shape_roles.json)에서 도출한다 — 마크 번호를 쓰지 않는다(RULES G41)."""
    gdir = Path(gdir)
    rows = TT.read_tables(table_dxf)
    rl = RR.roles(rows, member_len or {})
    byid = {r["mark"]: r for r in rows}
    surf = {}
    for g, key in (("G2", "min_cover"), ("G3", "cover"), ("G4", "cover")):
        f = gdir / ("%s_gate.json" % g)
        if f.exists():
            surf.update(json.loads(f.read_text(encoding="utf-8"))["summary"].get(key, {}))
    res = {"기준": minimum, "도면치수": drawing_cover_dims(dxf1), "주철근": [], "걸림": [], "역할": {m: {k: v for k, v in x.items() if k in ("member", "role", "host")} for m, x in rl.items()}}
    for mk, v in rl.items():
        if v["role"] != "main" or mk not in surf:
            continue
        d = float(v["dia"][1:])
        center = surf[mk] + d / 2.0                      # 앱 파이프 반지름 = 호칭 지름/2
        res["주철근"].append({"부재": v["member"], "마크": mk, "직경": v["dia"], "표면 피복": surf[mk], "중심 피복": round(center, 1), "판정": "충족" if center >= minimum - 0.5 else "미달"})
    for mk, v in rl.items():
        if "host" in v:
            hd = float(rl[v["host"]]["dia"][1:])
            res["걸림"].append({"마크": mk, "역할": v["role"], "걸리는 주철근": v["host"], "h=(%s+%s)/2" % (v["dia"], rl[v["host"]]["dia"]): round((float(v["dia"][1:]) + hd) / 2, 2)})
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    mn = float(sys.argv[sys.argv.index("--min") + 1]) if "--min" in sys.argv else 100.0
    if "--min" in sys.argv:
        a = [x for x in a if x != sys.argv[sys.argv.index("--min") + 1]]
    ml = json.loads(sys.argv[sys.argv.index("--member-len") + 1]) if "--member-len" in sys.argv else {}
    a = [x for x in a if x != (sys.argv[sys.argv.index("--member-len") + 1] if "--member-len" in sys.argv else None)]
    r = run(a[0], a[1], a[2], mn, ml)
    print("도면 피복 치수(단면·평면도 옆 글자):")
    for d in r["도면치수"]:
        print("  단면 bbox %s : %s" % (d["bbox"], d["dims"]))
    print("주철근 중심 피복 (기준 %.0f):" % mn)
    for x in r["주철근"]:
        print("  %-3s %-4s %-4s 표면 %6.1f  중심 %6.1f  %s" % (x["부재"], x["마크"], x["직경"], x["표면 피복"], x["중심 피복"], x["판정"]))
    print("전단·루프가 주철근에 걸리는 거리:", r["걸림"])
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
