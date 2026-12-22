# -*- coding: utf-8 -*-
# 모델 3dm 을 열고 SHOTS_JSON(파일 경로)에 적힌 여러 장면을 차례로 PNG 로 저장한다. rhino_mcp execute_code(IronPython 2.7). 호출 전에 정의: MODEL, SHOTS_JSON
# 장면 항목: out(저장 경로), pier("P1"), marks(철근 마크 목록, "ALL"=모든 마크), concrete(콘크리트 켜기), coping(코핑 철근 켜기), view("Front"/"Top"/"Right"),
#           box([x0,y0,z0,x1,y1,z1]), mode("Shaded"/"Ghosted"), size([w,h]), zslice(z, 짧은 철근은 이 높이 근처만 남김)
import json
import Rhino
import Rhino.Geometry as rg
import System

shots = json.load(open(SHOTS_JSON))
Rhino.RhinoDoc.ActiveDoc.Modified = False
ok = Rhino.RhinoDoc.Open(MODEL)
d = Rhino.RhinoDoc.ActiveDoc
view = d.Views.ActiveView
vp = view.ActiveViewport
CONC = (u"::말뚝", u"::기둥", u"::코핑")
globals()['d'] = d
globals()['CONC'] = CONC
globals()['Rhino'] = Rhino


def set_layers(pier, marks, concrete, coping, cm=None):
    for L in d.Layers:
        n = L.FullPath
        vis = n.startswith(pier)
        if vis:
            if n.endswith(u"::중심선"):
                vis = False
            elif u"::철근" not in n and n.endswith(CONC):
                vis = bool(concrete)
            elif u"::철근::코핑" in n:
                vis = bool(coping)
                if vis and cm is not None and not n.endswith(u"::철근::코핑"):
                    vis = n.split(u"::")[-1] in cm
            elif (u"::철근::기둥::" in n) or (u"::철근::말뚝::" in n):
                vis = (marks == "ALL") or (n.split(u"::")[-1] in marks)
        L.IsVisible = vis


def unhide_all():
    for o in d.Objects.GetObjectList(Rhino.DocObjects.ObjectEnumeratorSettings()):
        pass


res = []
hidden = []
for s in shots:
    for o in hidden:
        d.Objects.Show(o, True)
    hidden = []
    set_layers(s["pier"], s["marks"], s.get("concrete", False), s.get("coping", False), s.get("coping_marks"))
    if s.get("zslice") is not None:
        zc0 = s["zslice"]
        for o in d.Objects:
            nm = o.Name or ""
            if nm.startswith(s["pier"] + "-R-") and o.Visible:
                bb = o.Geometry.GetBoundingBox(True)
                if (bb.Max.Z - bb.Min.Z) < 400 and abs((bb.Max.Z + bb.Min.Z) / 2.0 - zc0) > 120:
                    d.Objects.Hide(o, True)
                    hidden.append(o)
    vname = s.get("view", "Front")
    proj = {"Front": Rhino.Display.DefinedViewportProjection.Front, "Top": Rhino.Display.DefinedViewportProjection.Top,
            "Right": Rhino.Display.DefinedViewportProjection.Right}[vname]
    vp.SetProjection(proj, vname, False)
    vp.DisplayMode = Rhino.Display.DisplayModeDescription.FindByName(s.get("mode", "Shaded"))
    b = s["box"]
    vp.ZoomBoundingBox(rg.BoundingBox(rg.Point3d(b[0], b[1], b[2]), rg.Point3d(b[3], b[4], b[5])))
    view.Redraw()
    w, h = s.get("size", [1400, 900])
    bmp = view.CaptureToBitmap(System.Drawing.Size(w, h))
    bmp.Save(s["out"], System.Drawing.Imaging.ImageFormat.Png)
    res.append("ok " + s["out"].split("/")[-1].split("\\")[-1])
for o in hidden:
    d.Objects.Show(o, True)
result = "ok=%s shots=%d" % (ok, len(res))
