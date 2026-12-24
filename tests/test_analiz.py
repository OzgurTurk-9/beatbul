import sys
from pathlib import Path
import numpy as np, pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import analiz
from beat_core import file_name

R = analiz.RATE


def beat(bpm, root, minor, style, seconds=60, seed=0):
    """Davul, 808 ve akorlu sentetik beat."""
    rng = np.random.default_rng(seed); n = int(seconds * R); out = np.zeros(n + R)
    step = 60 / bpm / 4
    def add(t, s):
        i = int(t * R); out[i:i + len(s)] += s[:len(out) - i]
    t = np.arange(int(.3 * R)) / R
    kick = np.sin(2 * np.pi * (50 * t + 8 * (1 - np.exp(-t * 30)))) * np.exp(-t * 12)
    snare = rng.normal(size=len(t)) * np.exp(-t * 18) * .6
    hat = np.diff(rng.normal(size=len(t) + 1)) * np.exp(-t * 60) * .2
    kicks, snares, hats = {"trap": ([0, 6, 10], [8], range(0, 16, 2)), "boombap": ([0, 7, 10], [4, 12], range(0, 16, 2)),
                           "drill": ([0, 6, 11], [6, 14], [0, 3, 6, 8, 11, 14])}[style]
    prog = [(0, minor), (8, False), (3, False), (10, False)] if minor else [(0, False), (7, False), (9, True), (5, False)]
    for bar in range(int(seconds / (16 * step))):
        s0 = bar * 16 * step
        for k in kicks: add(s0 + k * step, kick)
        for k in snares: add(s0 + k * step, snare)
        for k in hats: add(s0 + k * step, hat)
        off, mn = prog[bar % 4]; tt = np.arange(int(16 * step * R)) / R
        for iv, g in ((-24, .5), (0, .15), (3 if mn else 4, .15), (7, .15)):
            f = 440 * 2 ** ((60 + root + off + iv - 69) / 12)
            add(s0, g * sum(np.sin(2 * np.pi * f * h * tt) / h ** 1.5 for h in (1, 2, 3)) * np.exp(-tt * .7))
    return (out[:n] / np.abs(out).max()).astype("f4")


CASES = [(140, 6, True, "trap"), (92, 0, False, "boombap"), (87, 9, True, "boombap"), (143, 1, True, "drill"),
         (128, 7, True, "trap"), (155, 4, True, "trap"), (110, 2, False, "boombap"), (101, 10, True, "trap")]


@pytest.mark.parametrize("bpm,root,minor,style", CASES)
def test_estimates(bpm, root, minor, style):
    audio = beat(bpm, root, minor, style)
    assert analiz.estimate_bpm(audio) == bpm
    # Aynı notaları kullanan paralel ton (ör. Am / C) kabul edilir.
    assert analiz.estimate_key(audio) in (analiz.key_name(root, minor), analiz.key_name(root + (3 if minor else 9), not minor))


def test_no_guess():
    assert analiz.estimate_bpm(np.zeros(R * 20, "f4")) is None
    assert analiz.estimate_key(np.zeros(R * 20, "f4")) is None


def test_keysh(tmp_path):
    import subprocess, imageio_ffmpeg
    webm = tmp_path / "b.webm"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "f32le", "-ar", str(R), "-ac", "1", "-i", "-",
                    "-c:a", "libopus", str(webm)], input=beat(92, 0, False, "boombap", 40).tobytes(), check=True)
    assert analiz.keysh_key(webm) in ("Cmaj", "Am")
    assert analiz.keysh_key(tmp_path / "yok.webm") is None


@pytest.mark.parametrize("text,bpm,key", [
    ("Dark Trap Beat 140 BPM F# Minor", 140, "F#m"), ("BPM: 92 | Key: Am", 92, "Am"),
    ("Eb min 150bpm", 150, "D#m"), ("Beat (142.5 BPM) C Major", 142.5, "Cmaj"), ("BPM 97,5", 97.5, None),
    ("I Am Free type beat 2026", None, None), ("DM me for beats", None, None), ("Cb minor", None, "Bm"), ("B♭ minor", None, "A#m"), ("F# major", None, "F#maj")])
def test_text(text, bpm, key):
    assert (analiz.bpm_from_text(text), analiz.key_from_text(text)) == (bpm, key)


def test_file_name():
    a = analiz.Analysis(140, "F#m", True)
    assert file_name("Gece", a) == "Gece - 140 BPM - F#m"
    assert file_name("Gece 140 bpm", a) == "Gece 140 bpm - F#m"


def test_full_download_names_file(tmp_path, monkeypatch):
    import wave, beat_core
    src = tmp_path / "s.wav"
    with wave.open(str(src), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(R)
        w.writeframes((beat(140, 6, True, "trap", 30) * 32000).astype("<i2").tobytes())
    info = {"title": "Gece", "description": "Key: F# minor"}
    def fake(url, options, download, failure):
        import shutil; shutil.copy(src, options["outtmpl"].replace("%(ext)s", "wav"))
        return dict(info)
    monkeypatch.setattr(beat_core, "_extract", fake)
    b = beat_core.download("https://youtu.be/dQw4w9WgXcQ", ["wav"], tmp_path / "out")
    assert b.files[0].name == "Gece - 140 BPM - F#m.wav" and b.analysis.estimated and not b.analysis.backup_key
    info["description"] = ""
    monkeypatch.setattr(analiz, "keysh_key", lambda source: None)
    assert beat_core.download("https://youtu.be/dQw4w9WgXcQ", ["wav"], tmp_path / "out2").analysis.backup_key
