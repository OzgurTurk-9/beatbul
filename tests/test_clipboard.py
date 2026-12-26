import os
import subprocess

import pytest

import clipboard


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_reads_copied_text():
    text = "https://youtu.be/dQw4w9WgXcQ Işık"
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:COPIED"],
                   env={**os.environ, "COPIED": text}, check=True)
    assert clipboard.read() == text
