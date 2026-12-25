import sys, threading
from pathlib import Path
import pytest
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import beat_core as core, depo
from test_senkron import ID, save
from test_analiz import beat


@pytest.fixture
def fetched(tmp_path, monkeypatch):
    """YouTube yerine yerel dosya veren indirme; kaç kez indiğini sayar."""
    song, calls = save(tmp_path / "kaynak.wav", beat(140, 6, True, "trap", 42)), []
    def fetch(url, folder, wanted, progress=None):
        calls.append(url)
        target = folder / "source.wav"
        target.write_bytes(song.read_bytes())
        return {"title": "Gece", "channel": "Boğaz", "description": "140 BPM", "duration": 20}, target
    monkeypatch.setattr(core, "_fetch", fetch)
    return calls


def test_second_format_and_loop_reuse_audio(tmp_path, fetched):
    store, url = depo.Store(tmp_path / "depo"), f"https://www.youtube.com/watch?v={ID}"
    beats = [core.download(url, [f], tmp_path / "out", store=store) for f in ("wav", "mp3")]
    assert [b.files[0].name for b in beats] == ["Gece - 140 BPM - F#m.wav", "Gece - 140 BPM - F#m.mp3"]
    assert beats[1].channel == "Boğaz"
    folder = tmp_path / "t"; folder.mkdir()
    store.bring(ID, folder, lambda f: core.fetch_audio(ID, f, 900))
    assert len(fetched) == 1
    store._info(ID).unlink()  # bilgisi eksikse yeniden iner
    core.download(url, ["mp3"], tmp_path / "out", store=store)
    assert len(fetched) == 2


def test_simultaneous_requests_download_once(tmp_path, fetched):
    store = depo.Store(tmp_path / "depo")
    work = [threading.Thread(target=core.download, args=(f"https://youtu.be/{ID}", [f], tmp_path / "out"), kwargs={"store": store})
            for f in ("wav", "mp3")]
    for t in work: t.start()
    for t in work: t.join()
    assert len(fetched) == 1 and len(list((tmp_path / "out").iterdir())) == 2


def test_prune_and_size(tmp_path, monkeypatch):
    store = depo.Store(tmp_path / "depo")
    source = tmp_path / "s.webm"; source.write_bytes(b"x" * 100)
    for n in range(depo.KEEP_VIDEOS + 3): store._keep(f"{n:011d}", {}, source)
    assert len(list(store.folder.glob("video-*"))) == len(list(store.folder.glob("bilgi-*"))) == depo.KEEP_VIDEOS
    monkeypatch.setattr(depo, "LARGEST", 50)
    store._keep(ID, {}, source)
    assert store.get(ID) is None


def test_search_is_remembered(monkeypatch):
    asked = []
    monkeypatch.setattr(core, "_videos", lambda *a: asked.append(a) or [{"id": ID, "views": 1, "published": 1}])
    core._kept.clear()
    now = [1000.0]
    monkeypatch.setattr(core.time, "monotonic", lambda: now[0])
    core.search("trap"); core.search(" trap ")
    assert len(asked) == 1
    core.search("trap", 1); core.search("trap", 0, "views")
    assert len(asked) == 3
    now[0] += core.REMEMBER + 1
    core.search("trap")
    assert len(asked) == 4
    core._kept.clear()
