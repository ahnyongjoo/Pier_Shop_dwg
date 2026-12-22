p = "app_server.py"
s = open(p, encoding="utf-8").read()
s = s.replace("import model_import as MI  # noqa: E402", "import model_import as MI  # noqa: E402\nimport exporters_generic as EG  # noqa: E402", 1)
a = s.index("@app.route(\"/api/export/draw-draw\")")
b = s.index("def ensure_interference():")
new = r'''def piers_info():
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
        np_ = os.path.join(DATA, "length_notes_%s.json" % pname())  # 프로젝트별 길이 메모(있을 때만, 예: length_notes_곡천교.json)
        if os.path.exists(np_):
            notes = {k: v for k, v in json.load(open(np_, encoding="utf-8")).items() if not k.startswith("_")}
        f = _export_path("도면-모델_점검")
        EG.draw_model_xlsx(pname(), piers, f, os.path.join(proj(), "점검", "이미지"), notes)
    if not f:
        abort(404)
    return send_file(f, as_attachment=True, download_name=os.path.basename(f))


'''
s = s[:a] + new + s[b:]
open(p, "w", encoding="utf-8").write(s)
print("generic wired")
