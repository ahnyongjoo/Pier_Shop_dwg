# -*- coding: utf-8 -*-
"""구조도와 재료표가 따로 있는 도면 세트를 한 장의 시트(dxf)로 합친다(2026-11-16).
기존 읽기 코드(struct_read·재료표 읽기)는 '구조 뷰와 재료표가 한 도면에 있는 시트'를 입력으로 받는다. 짝(drawing_set.analyze)이 정해진 구조도·재료표를 합치면 같은 코드로 읽을 수 있다.
방법: 구조도 dxf 를 기준으로 열고, 재료표 dxf 의 모델 공간 객체를 가져와(ezdxf Importer: 층·블록 정의 포함) 구조도 오른쪽으로 옮긴다(겹치지 않게 간격을 둠).
사용: python drawing_merge.py <구조도.dxf> <재료표.dxf> <출력.dxf>"""
import sys

import ezdxf
from ezdxf.addons import Importer
from ezdxf import bbox


def merge(structure, table, out, gap=8000.0):
    dst = ezdxf.readfile(structure)
    src = ezdxf.readfile(table)
    msp = dst.modelspace()
    ext = bbox.extents(msp)
    x_right = ext.extmax.x if ext.has_data else 0.0
    before = {e.dxf.handle for e in msp}
    imp = Importer(src, dst)
    imp.import_modelspace()
    imp.finalize()
    new = [e for e in msp if e.dxf.handle not in before]
    if new:
        sx = bbox.extents(new)
        dx = (x_right + gap) - sx.extmin.x
        dy = (ext.extmin.y if ext.has_data else 0.0) - sx.extmin.y
        # 두 도면의 세로 범위가 많이 겹치면(같은 도면 틀·같은 높이 기준에서 나온 구조도들, 예: 운곡교 025·026) 세로 위치는 원래 좌표 그대로 둔다 — 세로로 옮기면 정면도의 EL 기준과 기초·기둥 높이가 서로 어긋난다(2026-11-17).
        if ext.has_data:
            ov = min(ext.extmax.y, sx.extmax.y) - max(ext.extmin.y, sx.extmin.y)
            if ov > 0.3 * min(ext.extmax.y - ext.extmin.y, sx.extmax.y - sx.extmin.y):
                dy = 0.0
        for e in new:
            e.translate(dx, dy, 0)
    # 가져온 도면의 블록은 이름이 겹치면 뒤에 번호가 붙는다(CSBSEC1 → CSBSEC10). 읽기 코드는 정확한 블록 이름(CSBSEC1·CSBNUM1…)으로 찾으므로,
    # 번호가 붙은 INSERT 를 원래 이름 블록으로 되돌린다(원래 이름 블록이 합친 도면에 이미 있을 때만; 도면 내용은 그대로).
    names = {b.name for b in dst.blocks}
    for e in msp:
        if e.dxftype() != "INSERT" or e.dxf.name not in names:
            continue
        nm = e.dxf.name
        for cut in (1, 2):                                       # 끝의 한두 글자(번호)를 떼어 원래 이름 블록이 있으면 되돌린다
            if len(nm) > cut and nm[-cut:].isdigit() and nm[:-cut] in names:
                try:
                    e.dxf.name = nm[:-cut]
                except Exception:
                    pass
                break
    dst.saveas(out)
    return len(new)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("가져온 객체", merge(sys.argv[1], sys.argv[2], sys.argv[3]))
