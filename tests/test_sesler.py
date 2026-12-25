import subprocess, sys, time, wave
from pathlib import Path
import imageio_ffmpeg, numpy as np, pytest
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import analiz, beat_core as core, sesler
from test_analiz import R, beat
from test_app import app, call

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
    raise AssertionError("bitmedi")


@pytest.fixture
def song(tmp_path):
    """0,4 sn sessizlikten sonra başlayan 140 BPM beat."""
    return save(tmp_path / "beat" / "Gece - 140 BPM - F#m.wav", np.concatenate([np.zeros(int(.4 * R)), beat(140, 6, True, "trap", 42)]))


@pytest.fixture
def sounds(tmp_path):
    s = sesler.Sounds(tmp_path / "onbellek")
    yield s
    s.close()


def test_tone(sounds, song):
    got = wait(sounds.ask, "tone", str(song), -1)
    assert Path(got["target"]) == song.parent / "Tonu değişenler" / "Gece - 140 BPM - Fm (-1).wav"
    assert b"acid" in Path(got["file"]).read_bytes()[:200]
    assert analiz.estimate_key(analiz._decode(Path(got["file"]))) in ("Fm", "G#maj")
    assert sesler.tone_name("Beat - Amaj", 3) == "Beat - Cmaj (+3)" and sesler.tone_name("Beat", 3) == "Beat (+3)"


def test_snap():
    bar = 2.0
    assert sesler.snap(16.4, 33.0, bar, 0.5, 100) == (16.5, 8)
    assert sesler.snap(0, 24.5, bar, 0.5, 100) == (0.5, 8)   # 12 ölçü: sığan en uzun 8
    assert sesler.snap(90, 100, bar, 0.5, 100.5) == (90.5, 4)
    assert sesler.snap(96.5, 100, bar, 0.5, 100.5) == (92.5, 4)  # sona taşmaz
    with pytest.raises(core.BeatError): sesler.snap(0, 5, bar, 0.5, 6)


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
    # Dikişteki sıçrama, sesin içindeki olağan değişimi aşmaz.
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
        code, body = call(app, "api/tone", ok | {"path": str(song.with_name("yok.wav"))})
        if code != 200: break
        time.sleep(0.02)
    assert code == 502 and "yerinde değil" in body["error"]
