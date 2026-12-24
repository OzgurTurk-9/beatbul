import json, sys, threading
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import beat_core as core, kanallar
from server import Server

ID, C1, C2 = "dQw4w9WgXcQ", "UC" + "a" * 22, "UC" + "b" * 22


@pytest.fixture
def app(tmp_path):
    s = Server(tmp_path / "a.json")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.jobs.close(); s.shutdown()


def test_csv_any_language(tmp_path):
    c = kanallar.Channels(tmp_path / "k.json")
    assert c.import_csv(f"\ufeffKanal kimliği,Kanal URL'si,Kanal başlığı\n{C1},http://x,Şarkı\n{C2},http://y,\"A, B\"\n") == 2
    assert [x["title"] for x in kanallar.Channels(tmp_path / "k.json").data()["channels"]] == ["A, B", "Şarkı"]
    with pytest.raises(core.BeatError):
        c.import_csv("a,b\n1,2")


class Window:
    """giris.py için sahte pencere: önce giriş sayfası, sonra iki adımda yüklenen kanallar."""
    def __init__(self):
        from types import SimpleNamespace
        self.events = SimpleNamespace(closed=threading.Event())
        self.pages = iter(["https://accounts.google.com/x", "https://www.youtube.com/", "https://www.youtube.com/feed/channels"])
        self.url, self.loaded, self.step = None, [], 0
    def get_current_url(self):
        self.url = next(self.pages, self.url); return self.url
    def load_url(self, url): self.loaded.append(url)
    def run_js(self, script):
        assert "youtube.com" in self.url
        self.step += 1
        return {"logged": True, "found": {C1: "Bir"} if self.step < 4 else {C1: "Bir", C2: "Iki"}, "more": self.step < 6}
    def destroy(self): self.events.closed.set()


def test_login_window():
    import giris
    window, result = Window(), {}
    giris.watch(window, result, pause=0)
    assert result == {"channels": {C1: "Bir", C2: "Iki"}} and window.loaded == [giris.CHANNELS]


def test_login_and_logout(app, monkeypatch, tmp_path):
    def run(command, **kwargs):
        Path(command[-2]).mkdir()
        Path(command[-1]).write_text(json.dumps({"channels": {C1: "Bir", "bozuk": "x"}}))
    monkeypatch.setattr(kanallar.subprocess, "run", run)
    app.channels._log_in()
    data = app.channels.data()
    assert data["login"]["state"] == "done" and data["session"] and [c["id"] for c in data["channels"]] == [C1]
    app.channels.log_out()
    assert not app.channels.data()["session"]
    monkeypatch.setattr(kanallar.subprocess, "run", lambda c, **k: Path(c[-1]).write_text("{}"))
    app.channels._log_in()
    assert app.channels.login["state"] == "error"


FEED = f"""<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
<entry><yt:videoId>{ID}</yt:videoId><title>Dark Type Beat</title><published>2026-12-20T10:00:00+00:00</published>
<media:group><media:description>x</media:description><media:community><media:statistics views="12"/></media:community></media:group></entry>
<entry><yt:videoId>aaaaaaaaaaa</yt:videoId><title>Vlog</title><published>2026-12-21T10:00:00+00:00</published></entry></feed>""".encode()


def test_feed_and_fallback(tmp_path, monkeypatch):
    c = kanallar.Channels(tmp_path / "k.json"); c.add({C1: "Bir", C2: "Iki"})
    def fake(url, *a):
        if "UULF" + "b" * 22 in url: raise OSError("404")
        return FEED
    monkeypatch.setattr(kanallar, "_get", fake)
    monkeypatch.setattr(core, "_extract", lambda *a, **k: {"entries": [{"id": "bbbbbbbbbbb", "title": "Beat", "timestamp": 1}]})
    out = c.feed()
    assert [(v["title"], v["beat"], v["channel"]) for v in out["videos"]] == [("Vlog", False, "Bir"), ("Dark Type Beat", True, "Bir"), ("Beat", True, "Iki")]
    def down(*a, **k): raise core.BeatError("x")
    monkeypatch.setattr(core, "_extract", down)
    out = c.feed(fresh=True)
    assert out["failed"] == 1 and len(out["videos"]) == 3


def test_popular(tmp_path, monkeypatch):
    c = kanallar.Channels(tmp_path / "k.json"); c.add({C1: "Bir", C2: "Iki"})
    seen = []
    monkeypatch.setattr(kanallar, "_rss", lambda kind, channel: None)
    def page(url, options, **k):
        seen.append((url[-24:], options["playlist_items"]))
        if "b" * 22 in url: raise core.BeatError("The playlist does not exist.")
        return {"entries": [{"id": x * 11, "title": f"{x} beat", "view_count": n} for x, n in (("x", 5), ("y", 90))]}
    monkeypatch.setattr(core, "_extract", page)
    out = c.feed(popular=True)
    assert [v["views"] for v in out["videos"]] == [90, 5] and out["failed"] == 0
    c.feed(popular=True)
    assert len(seen) == 2
    assert len(c.feed(popular=True, only=C1)["videos"]) == 2 and seen[-1] == ("LP" + "a" * 22, "1:60")
