# -*- coding: utf-8 -*-
"""Rhino 안에서 실행: 중심선(<루트>::철근::중심선)을 따라 파이프(솔리드)를 만들어 <루트>::철근::<부재>::<마크> 층에 넣고 새 파일로 저장한다.
기존 모델 규칙(운곡교 수정26): 중심선 이름 <루트>-RC-<마크>-<발생>, 파이프 이름 <루트>-R-<마크>-<발생>, 속성 id·mark·dia·shape·occurrence·host. 파이프 지름 = 직경 숫자(S25 → 25 mm), 양 끝 평평한 마감.
설정: 환경변수 REBAR_PIPES_CFG 가 가리키는 json {in: 입력 3dm, out: 출력 3dm}
사용: Rhino 시작 시 runscript 로 -_RunPythonScript 에 이 파일을 지정"""
import io
import json
import os
import re
import time

import Rhino
import rhinoscriptsyntax as rs
import scriptcontext

CFG = os.environ.get("REBAR_PIPES_CFG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "rebar_pipes_cfg.json")
cfg = json.load(io.open(CFG, encoding="utf-8"))
PATH_IN, PATH_OUT = cfg["in"], cfg["out"]
LOG = cfg.get("log", PATH_OUT + ".pipes_log.txt")
NAME = os.path.basename(PATH_IN)
state = {"last": -1, "t": 0.0, "done": False}
PALETTE = {"S22": (230, 80, 80), "S25": (80, 120, 230), "S29": (60, 170, 200), "H22": (80, 200, 120), "H19": (200, 80, 200), "H25": (240, 170, 60)}


def log(s):
    io.open(LOG, "a", encoding="utf-8").write(s + u"\n")


def layer_index(doc, path, color=None):
    """'A::B::C' 층을 만들고(부모부터) 인덱스 반환."""
    names = path.split(u"::")
    parent_id = None
    full = u""
    idx = -1
    for nm in names:
        full = nm if not full else full + u"::" + nm
        found = doc.Layers.FindByFullPath(full, -1)
        if found < 0:
            lay = Rhino.DocObjects.Layer()
            lay.Name = nm
            if parent_id is not None:
                lay.ParentLayerId = parent_id
            if color is not None and nm == names[-1]:
                lay.Color = System.Drawing.Color.FromArgb(*color)
            found = doc.Layers.Add(lay)
        idx = found
        parent_id = doc.Layers[idx].Id
    return idx


def _conv(sg, tol):
    """NURBS 로 저장된 정확한 호·원을 ArcCurve 로 되돌린다(기존 4개교 모델과 같은 형식 — 반지름 확인·수정·검토가 쉽다, 사용자 결정 D12)."""
    if isinstance(sg, Rhino.Geometry.NurbsCurve):
        ok, circ = sg.TryGetCircle(tol)
        if ok:
            return Rhino.Geometry.ArcCurve(circ), 1
        ok, arc = sg.TryGetArc(tol)
        if ok:
            return Rhino.Geometry.ArcCurve(arc), 1
    return sg, 0


def to_arc_curve(crv, tol):
    n = 0
    if isinstance(crv, Rhino.Geometry.PolyCurve):
        pc = Rhino.Geometry.PolyCurve()
        for i in range(crv.SegmentCount):
            c, k = _conv(crv.SegmentCurve(i), tol)
            pc.Append(c)
            n += k
        return pc, n
    return _conv(crv, tol)


def process(doc):
    scriptcontext.doc = doc
    root = None
    for l in doc.Layers:
        if not l.IsDeleted and l.FullPath.endswith(u"::철근::중심선"):
            root = l.FullPath[: -len(u"::철근::중심선")]
    if root is None:
        log(u"error 철근::중심선 층을 못 찾음")
        return
    cl_idx = doc.Layers.FindByFullPath(root + u"::철근::중심선", -1)
    objs = [o for o in doc.Objects if o.Attributes.LayerIndex == cl_idx and isinstance(o.Geometry, Rhino.Geometry.Curve)]
    made, fail = 0, 0
    arcs_done = [0]
    tol = doc.ModelAbsoluteTolerance
    for o in objs:
        a = o.Attributes
        dia = a.GetUserString("dia") or ""
        num = re.sub(r"\D", u"", dia)
        if not num:
            fail += 1
            continue
        r = float(num) / 2.0
        geom, narc = to_arc_curve(o.Geometry, 0.05)
        if narc:
            doc.Objects.Replace(o.Id, geom)
            arcs_done[0] += narc
        pipes = Rhino.Geometry.Brep.CreatePipe(geom, r, False, Rhino.Geometry.PipeCapMode.Flat, True, tol, 0.01)
        if not pipes:
            fail += 1
            log(u"pipe fail %s" % a.Name)
            continue
        mark = a.GetUserString("mark")
        member = a.GetUserString("member") or u"기초"
        li = layer_index(doc, u"%s::철근::%s::%s" % (root, member, mark), PALETTE.get(dia))
        na = Rhino.DocObjects.ObjectAttributes()
        na.LayerIndex = li
        pname = a.Name.replace(u"-RC-", u"-R-")
        na.Name = pname
        na.SetUserString(u"id", pname)
        for k in (u"mark", u"dia", u"shape", u"occurrence", u"host"):
            v = a.GetUserString(k)
            if v is not None:
                na.SetUserString(k, v)
        for b in pipes:
            doc.Objects.AddBrep(b, na)
        made += 1
    doc.Views.Redraw()
    ok = doc.WriteFile(PATH_OUT, Rhino.FileIO.FileWriteOptions())
    log(u"ok pipes=%d fail=%d of %d curves arcs_converted=%d saved=%s -> %s" % (made, fail, len(objs), arcs_done[0], ok, PATH_OUT))


def tick():
    doc = Rhino.RhinoDoc.ActiveDoc
    if doc is None or doc.Name != NAME or doc.Objects.Count == 0:
        return False
    cnt = doc.Objects.Count
    now = time.time()
    if cnt != state["last"]:
        state["last"], state["t"] = cnt, now
        return False
    if now - state["t"] > 4.0 and not state["done"]:
        state["done"] = True
        try:
            process(doc)
        except Exception as ex:
            import traceback
            log(u"error %s %s" % (ex, traceback.format_exc()))
        return True
    return False


def poll():
    t0 = time.time()
    flag = {"v": False}

    def run():
        try:
            flag["v"] = tick()
        except Exception as ex:
            log(u"tick error %s" % ex)
    while not flag["v"] and time.time() - t0 < 900:
        time.sleep(2.0)
        Rhino.RhinoApp.InvokeOnUiThread(System.Action(run))


import System
import System.Drawing
import threading
th = threading.Thread(target=poll)
th.daemon = True
th.start()
rs.Command(u'-_Open "%s" ' % PATH_IN, False)
log(u"opened requested")
