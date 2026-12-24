"""Eklentinin senkron çalmasını sahte bir projeyle dener. Kullanım: senkron_dene.py "Senkron Dene.exe" """
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

root = Path(__file__).parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import numpy as np

import bolumler
from test_analiz import R, beat
from test_senkron import save

RATE = 48000
folder = Path(tempfile.mkdtemp())
source = save(folder / "Gece - 140 BPM.wav", np.concatenate([np.zeros(int(.4 * R)), beat(140, 6, True, "trap", 42)]))
run = subprocess.run([sys.argv[1], str(source), str(folder / "out.wav")], capture_output=True, text=True, timeout=150)
print(run.stdout, run.stderr)
assert run.returncode == 0
with wave.open(str(folder / "out.wav")) as w:
    raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 2, 3)[:, 0].astype(int)
sound = (raw[:, 0] | raw[:, 1] << 8 | raw[:, 2] << 16)
sound = np.where(sound >= 1 << 23, sound - (1 << 24), sound) / (1 << 23)


def off_beat(part, bpm):
    """Vuruşların projedeki yerinden kayması, milisaniye."""
    n = int(len(part) * R / RATE)
    unit, phase = bolumler._grid(np.interp(np.arange(n) * RATE / R, np.arange(len(part)), part).astype("f4"), bpm)
    return ((phase + unit / 2) % unit - unit / 2) * 1000


at = lambda seconds: int(seconds * RATE)
shifts = {"120 BPM": off_beat(sound[:at(4)], 120), "başa sarınca": off_beat(sound[at(4):at(8)], 120), "90 BPM": off_beat(sound[at(9):], 180)}
print("kayma (ms):", {k: round(float(v), 1) for k, v in shifts.items()}, "dururken:", np.abs(sound[at(8.05):at(8.9)]).max())
assert max(map(abs, shifts.values())) < 20 and np.abs(sound[at(8.05):at(8.9)]).max() == 0 and np.abs(sound[:at(4)]).max() > 0.1
