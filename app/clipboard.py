"""Reads text from the Windows clipboard. The page itself may only do that after a permission prompt."""
from __future__ import annotations

import os
import time

LIMIT = 10_000


def read() -> str:
    """The copied text, or an empty string if something else or nothing was copied."""
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.OpenClipboard.argtypes = [wintypes.HWND]
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = [wintypes.HANDLE]
    for _ in range(20):  # another program may be using it for a moment
        if user.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        raise OSError("Another program is using the clipboard. Try again.")
    try:
        handle = user.GetClipboardData(13)  # CF_UNICODETEXT
        address = kernel.GlobalLock(handle) if handle else None
        if not address:
            return ""
        try:
            return ctypes.wstring_at(address)[:LIMIT]
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()
