import json, threading, time
from pathlib import Path
import pytest
import core, channels
from server import Server

ID, C1, C2 = "dQw4w9WgXcQ", "UC" + "a" * 22, "UC" + "b" * 22


@pytest.fixture
def app(tmp_path):
    s = Server(tmp_path / "a.json")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.jobs.close(); s.shutdown()


def test_csv_any_language(tmp_path):
    c = channels.Channels(tmp_path / "c.json")
    assert c.import_csv(f"\ufeffKanal kimliği,Kanal URL'si,Kanal başlığı\n{C1},http://x,Şarkı\n{C2},http://y,\"A, B\"\n") == 2
    assert [x["title"] for x in channels.Channels(tmp_path / "c.json").data()["channels"]] == ["A, B", "Şarkı"]
    with pytest.raises(core.BeatError):
        c.import_csv("a,b\n1,2")


class Window:
    """A fake window for login.py: the sign-in page first, then channels that load in two steps."""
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
        return {"logged": True, "found": {C1: "One"} if self.step < 4 else {C1: "One", C2: "Two"}, "more": self.step < 6}
    def destroy(self): self.events.closed.set()


def test_login_window():
    import login
    window, result = Window(), {}
    login.watch(window, result, pause=0)
    assert result == {"channels": {C1: "One", C2: "Two"}, "complete": True} and window.loaded == [login.CHANNELS]


def test_login_and_logout(app, monkeypatch, tmp_path):
    def run(command, **kwargs):
        Path(command[-2]).mkdir()
        Path(command[-1]).write_text(json.dumps({"channels": {C1: "One", "broken": "x"}}))
    monkeypatch.setattr(channels.subprocess, "run", run)
    app.channels._log_in()
    data = app.channels.data()
    assert data["login"]["state"] == "done" and data["session"] and [c["id"] for c in data["channels"]] == [C1]
    app.channels.log_out()
    assert not app.channels.data()["session"]
    monkeypatch.setattr(channels.subprocess, "run", lambda c, **k: Path(c[-1]).write_text("{}"))
    app.channels._log_in()
    assert app.channels.login["state"] == "error"


FEED = f"""<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
<entry><yt:videoId>{ID}</yt:videoId><title>Dark Type Beat</title><published>2026-12-20T10:00:00+00:00</published>
<media:group><media:description>x</media:description><media:community><media:statistics views="12"/></media:community></media:group></entry>
<entry><yt:videoId>aaaaaaaaaaa</yt:videoId><title>Vlog</title><published>2026-12-21T10:00:00+00:00</published></entry></feed>""".encode()


def read(c):
    c.feed(); c._reader.join(5)
    return c


def names(c, **k):
    return [v["title"] for v in c.feed(**k)["videos"]]


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(channels, "RETRY", 0)


def test_feed_and_fallback(tmp_path, monkeypatch):
    c = channels.Channels(tmp_path / "c.json"); c.add({C1: "One", C2: "Two"})
    def fake(url, *a):
        if "UULF" + "b" * 22 in url: raise OSError("404")
        return FEED
    monkeypatch.setattr(channels, "_get", fake)
    monkeypatch.setattr(core, "_extract", lambda *a, **k: {"entries": [{"id": "bbbbbbbbbbb", "title": "Beat", "timestamp": 1}]})
    monkeypatch.setattr(channels, "_all", lambda channel: [])
    assert names(read(c)) == ["Vlog", "Dark Type Beat", "Beat"]
    out = c.feed(beats=True)
    assert [(v["title"], v["channel"]) for v in out["videos"]] == [("Dark Type Beat", "One"), ("Beat", "Two")] and out["total"] == 2
    assert c.feed(start=2)["videos"][0]["title"] == "Beat" and names(c, only=C2) == ["Beat"]
    # When YouTube does not answer, and after a restart, what is known stays.
    def down(*a, **k): raise core.BeatError("x")
    monkeypatch.setattr(core, "_extract", down)
    monkeypatch.setattr(channels, "FEED_KEEP", -1)
    c = channels.Channels(tmp_path / "c.json")
    assert len(names(read(c))) == 3
    c._reader.join(5)
    assert c.reading()["failed"] == 1 and c.reading()["what"] == ""


def video(name, day=1.0, views=1, beat=True):
    return {"id": name.replace(" ", "_").ljust(11, "x")[:11], "title": name, "published": time.time() - day * 86400, "views": views, "duration": 100, "beat": beat, "exact": False}


