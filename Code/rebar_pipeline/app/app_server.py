# -*- coding: utf-8 -*-
"""철근 모델 앱 서버(Flask). 도면(dxf) 올리기 → 철근 모델 생성 → 뷰어·검토 엑셀. 라이노·클로드 없이 동작.
실행: python app_server.py [기본 프로젝트 폴더(곡천교 교각도)] [포트 8765]
프로젝트: app/projects.json (이름 → 폴더). 새 프로젝트는 app_data/<이름>/ 아래에 만든다.
  GET  /                              뷰어(viewer.html, 탭: 도면 올리기 / 모델 보기 / 엑셀 올리기)
  GET  /api/projects, POST /api/projects {name}, POST /api/select {name}
  POST /api/upload                    dxf 여러 개 올리기(도면 역할 자동 판별)
  GET  /api/files                     올린 도면 목록과 역할
  POST /api/run {standard}            분석 시작(백그라운드), GET /api/run/status
  GET  /api/export/draw-draw|draw-model|interference
  POST /api/import/draw-draw|draw-model, GET /api/decisions/<kind>"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exporters as EX  # noqa: E402
import decision_apply as DA  # noqa: E402
import model_import as MI  # noqa: E402
import exporters_generic as EG  # noqa: E402

PY = os.path.abspath(os.path.join(HERE, "..", "python"))
DATA = os.path.abspath(os.path.join(HERE, "..", "data"))
WEB = os.path.abspath(os.path.join(HERE, "..", "web"))
APPDATA = os.path.abspath(os.path.join(HERE, "..", "app_data"))
PROJFILE = os.path.join(HERE, "projects.json")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import settings as ST  # noqa: E402
_DP = ST.pipeline().get("default_project", {})
DEFAULT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else _DP.get("폴더", "")
if DEFAULT and not os.path.isabs(DEFAULT):
    DEFAULT = os.path.normpath(os.path.join(os.path.dirname(HERE), DEFAULT))
DEFAULT_NAME = _DP.get("이름", "기본")
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else int(os.environ.get("REBAR_APP_PORT", "8765"))
# 기본은 이 PC에서만 열림(127.0.0.1). 사내 공유 서버로 쓸 때만 REBAR_APP_HOST=0.0.0.0 (start_shared_server.bat)
HOST = os.environ.get("REBAR_APP_HOST", "127.0.0.1")
TEMP = os.environ.get("TEMP", "/tmp")
app = Flask(__name__, static_folder=None)
app.config["JSON_AS_ASCII"] = False
sys.path.insert(0, PY)


BASE = os.path.abspath(os.path.join(HERE, ".."))  # Code/rebar_pipeline — 상대 경로 프로젝트의 기준


def _abs_proj(p):
    """projects.json·설정의 프로젝트 폴더가 상대 경로면 Code/rebar_pipeline 기준으로 바꾼다(저장소를 어디에 받아도 동작)."""
    return p if (not p or os.path.isabs(p)) else os.path.normpath(os.path.join(BASE, p))


def load_projects():
    if os.path.exists(PROJFILE):
        d = json.load(open(PROJFILE, encoding="utf-8"))
    else:
        d = {"current": DEFAULT_NAME, "list": {DEFAULT_NAME: DEFAULT}}
    d["list"].setdefault(DEFAULT_NAME, DEFAULT)
    d["list"] = {k: _abs_proj(v) for k, v in d["list"].items()}
    return d


def _rel_proj(p):
    """저장할 때 Code/rebar_pipeline 아래 폴더는 상대 경로로 되돌린다(PC마다 다른 절대 경로가 저장소에 남지 않게)."""
    try:
        r = os.path.relpath(p, BASE)
        return p if r.startswith("..") or os.path.isabs(r) else r.replace(os.sep, "/")
    except ValueError:
        return p


def save_projects(d):
    d = dict(d, list={k: _rel_proj(v) for k, v in d["list"].items()})
    json.dump(d, open(PROJFILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def proj():
    d = load_projects()
    return d["list"][d["current"]]


def pname():
    return load_projects()["current"]


def decide_dir():
    p = os.path.join(proj(), "05 결정필요")
    os.makedirs(p, exist_ok=True)
    return p


def sheets_dir_of(root):
    for n in ("EGBIM교각별", "교각별"):
        p = os.path.join(root, "01 변환_dxf", n)
        if os.path.isdir(p) and glob.glob(os.path.join(p, "*_표*.dxf")):
            return p
    return os.path.join(root, "01 변환_dxf", "교각별")


def sheets_dir():
    return sheets_dir_of(proj())


def pier_dirs():
    return sorted(glob.glob(os.path.join(proj(), "02 모델", "교각_표*")), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0))


def env(standard=None):
    e = dict(os.environ, PYTHONIOENCODING="utf-8")
    ps = ST.project(proj())
    e["SHAPE_ROLES"] = os.path.join(DATA, standard or ps.get("shape_roles") or ST.pipeline().get("default_shape_roles", ""))
    if ps.get("length_notes"):
        e["LENGTH_NOTES"] = ST.data_file(ps["length_notes"])
    else:
        e.pop("LENGTH_NOTES", None)
    e["COPING_HOLD"] = ST.data_file(ps["coping_hold"]) if ps.get("coping_hold") else ""
    ov = os.path.join(decide_dir(), "결정", "overrides.json")
    if os.path.exists(ov):
        e["DECISION_OVERRIDES"] = ov
    return e


# ------------------------------------------------------------------ 프로젝트
@app.route("/api/projects", methods=["GET", "POST"])
def projects():
    d = load_projects()
    if request.method == "POST":
        name = re.sub(r"[\\/:*?\"<>|]", "_", (request.json or {}).get("name", "").strip())
        if not name:
            abort(400, "이름이 없습니다")
        if name not in d["list"]:
            root = os.path.abspath(os.path.join(APPDATA, name))
            for sub in ("00 업로드_dxf", "01 변환_dxf/복원세트", "02 모델", "점검", "05 결정필요/결정"):
                os.makedirs(os.path.join(root, sub), exist_ok=True)
            d["list"][name] = root
        d["current"] = name
        save_projects(d)
    return jsonify(current=d["current"], list=list(d["list"].keys()))


@app.route("/api/select", methods=["POST"])
def select():
    d = load_projects()
    name = (request.get_json(silent=True) or {}).get("name")
    if name not in d["list"]:
        abort(404)
    d["current"] = name
    save_projects(d)
    return jsonify(current=name)


# ------------------------------------------------------------------ 도면 올리기·분석
RUN = {"state": "idle", "log": [], "start": 0, "project": ""}
HIST = os.path.join(HERE, "run_history.json")


def hist_load():
    try:
        return json.load(open(HIST, encoding="utf-8"))
    except Exception:
        return {}


def hist_add(project, mode, seconds):
    h = hist_load()
    h.setdefault(project, {}).setdefault(mode, []).append(int(seconds))
    h[project][mode] = h[project][mode][-5:]
    json.dump(h, open(HIST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def hist_expected(project, mode):
    v = sorted(hist_load().get(project, {}).get(mode, []))
    return v[len(v) // 2] if v else None



def classify_file(path):
    try:
        import run_bridge as RB
        return RB.classify(path)
    except Exception as ex:
        return "읽기 실패: %s" % ex


@app.route("/api/upload", methods=["POST"])
def upload():
    fs = request.files.getlist("files")
    if not fs:
        abort(400, "파일이 없습니다")
    up = os.path.join(proj(), "00 업로드_dxf")
    rs = os.path.join(proj(), "01 변환_dxf", "복원세트")
    os.makedirs(up, exist_ok=True)
    os.makedirs(rs, exist_ok=True)
    out = []
    for f in fs:
        name = os.path.basename(f.filename or "도면.dxf")
        if not name.lower().endswith(".dxf"):
            continue
        p = os.path.join(up, name)
        f.save(p)
        stem = os.path.splitext(name)[0]
        dst = os.path.join(rs, stem + "_복원.dxf")
        shutil.copy(p, dst)        # CAD(EG-BIM) 에서 저장한 dxf 는 글자가 TEXT 라 복원 단계 없이 그대로 쓴다
        try:                       # 번호 풍선이 원+글자로 분해된 도면(운곡교 등)은 속성 있는 풍선 블록으로 합성해 읽히게 한다(이미 블록 풍선이 있는 도면은 그대로)
            import ezdxf
            import dxf_restore as DRS
            doc_ = ezdxf.readfile(dst)
            n_a = DRS.synthesize_balloons(doc_)
            n_b = DRS.synthesize_section_dots(doc_)
            if n_a or n_b:
                doc_.saveas(dst)
        except Exception:
            pass
        out.append(dict(name=name, role=classify_file(dst)))
    return jsonify(files=out)


@app.route("/api/files")
def files():
    up = os.path.join(proj(), "00 업로드_dxf")
    out = []
    # 분석(3단계) 뒤에는 분석이 정한 도면 역할(도면역할.json: 복원본 이름 '<이름>_복원.dxf')을 보여준다 — 올리기 직후 글자 기준 판별(기타)이 그대로 남아 보이던 문제(사용자 2026-11-18)
    rolemap = {}
    try:
        rj = json.load(open(os.path.join(proj(), "01 변환_dxf", "도면역할.json"), encoding="utf-8"))
        rolemap = {os.path.basename(k.replace("\\", "/")): v for k, v in rj.items()}
    except Exception:
        pass
    for p in sorted(glob.glob(os.path.join(up, "*.dxf"))):
        nm_ = os.path.basename(p)
        out.append(dict(name=nm_, role=rolemap.get(nm_[:-4] + "_복원.dxf") or classify_file(p), size=os.path.getsize(p)))
    std = [os.path.basename(x) for x in sorted(glob.glob(os.path.join(DATA, "shape_roles_*.json")))]
    return jsonify(files=out, standards=std, project=pname(), has_model=os.path.exists(os.path.join(proj(), "02 모델", "viewer", "model.json")))


def _run(standard, root, mode="model"):
    """mode = analyze: 도면 판별·짝짓기·도면-도면 검토(3단계)까지만 / model: 교각 시트 분리·형상·철근 생성·점검·좌표 배치·뷰어 데이터(4~10단계)"""
    log = RUN["log"]
    e = env(standard)

    # ---- 진행률(%): 로그 줄을 보고 단계 비중으로 계산한다(분석 = 도면 개수, 모델 생성 = 단계별 비중)
    pg = {"n_files": max(1, len(glob.glob(os.path.join(root, "00 업로드_dxf", "*.dxf")))), "files": 0, "sheets": None, "d5": 0, "n6": 0, "n7": 0, "n8": 0}
    RUN["progress"] = 0
    RUN["stage"] = "준비 중"

    def setp(v, label=None):
        RUN["progress"] = max(RUN.get("progress", 0), min(int(v), 99))
        if label:
            RUN["stage"] = label

    def n_sheets():
        if pg["sheets"] is None:
            pg["sheets"] = max(1, len(glob.glob(os.path.join(sheets_dir_of(root), "*_표*.dxf"))))
        return pg["sheets"]

    def on_line(line):
        t = line.strip()
        if mode == "analyze":
            if "_복원.dxf =" in t:
                pg["files"] += 1
                setp(5 + 85.0 * pg["files"] / pg["n_files"], "도면 내용 판별 %d/%d" % (pg["files"], pg["n_files"]))
            elif t.startswith("짝"):
                setp(95, "구조도·재료표 짝짓기·도면-도면 검토")
            return
        if t.startswith("[4]"):
            setp(2, "교각 시트 분리")
        elif t.startswith("[5]"):
            setp(5, "철근 생성(교각 시트별)")
        elif "run_pier_sheet.py ->" in t and "DONE" in t:
            pg["d5"] += 1
            setp(5 + 45.0 * pg["d5"] / n_sheets(), "철근 생성 %d/%d" % (pg["d5"], n_sheets()))
        elif t.startswith("[6]"):
            setp(50, "파이프 만들기(Rhino)")
        elif re.match(r"표\d+ ", t):                                   # [6] 교각별 파이프 결과 줄
            pg["n6"] += 1
            setp(50 + 15.0 * pg["n6"] / n_sheets(), "파이프 만들기 %d/%d" % (pg["n6"], n_sheets()))
        elif t.startswith("[7]"):
            setp(65, "점검(굽힘 반지름·표 길이·간섭)")
        elif "length_audit.py ->" in t:
            pg["n7"] += 1
            setp(65 + 20.0 * pg["n7"] / n_sheets(), "점검 %d/%d" % (pg["n7"], n_sheets()))
        elif t.startswith("[8]"):
            setp(85, "받침 좌표 읽기·좌표 배치")
        elif "place_pier_world.py ->" in t:
            pg["n8"] += 1
            setp(85 + 8.0 * pg["n8"] / n_sheets(), "좌표 배치 %d/%d" % (pg["n8"], n_sheets()))
        elif t.startswith("[10]"):
            setp(94, "보고")
        elif t.startswith("▶ 뷰어 데이터"):
            setp(95, "뷰어 데이터 만들기")
        elif re.search(r"\d+ 철근$", t):
            setp(98, "뷰어 데이터 만들기")

    def sh(args, label):
        log.append("▶ " + label)
        on_line("▶ " + label)
        p = subprocess.Popen(args, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", cwd=PY)
        for line in p.stdout:
            line = line.rstrip()
            if line:
                log.append(line[:200])
                on_line(line[:200])
        p.wait()
        return p.returncode

    try:
        if mode == "analyze":
            sh([sys.executable, os.path.join(PY, "run_bridge.py"), root, "--stages", "3", "--force", "--sheets", sheets_dir_of(root)], "도면 판별·짝짓기·도면-도면 검토")
            RUN["state"] = "done"
            RUN["progress"], RUN["stage"] = 100, "분석 완료"
            hist_add(RUN["project"], "analyze", time.time() - RUN["start"])
            log.append("분석 완료 — 판별 결과를 확인한 뒤 '모델 생성'을 누르세요")
            return
        sh([sys.executable, os.path.join(PY, "run_bridge.py"), root, "--stages", "4,5,6,7,8,10", "--force", "--rhino", "--sheets", sheets_dir_of(root)], "교각 시트 분리·형상·철근 생성·파이프·점검·좌표 배치")   # 6 파이프: 교각마다 전체파이프.3dm(Rhino, 시작 시 Rhino 모두 종료)
        sh([sys.executable, os.path.join(PY, "make_viewer.py"), os.path.join(root, "02 모델"), os.path.join(root, "02 모델", "viewer")], "뷰어 데이터 만들기")
        RUN["state"] = "done" if os.path.exists(os.path.join(root, "02 모델", "viewer", "model.json")) else "error"
        if RUN["state"] == "done":
            RUN["progress"], RUN["stage"] = 100, "완료"
            hist_add(RUN["project"], "model", time.time() - RUN["start"])
        log.append("완료" if RUN["state"] == "done" else "모델을 만들지 못했습니다(위 로그 확인)")
    except Exception as ex:
        log.append("오류: %s" % ex)
        RUN["state"] = "error"


@app.route("/api/run", methods=["POST"])
def run():
    if RUN["state"] == "running":
        abort(409, "이미 분석 중입니다")
    js = request.get_json(silent=True) or {}
    standard = js.get("standard") or ST.project(proj()).get("shape_roles") or ST.pipeline().get("default_shape_roles", "")
    mode = "analyze" if js.get("mode") == "analyze" else "model"
    RUN.update(state="running", log=[], start=time.time(), project=pname(), mode=mode)
    threading.Thread(target=_run, args=(standard, proj(), mode), daemon=True).start()
    return jsonify(ok=True, mode=mode)


@app.route("/api/run/status")
def run_status():
    return jsonify(state=RUN["state"], log=RUN["log"][-80:], seconds=int(time.time() - RUN["start"]) if RUN["start"] else 0, project=RUN["project"], mode=RUN.get("mode", "model"), progress=RUN.get("progress", 0), stage=RUN.get("stage", ""), expected=hist_expected(RUN["project"], RUN.get("mode", "model")))


# ------------------------------------------------------------------ 검토 엑셀(곡천교 시험용 생성기)
def ensure_audits():
    for i, pd in enumerate(pier_dirs(), 1):
        m3 = os.path.join(pd, "전체중심선.3dm")
        js = os.path.join(TEMP, "la%d.json" % i)
        sheet = glob.glob(os.path.join(sheets_dir(), "*_표%d.dxf" % i))
        if not os.path.exists(m3) or not sheet:
            continue
        if os.path.exists(js) and os.path.getmtime(js) > os.path.getmtime(m3):
            continue
        subprocess.run([sys.executable, os.path.join(PY, "length_audit.py"), m3, sheet[0], "--json", js], env=env(), capture_output=True)


def build_excels():
    ensure_audits()
    gen = os.path.join(decide_dir(), "검토엑셀_생성.py")
    if not os.path.exists(gen):
        abort(501, "이 프로젝트용 검토 엑셀 생성기가 없습니다(일반화 예정)")
    r = subprocess.run([sys.executable, gen], cwd=decide_dir(), env=dict(env(), EXPORT_TAG="v" + time.strftime("%H%M%S")), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        abort(500, (r.stdout + r.stderr)[-500:])


def latest(pattern):
    fs = sorted(glob.glob(os.path.join(decide_dir(), "내보내기", pattern)), key=os.path.getmtime)
    return fs[-1] if fs else None


def piers_info():
    """교각별 정보(이름·길이 대조·폴더·시트). 길이 대조 json 은 점검/표N/길이대조.json 에 두고 중심선보다 오래됐으면 다시 만든다."""
    out = []
    for i, pd in enumerate(pier_dirs(), 1):
        m3 = os.path.join(pd, "전체중심선.3dm")
        sheet = glob.glob(os.path.join(sheets_dir(), "*_표%d.dxf" % i))
        if not os.path.exists(m3) or not sheet:
            continue
        js = os.path.join(proj(), "점검", "표%d" % i, "길이대조.json")
        os.makedirs(os.path.dirname(js), exist_ok=True)
        if not (os.path.exists(js) and os.path.getmtime(js) > os.path.getmtime(m3)):
            subprocess.run([sys.executable, os.path.join(PY, "length_audit.py"), m3, sheet[0], "--json", js], env=env(), capture_output=True)
        name = "표%d" % i
        bj = os.path.join(pd, "받침좌표.json")
        if os.path.exists(bj):
            j = json.load(open(bj, encoding="utf-8"))
            name = "방향%d_%s" % (j["block_index"] + 1, j["pier"])
        la = json.load(open(js, encoding="utf-8")) if os.path.exists(js) else []
        out.append(dict(name=name, i=i, la=la, dir=pd, sheet=sheet[0]))
    return out


def _export_path(kind):
    d = os.path.join(decide_dir(), "내보내기")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "%s_%s_%s_v%s.xlsx" % (pname(), kind, time.strftime("%Y%m%d"), time.strftime("%H%M%S")))


def _curated():
    """곡천교처럼 손으로 다듬은 생성기가 있고 ?generic=1 이 아니면 그것을 쓴다."""
    return os.path.exists(os.path.join(decide_dir(), "검토엑셀_생성.py")) and request.args.get("generic") != "1"


@app.route("/api/coupler-mode", methods=["POST"])
def coupler_mode():
    """뷰어에서 고른 커플러 배치(mid·zigzag·none)를 결정 폴더 overrides.json 에 저장한다 — 다음에 모델을 다시 만들 때 같은 값을 쓴다."""
    mode = (request.get_json(silent=True) or {}).get("mode")
    if mode not in ("mid", "zigzag", "none"):
        return jsonify(ok=False, error="mid·zigzag·none 중 하나"), 400
    ddir = os.path.join(decide_dir(), "결정")
    os.makedirs(ddir, exist_ok=True)
    p = os.path.join(ddir, "overrides.json")
    ov = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    ov["coupler_mode"] = mode
    json.dump(ov, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return jsonify(ok=True, mode=mode)


@app.route("/api/detail-request", methods=["POST"])
def detail_request():
    """뷰어에서 선택한 철근(여러 개, 상·하면·여러 마크 가능)을 시공상세도 요청 파일로 저장한다 — 시공상세도 생성기가 이 파일의 철근 id 목록을 읽는다."""
    body = request.get_json(silent=True) or {}
    if not body.get("rebars"):
        return jsonify(ok=False, error="선택한 철근이 없습니다"), 400
    import time
    d = os.path.join(proj(), "03 시공상세도", "요청")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "시공상세도_요청_%s_%d개.json" % (time.strftime("%Y%m%d_%H%M%S"), len(body["rebars"])))
    body["saved"] = time.strftime("%Y-%m-%d %H:%M:%S")
    json.dump(body, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return jsonify(ok=True, path=path, count=len(body["rebars"]))


def _pier_dirs():
    """뷰어 루트 이름(방향N_Pk) → 02 모델/교각_표K 폴더, 표 번호."""
    import glob
    out = {}
    for d in sorted(glob.glob(os.path.join(proj(), "02 모델", "교각_표*"))):
        bj = os.path.join(d, "받침좌표.json")
        k = int((re.search(r"표(\d+)", os.path.basename(d)) or re.search(r"(\d+)", os.path.basename(d)) or [0, "0"])[1])        # 폴더 이름 '교각_표2_P2' 의 표 번호 2 (숫자를 이어 붙여 22 로 읽지 않음, 2026-11-18)
        if os.path.exists(os.path.join(d, "말뚝좌표.json")):                       # 말뚝좌표 표로 놓은 교각이 우선(옛 받침좌표.json 이 남아 있어도 이름이 섞이지 않게)
            out[json.load(open(os.path.join(d, "말뚝좌표.json"), encoding="utf-8"))["pier"]] = (d, k)
        elif os.path.exists(bj):
            j = json.load(open(bj, encoding="utf-8"))
            out["방향%d_%s" % (j["block_index"] + 1, j["pier"])] = (d, k)
        else:
            out["교각%d" % k] = (d, k)
    return out


@app.route("/api/detail-build", methods=["POST"])
def detail_build():
    """선택한 철근의 (교각, 마크)마다 시공상세도 dxf 를 만든다(생성기 rebar_detail_auto.py). 생성기는 마크 전체를 한 장으로 그린다."""
    import glob
    import subprocess
    import time
    body = request.get_json(silent=True) or {}
    reb = body.get("rebars") or []
    if not reb:
        return jsonify(ok=False, error="선택한 철근이 없습니다"), 400
    cfg = json.load(open(os.path.join(HERE, "..", "data", "detail_inputs.json"), encoding="utf-8"))
    sample = cfg["sample"] if os.path.isabs(cfg["sample"]) else os.path.join(proj(), cfg["sample"])
    if not os.path.exists(sample):                                              # 샘플(도곽 든 dxf)이 이 프로젝트에 없으면 설정 파일의 다른 후보를 쓴다
        for alt_ in cfg.get("sample_alt", []):
            alt_ = alt_ if os.path.isabs(alt_) else os.path.join(BASE, alt_)       # 상대 경로는 Code/rebar_pipeline 기준(새 프로젝트도 공용 샘플을 쓴다)
            if os.path.exists(alt_):
                sample = alt_
                break
    stamp = time.strftime("%Y%m%d_%H%M%S")
    outdir = os.path.join(proj(), "03 시공상세도", "출력", stamp)
    os.makedirs(outdir, exist_ok=True)
    json.dump(body, open(os.path.join(outdir, "요청.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    dirs = _pier_dirs()
    pairs = []
    for r in reb:
        k = (r.get("pier"), r.get("mark"))
        if k not in pairs:
            pairs.append(k)
    results = []
    for root, mk in pairs:
        item = dict(pier=root, mark=mk, ok=False)
        if root not in dirs:
            item["msg"] = "교각 폴더를 못 찾음"
            results.append(item)
            continue
        d, kk = dirs[root]
        model = os.path.join(d, "전체중심선.3dm")
        tabs = glob.glob(os.path.join(proj(), cfg["table"].format(k=kk)))
        for alt_ in cfg.get("table_alt", []):                                   # 교량마다 시트 폴더 이름이 다름(EGBIM교각별 / 교각별)
            if not tabs:
                tabs = glob.glob(os.path.join(proj(), alt_.format(k=kk)))
        if not os.path.exists(sample) or not tabs or not os.path.exists(model):
            item["msg"] = "입력 파일 없음(샘플 %s · 재료표 %s · 모델 %s)" % (os.path.exists(sample), bool(tabs), os.path.exists(model))
            results.append(item)
            continue
        out = os.path.join(outdir, "%s_%s.dxf" % (root, mk))
        try:
            r_ = subprocess.run([sys.executable, os.path.join(PY, "rebar_detail_auto.py"), model, mk, sample, tabs[0], out], capture_output=True, text=True, encoding="utf-8", timeout=int(cfg.get("timeout_sec", 900)), env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            tail = (r_.stdout + r_.stderr).strip().splitlines()
            if os.path.exists(out) and r_.returncode == 0:
                item.update(ok=True, file=out, msg="생성됨")
            else:
                item["msg"] = (tail[-1] if tail else "생성 실패")[:200]
        except subprocess.TimeoutExpired:
            item["msg"] = "시간 초과"
        results.append(item)
    json.dump(results, open(os.path.join(outdir, "결과.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return jsonify(ok=True, outdir=outdir, results=results)


BATCH = {"state": "idle", "log": [], "start": 0, "done": 0, "total": 0, "outdir": "", "fail": 0}


def _batch_run(piers, outdir, sample):
    """교각마다 rebar_detail_set.py(코핑 마크별·코핑 전체 종류별·기둥 합치기)를 두 개씩 병행해 돌린다. 앱 버튼 '전체 시공상세도 일괄'."""
    dirs = _pier_dirs()
    jobs = []
    for root in piers:
        if root not in dirs:
            BATCH["log"].append("%s: 교각 폴더를 못 찾음" % root)
            continue
        d, kk = dirs[root]
        model = os.path.join(d, "전체중심선.3dm")
        tabs = glob.glob(os.path.join(sheets_dir(), "*표%d.dxf" % kk))
        if not os.path.exists(model) or not tabs:
            BATCH["log"].append("%s: 모델 또는 재료표를 못 찾음" % root)
            continue
        nm = re.sub(r"[^0-9A-Za-z가-힣_]", "", root.split("(")[0]) or "교각"
        jobs.append((nm, model, tabs[0]))
    BATCH["total"] = len(jobs)
    lock = threading.Lock()
    queue = list(jobs)

    def worker():
        while True:
            with lock:
                if not queue:
                    return
                nm, model, tab = queue.pop(0)
            BATCH["log"].append("▶ %s 만드는 중" % nm)
            r = subprocess.run([sys.executable, "-W", "ignore", os.path.join(PY, "rebar_detail_set.py"), model, tab, sample, os.path.join(outdir, nm), nm],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PY))
            n_fail = (r.stdout + r.stderr).count("실패")
            with lock:
                BATCH["done"] += 1
                BATCH["fail"] += n_fail
                BATCH["log"].append("✔ %s 끝(실패 %d)" % (nm, n_fail) if r.returncode == 0 else "✖ %s 오류" % nm)

    ts = [threading.Thread(target=worker, daemon=True) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    # 끝나면 폴더 이름 뒤에 걸린 시간을 붙인다(사용자 2026-11-18: '20261118_100315_전체(P1~P12)_소요52분'). 폴더가 열려 있어 이름을 못 바꾸면 그대로 둔다.
    try:
        import math as _m_
        mins_ = max(1, int(_m_.ceil((time.time() - BATCH["start"]) / 60.0)))              # 분 단위 올림(사용자 2026-11-18)
        new_ = outdir + "_소요%d분" % mins_
        os.rename(outdir, new_)
        BATCH["outdir"] = new_
    except Exception:
        pass
    BATCH["state"] = "done"


@app.route("/api/detail-batch", methods=["POST"])
def detail_batch():
    """모든(또는 지정한) 교각의 시공상세도를 한꺼번에 만든다. 진행은 /api/detail-batch/status."""
    if BATCH["state"] == "running":
        abort(409, "이미 만드는 중입니다")
    body = request.get_json(silent=True) or {}
    dirs = _pier_dirs()
    piers = body.get("piers") or sorted(dirs, key=lambda t: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)])
    cfg = json.load(open(os.path.join(HERE, "..", "data", "detail_inputs.json"), encoding="utf-8"))
    sample = cfg["sample"] if os.path.isabs(cfg["sample"]) else os.path.join(proj(), cfg["sample"])
    if not os.path.exists(sample):
        for alt_ in cfg.get("sample_alt", []):
            alt_ = alt_ if os.path.isabs(alt_) else os.path.join(BASE, alt_)       # 상대 경로는 Code/rebar_pipeline 기준(새 프로젝트도 공용 샘플을 쓴다)
            if os.path.exists(alt_):
                sample = alt_
                break
    # 폴더 이름에 만든 교각을 넣는다(사용자 2026-11-18): 체크한 교각이면 '날짜_시각_(P3,P5)', 프로젝트 전부이면 '날짜_시각_전체(P1~P12)'
    def _nat(s_):
        return [int(x_) if x_.isdigit() else x_ for x_ in re.split(r"(\d+)", s_)]
    names_ = sorted(piers, key=_nat)
    safe_ = lambda s_: re.sub(r'[\/:*?"<>|]', "", s_)
    if len(names_) == len(dirs) and set(names_) == set(dirs):
        lab_ = "전체(%s~%s)" % (safe_(names_[0]), safe_(names_[-1])) if len(names_) > 1 else "전체(%s)" % safe_(names_[0])
    else:
        lab_ = "(%s)" % ",".join(safe_(n_) for n_ in names_)
    outdir = os.path.join(proj(), "03 시공상세도", "출력", time.strftime("%Y%m%d_%H%M%S") + "_" + lab_)
    os.makedirs(outdir, exist_ok=True)
    BATCH.update(state="running", log=[], start=time.time(), done=0, total=len(piers), outdir=outdir, fail=0)
    threading.Thread(target=_batch_run, args=(piers, outdir, sample), daemon=True).start()
    return jsonify(ok=True, outdir=outdir, total=len(piers))


@app.route("/api/detail-batch/status")
def detail_batch_status():
    return jsonify(state=BATCH["state"], done=BATCH["done"], total=BATCH["total"], fail=BATCH["fail"], outdir=BATCH["outdir"], log=BATCH["log"][-12:],
                   seconds=int(time.time() - BATCH["start"]) if BATCH["start"] else 0)


@app.route("/api/open-folder", methods=["POST"])
def open_folder():
    """저장 폴더를 탐색기 창으로 연다(프로젝트 폴더 안쪽만 허용)."""
    path = os.path.abspath((request.get_json(silent=True) or {}).get("path") or "")
    root = os.path.abspath(proj())
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if not (path == root or path.startswith(root + os.sep)) or not os.path.isdir(path):
        return jsonify(ok=False, error="프로젝트 폴더 밖이거나 없는 폴더입니다"), 400
    os.startfile(path)
    return jsonify(ok=True)


@app.route("/api/detail-full", methods=["POST"])
def detail_full():
    """선택한 교각의 전체 시공상세도(코핑: 정면도·평면도 + 단면, 기둥·말뚝: 정면도 + 철근이 바뀌는 높이마다 평면 단면)를 만든다."""
    import subprocess
    import time
    body = request.get_json(silent=True) or {}
    piers = body.get("piers") or []
    if not piers:
        return jsonify(ok=False, error="선택한 교각이 없습니다"), 400
    cfg = json.load(open(os.path.join(HERE, "..", "data", "detail_inputs.json"), encoding="utf-8"))
    sample = cfg["sample"] if os.path.isabs(cfg["sample"]) else os.path.join(proj(), cfg["sample"])
    if not os.path.exists(sample):
        for alt_ in cfg.get("sample_alt", []):
            alt_ = alt_ if os.path.isabs(alt_) else os.path.join(BASE, alt_)       # 상대 경로는 Code/rebar_pipeline 기준(새 프로젝트도 공용 샘플을 쓴다)
            if os.path.exists(alt_):
                sample = alt_
                break
    outdir = os.path.join(proj(), "03 시공상세도", "출력", time.strftime("%Y%m%d_%H%M%S") + "_전체")
    os.makedirs(outdir, exist_ok=True)
    dirs = _pier_dirs()
    results = []
    for root in dict.fromkeys(piers):
        item = dict(pier=root, files=[], ok=False)
        if root not in dirs:
            item["msg"] = "교각 폴더를 못 찾음"
            results.append(item)
            continue
        d, kk = dirs[root]
        model = os.path.join(d, "전체중심선.3dm")
        if not os.path.exists(model) or not os.path.exists(sample):
            item["msg"] = "입력 파일 없음(모델 %s · 샘플 %s)" % (os.path.exists(model), os.path.exists(sample))
            results.append(item)
            continue
        nm = re.sub(r"[^0-9A-Za-z가-힣_]", "", root.split("(")[0]) or "교각"
        jobs = [("rebar_detail_coping_all.py", [model, sample, os.path.join(outdir, nm + "_코핑"), "--pier", nm], ("_코핑_정면도_평면도.dxf", "_코핑_단면.dxf"))]
        for c in (1, 2):
            jobs.append(("rebar_detail_pier.py", [model, str(c), sample, os.path.join(outdir, "%s_기둥%d" % (nm, c)), "--pier", nm], ("_기둥%d_정면도.dxf" % c, "_기둥%d_단면.dxf" % c)))
        for script, args, suffixes in jobs:
            try:
                r_ = subprocess.run([sys.executable, os.path.join(PY, script)] + args, capture_output=True, text=True, encoding="utf-8", timeout=600, env=dict(os.environ, PYTHONPATH=PY, PYTHONIOENCODING="utf-8"))
                if r_.returncode == 0:
                    for sf in suffixes:
                        f_ = os.path.join(outdir, nm + sf)
                        if os.path.exists(f_):
                            item["files"].append(f_)
                else:
                    item["msg"] = ((r_.stdout + r_.stderr).strip().splitlines() or ["생성 실패"])[-1][:160]
            except subprocess.TimeoutExpired:
                item["msg"] = "시간 초과"
        item["ok"] = bool(item["files"])
        results.append(item)
    json.dump(results, open(os.path.join(outdir, "결과.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return jsonify(ok=True, outdir=outdir, results=results)


@app.route("/api/detail-file")
def detail_file():
    """만들어진 시공상세도 파일 내려받기(03 시공상세도 폴더 안만)."""
    from flask import send_file
    path = os.path.abspath(request.args.get("path", ""))
    root = os.path.abspath(os.path.join(proj(), "03 시공상세도"))
    if not path.startswith(root) or not os.path.isfile(path):
        return jsonify(ok=False, error="파일을 찾을 수 없습니다"), 404
    return send_file(path, as_attachment=True)


@app.route("/api/export/draw-draw")
def export_dd():
    if _curated():
        build_excels()
        f = latest("*도면-도면_확인요청_*.xlsx")
    else:
        piers = piers_info()
        if not piers:
            abort(404, "모델이 없습니다 — 먼저 도면을 올려 분석하세요")
        f = _export_path("도면-도면_확인요청")
        EG.draw_draw_xlsx(pname(), piers, f, os.path.join(proj(), "점검", "이미지"))
    if not f:
        abort(404)
    return send_file(f, as_attachment=True, download_name=os.path.basename(f))


@app.route("/api/export/draw-model")
def export_dm():
    if _curated():
        build_excels()
        f = latest("*도면-모델_점검_*.xlsx")
    else:
        piers = piers_info()
        if not piers:
            abort(404, "모델이 없습니다 — 먼저 도면을 올려 분석하세요")
        notes = {}
        ln_ = ST.project(proj()).get("length_notes")
        if ln_ and os.path.exists(ST.data_file(ln_)):
            notes = {k: v for k, v in json.load(open(ST.data_file(ln_), encoding="utf-8")).items() if not k.startswith("_")}
        f = _export_path("도면-모델_점검")
        EG.draw_model_xlsx(pname(), piers, f, os.path.join(proj(), "점검", "이미지"), notes)
    if not f:
        abort(404)
    return send_file(f, as_attachment=True, download_name=os.path.basename(f))


def ensure_interference():
    out = []
    for i, pd in enumerate(pier_dirs(), 1):
        m3 = os.path.join(pd, "전체중심선.3dm")
        bj = os.path.join(pd, "받침좌표.json")
        if not os.path.exists(m3):
            continue
        jp = os.path.join(proj(), "점검", "표%d" % i, "간섭.json")
        os.makedirs(os.path.dirname(jp), exist_ok=True)
        if not (os.path.exists(jp) and os.path.getmtime(jp) > os.path.getmtime(m3)):
            subprocess.run([sys.executable, os.path.join(PY, "interference_check.py"), m3, "--json", jp], env=env(), capture_output=True)
        name = "표%d" % i
        if os.path.exists(bj):
            j = json.load(open(bj, encoding="utf-8"))
            name = "방향%d_%s" % (j["block_index"] + 1, j["pier"])
        out.append((name, jp))
    return out


@app.route("/api/export/check-history")
def export_check_history():
    """점검 결과(길이 대조·간섭·굽힘)를 날짜별 보관본과 현재까지 쌓아 비교한 엑셀."""
    sys.path.insert(0, PY)
    import check_history as CH
    out = _export_path("점검_날짜별비교")                         # 프로젝트 폴더 안 05 결정필요/내보내기 에 저장(사용자 2026-11-18)
    try:
        CH.build(proj(), out)
    except SystemExit as e:
        abort(404, str(e))
    return send_file(out, as_attachment=True, download_name=os.path.basename(out))


@app.route("/api/export/interference")
def export_if():
    piers = ensure_interference()
    if not piers:
        abort(404, "모델이 없습니다 — 먼저 도면을 올려 분석하세요")
    out = _export_path("간섭list")                                # 프로젝트 폴더 안 05 결정필요/내보내기 에 저장(사용자 2026-11-18)
    EX.interference_xlsx(proj(), piers, out, os.path.join(proj(), "점검", "간섭이미지"))
    return send_file(out, as_attachment=True, download_name=os.path.basename(out))


# ------------------------------------------------------------------ 결정 엑셀 받기
def _decision_dir():
    d = os.path.join(decide_dir(), "결정")
    os.makedirs(d, exist_ok=True)
    return d


@app.route("/api/import/<kind>", methods=["POST"])
def import_decisions(kind):
    if kind not in ("draw-draw", "draw-model"):
        abort(404)
    f = request.files.get("file")
    if not f:
        abort(400, "파일이 없습니다")
    d = _decision_dir()
    saved = os.path.join(d, "올린_%s_%s.xlsx" % (kind, time.strftime("%Y%m%d_%H%M%S")))
    f.save(saved)
    res = EX.read_decisions(saved)
    res["kind"], res["file"] = kind, os.path.basename(f.filename or saved)
    json.dump(res, open(os.path.join(d, "decisions_%s.json" % kind), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return jsonify(res)


@app.route("/api/decisions/<kind>")
def get_decisions(kind):
    p = os.path.join(_decision_dir(), "decisions_%s.json" % kind)
    if not os.path.exists(p):
        return jsonify(sheets=[], decided=0, total=0, kind=kind)
    return jsonify(json.load(open(p, encoding="utf-8")))


@app.route("/api/decisions/apply", methods=["POST"])
def apply_decisions():
    """받은 결정을 반영 규칙(overrides.json)으로 만들고 요약을 돌려준다. 이어서 /api/run 을 호출하면 새 규칙으로 모델을 다시 만든다."""
    ov, rows = DA.write_overrides(decide_dir())
    cnt = {}
    for r in rows:
        cnt[r["kind"]] = cnt.get(r["kind"], 0) + 1
    return jsonify(overrides=ov, counts=cnt, rows=rows)


@app.route("/api/decisions/report")
def decisions_report():
    p = os.path.join(_decision_dir(), "반영_보고.json")
    return jsonify(rows=json.load(open(p, encoding="utf-8")) if os.path.exists(p) else [])



@app.route("/api/import-model", methods=["POST"])
def import_model():
    """3dm(라이노) · obj · ifc 를 뷰어 JSON 으로 바꿔 돌려준다. rvt 는 읽을 수 없어 IFC 로 내보내도록 안내한다."""
    f = request.files.get("file")
    if not f:
        abort(400, "파일이 없습니다")
    name = os.path.basename(f.filename or "model")
    d = os.path.join(proj(), "00 업로드_모델")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    f.save(p)
    try:
        res = MI.to_viewer(p)
    except ValueError as ex:
        return jsonify(error=str(ex)), 415
    except Exception as ex:
        return jsonify(error="읽는 중 오류: %s" % ex), 500
    res["file"] = name
    return jsonify(res)


# ------------------------------------------------------------------ 화면
@app.route("/")
@app.route("/viewer.html")
def index():
    r = send_from_directory(WEB, "viewer.html")
    r.headers["Cache-Control"] = "no-store"
    return r


@app.route("/model.json")
def model_json():
    p = os.path.join(proj(), "02 모델", "viewer")
    if not os.path.exists(os.path.join(p, "model.json")):
        abort(404)
    r = send_from_directory(p, "model.json")
    r.headers["Cache-Control"] = "no-store"
    return r


@app.route("/api/status")
def status():
    return jsonify(project=proj(), name=pname(), time=time.strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    print("앱 서버: http://localhost:%d  기본 프로젝트 %s" % (PORT, DEFAULT))
    if HOST != "127.0.0.1":
        import socket
        print("사내 공유 모드: 다른 PC에서 http://%s:%d 로 접속" % (socket.gethostbyname(socket.gethostname()), PORT))
    app.run(host=HOST, port=PORT, threaded=True)
