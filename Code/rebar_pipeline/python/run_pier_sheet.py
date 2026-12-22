# -*- coding: utf-8 -*-
"""교각 시트 1장(dxf) -> 구조 읽기 -> 콘크리트 -> 기초·기둥·띠철근·코핑 철근 중심선 3dm. 사용: python run_pier_sheet.py <시트 dxf> <출력 폴더> <이름>"""
import os, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
dxf, out, nm = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
H = os.path.dirname(os.path.abspath(__file__))
env = dict(os.environ, PYTHONIOENCODING="utf-8")
import settings as ST
env.setdefault("SHAPE_ROLES", ST.data_file(ST.pipeline().get("default_shape_roles")))           # 도면 세트 표준(앱에서 선택해 환경변수로 넘김)
j = os.path.join(out, "구조읽기.json"); env["STRUCT_JSON"] = j
def run(*a):
    r = subprocess.run([sys.executable] + [os.path.join(H, a[0])] + list(a[1:]), env=env, capture_output=True, text=True, encoding="utf-8")
    print(a[0], r.returncode, (r.stdout + r.stderr)[-300:].replace("\n", " | "), flush=True)
    if r.returncode: sys.exit(1)
sdxf = env.get("STRUCT_DXF") or dxf                  # 형상(구조체)은 일반도에서, 배근·재료표는 시트에서 읽는다(도면 역할 분리). 지정이 없으면 시트 하나로 모두 읽는다.
run("struct_read.py", sdxf, j)
# 말뚝좌표 표(일반도)가 있으면 이 교각의 좌·우 기둥 좌표를 저장 — 받침 좌표표가 없는 교량의 평면 배치에 쓴다(뷰어가 읽음)
try:
    import pile_coords_read as _PC
    _pn = env.get("PIER_NAME")
    _tab = _PC.read(sdxf) if (sdxf and _pn) else {}
    if _pn in _tab:
        import json as _j2
        _j2.dump(dict(pier=_pn, left=_tab[_pn]["left"], right=_tab[_pn]["right"], source=os.path.basename(sdxf)), open(os.path.join(out, "말뚝좌표.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("말뚝좌표 저장:", _pn, flush=True)
    elif _pn and _tab:
        print("말뚝좌표 표에 %s 없음(표에 있는 교각: %s) — 평면 배치 못 함" % (_pn, ",".join(_tab)), flush=True)
except Exception as _e:
    print("말뚝좌표 읽기 실패:", _e, flush=True)
if sdxf != dxf:                                      # 형상 도면과 배근 도면이 다르면, 배근 도면의 코핑 윗면 계단선에 맞춰 구조 좌표를 옮긴다(register_structure.py)
    import register_structure as _RG
    _rg = _RG.register(j, dxf)
    print("구조 좌표를 배근 도면 좌표로 옮김:", _rg, flush=True)
bsrc = env.get("BEARING_SRC")                      # 받침 도면(있으면): 교좌면 보강(S 마크)용 받침 좌표를 코핑보다 먼저 읽는다
if bsrc and os.path.exists(bsrc):
    bj = os.path.join(out, "받침좌표.json")
    try:
        run("bearing_coords_read.py", bsrc, dxf, bj)
        env["BEARING_JSON"] = bj
    except SystemExit:
        print("받침 좌표를 읽지 못함 — 교좌면 보강은 임시 규칙", flush=True)
if env.get("BEARING_JSON"):                          # 받침대(받침 콘크리트)·보강근 격자 읽기 → 구조읽기.json (구조 모델·철근이 같은 값을 씀)
    run("seat_pedestal.py", j, env["BEARING_JSON"], dxf)
else:                                                  # 받침 좌표 도면이 없는 세트(예: 운곡교): 교각 시트 한 장에서 받침대·교좌면 보강(S 마크) 위치 읽기(seat_s_marks.py, 2026-11-18)
    try:
        run("seat_s_marks.py", j, dxf)
    except SystemExit:
        print("받침대(교좌면 보강) 읽기 실패 — S 마크 보류", flush=True)
run("struct_model.py", j, os.path.join(out, "구조.3dm"), nm)
import json as _json
_st = _json.load(open(j, encoding="utf-8")).get("structure", {})
nofoot = bool((_st.get("footing") or {}).get("none"))
if nofoot:
    # 기초가 없는 구조(현장타설말뚝 + 기둥): 기초 단계는 건너뛰고 말뚝·기둥부터 시작한다. 말뚝·기둥 철근은 말뚝 상세도 읽기가 만들어지면 이어서 넣는다.
    print("기초 없음 — 기초 철근 단계를 건너뜀", flush=True)
    ddir = env.get("DRAWING_DIR")                      # 기둥·말뚝 도면(단면·변화치수표·재료표)이 들어 있는 폴더 — 도면 내용으로 역할을 찾는다
    if ddir and os.path.isdir(ddir):
        run("pile_column_rebar.py", j, ddir, os.path.join(out, "구조.3dm"), os.path.join(out, "기둥말뚝.3dm"), os.path.join(out, "기둥말뚝철근_점검.json"))
        base_ = os.path.join(out, "기둥말뚝.3dm")
    else:
        base_ = os.path.join(out, "구조.3dm")
    run("coping_rebar.py", j, dxf, base_, os.path.join(out, "전체중심선.3dm"), os.path.join(out, "코핑철근_점검.json"))
else:
    run("footing_rebar.py", j, dxf, os.path.join(out, "구조.3dm"), os.path.join(out, "기초.3dm"), os.path.join(out, "기초철근_점검.json"))
    run("column_rebar.py", j, dxf, os.path.join(out, "기초.3dm"), os.path.join(out, "기둥.3dm"), os.path.join(out, "기둥철근_점검.json"), os.path.join(out, "기초철근_점검.json"))
    run("column_ties.py", j, dxf, os.path.join(out, "기둥.3dm"), os.path.join(out, "기둥띠.3dm"), os.path.join(out, "기둥띠철근_점검.json"))
    run("coping_rebar.py", j, dxf, os.path.join(out, "기둥띠.3dm"), os.path.join(out, "전체중심선.3dm"), os.path.join(out, "코핑철근_점검.json"))
# 사용자 결정 반영: '만들지 않음' 으로 결정된 마크를 모델에서 뺀다(앱이 만든 overrides.json, 환경변수 DECISION_OVERRIDES)
ovp = env.get("DECISION_OVERRIDES")
if ovp and os.path.exists(ovp):
    import json
    import rhino3dm as R
    ex = set(json.load(open(ovp, encoding="utf-8")).get("exclude_marks", []))
    if ex:
        fp = os.path.join(out, "전체중심선.3dm")
        m = R.File3dm.Read(fp)
        o2 = R.File3dm()
        o2.Settings.ModelUnitSystem = R.UnitSystem.Millimeters
        for l in m.Layers:
            o2.Layers.Add(l)
        n_drop = 0
        for o in m.Objects:
            if o.Attributes.GetUserString("mark") in ex:
                n_drop += 1
                continue
            o2.Objects.Add(o.Geometry, o.Attributes)
        o2.Write(fp, 7)
        print("결정 반영: 제외 마크", sorted(ex), "-", n_drop, "개 철근을 뺌")
run("model_error_check.py", out, dxf)          # 재료표·도면 그대로 만든 모델에서 생기는 도면 오류 후보를 기록(모델은 고치지 않음)
print("DONE", nm)
