import functools, http.server, re, subprocess, threading
import imageio_ffmpeg, pytest
import core

FF = imageio_ffmpeg.get_ffmpeg_exe()


def probe(path):
    return subprocess.run([FF, "-i", str(path)], capture_output=True, text=True).stderr


@pytest.fixture
def server(tmp_path):
    src = tmp_path / "src"; src.mkdir()
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "sine=440:r=48000:d=5",
                    "-c:a", "libopus", str(src / "Test Beat.webm")], check=True)
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(src)))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/Test%20Beat.webm"
    s.shutdown()


def test_download_both(server, tmp_path):
    seen, out = [], tmp_path / "Çıktı folder"
    beat = core._download(server, ["wav", "mp3"], out, seen.append)
    wav, mp3 = beat.files
    assert re.search(r"pcm_s24le.*44100 Hz, stereo", probe(wav))
    assert re.search(r"mp3.*44100 Hz, stereo.*320 kb/s", probe(mp3))
    assert all("Duration: 00:00:05.0" in probe(f) for f in (wav, mp3))
    assert seen
    again = core._download(server, ["wav"], out, None).files[0]
    assert again.name.endswith("(2).wav") and wav.exists()


def test_failure_is_readable(server, tmp_path):
    with pytest.raises(core.BeatError):
        core._download(server + "x", ["wav"], tmp_path, None)


@pytest.mark.parametrize("url,ok", [
    ("https://www.youtube.com/watch?v=abc&list=x", True), ("https://youtu.be/abc", True),
    ("https://music.youtube.com/watch?v=a", True), ("https://notyoutube.com/a", False),
    ("https://youtube.com.evil.com/a", False), ("file:///etc/passwd", False), ("hello", False)])
def test_urls(url, ok):
    assert core.is_youtube_url(url) is ok


@pytest.mark.parametrize("title,name", [
    ('[FREE] "Gece" | Drake x Travis: Type Beat?', "[FREE] Gece Drake x Travis Type Beat"),
    ("Şarkı ığü 140 BPM...", "Şarkı ığü 140 BPM"), ("???", "beat"), ("CON", "_CON")])
def test_names(title, name):
    assert core.safe_name(title) == name


def test_likely_date():
    day = 86400
    now = 20000 * day + 16 * 3600.0
    assert core.likely_date(now - 5000, now) == now - 5000 and core.likely_date(None, now) is None
    age = lambda days: (now - core.likely_date((20001 - days) * day, now)) / day
    assert [age(n) for n in (1, 2, 14, 60, 730)] == [1.5, 2.5, 17.5, 75, 912.5]
