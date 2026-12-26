"""Server without a window. The FL Studio plugin shows the interface through it.

It writes its address to the given file and exits together with the program that hosts the plugin.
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


def yield_to_host() -> None:
    """Lets FL Studio go first when the CPU is busy. The programs started from here, such as FFmpeg, inherit this."""
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS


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
    parser.add_argument("--address-file", type=Path, required=True)
    parser.add_argument("--parent-pid", type=int, required=True)
    args = parser.parse_args()
    yield_to_host()
    server = Server()
    server.pick_folder = pick_folder
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.channels.keep_synced()
    temp = args.address_file.with_suffix(".tmp")
    temp.write_text(server.url, encoding="ascii")
    temp.replace(args.address_file)
    wait_for_exit(args.parent_pid)
    os._exit(0)


if __name__ == "__main__":
    main()
