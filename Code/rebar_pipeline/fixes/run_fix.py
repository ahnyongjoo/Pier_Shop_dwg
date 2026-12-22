# -*- coding: utf-8 -*-
r"""fixes 스크립트 실행 도우미: 교량별 값 파일(values/*.json)의 값을 스크립트 앞에 넣어 Rhino 에서 실행한다.

사용 (Rhino 8 에서 고칠 모델을 열고, Rhino 소켓 서버(포트 9876)를 켠 뒤):
    python fixes/run_fix.py <스크립트 이름> --values fixes/values/운곡교.json            # 시험(DRY, 모델 안 바뀜)
    python fixes/run_fix.py <스크립트 이름> --values fixes/values/운곡교.json --apply    # 실제 적용
    python fixes/run_fix.py <스크립트 이름> --values ... --set JLAP=1000 --root P1완도_모델방
    python fixes/run_fix.py <스크립트 이름> --values ... --save 실행본.py   # Rhino 로 보내지 않고 파일만 만든다(RunPythonScript 로 실행)
    python fixes/run_fix.py --list --values fixes/values/운곡교.json           # 값 파일에 든 스크립트와 빠진 값

값 파일에서 값이 null 이면 아직 정하지 않은 값이다. --set 으로 주거나 파일에 넣기 전에는 실행하지 않는다.
ROOT(객체 이름 머리)는 비워 두면 스크립트가 모델에서 스스로 찾는다.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "공통"))
FUNC_SCRIPTS = ("ungok_cap_leg_resize", "coping_leg_rules")
ESC = "[u-escaped]"
# 소켓 서버(rhino_mcp_client)는 결과를 str() 로 보내는데, 한글이 섞인 unicode 는 IronPython 에서 ascii 오류가 난다 → \\u 표기로 보내고 받는 쪽에서 되돌린다.
SAFE_RESULT = """_r = _r if isinstance(_r, basestring) else repr(_r)
result = %r + unicode(_r).encode('unicode_escape')
del _r
""" % ESC


def find_script(name):
    for sub in ("공통", "교량별"):
        p = os.path.join(HERE, sub, name + ".py")
        if os.path.exists(p):
            return p
    raise SystemExit("스크립트를 찾지 못함: %s (fixes/공통, fixes/교량별 의 파일 이름에서 .py 를 뺀 이름)" % name)


def lit(v):
    """JSON 값 → IronPython 2.7 소스 표기(한글 문자열은 u'')."""
    if isinstance(v, str):
        return "u" + repr(v)
    if isinstance(v, bool) or v is None:
        return repr(v)
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(lit(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join("%s: %s" % (lit(k), lit(x)) for k, x in v.items()) + "}"
    raise ValueError(v)


def parse_set(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k.strip()] = json.loads(v)
        except ValueError:
            out[k.strip()] = v
    return out


def build(name, params, dry, root):
    src = open(find_script(name), encoding="utf-8").read()
    missing = [k for k, v in params.items() if v is None]
    if missing:
        raise SystemExit("값이 비어 있음(%s): %s — 값 파일에 넣거나 --set 으로 주세요." % (name, ", ".join(missing)))
    head = "# -*- coding: utf-8 -*-\n"
    if name == "coping_leg_rules":
        kw = ", ".join("%s=%s" % (k, lit(v)) for k, v in params.items())
        return head + "ns = {}\nexec(compile(%s, 'coping_leg_rules.py', 'exec'), ns)\n_r = ns['run'](dry=%s, root=%s%s)\n" % (
            lit(src), dry, lit(root or None), (", " + kw) if kw else "") + SAFE_RESULT
    if name == "ungok_cap_leg_resize":
        return head + src + "\n_r = run(%s, %s, %s)\n" % (lit(params.get("J_BY_MARK")), dry, lit(root or None)) + SAFE_RESULT
    lines = ["DRY = %s" % dry]
    if root:
        lines.append("ROOT = %s" % lit(root))
    lines += ["%s = %s" % (k, lit(v)) for k, v in params.items()]
    return head + "\n".join(lines) + "\n" + src


def main():
    ap = argparse.ArgumentParser(description="fixes 스크립트를 교량별 값으로 Rhino 에서 실행")
    ap.add_argument("script", nargs="?")
    ap.add_argument("--values", help="교량별 값 파일(fixes/values/*.json)")
    ap.add_argument("--apply", action="store_true", help="실제로 모델을 바꾼다(없으면 DRY 시험)")
    ap.add_argument("--root", default=None, help="객체 이름 머리(비우면 자동)")
    ap.add_argument("--set", action="append", help="값 덮어쓰기 K=V (V 는 JSON: 1000, [\"C7\"], {\"C12\":1000})")
    ap.add_argument("--save", help="Rhino 로 보내지 않고 실행본 파일만 저장")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    vals = json.load(open(a.values, encoding="utf-8")) if a.values else {}
    scripts = vals.get("스크립트", {})
    if a.list:
        for k, v in scripts.items():
            miss = [x for x, y in v.items() if y is None]
            print("%-28s %s" % (k, ("빠진 값: " + ", ".join(miss)) if miss else "값 준비됨"))
        return
    if not a.script:
        ap.error("스크립트 이름을 주세요(또는 --list)")
    params = dict(scripts.get(a.script, {}))
    params.update(parse_set(a.set))
    root = a.root if a.root is not None else (vals.get("ROOT") or None)
    code = build(a.script, params, not a.apply, root)
    if a.save:
        open(a.save, "w", encoding="utf-8").write(code)
        print("저장:", a.save)
        return
    import rhino_call as RC
    r = RC.call("execute_code", {"code": code}, timeout=900)
    if r.get("status") != "success":
        print("오류:", r.get("message"))
        sys.exit(1)
    res = r.get("result")
    if res and res.startswith(ESC):
        res = res[len(ESC):].encode("ascii", "replace").decode("unicode_escape")
    print(res if res else json.dumps(r.get("variables", {}), ensure_ascii=False, indent=1)[:6000])
    print("(시험 실행 — 모델은 바뀌지 않음. 적용하려면 --apply)" if not a.apply else "(적용됨 — Rhino 에서 저장하세요)")


if __name__ == "__main__":
    main()
