import json, time, urllib.error, urllib.request, threading
import pytest
import core
from analysis import Analysis
from server import Server

ID = "dQw4w9WgXcQ"


@pytest.fixture
def app(tmp_path):
    s = Server(tmp_path / "settings" / "a.json")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.jobs.close(); s.sounds.close(); s.shutdown()


def call(app, path, body=None, **headers):
    req = urllib.request.Request(app.url + path, json.dumps(body).encode() if body is not None else None,
                                 {"X-Token": app.token, **headers})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_clipboard(app, monkeypatch):
    monkeypatch.setattr("clipboard.read", lambda: "copied")
    assert call(app, "api/clipboard") == (200, {"text": "copied"})
    assert call(app, "api/clipboard", **{"X-Token": "x"})[0] == 403


def test_rejects_other_sites(app):
    assert call(app, "api/jobs", **{"X-Token": "x"})[0] == 403
    assert call(app, "api/jobs", Host="evil.com")[0] == 403
    assert call(app, "api/download", {"id": "../../etc", "format": "wav"})[0] == 400


def test_queue(app, monkeypatch, tmp_path):
    def fake(url, formats, folder, progress, detect, store):
        progress(0.5); time.sleep(0.1)
        if formats == ["mp3"]:
            raise core.BeatError("did not work")
        folder.mkdir(exist_ok=True); (folder / "t.wav").write_bytes(b"x")
        return core.Beat("t", "c", 1, [folder / "t.wav"], Analysis(140, "F#m", True))
    monkeypatch.setattr(core, "download", fake)
    app.settings.folder = tmp_path / "beats"
    first = call(app, "api/download", {"id": ID, "title": "t", "format": "wav"})[1]
    assert call(app, "api/download", {"id": ID, "title": "t", "format": "wav"})[1]["id"] == first["id"]
    call(app, "api/download", {"id": ID, "title": "t", "format": "mp3"})
    time.sleep(0.5)
    mp3, wav = call(app, "api/jobs")[1]
    assert wav["info"] == "140 BPM · F#m (estimated)"
    assert (wav["state"], mp3["state"], mp3["error"]) == ("done", "failed", "did not work")
    assert app.jobs.path(wav["id"]) == tmp_path / "beats" / "t.wav" and app.jobs.path("/etc/passwd") is None

    # After a restart: a recorded download, a file placed by hand, and a deleted file
    (tmp_path / "beats" / "Old - 92 BPM.mp3").write_bytes(b"x")
    (tmp_path / "beats" / "notes.txt").write_bytes(b"x")
    again = Server(tmp_path / "settings" / "a.json")
    again.settings.folder = tmp_path / "beats"
    listed = {(j["title"], j["format"], j["video"], j["state"]) for j in again.jobs.list()}
    assert listed == {("t", "wav", ID, "done"), ("Old - 92 BPM", "mp3", "", "done")}
    (tmp_path / "beats" / "t.wav").unlink()
    assert [j["title"] for j in again.jobs.list()] == ["Old - 92 BPM"]
    again.jobs.close(); again.server_close()


def test_search_mapping(monkeypatch):
    seen = {}
    def fake(url, options, download, failure):
        seen.update(url=url, items=options["playlist_items"])
        return {"entries": [{"id": ID, "title": "A", "uploader": "U", "duration": 61.0, "view_count": 5},
                            {"id": "UCxxxxxxxxxxxxxxxxxxxxxx", "title": "channel"},
                            {"id": ID, "title": "live", "live_status": "is_live"}]}
    monkeypatch.setattr(core, "_extract", fake)
    assert core.search("x", 1) == [{"id": ID, "title": "A", "channel": "U", "duration": 61.0, "views": 5, "published": None, "channel_id": ""}]
    assert seen == {"url": "https://www.youtube.com/results?search_query=x&sp=EgIQAfABAQ%3D%3D", "items": "25:48"}


def test_sorting(app, monkeypatch):
    now, urls = time.time(), []
    ages = {"a": 0.5, "b": 3, "c": 200, "d": 20}
    def fake(url, options, download, failure):
        urls.append(url)
        return {"entries": [{"id": k * 11, "title": k, "timestamp": now - d * 86400, "view_count": int(d * 10)} for k, d in ages.items()]}
    monkeypatch.setattr(core, "_extract", fake)
    core._kept.clear()
    names = lambda **k: "".join(v["title"] for v in core.search("x", **k))
    assert names() == "abcd" and names(sort="views") == "cdba"
    assert names(sort="views", period="month") == "dba"  # an old video that got past the filter is dropped
    assert urls[-1].endswith("sp=CAMSBAgEEAHwAQE%3D")
    assert names(sort="newest") == "abd" and names(sort="newest", period="week") == "ab"
    count = len(urls)
    assert names(sort="newest") == "abd" and names(sort="newest", page=1) == "" and len(urls) == count
    assert names(sort="trending") == "".join(sorted("abd", key=lambda k: -ages[k] * 10 / (ages[k] + 1)))
    assert sorted(names(sort="random")) == list("abcd") and names(sort="random", page=1) == ""
    assert call(app, "api/search?q=x&sort=evil")[0] == 400
    assert call(app, "api/feed?sort=evil")[0] == 400 and call(app, "api/feed?sort=random&beats=1")[1] == {"videos": [], "total": 0}
    assert [v["title"] for v in call(app, "api/search?q=x&sort=newest&period=day")[1]] == ["a"]


@pytest.mark.parametrize("url,want", [
    (f"https://www.youtube.com/watch?v={ID}&list=RD", ID), (f"https://youtu.be/{ID}?si=x", ID),
    (f"https://youtube.com/shorts/{ID}", ID), ("https://www.youtube.com/playlist?list=PL1", None),
    (f"https://evil.com/watch?v={ID}", None)])
def test_video_id(url, want):
    assert core.video_id(url) == want


def test_settings_persist(app, tmp_path):
    assert call(app, "api/settings", {"pick": True})[0] == 400
    app.pick_folder = lambda current: str(tmp_path / "New folder")
    assert call(app, "api/settings", {"pick": True, "detect": False})[0] == 200
    app.pick_folder = lambda current: None
    call(app, "api/settings", {"pick": True})
    from server import Settings
    assert Settings(tmp_path / "settings" / "a.json").data() == {"folder": str(tmp_path / "New folder"), "detect": False}
