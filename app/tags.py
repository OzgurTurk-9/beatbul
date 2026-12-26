"""Decides which tags a track gets. What the user says comes first, then what the producer wrote, then what is heard."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import numpy as np

# Genres and moods with the words that producers use for them
GENRES = {
    "Trap": r"\btrap\b", "Drill": r"\bdrill\b", "Boom Bap": r"\bboom ?-?bap\b|\bold ?-?school\b|\bgriselda\b", "Lo-fi": r"\blo-? ?fi\b",
    "Phonk": r"\bphonk\b|\bmemphis\b", "Jersey Club": r"\bjersey( club)?\b", "R&B": r"\br ?(&|n|and) ?b\b", "Cloud Rap": r"\bcloud ?(rap|trap)\b",
    "West Coast": r"\bwest ?-?coast\b|\bg-? ?funk\b", "Detroit": r"\bdetroit\b|\bflint\b", "Rage": r"\brage\b", "Pluggnb": r"\bplugg(nb)?\b",
    "Hyperpop": r"\bhyper ?pop\b|\bdigicore\b", "Arabesk": r"\barabesk\b", "Afrobeats": r"\bafro ?-?beats?\b|\bafro\b|\bamapiano\b",
    "Dancehall": r"\bdance ?hall\b", "Reggaeton": r"\breggaeton\b|\bdembow\b", "House": r"\bhouse\b|\btechno\b",
    "Rock": r"\brock\b(?! ?star)|\bpunk\b", "Pop": r"\bpop\b(?! ?smoke)",
}
MOODS = {
    "Dark": r"\bdark\b(?! twisted)|\bevil\b|\bsinister\b|\bscary\b|\bkaranl[ıi]k\b", "Emotional": r"\bemotional\b|\bsad\b|\bpain\b|\bheartbreak\b|\bduygusal\b|\bh[üu]z[üu]nl[üu]\b",
    "Aggressive": r"\bhard\b|\baggressive\b|\bangry\b|\bagresif\b|\bsert\b", "Chill": r"\bchill\b|\brelax(ed|ing)?\b|\bsmooth\b|\bsakin\b",
    "Melodic": r"\bmelodic\b|\bmelodik\b", "Happy": r"\bhappy\b|\bupbeat\b|\bfeel ?good\b", "Dreamy": r"\bdreamy\b|\bethereal\b|\bambient\b",
    "Romantic": r"\bromantic\b|\blove\b|\bsexy\b|\ba[şs]k\b",
}
SPOKEN = {"R&B": "rnb", "Aggressive": "hard"}
# How sure to be before naming a genre that is only heard, and a second one
GENRE_SURE = (0.15, 0.25)
# The same for moods, as a multiple of how common the mood is
MOOD_SURE = (1.3, 1.6)
# Where a name starts that the sound model does not know, so that only the user can teach it, and the value that counts as certain
UNHEARD = {"genres": 0.02, "moods": 0.3}
CERTAIN = {"genres": 1.0, "moods": 4.0}
CLOSE = 4  # how quickly a correction loses its effect on tracks that sound different


def tag(name: str) -> str:
    return "#" + (SPOKEN.get(name) or re.sub(r"[^a-z0-9]", "", name.lower()))


def _written(kinds: dict[str, str], title: str, description: str) -> list[str]:
    """What the title says. The description counts only if it names a single one, because many list every genre to be found."""
    found = [name for name, words in kinds.items() if re.search(words, title, re.I)]
    if found:
        return found
    found = [name for name, words in kinds.items() if re.search(words, description, re.I)]
    return found if len(found) == 1 else []


def written(title: str, description: str) -> dict:
    """Genres and moods that the producer names. Only beats are read this way: a song called "Dark Love" says nothing about its sound."""
    if not re.search(r"\bbeats?\b|\binstrumental\b|\bprod\b", title, re.I):
        return {"genres": [], "moods": []}
    title = re.sub(r"[\"“”'][^\"“”']*[\"“”']", " ", title)  # the beat's own name
    return {"genres": _written(GENRES, title, description), "moods": _written(MOODS, title, description)}


class Corrections:
    """The tags that the user has set, and what they say about other tracks. Shared by the app and the plugin."""

    def __init__(self, file: Path):
        self._file = file
        self._lock = threading.Lock()
        self._stamp = None
        self._known: dict[str, dict] = {}

    def _load(self) -> dict[str, dict]:
        try:
            stat = self._file.stat()
            if (stat.st_mtime_ns, stat.st_size) != self._stamp:
                self._known = json.loads(self._file.read_text(encoding="utf-8"))
                self._stamp = (stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            self._known, self._stamp = {}, None
        except (OSError, ValueError):
            pass  # being written by the other window
        return self._known

    def set(self, video: str, heard: dict, genres: list[str], moods: list[str]) -> None:
        with self._lock:
            known = dict(self._load())
            known[video] = {"genres": genres, "moods": moods, **{k: heard[k] for k in ("vector", "genre_chances", "mood_chances")}}
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temp = self._file.with_suffix(".tmp")
            temp.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._file)

    def tags(self, video: str, heard: dict) -> dict:
        """{"genres": [...], "moods": [...]}, at most two of each, the surest first."""
        with self._lock:
            known = self._load()
        if video in known:
            return {kind: known[video][kind] for kind in ("genres", "moods")}
        genres = _taught(heard, known, "genres", "genre_chances", GENRES)
        moods = _taught(heard, known, "moods", "mood_chances", MOODS)
        said = heard["written"]
        by_ear = [g for g, least in zip(sorted(genres, key=genres.get, reverse=True), GENRE_SURE) if genres[g] >= least]
        by_mood = [m for m, least in zip(sorted(moods, key=moods.get, reverse=True), MOOD_SURE) if moods[m] >= least]
        return {"genres": sorted(said["genres"], key=genres.get, reverse=True)[:2] or by_ear,
                "moods": (sorted(said["moods"], key=moods.get, reverse=True)[:2] + [m for m in by_mood if m not in said["moods"]])[:2]}


def _taught(heard: dict, known: dict, kind: str, chances: str, names) -> dict[str, float]:
    """The chances of each name, moved by the corrections of tracks that sound alike."""
    start = {n: heard[chances].get(n, UNHEARD[kind]) for n in names}
    score = {n: np.log(max(c, 1e-6)) for n, c in start.items()}
    for other in known.values():
        near = max(0.0, float(np.dot(heard["vector"], other["vector"]))) ** CLOSE
        if not near:
            continue
        for n in names:
            guess = min(1.0, other[chances].get(n, UNHEARD[kind]) / CERTAIN[kind])
            score[n] += near * ((n in other[kind]) - guess)
    return {n: float(np.exp(s)) for n, s in score.items()}
