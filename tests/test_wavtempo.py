import ctypes, subprocess, sys
from pathlib import Path
import imageio_ffmpeg, pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import beat_core as core

FF = imageio_ffmpeg.get_ffmpeg_exe()


class Loop(ctypes.Structure):
    _fields_ = [("num", ctypes.c_short), ("den", ctypes.c_short), ("mode", ctypes.c_int), ("beats", ctypes.c_int),
                ("bpm", ctypes.c_float), ("root", ctypes.c_int), ("future", ctypes.c_int * 6)]


def pcm(path, seconds):
    return subprocess.run([FF, "-v", "error", "-i", str(path), "-t", str(seconds), "-f", "s24le", "-"], capture_output=True, check=True).stdout


@pytest.mark.parametrize("bpm", [140, 142.5, 87])
def test_tempo_read_by_libsndfile(tmp_path, bpm):
    import soundfile
    src = tmp_path / "s.webm"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "sine=d=10.3", "-c:a", "libopus", str(src)], check=True)
    plain, tagged = tmp_path / "a.wav", tmp_path / "b.wav"
    core._convert(src, plain, "wav", "Şarkı", "k", None)
    core._convert(src, tagged, "wav", "Şarkı", "k", bpm)
    lib, loop = soundfile._snd, Loop()
    with soundfile.SoundFile(str(tagged)) as f:
        buffer = soundfile._ffi.new("char[]", ctypes.sizeof(Loop))
        assert lib.sf_command(f._file, 0x10E0, buffer, ctypes.sizeof(Loop)) == 1
        loop = Loop.from_buffer_copy(bytes(soundfile._ffi.buffer(buffer)))
        frames = f.frames
    assert loop.bpm == pytest.approx(bpm) and (loop.num, loop.den) == (4, 4)
    assert abs(frames / 44100 * bpm / 60 - loop.beats) < 1e-3
    assert pcm(plain, 10) == pcm(tagged, 10)
    assert 0 <= frames - soundfile.info(str(plain)).frames <= 44100 * 60 / bpm


def test_mp3_tag(tmp_path):
    src = tmp_path / "s.wav"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(src)], check=True)
    core._convert(src, tmp_path / "a.mp3", "mp3", "t", "k", 142.5)
    assert b"TBPM" in (tmp_path / "a.mp3").read_bytes()[:500]
