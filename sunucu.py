"""Penceresiz sunucu: FL Studio eklentisi arayüzü bunun üzerinden gösterir.

Adresini ve anahtarını verilen dosyaya yazar ve eklentiyi çalıştıran program kapanınca kendisi de kapanır.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from server import Server

_PICK = ("import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();"
         "r.attributes('-topmost',True);print(f.askdirectory(initialdir=sys.argv[1],parent=r))")


def pick_folder(current: Path) -> str | None:
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", _PICK, str(current)], capture_output=True, text=True,
                            encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.stdout.strip() or None


def wait_for_exit(pid: int) -> None:
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if handle:
            kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0xFFFFFFFF)
        return
    while True:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adres", type=Path, required=True)
    parser.add_argument("--ebeveyn", type=int, required=True)
    args = parser.parse_args()
    server = Server()
    server.pick_folder = pick_folder
    threading.Thread(target=server.serve_forever, daemon=True).start()
    temp = args.adres.with_suffix(".tmp")
    temp.write_text(f"{server.url}\n{server.token}", encoding="ascii")
    temp.replace(args.adres)
    wait_for_exit(args.ebeveyn)
    os._exit(0)


if __name__ == "__main__":
    main()
