p = "app_server.py"
s = open(p, encoding="utf-8").read()
s = s.replace("import decision_apply as DA  # noqa: E402", "import decision_apply as DA  # noqa: E402\nimport model_import as MI  # noqa: E402", 1)
extra = '''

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
'''
s = s.replace("\n# ------------------------------------------------------------------ 화면", extra + "\n\n# ------------------------------------------------------------------ 화면", 1)
open(p, "w", encoding="utf-8").write(s)
print("server patched")
