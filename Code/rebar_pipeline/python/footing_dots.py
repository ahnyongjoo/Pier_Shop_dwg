# -*- coding: utf-8 -*-
"""단면의 철근 점(지름≈27 의 작은 원 모양 폴리선)에서 간격·개수를 읽는다(RULES G24-i).
풍선이 가리키는 점들을 좌표로 모아, 같은 줄(같은 y 또는 같은 x)의 인접 차이 중 가장 많은 값 = 간격. 점 개수·줄도 함께 보고."""
import collections, glob, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coping_reader as CR


def dots_of(ents, hits):
    out = []
    for k in hits:
        kind, g = ents[k]
        if kind == "POLY" and len(g) == 1:
            s = g[0]
            if 20 <= abs(s[2] - s[0]) + abs(s[3] - s[1]) <= 34:
                out.append(((s[0] + s[2]) / 2.0, (s[1] + s[3]) / 2.0))
    return out


def spacing(pts):
    """줄별(같은 y / 같은 x) 인접 차이 최빈값. 반환 (간격, 축, 줄 수) 또는 None."""
    best = None
    for axis, other in (("x", 1), ("y", 0)):
        rows = collections.defaultdict(list)
        for p in pts:
            rows[round(p[other] / 5)].append(p[1 - other])
        diffs = collections.Counter()
        for v in rows.values():
            v = sorted(v)
            for a, b in zip(v, v[1:]):
                diffs[round((b - a) / 5) * 5] += 1
        if diffs:
            d, c = diffs.most_common(1)[0]
            if d > 0 and (best is None or c > best[3]):
                best = (d, axis, len(rows), c)
    return best


def run(folder):
    res = collections.defaultdict(list)
    for p in sorted(glob.glob(os.path.join(folder, "*.dxf"))):
        if "검토표시" in p:
            continue
        msp = CR.load(p)
        ents = CR.rebar_entities(msp)
        for mk, hits, pos in CR.balloon_hits_text(msp, ents):
            pts = dots_of(ents, hits)
            if len(pts) >= 3:
                res[mk].append((os.path.basename(p), len(pts), spacing(pts)))
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(sys.argv[1])
    for mk in sorted(r, key=lambda m: (m[0], int(m[1:]))):
        print(mk, r[mk])
