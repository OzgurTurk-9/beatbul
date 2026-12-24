import json, sys, threading, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import beat_core as core, dinle, kanallar
from server import Server

ID, C1, C2 = "dQw4w9WgXcQ", "UC" + "a" * 22, "UC" + "b" * 22
DATA = bytes(range(256)) * 12000


@pytest.fixture
def app(tmp_path):
    s = Server(tmp_path / "a.json")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.jobs.close(); s.shutdown()


@pytest.fixture
def upstream():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path == "/old": self.send_error(403); return
            a, b = map(int, self.headers["Range"][6:].split("-")); b = min(b, len(DATA) - 1)
            self.send_response(206); self.send_header("Content-Range", f"bytes {a}-{b}/{len(DATA)}")
            self.send_header("Content-Length", str(b - a + 1)); self.end_headers(); self.wfile.write(DATA[a:b + 1])
    s = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def get(app, path, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(app.url + path, headers=headers)) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_stream_seek_and_expired_address(app, upstream, monkeypatch):
    urls = iter([upstream + "/old", upstream + "/new"])
    monkeypatch.setattr(dinle, "resolve", lambda v: (next(urls), {}, "audio/mp4"))
    path = f"stream?id={ID}&t={app.token}"
    status, body, head = get(app, path, Range="bytes=2000000-")
    assert status == 206 and body == DATA[2000000:2000000 + dinle.CHUNK]
    assert head["Content-Range"] == f"bytes 2000000-{2000000 + dinle.CHUNK - 1}/{len(DATA)}"
    assert get(app, path, Range="bytes=0-99")[1] == DATA[:100]
    assert get(app, f"stream?id={ID}&t=x")[0] == 403
    assert get(app, f"stream?id=../x&t={app.token}")[0] == 400


def test_csv_any_language(tmp_path):
    c = kanallar.Channels(tmp_path / "k.json")
    assert c.import_csv(f"\ufeffKanal kimliği,Kanal URL'si,Kanal başlığı\n{C1},http://x,Şarkı\n{C2},http://y,\"A, B\"\n") == 2
    assert [x["title"] for x in kanallar.Channels(tmp_path / "k.json").data()["channels"]] == ["A, B", "Şarkı"]
    with pytest.raises(core.BeatError):
        c.import_csv("a,b\n1,2")


def test_google_flow(app, monkeypatch, tmp_path):
    opened, calls = [], []
    monkeypatch.setattr(kanallar.webbrowser, "open", opened.append)
    def fake(url, headers=None, data=None):
        calls.append((url, headers, data))
        if "token" in url and data: return b'{"access_token": "GIZLI"}'
        more = "pageToken" not in url
        item = {"snippet": {"title": "Bir" if more else "Iki", "resourceId": {"channelId": C1 if more else C2}}}
        return json.dumps({"items": [item], **({"nextPageToken": "2"} if more else {})}).encode()
    monkeypatch.setattr(kanallar, "_get", fake)
    with pytest.raises(core.BeatError):
        app.channels.set_client('{"web": {}}')
    app.channels.set_client('{"installed": {"client_id": "id", "client_secret": "s"}}')
    app.channels.connect(app.url)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(opened[0]).query)
    assert q["scope"] == [kanallar.SCOPE] and q["redirect_uri"] == [app.url]
    get(app, "?state=yanlis&code=x")
    assert app.channels.google["state"] == "waiting" and not calls
    get(app, f"?state={q['state'][0]}&code=kod")
    assert app.channels.google["state"] == "done" and len(app.channels.data()["channels"]) == 2
    assert b"code_verifier" in calls[0][2]
    assert "GIZLI" not in (tmp_path / "kanallar.json").read_text()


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
