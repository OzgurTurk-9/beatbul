import subprocess, sys, time, urllib.request
from pathlib import Path


def test_handshake_and_parent_exit(tmp_path):
    address = tmp_path / "x.address"
    parent = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    child = subprocess.Popen([sys.executable, str(Path(__file__).parents[1] / "app" / "headless.py"), "--address-file", str(address), "--parent-pid", str(parent.pid)])
    try:
        for _ in range(300):
            if address.exists(): break
            time.sleep(0.1)
        assert b"app.js" in urllib.request.urlopen(address.read_text()).read()
        parent.communicate(b"\n")
        assert child.wait(10) == 0
    finally:
        parent.kill(); child.kill()
