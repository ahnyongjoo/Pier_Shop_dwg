# -*- coding: utf-8 -*-
"""app_server.py 에 간섭 list 내보내기·결정 엑셀 받기 API 를 덧붙이는 일회용 패치."""
p = "app_server.py"
s = open(p, encoding="utf-8").read()
s = s.replace("HERE = os.path.dirname(os.path.abspath(__file__))\n", "HERE = os.path.dirname(os.path.abspath(__file__))\nsys.path.insert(0, HERE)\nimport json\nimport exporters as EX\n", 1)
s = s.replace("from flask import Flask, abort, jsonify, send_file, send_from_directory", "from flask import Flask, abort, jsonify, request, send_file, send_from_directory")
extra = r'''

def ensure_interference():
    """교각별 간섭 json(점검/표N/간섭.json) 이 중심선보다 새로우면 건너뛰고 아니면 interference_check 실행(교각당 약 20초)."""
    out = []
    for i in range(1, 7):
        m3 = os.path.join(PROJ, "02 모델", "교각_표%d" % i, "전체중심선.3dm")
        bj = os.path.join(PROJ, "02 모델", "교각_표%d" % i, "받침좌표.json")
        if not os.path.exists(m3):
            continue
        jp = os.path.join(PROJ, "점검", "표%d" % i, "간섭.json")
        os.makedirs(os.path.dirname(jp), exist_ok=True)
        if not (os.path.exists(jp) and os.path.getmtime(jp) > os.path.getmtime(m3)):
            subprocess.run([sys.executable, os.path.join(PY, "interference_check.py"), m3, "--json", jp], env=_env(), capture_output=True)
        name = "표%d" % i
        if os.path.exists(bj):
            j = json.load(open(bj, encoding="utf-8"))
            name = "방향%d_%s" % (j["block_index"] + 1, j["pier"])
        out.append((name, jp))
    return out


@app.route("/api/export/interference")
def export_if():
    piers = ensure_interference()
    out = os.path.join(TEMP, "%s_간섭list_%s.xlsx" % (os.path.basename(os.path.normpath(PROJ)), time.strftime("%Y%m%d")))
    EX.interference_xlsx(PROJ, piers, out, os.path.join(PROJ, "점검", "간섭이미지"))
    return send_file(out, as_attachment=True, download_name=os.path.basename(out))


def _decision_dir():
    d = os.path.join(DECIDE, "결정")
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
'''
s = s.replace('\n@app.route("/api/status")', extra + '\n\n@app.route("/api/status")', 1)
open(p, "w", encoding="utf-8").write(s)
print("patched")
