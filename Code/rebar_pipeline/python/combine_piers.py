# -*- coding: utf-8 -*-
"""좌표에 배치된 교각 3dm 여러 개를 한 파일로 합친다(루트 층 이름을 교각 이름으로 바꿈).
사용: python combine_piers.py <출력.3dm> <이름1>=<파일1.3dm> <이름2>=<파일2.3dm> ..."""
import sys

import rhino3dm as R

out = R.File3dm()
out.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
EMPTY = "00000000-0000-0000-0000-000000000000"
for arg in sys.argv[2:]:
    name, path = arg.split("=", 1)
    m = R.File3dm.Read(path)
    off = len(out.Layers)
    for l in m.Layers:
        l2 = l
        if str(l.ParentLayerId) == EMPTY:
            l2.Name = (name + "_받침좌표") if l.Name.startswith("참조") else name
        out.Layers.Add(l2)
    for o in m.Objects:
        a = o.Attributes
        a.LayerIndex = a.LayerIndex + off
        out.Objects.Add(o.Geometry, a)
    for k in ("현장원점_E0_m(Y좌표)", "현장원점_N0_m(X좌표)", "좌표 규칙"):
        try:
            out.Strings[k] = m.Strings[k]
        except Exception:
            pass
    print(name, len(m.Objects), flush=True)
print("write", out.Write(sys.argv[1], 7))
