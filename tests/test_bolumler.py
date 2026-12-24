import sys
from pathlib import Path
import numpy as np, pytest
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import bolumler
from test_analiz import R, beat

ID = "dQw4w9WgXcQ"


def arrange(bpm=140, start=0.7):
    """Giriş 4 (yalnız akor), nakarat 8 (ezgi ve shaker eklenir), kısım 8 (sade), nakarat 8, kısım 8, nakarat 8, çıkış 4."""
    bar = 240 / bpm
    parts, n = [("I", 4), ("H", 8), ("V", 8), ("H", 8), ("V", 8), ("H", 8), ("O", 4)], int(bar * R)
    drums = beat(bpm, 3, True, "trap", 48 * bar + 1)
    t = np.arange(len(drums)) / R
    chord = sum(np.sin(2 * np.pi * f * t) for f in (311.1, 370, 466.2)) * 0.06
    lead = np.sin(2 * np.pi * 1244.5 * t) * (np.sin(np.pi * t / bar * 4) > 0) * 0.15
    shaker = np.diff(np.random.default_rng(1).normal(size=len(t) + 1)) * 0.05
    out, truth, at = np.zeros(len(drums)), [], 0
    for name, size in parts:
        s = slice(at * n, (at + size) * n)
        out[s] = chord[s] + (0 if name in "IO" else drums[s]) + (lead[s] + shaker[s] if name == "H" else 0)
        truth.append(start + at * n / R)
        at += size
    return np.concatenate([np.zeros(int(start * R)), out[:at * n], np.zeros(R)]).astype("f4"), truth


@pytest.mark.parametrize("bpm", [92, 140])
def test_sections(bpm):
    audio, truth = arrange(bpm)
    found = bolumler.analyze(audio, bpm)
    assert np.allclose([s["start"] for s in found[1:]], truth[1:], atol=0.15)
    assert [s["name"] for s in found] == ["Giriş", "Nakarat", "Bölüm A", "Nakarat", "Bölüm A", "Nakarat", "Çıkış"]
    assert found[0]["start"] == 0 and found[1]["group"] == found[3]["group"] != found[2]["group"]


def test_no_sections():
    assert bolumler.analyze(np.zeros(R * 60, "f4")) == []
    assert bolumler.analyze(beat(140, 3, True, "trap", 90)) == []


def test_chapters_and_cache(monkeypatch, tmp_path):
    calls = []
    def fetch(video, folder, limit):
        calls.append(video)
        return {"duration": 90, "chapters": [{"start_time": 0, "end_time": 14, "title": "Intro"}, {"start_time": 14, "end_time": 50, "title": "Hook"},
                {"start_time": 50, "end_time": 51, "title": "x"}, {"start_time": 51, "end_time": None, "title": "hook"}]}, None
    monkeypatch.setattr(bolumler.core, "fetch_for_sections", fetch)
    store = bolumler.Sections(tmp_path / "b.json")
    data = store.get(ID)
    assert [(s["name"], s["end"], s["group"]) for s in data["sections"]] == [("Intro", 14, 0), ("Hook", 50, 1), ("hook", 90, 1)]
    assert bolumler.Sections(tmp_path / "b.json").get(ID) == data and calls == [ID]


def test_too_long(monkeypatch, tmp_path):
    monkeypatch.setattr(bolumler.core, "fetch_for_sections", lambda *a: ({"duration": 4000}, None))
    with pytest.raises(bolumler.core.BeatError, match="uzun"):
        bolumler.Sections(tmp_path / "b.json").get(ID)
