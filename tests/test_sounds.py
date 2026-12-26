import subprocess, time, wave
from pathlib import Path
import imageio_ffmpeg, numpy as np, pytest
import analysis, core, sounds as sounds_module
from test_analysis import R, beat
from test_server import app, call

ID = "dQw4w9WgXcQ"


def save(path, audio, rate=R):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    "-ar", "44100", "-ac", "2", str(path)], input=audio.astype("<f4").tobytes(), check=True)
    return path


def wait(ask, *key):
    for _ in range(200):
        got = ask(*key)
        if got["state"] == "ready": return got
        time.sleep(0.05)
    raise AssertionError("did not finish")


@pytest.fixture
def song(tmp_path):
    """A 140 BPM beat that starts after 0.4 seconds of silence."""
    return save(tmp_path / "beat" / "Gece - 140 BPM - F#m.wav", np.concatenate([np.zeros(int(.4 * R)), beat(140, 6, True, "trap", 42)]))


@pytest.fixture
def sounds(tmp_path):
    s = sounds_module.Sounds(tmp_path / "cache")
    yield s
    s.close()


def test_tone(sounds, song):
    got = wait(sounds.ask, "tone", str(song), -1)
    assert Path(got["target"]) == song.parent / "Transposed" / "Gece - 140 BPM - Fm (-1).wav"
    assert b"acid" in Path(got["file"]).read_bytes()[:200]
    assert analysis.estimate_key(analysis._decode(Path(got["file"]))) in ("Fm", "G#maj")
    assert sounds_module.tone_name("Beat - Amaj", 3) == "Beat - Cmaj (+3)" and sounds_module.tone_name("Beat", 3) == "Beat (+3)"


def test_pieces_join_unheard(tmp_path, monkeypatch):
    """A beat done in pieces has the length of one done in one go, and no click, dropout or doubling at the seams."""
    t = np.arange(50 * R) / R
    pad = sum(np.sin(2 * np.pi * f * t + 3 * np.sin(.3 * t)) for f in (110, 164.8, 220.7, 329.1)) * .04
    source, made = save(tmp_path / "x.wav", beat(140, 6, True, "trap", 50) * .6 + pad), {}
    monkeypatch.setattr(sounds_module.os, "cpu_count", lambda: 8)
    for pieces in (1, 3):
        monkeypatch.setattr(sounds_module, "PIECES", pieces)
        target = tmp_path / f"{pieces}.wav"
        sounds_module._shift(source, target, -2, None)
        made[pieces] = np.frombuffer(sounds_module._run("-i", target, "-f", "f32le", "-"), "<f4").reshape(-1, 2)[:, 0]
    whole, joined = made[1], made[3]
    assert len(whole) == len(joined)
    assert np.abs(np.diff(joined)).max() <= 1.1 * np.abs(np.diff(whole)).max()
    level = [10 * np.log10((a[:len(a) // 2205 * 2205].reshape(-1, 2205) ** 2).mean(axis=1) + 1e-6) for a in (whole, joined)]
    assert np.abs(level[0] - level[1]).max() < 3


def test_snap():
    bar = 2.0
    assert sounds_module.snap(16.4, 33.0, bar, 0.5, 100) == (16.5, 8)
    assert sounds_module.snap(0, 24.5, bar, 0.5, 100) == (0.5, 8)   # 12 bars: the longest that fits is 8
    assert sounds_module.snap(90, 100, bar, 0.5, 100.5) == (90.5, 4)
    assert sounds_module.snap(96.5, 100, bar, 0.5, 100.5) == (92.5, 4)  # does not run past the end
    with pytest.raises(core.BeatError): sounds_module.snap(0, 5, bar, 0.5, 6)


def test_loop_is_seamless(sounds, song, monkeypatch):
    calls = []
    def fetch(video, folder, limit):
        calls.append(video)
        target = folder / "source.webm"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(song), "-c:a", "libopus", str(target)], check=True)
        return {"title": "Gece", "description": "140 bpm"}, target
    monkeypatch.setattr(core, "fetch_audio", fetch)
    got = wait(sounds.ask, "loop", ID, 7.0, 21.0)
    bar = 240 / 140
    assert got["bars"] == 8 and abs((got["start"] - 0.4) / bar - 4) < 0.02
    with wave.open(got["file"]) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2)[:, 0].astype(float)
    assert abs(len(data) / 44100 - 8 * bar) < 0.01
    # The jump at the seam is no larger than the usual change within the audio.
    assert abs(data[0] - data[-1]) <= np.abs(np.diff(data)).max()
    wait(sounds.ask, "loop", ID, 0.0, 7.0)
    assert calls == [ID]


def test_api(app, song):
    ok = {"path": str(song), "semitones": 1}
    for bad in ({"path": "x.wav"}, {"path": str(song.with_suffix(".txt"))}, {"semitones": 13}, {"semitones": True}):
        assert call(app, "api/tone", ok | bad)[0] == 400
    assert call(app, "api/loop", {"id": "..", "start": 0, "end": 1})[0] == 400
    assert call(app, "api/audio?file=../a.json")[0] == 404
    got = wait(lambda: call(app, "api/tone", ok)[1])
    assert Path(got["file"]).exists()
    for _ in range(100):
        code, body = call(app, "api/tone", ok | {"path": str(song.with_name("missing.wav"))})
        if code != 200: break
        time.sleep(0.02)
    assert code == 502 and "no longer there" in body["error"]
