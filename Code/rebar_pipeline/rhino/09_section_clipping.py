# -*- coding: utf-8 -*-
# 09_section_clipping.py  (2026-11-04, 출처: 클로드로 모델그리기\대호지교 P1\notes.md 의 "P1 단면 작업")
# 목적: 단면 추출 컨벤션과 상시 규칙을 코드로 고정해 잊지 않게 한다. 모델 공간에서 단면을 뽑는
#       작업(모델에서 도면화 4단계 중 2단계)의 기준 모듈.
# 실행: execute_rhino_code 로 이 파일 내용을 보낸 뒤 make_clipping_plane / move_name_dots_outside 호출.
# 미검증: ClippingDrawings 명령 호출(run_clipping_drawings)은 실제 Rhino 에서 아직 돌려보지 않았다.
import Rhino
import scriptcontext as sc
doc = sc.doc

# --- 단면 추출 방법 컨벤션 (사용자가 번호로 지시) -------------------------------------------
METHODS = {
    1: "수동: BrepPlane 으로 곡선 추출 후 직접 만든 2D 박스/프레임에 치수·라벨을 손으로 배치",
    2: "네이티브: ClippingPlane + ClippingDrawings (모델과 연동, UpdateClippingDrawings 로 갱신)",
    3: "시각용: ClippingPlane 으로 3D 모델 위에서 바로 자름 (2D 곡선 추출 안 함)",
}

# --- 상시 규칙 ---------------------------------------------------------------------------
FRAME_CELLS = 3          # A1 프레임 박스는 3분할, 단면은 항상 가운데 칸(인덱스 1)에 배치
FRAME_MIDDLE = 1
DIM_TIER2_OFFSET = 1000.0    # 2단(외부/합계) 치수선은 1단에서 1000 떨어진 위치
DIM_TIER2_LEG_STUB = 1500.0  # 화살표 아래쪽 인출선만 늘림(1:1 도면에서 15). 화살표 위치·위 돌출 길이는 불변
NEVER_DELETE_WITHOUT_ASKING = True   # 라이노 객체 삭제 전에는 항상 사용자에게 먼저 묻는다 (이 모듈은 삭제 함수를 두지 않음)


def make_clipping_plane(origin, normal, size, viewport_ids=None):
    """방법 2·3 공통: 자를 위치에 ClippingPlane 생성. origin/normal 은 Point3d/Vector3d, size 는 평면 한 변 길이."""
    plane = Rhino.Geometry.Plane(origin, normal)
    ids = viewport_ids if viewport_ids is not None else [doc.Views.ActiveView.ActiveViewportID]
    return doc.Objects.AddClippingPlane(plane, size, size, ids)


def run_clipping_drawings():
    """방법 2: 선택해 둔 ClippingPlane 으로 단면선(2D) 생성. 모델을 고친 뒤에는 update_clipping_drawings()."""
    return Rhino.RhinoApp.RunScript("_ClippingDrawings", False)


def update_clipping_drawings():
    return Rhino.RhinoApp.RunScript("_UpdateClippingDrawings", False)


def middle_cell_origin(frame_min, frame_max):
    """프레임 박스(Point3d 두 개)를 가로 3분할했을 때 가운데 칸의 중심점. 단면은 여기에 놓는다."""
    w = (frame_max.X - frame_min.X) / float(FRAME_CELLS)
    cx = frame_min.X + w * (FRAME_MIDDLE + 0.5)
    cy = (frame_min.Y + frame_max.Y) / 2.0
    return Rhino.Geometry.Point3d(cx, cy, 0.0)


def move_name_dots_outside(frame_min, frame_max, gap=200.0, names=None):
    """ClippingDrawings 가 만드는 텍스트닷(AA, BB 등)을 프레임 박스 바깥(아래쪽)으로 옮긴다.
    객체를 지우지 않고 옮기기만 한다. 옮긴 개수를 돌려준다."""
    moved = 0
    for o in doc.Objects.GetObjectList(Rhino.DocObjects.ObjectType.TextDot):
        dot = o.Geometry
        if names is not None and dot.Text not in names:
            continue
        p = dot.Point
        inside = frame_min.X <= p.X <= frame_max.X and frame_min.Y <= p.Y <= frame_max.Y
        if inside:
            target = Rhino.Geometry.Point3d(p.X, frame_min.Y - gap, p.Z)
            doc.Objects.Transform(o, Rhino.Geometry.Transform.Translation(target - p), True)
            moved += 1
    return moved
