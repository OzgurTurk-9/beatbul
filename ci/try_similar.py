"""Tries the installed sound description for real: downloads the models and describes a generated beat."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(os.environ["LOCALAPPDATA"]) / "Beatbul"
sys.path.insert(0, str(root / "app"))
import imageio_ffmpeg
import style

with tempfile.TemporaryDirectory() as tmp:
    beat = Path(tmp) / "beat.wav"
    kick = "aevalsrc='0.8*sin(2*PI*55*t)*exp(-8*mod(t,0.43))+0.2*sin(2*PI*440*t)*exp(-6*mod(t,0.86))':d=30"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi", "-i", kick, str(beat)], check=True)
    found = style.describe(beat, style.fetch_models(Path(tmp) / "models"))
    print(found["genre_chances"], found["mood_chances"])
    assert len(found["vector"]) == 64
