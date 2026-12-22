# -*- coding: utf-8 -*-
# 저장된 3dm 이 RULES.md 의 층·이름 규칙(L1~L5)을 지키는지 점검. rhino_mcp execute_code(IronPython 2.7). 호출 전에 정의: FN (3dm 경로)
import Rhino
f = Rhino.FileIO.File3dm.Read(FN)
lay = {}
for L in f.AllLayers:
    lay[L.Index] = L.FullPath
bad = []
pipes = {}
cl = {}
nobj = 0
for o in f.Objects:
    nobj += 1
    nm = o.Attributes.Name or ""
    ly = lay.get(o.Attributes.LayerIndex, "?")
    parts = ly.split("::")
    if "-R-" in nm:
        pipes[nm.replace("-R-", "-X-")] = ly
        if len(parts) != 4 or parts[1] != u"철근" or parts[2] not in (u"코핑", u"기둥", u"말뚝"):
            bad.append(u"파이프 층 규칙 위반(L2): %s -> %s" % (nm, repr(ly)))
    elif "-RC-" in nm:
        cl[nm.replace("-RC-", "-X-")] = ly
        if not ly.endswith(u"::철근::중심선"):
            bad.append(u"중심선 층 규칙 위반(L3): %s -> %s" % (nm, repr(ly)))
for k in pipes:
    if k not in cl:
        bad.append("pipe without centerline (L3): " + repr(k))
for k in cl:
    if k not in pipes:
        bad.append("centerline without pipe (L3): " + repr(k))
flat = 0
for L in f.AllLayers:
    if "::" not in L.FullPath and L.FullPath.startswith(("C1", u"말뚝", u"기둥", u"코핑")):
        flat += 1
if flat:
    bad.append("broken layer parents (L5): %d" % flat)
# ---- 샘플 표준 점검(RULES L8): 층 색, 콘크리트 이름·속성, 철근 속성 10종, 파이프 ColorFromObject / 중심선 ColorFromLayer ----
try:
    STDJ
except NameError:
    STDJ = None
if STDJ is not None:
    import io
    import json
    STD = json.load(io.open(STDJ, encoding="utf-8"))
    want = STD["layers"]
    for L in f.AllLayers:
        fp = L.FullPath
        parts = fp.split("::")
        if len(parts) == 1:
            key = u"교각"
        elif len(parts) == 2:
            key = parts[1]
        elif len(parts) == 3 and parts[1] == u"철근":
            key = u"철근::" + parts[2]
        else:
            key = None
        if key is not None and key in want:
            c = L.Color
            if [c.R, c.G, c.B] != want[key]:
                bad.append("layer color differs from standard: " + repr(fp))
    need = ["id", "mark", "dia", "shape", "occurrence", "host", "design_length", "coupler_length", "src"]  # anchor_hosts 는 기둥 주철근에만(샘플과 같음)
    cneed = ["id", "role", "fck", "source_views"]
    import re
    for o in f.Objects:
        a = o.Attributes
        nm = a.Name or ""
        ks = [k for k in a.GetUserStrings().AllKeys]
        if "-R-" in nm:
            if a.ColorSource.ToString() != "ColorFromObject":
                bad.append("pipe color source not ColorFromObject: " + nm)
            for k in need:
                if k not in ks:
                    bad.append("pipe missing attribute %s: %s" % (k, nm))
                    break
        elif "-RC-" in nm:
            if a.ColorSource.ToString() != "ColorFromLayer":
                bad.append("centerline color source not ColorFromLayer: " + nm)
        else:
            if not re.match(r"^P\d+-(PL\d\d|CL\d\d|CP)$", nm):
                bad.append("concrete name not standard: " + repr(nm))
            for k in cneed:
                if k not in ks:
                    bad.append("concrete missing attribute %s: %s" % (k, nm))
                    break
msg = "FAIL %d: %s" % (len(bad), "; ".join([repr(b) for b in bad[:8]])) if bad else "ALL PASS (layer/name rules L1-L5)"
result = "objects=%d pipes=%d centerlines=%d | %s" % (nobj, len(pipes), len(cl), msg)
