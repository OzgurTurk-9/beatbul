import json, time
from pathlib import Path
import numpy as np
import pytest
import core, similar, style, tags
from similar import Styles, artists_in, headline, split_song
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
    assert tags.tag("R&B") == "#rnb" and tags.tag("Jersey Club") == "#jerseyclub"


def test_sound_model_input():
    tone = np.sin(2 * np.pi * 1000 * np.arange(style.RATE * 5) / style.RATE).astype("f4")
    patches = style._patches(tone)
    assert patches.shape == (2, 128, 96)
    assert patches[0].mean(axis=0).argmax() == 31  # the band around 1000 Hz
    for seconds in (15, 50):
        window = style._clap_window(np.resize(tone, style.CLAP_RATE * seconds))
        assert style._clap_patches(window).shape == (1, 1008, 256)
    with np.load(Path(style.__file__).with_name("style.npz")) as head:
        found = style.judge(np.random.default_rng(1).random(1280), np.random.default_rng(2).random(640), head)
    assert len(found["vector"]) == 64 and sum(found["genre_chances"].values()) == pytest.approx(1, abs=0.01)
    assert set(found["genre_chances"]) <= set(tags.GENRES) and set(found["mood_chances"]) <= set(tags.MOODS)


def heard(angle=0.0, genre="Jersey Club", mood="Dark", said=((), ())):
    return {"genre_chances": {"Jersey Club": 0.1, "Trap": 0.1, genre: 0.6}, "mood_chances": {"Dark": 0.5, "Chill": 0.5, mood: 2.0},
            "vector": [float(np.cos(angle)), float(np.sin(angle))], "written": {"genres": list(said[0]), "moods": list(said[1])}}


@pytest.mark.parametrize("title,description,genres,moods", [
    ("[FREE] Drake Type Beat - \"Love\" | Dark Trap Beat", "", ["Trap"], ["Dark"]),
    ("Pop Smoke Type Beat", "", [], []), ("My Beautiful Dark Twisted Fantasy type beat", "", [], []),
    ("Ezhel Type Beat", "melodic trap instrumental", ["Trap"], ["Melodic"]), ("Drake Type Beat", "trap, drill, boom bap, lofi", [], []),
    ("Artist - Dark House (Official Video)", "", [], [])])
def test_what_the_producer_wrote(title, description, genres, moods):
    assert tags.written(title, description) == {"genres": genres, "moods": moods}


def test_the_user_knows_best(tmp_path):
    file = tmp_path / "corrections.json"
    mine, other_window = tags.Corrections(file), tags.Corrections(file)
    assert mine.tags("a", heard()) == {"genres": ["Jersey Club"], "moods": ["Dark"]}
    assert mine.tags("a", heard(said=(["Drill"], ["Chill"]))) == {"genres": ["Drill"], "moods": ["Chill", "Dark"]}
    for n in range(4):
        mine.set(f"t{n}", heard(0.05 * n), ["Rage"], ["Happy"])
    assert other_window.tags("t0", heard(said=(["Drill"], []))) == {"genres": ["Rage"], "moods": ["Happy"]}
    near = other_window.tags("b", heard(0.1))
    assert "Rage" in near["genres"] or near["genres"] != ["Jersey Club"]
    assert other_window.tags("c", heard(1.5)) == {"genres": ["Jersey Club"], "moods": ["Dark"]}  # sounds different: not affected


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
        return {**heard(angle), "bpm": 140, "key": "Am",
                "title": "Drake - Sticky (Official Video)" if name == SONG else "x", "channel": "", "artists": []}
    monkeypatch.setattr(core, "search", search)
    monkeypatch.setattr(Styles, "get", get)
    return world


def test_beats_like_a_song(app, youtube):
    link = f"https://youtu.be/{SONG}"
    done = wait(lambda: call(app, "api/similar", {"q": link})[1])
    assert done["reference"] == {"id": SONG, "artists": ["Drake"], "genres": ["Jersey Club"], "moods": ["Dark"], "name": "Drake - Sticky (Official Video)", "headline": "Drake x Jersey Club type beat",
                                 "tags": ["#jerseyclub", "#dark"], "bpm": 140, "key": "Am"}
    assert "Drake Jersey Club type beat" in youtube["searches"]
    ids = [int(v["id"]) for v in done["videos"]]
    assert ids == [*range(5, 21), 4, 3, 2, 1]  # the 16 that were heard by sound, then the rest in YouTube's order
    assert done["videos"][0]["tags"] == ["#jerseyclub", "#dark", "140 BPM"] and "tags" not in done["videos"][-1]
    before = len(youtube["heard"])
    assert call(app, "api/similar", {"q": link})[1]["state"] == "ready" and len(youtube["heard"]) == before

    fixed = call(app, "api/tags", {"id": SONG, "genres": ["Drill"], "moods": []})[1]
    assert (fixed["reference"]["headline"], fixed["reference"]["tags"]) == ("Drake x Drill type beat", ["#drill"])
    assert [v["id"] for v in fixed["videos"]] == [v["id"] for v in done["videos"]]
    fixed = call(app, "api/tags", {"id": done["videos"][3]["id"], "genres": ["Trap"], "moods": ["Chill"]})[1]
    assert fixed["videos"][3]["tags"] == ["#trap", "#chill", "140 BPM"]
    assert call(app, "api/tags", {"id": SONG, "genres": ["Nonsense"], "moods": []})[0] == 400
    assert ["R&B", "#rnb"] in call(app, "api/tags")[1]["genres"]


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
    monkeypatch.setattr(style, "fetch_models", lambda folder: folder)
    monkeypatch.setattr(style, "describe", lambda source, models: {"genre_chances": {}, "mood_chances": {}, "vector": [1.0]})
    file = tmp_path / "styles.json"
    first = Styles(file, tmp_path).get(SONG)
    assert (first["bpm"], first["key"]) == (140, "Am")
    assert Styles(file, tmp_path).get(SONG, with_key=True) == first and fetched == [SONG]
