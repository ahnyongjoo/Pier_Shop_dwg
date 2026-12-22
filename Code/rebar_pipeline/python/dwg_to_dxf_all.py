# -*- coding: utf-8 -*-
"""폴더 아래의 .dwg 를 전부 찾아 옆에 같은 이름의 .dxf 로 바꾼다(Rhino headless: CreateHeadless -> Import -> Export).
이미 같은 .dwg(크기·수정시각 같음)에서 바꾼 .dxf 가 있으면 건너뛰고, 새 파일·바뀐 파일만 변환한다. 기록: <폴더>/.dwg2dxf_manifest.json
도면(dwg)을 받으면 무조건 이 도구를 먼저 돌린다(RULES G0·G4). Rhino 서버(9876)가 꺼져 있으면 직접 켠다.
사용: python dwg_to_dxf_all.py <폴더> [--force]"""
import json
import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings as ST  # noqa: E402

RHINO = os.environ.get("RHINO_EXE") or ST.pipeline().get("rhino_exe", r"C:\Program Files\Rhino 8\System\Rhino.exe")
CLIENT = os.environ.get("RHINO_MCP_CLIENT") or os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rhino_mcp", "rhino_mcp_client.py"))  # 저장소의 Code/rhino_mcp
PORT = 9876


def server_up():
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=2).close()
        return True
    except OSError:
        return False


def ensure_server():
    if server_up():
        return
    arg = '/runscript="-_RunPythonScript ""%s"""' % CLIENT
    subprocess.Popen('"%s" %s' % (RHINO, arg))
    for _ in range(60):
        time.sleep(3)
        if server_up():
            return
    raise RuntimeError("Rhino 서버(9876)를 켜지 못함")


def run_code(code):
    s = socket.create_connection(("127.0.0.1", PORT), timeout=900)
    s.sendall(json.dumps({"type": "execute_code", "params": {"code": code}}).encode("utf-8"))
    buf = b""
    while True:
        chunk = s.recv(1 << 20)
        buf += chunk
        try:
            return json.loads(buf.decode("utf-8"))
        except ValueError:
            if not chunk:
                raise


CODE = u'''# -*- coding: utf-8 -*-
import Rhino, os
hd = Rhino.RhinoDoc.CreateHeadless(None)
ok = hd.Import(SRC)
c = hd.Objects.Count
ok2 = hd.Export(DST) if c > 0 else False
result = "import=%s objs=%d export=%s size=%d" % (ok, c, ok2, os.path.getsize(DST) if os.path.exists(DST) else -1)
'''


def main():
    root = sys.argv[1]
    force = "--force" in sys.argv
    man_path = os.path.join(root, ".dwg2dxf_manifest.json")
    man = json.load(open(man_path, encoding="utf-8")) if os.path.exists(man_path) else {}
    todo = []
    for dp, _, fs in os.walk(root):
        for f in sorted(fs):
            if f.lower().endswith(".dwg"):
                src = os.path.join(dp, f)
                dst = src[:-4] + ".dxf"
                st = os.stat(src)
                sig = "%d|%d" % (st.st_size, int(st.st_mtime))
                if force or not os.path.exists(dst) or man.get(src) != sig:
                    todo.append((src, dst, sig))
    print("변환 대상 %d개" % len(todo))
    if not todo:
        return
    ensure_server()
    for src, dst, sig in todo:
        r = run_code(u'SRC = u"%s"\nDST = u"%s"\n' % (src.replace("\\", "/"), dst.replace("\\", "/")) + CODE)
        msg = r.get("result", r.get("message", ""))
        print(os.path.basename(src), "->", msg)
        if "export=True" in str(msg):
            man[src] = sig
    json.dump(man, open(man_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
