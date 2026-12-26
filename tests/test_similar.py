import json, time
from pathlib import Path
import numpy as np
import pytest
import core, similar, style
from similar import Similar, Styles, artists_in, headline, split_song
from test_server import app, call

SONG = "songsongson"


@pytest.mark.parametrize("title,names", [
    ("[FREE] Drake x Don Toliver Type Beat 2026 - \"Night\"", ["Drake", "Don Toliver"]),
    ("(FREE) Travis Scott Type Beat - \"CRIES\" | Dark Trap Type Beat", ["Travis Scott"]),
    ("Starstruck Beats - Kendrick Lamar X Jay Rock Type Beat [Blind Faith]", ["Kendrick Lamar", "Jay Rock"]),
    ("Dark Trap Type Beat", []), ("Emo Rock X Pop Smoke Type Beat", ["Pop Smoke"]), ("Drake - Sticky", [])])
def test_artists_in_beat_titles(title, names):
    assert artists_in(title) == names


def test_song_titles():
    assert split_song("Drake, 21 Savage - Rich Flex (Official Audio)") == (["Drake", "21 Savage"], "Rich Flex")
    assert split_song("Travis Scott - FE!N ft. Playboi Carti") == (["Travis Scott"], "FE!N")
    assert split_song("Ezhel") == ([], "Ezhel")


def test_headline():
    assert headline(["Drake", "Future"], ["Jersey Club", "Trap"], ["Dark"]) == "Drake x Jersey Club type beat"
    assert headline([], ["Trap"], ["Aggressive"]) == "Hard Trap type beat"
    assert similar.tag("R&B") == "#rnb" and similar.tag("Jersey Club") == "#jerseyclub"


def test_sound_model_input():
    tone = np.sin(2 * np.pi * 1000 * np.arange(style.RATE * 5) / style.RATE).astype("f4")
    patches = style._patches(tone)
    assert patches.shape == (2, 128, 96)
    assert patches[0].mean(axis=0).argmax() == 31  # the band around 1000 Hz
    with np.load(Path(style.__file__).with_name("style.npz")) as head:
        found = style.judge(np.random.default_rng(1).random(1280), head)
    assert len(found["vector"]) == 32 and set(found["genres"]) <= {str(g) for g in head_names()}


def head_names():
    with np.load(Path(style.__file__).with_name("style.npz")) as head:
        return list(head["genres"])


def video(n, title, channel="c"):
    return {"id": f"{n:011d}", "title": title, "channel": channel + str(n), "channel_id": "", "duration": 150, "views": 1, "published": None}


def wait(ask):
    for _ in range(200):
        now = ask()
        if now["state"] != "working":
            return now
        time.sleep(0.02)
    raise AssertionError("still working")


@pytest.fixture
def youtube(monkeypatch):
    """Beat n sounds less like the song the higher n is; the best match is last in YouTube's order."""
    world = {"searches": [], "heard": [], "artist": "Drake", "down": False}
    def search(query, *_):
        world["searches"].append(query)
        return [video(n, f"[FREE] {world['artist']} Type Beat {n}") for n in range(20, 0, -1)] + [video(99, "Drake live")]
    def get(self, name, with_key=False):
        if world["down"] and name != SONG:
            raise core.BeatError("blocked")
        world["heard"].append(name)
        angle = 0 if name == SONG else int(name) / 20
        return {"genres": ["Jersey Club"], "moods": ["Dark"], "vector": [np.cos(angle), np.sin(angle)], "bpm": 140, "key": "Am",
                "title": "Drake - Sticky (Official Video)" if name == SONG else "x", "channel": "", "artists": []}
    monkeypatch.setattr(core, "search", search)
    monkeypatch.setattr(Styles, "get", get)
    return world


def test_beats_like_a_song(app, youtube):
    link = f"https://youtu.be/{SONG}"
    done = wait(lambda: call(app, "api/similar", {"q": link})[1])
    assert done["reference"] == {"name": "Drake - Sticky (Official Video)", "headline": "Drake x Jersey Club type beat",
                                 "tags": ["#jerseyclub", "#dark"], "bpm": 140, "key": "Am"}
    assert "Drake Jersey Club type beat" in youtube["searches"]
    ids = [int(v["id"]) for v in done["videos"]]
    assert ids == [*range(5, 21), 4, 3, 2, 1]  # the 16 that were heard by sound, then the rest in YouTube's order
    assert done["videos"][0]["tags"] == ["#jerseyclub", "#dark", "140 BPM"] and "tags" not in done["videos"][-1]
    heard = len(youtube["heard"])
    assert call(app, "api/similar", {"q": link})[1]["state"] == "ready" and len(youtube["heard"]) == heard


def test_unknown_artist_is_compared_with_known_ones(app, youtube):
    youtube["artist"] = "Future"
    done = wait(lambda: call(app, "api/similar", {"q": f"https://youtu.be/{SONG}"})[1])
    assert done["reference"]["headline"] == "Future x Jersey Club type beat"


def test_stops_when_youtube_refuses(app, youtube):
    youtube["down"] = True
    done = wait(lambda: call(app, "api/similar", {"q": f"https://youtu.be/{SONG}"})[1])
    assert done["state"] == "ready" and len(done["videos"]) == 20 and "not letting" in done["note"]


def test_errors_are_shown_once_then_tried_again(app, youtube):
    ask = lambda: call(app, "api/similar", {"q": "https://example.com/a"})[1]
    assert "YouTube or Spotify" in wait(ask)["error"]
    assert ask()["state"] == "working"
    assert call(app, "api/similar", {"q": " "})[0] == 400


def test_descriptions_are_kept(tmp_path, monkeypatch):
    fetched = []
    def fetch(video, folder, limit):
        fetched.append(video)
        return {"title": "Night 140 BPM", "description": "Key: Am"}, folder / "x"
    monkeypatch.setattr(core, "fetch_small", fetch)
    monkeypatch.setattr(style, "fetch_model", lambda folder: folder)
    monkeypatch.setattr(style, "describe", lambda source, model: {"genres": [], "moods": [], "vector": [1.0]})
    file = tmp_path / "styles.json"
    first = Styles(file, tmp_path).get(SONG)
    assert (first["bpm"], first["key"]) == (140, "Am")
    assert Styles(file, tmp_path).get(SONG, with_key=True) == first and fetched == [SONG]