def test_whole_lists_and_orders(tmp_path, monkeypatch):
    c = channels.Channels(tmp_path / "c.json"); c.add({C1: "Beats", C2: "News"})
    monkeypatch.setattr(channels, "_videos", lambda ch: [video("new", 1, 50)] if ch == C1 else [video("song by news", 0, 9000, False)])
    asked = []
    everything = [video("new", 1, 50), video("old", 900, 5000), video("mid", 10, 400)] + [video(f"m{n}", 100 + n) for n in range(60)]
    monkeypatch.setattr(channels, "_all", lambda ch: asked.append(ch) or everything)
    read(c)
    assert asked == [C1]  # a channel without beats is not read in full
    assert names(c, beats=True)[:2] == ["new", "mid"] and names(c)[0] == "song by news"
    assert names(c, sort="popular", beats=True)[:2] == ["old", "mid"]
    assert names(c, sort="trending", beats=True)[:2] == ["mid", "new"]
    first, second = names(c, sort="random", beats=True), names(c, sort="random", beats=True)
    assert len(first) == 48 and not {*first} & {*second[:15]} and len({*first, *second[:15]}) == 63
    assert "song by news" in names(c, sort="random")  # each channel has its turn on the first screen
    c._reader.join(5)
    everything.pop(1)
    c._catalogue.put(C1, "One", everything, everything=True)
    assert "old" not in names(c, sort="popular")
    c._catalogue.put(C1, "One", everything[:3], everything=True)
    assert c.feed(only=C1)["total"] == 62


def test_first_date_is_kept(tmp_path):
    from catalogue import Catalogue
    c = Catalogue(tmp_path / "v.db")
    c.put(C1, "One", [video("a", 15)]); c.put(C1, "One", [{**video("a", 45), "views": None}])
    [v] = c.videos({C1: "One"})
    assert round((time.time() - v["published"]) / 86400) == 15 and v["views"] == 1
    c.put(C1, "One", [{**video("a", 17), "exact": True}])
    assert round((time.time() - c.videos({C1: "One"})[0]["published"]) / 86400) == 17


def test_damaged_catalogue(tmp_path):
    from catalogue import Catalogue
    (tmp_path / "v.db").write_bytes(b"no database" * 500)
    assert Catalogue(tmp_path / "v.db").videos({C1: "One"}) == []


def test_subscriptions(tmp_path):
    ids = ["UC" + f"{n:022d}" for n in range(30)]
    c = channels.Channels(tmp_path / "c.json"); c.add({C1: "Own"})
    c._subscriptions({i: i for i in ids}, True, asked=True)
    c.remove(ids[0])
    other = channels.Channels(tmp_path / "c.json")
    other._subscriptions({i: i for i in [*ids[:28], C2]}, True, asked=False)
    now = {x["id"] for x in c.data()["channels"]}  # the change by the other program is seen
    assert now == {C1, C2, *ids[1:28]}
    c._subscriptions({ids[5]: "x"}, True, asked=False)  # a list that was cut off
    c._subscriptions({ids[5]: "x"}, False, asked=False)
    assert len(c.data()["channels"]) == len(now)


def test_quiet_sync(tmp_path, monkeypatch):
    c = channels.Channels(tmp_path / "c.json")
    results = [{"channels": {C1: "One"}, "complete": True}, {"signed_out": True}]
    monkeypatch.setattr(c, "_read_subscriptions", lambda *o: results.pop(0))
    c.sync()
    assert len(results) == 2  # never signed in
    c._profile.mkdir(); c.sync(); c.sync()
    assert len(results) == 1 and [x["id"] for x in c.data()["channels"]] == [C1] and c.login["state"] == "idle"
    c._synced = 0; c._save(); c.sync()
    assert "Sign in again" in c.login["message"] and len(c.data()["channels"]) == 1


def test_quiet_window_gives_up():
    import login
    window, result = Window(), {}
    window.run_js = lambda script: {"logged": False, "found": {}, "more": False}
    login.watch(window, result, pause=0, limit=5)
    assert result == {"signed_out": True} and window.events.closed.is_set()


def test_channels_without_music(tmp_path, monkeypatch):
    c = channels.Channels(tmp_path / "c.json"); c.add({C1: "Producer", C2: "Football"})
    asked = []
    monkeypatch.setattr(channels, "_videos", lambda ch: asked.append(ch) or ([video("beat")] if ch == C1 else [video("Match report", beat=False)]))
    monkeypatch.setattr(channels, "_all", lambda ch: [])
    monkeypatch.setattr(channels, "FEED_KEEP", -1)
    assert names(read(c)) == ["beat"] and {x["id"]: x["music"] for x in c.data()["channels"]} == {C1: True, C2: False}
    c._reader.join(5); asked.clear(); read(c)
    assert asked == [C1]  # the other one is not asked for again
    assert names(c, only=C2) == ["Match report"]
    c.add({C2: "Football"}, by_hand=True)
    assert set(names(channels.Channels(tmp_path / "c.json"))) == {"beat", "Match report"}


def test_more_subscriptions_than_youtube_lists(tmp_path, monkeypatch):
    monkeypatch.setattr(channels, "MANY", 1)
    c = channels.Channels(tmp_path / "c.json")
    c._subscriptions({C1: "One"}, True, asked=True); c._subscriptions({C2: "Two"}, True, asked=False)
    assert len(c.data()["channels"]) == 2
