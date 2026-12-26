"""Finds beats that suit a reference: an artist's name, or a link to a song or beat.

The reference is listened to and described ("Drake x Jersey Club type beat", #dark). YouTube is searched with that description,
and the first results are listened to as well, so that the ones that sound the most like the reference come first.
"""
from __future__ import annotations

import html
import json
import re
import tempfile
import threading
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

import analysis
import core
import style
import tags
from channels import TLS, _BEAT

LISTEN = 16  # results that are compared by sound; more would take long, and YouTube blocks computers that fetch a lot
WORKERS = 2
GIVE_UP = 3  # failures in a row after which YouTube is left alone
SHORTEST, LONGEST = 60, 480  # seconds
KEEP = 2000  # described videos
VERSION = 2  # descriptions by an older version are made again
SAME_TEMPO = 0.1  # what the same tempo adds to the likeness, which goes from -1 to 1
SAME_TAG = 0.05  # and each genre or mood in common

_NOISE = re.compile(r"\([^)]*\)|\[[^\]]*\]|\*[^*]*\*|[\"“”][^\"“”]*[\"“”]|\bfree\b|\bfor profit\b|\b(?:19|20)\d\d\b", re.I)
_FEATURED = re.compile(r"\s*[(\[]?\b(?:feat|ft|featuring)\b\.?.*", re.I)
# Words that are never part of an artist's name, and words that are not one by themselves ("Pop Smoke", but not "Dark Pop")
_NEVER = re.compile(r"\b(?:beats?|instrumentals?|trap|drill|boom ?bap|lo-?fi|phonk|r&b|rnb|jersey|plugg\w*|afrobeats?|amapiano|dancehall|reggaeton|"
                    r"hip ?hop|freestyle|bpm|prod\w*|type)\b", re.I)
_DESCRIBING = re.compile(r"(?:(?:club|rage|afro|house|rock|pop|cloud|detroit|west|east|coast|rap|dark|sad|emotional|emo|hard|aggressive|chill|happy|"
                         r"melodic|guitar|piano|ambient|dreamy|storytelling|soul|soulful|samples?|old|school|uk|ny|instru|hype|vibes?|love|"
                         r"indie|punk|\d\w*)\W*)+", re.I)


def plain(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.casefold()).strip()


def artists_in(title: str) -> list[str]:
    """The artists a beat is named after: "[FREE] Drake x Don Toliver Type Beat" gives Drake and Don Toliver."""
    before = re.split(r"\btype\b", _NOISE.sub(" ", title), maxsplit=1, flags=re.I)
    if len(before) < 2:
        return []
    last = re.split(r"\s[-–—|]\s|[|:]", before[0])[-1]
    names = [" ".join(n.split()).strip(" -–—.!*'") for n in re.split(r"\s+[x×X&+]\s+|,|/", last)]
    return [n.title() if n.isupper() and len(n) > 4 else n for n in names
            if 1 < len(n) <= 30 and len(n.split()) <= 4 and not _NEVER.search(n) and not _DESCRIBING.fullmatch(n)]


def split_song(title: str) -> tuple[list[str], str]:
    """Artists and song in a title such as "Drake, 21 Savage - Rich Flex (Official Audio)"."""
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(parts) < 2:
        return [], title
    song = re.sub(r"\s+", " ", _FEATURED.sub("", re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", parts[1]))).strip()
    names = [n.strip() for n in re.split(r"\s+[x×X&]\s+|,", _FEATURED.sub("", parts[0]))]
    return [n for n in names if n], song


def _spotify(url: str) -> tuple[list[str], str]:
    """Artists and song of a Spotify link; the song is empty if the link is for an artist."""
    kind = re.search(r"/(track|artist)/([A-Za-z0-9]{22})", urlparse(url).path)
    if not kind:
        raise core.BeatError("Use a Spotify link to a single song or an artist.")
    try:
        request = urllib.request.Request(f"https://open.spotify.com/embed/{kind[1]}/{kind[2]}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=20, context=TLS) as reply:
            page = reply.read().decode("utf-8", "replace")
        data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)[1])
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
        name = html.unescape(entity["name"])
        return ([name], "") if kind[1] == "artist" else ([a["name"] for a in entity["artists"]], name)
    except (OSError, ValueError, KeyError, TypeError):
        raise core.BeatError("This Spotify link could not be read. Type the artist and the song instead.") from None


def headline(artists: list[str], genres: list[str], moods: list[str]) -> str:
    if artists:
        return " x ".join([artists[0], *genres[:1]]) + " type beat"
    words = [*(["Hard" if moods[0] == "Aggressive" else moods[0]] if moods else []), *genres[:1]]
    return " ".join([*words, "type beat"]) if words else ""


def _same_tempo(a: float | None, b: float | None) -> bool:
    """Half and double time count as the same."""
    return bool(a and b) and any(abs(a / b / k - 1) < 0.04 for k in (0.5, 1, 2))


class Styles:
    """What was heard in each video, so that none is fetched twice."""

    def __init__(self, file: Path, models: Path):
        self._file, self._models = file, models
        self._lock = threading.Lock()
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            self._known = data["videos"] if data["version"] == VERSION else {}
        except (OSError, ValueError, KeyError, TypeError):
            self._known = {}

    def get(self, video: str, with_key: bool = False) -> dict:
        with self._lock:
            known = self._known.get(video)
        if known and (known["key"] or not with_key):
            return known
        with tempfile.TemporaryDirectory(prefix="style-", ignore_cleanup_errors=True) as tmp:
            info, source = core.fetch_small(video, Path(tmp), style.SECONDS * 3)
            heard = style.describe(source, style.fetch_models(self._models))
            title, text = info.get("title") or "", info.get("description") or ""
            bpm = analysis.bpm_from_text(title) or analysis.bpm_from_text(text)
            key = analysis.key_from_text(title) or analysis.key_from_text(text, labelled_only=True)
            heard["bpm"] = bpm or analysis.estimate_bpm(analysis._decode(source))
            heard["written"] = tags.written(title, text)
            heard["key"] = key or (analysis.keysh_key(source) if with_key else None)
        artists = info.get("artists") or ([info["artist"]] if info.get("artist") else [])
        heard.update(title=title, channel=info.get("channel") or "", artists=[str(a) for a in artists])
        with self._lock:
            self._known[video] = heard
            while len(self._known) > KEEP:
                del self._known[next(iter(self._known))]
            self._save()
        return heard

    def _save(self) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temp = self._file.with_suffix(".tmp")
            temp.write_text(json.dumps({"version": VERSION, "videos": self._known}, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._file)
        except OSError:
            pass  # if it cannot be saved, it is heard again next time


class Similar:
    """One search at a time: a new one ends the one before."""

    def __init__(self, styles: Styles, corrections: tags.Corrections):
        self.styles, self.corrections = styles, corrections
        self._lock = threading.Lock()
        self._job: dict | None = None

    def ask(self, query: str) -> dict:
        """The state of the search so far. Asking again after a failure starts over."""
        query = " ".join(query.split())
        with self._lock:
            job = self._job
            if not job or job["query"] != query or job.get("told"):
                job = self._job = {"query": query, "state": "working", "step": "Looking up the reference…",
                                   "reference": None, "videos": [], "note": "", "heard": {}}
                threading.Thread(target=self._run, args=(job,), daemon=True).start()
            if job["state"] == "failed":
                job["told"] = True
            return {k: v for k, v in job.items() if k != "heard"}

    def correct(self, video: str, genres: list[str], moods: list[str]) -> dict | None:
        """Sets the tags of a video that was heard, and gives the current search back with new tags. The order stays."""
        self.corrections.set(video, self.styles.get(video), genres, moods)
        with self._lock:
            job = self._job
            if not job:
                return None
            job["videos"] = [self._tagged(v, job["heard"].get(v["id"])) for v in job["videos"]]
            reference = job["reference"]
            if reference and reference["id"]:
                found = self.corrections.tags(reference["id"], job["heard"][reference["id"]])
                job["reference"] = {**reference, **found, "tags": _shown(found), "headline": headline(reference["artists"], **found)}
        return self.ask(job["query"])

    def _tagged(self, video: dict, heard: dict | None) -> dict:
        if not heard:
            return video
        found = self.corrections.tags(video["id"], heard)
        return {**video, **found, "tags": _shown(found) + ([f"{heard['bpm']:g} BPM"] if heard["bpm"] else [])}

    def close(self) -> None:
        with self._lock:
            self._job = None

    def _set(self, job: dict, **changes) -> None:
        with self._lock:
            if self._job is not job:
                raise _Replaced
            job.update(changes)

    def _run(self, job: dict) -> None:
        try:
            self._find(job)
        except _Replaced:
            pass
        except Exception as exc:  # the user should see unexpected errors too
            with self._lock:
                job.update(state="failed", step="", error=str(exc) or type(exc).__name__)

    def _find(self, job: dict) -> None:
        artists, name, songs = self._reference(job["query"])
        self._set(job, step=f"Listening to {name}…" if name else "Listening to the reference…")
        heard, failure = [], None
        for song in songs:
            try:
                heard.append(self.styles.get(song, with_key=len(songs) == 1))
            except Exception as exc:
                failure = exc
        if not heard and not artists:
            raise failure or core.BeatError("The reference could not be found.")
        if len(songs) == 1 and heard:  # the video itself knows best who made it
            title = heard[0]["title"]
            named = artists_in(title)
            artists = artists or named or heard[0]["artists"] or split_song(title)[0]
            name = name or title
        single = songs[0] if len(songs) == 1 and heard else None
        each = [self.corrections.tags(single or "", h) for h in heard]
        found = {kind: _common(e[kind] for e in each) for kind in ("genres", "moods")}
        genres, moods = found["genres"], found["moods"]
        if single:
            job["heard"][single] = heard[0]
        reference = {"id": single, "artists": artists, "name": name, "headline": headline(artists, genres, moods), **found, "tags": _shown(found),
                     "bpm": heard[0]["bpm"] if len(heard) == 1 else None, "key": heard[0]["key"] if len(heard) == 1 else None}
        self._set(job, reference=reference, step="Searching for beats…")

        named, videos = self._search(artists, genres, moods, set(songs))
        if not videos:
            raise core.BeatError("No beats found for this reference. Try another artist or song.")
        if not named:  # nobody names beats after this artist: the beats that sound alike tell whom it resembles
            reference = {**reference, "artists": [], "headline": headline([], genres, moods)}
        if not heard:
            return self._set(job, state="ready", step="", reference=reference, videos=videos,
                             note=f"The reference could not be listened to, so these beats are not sorted by sound. {failure or ''}".strip())
        self._set(job, reference=reference, videos=videos)

        vector = np.mean([h["vector"] for h in heard], axis=0)
        vector /= np.linalg.norm(vector) or 1
        known, blocked = self._listen(job, videos)
        job["heard"].update(known)
        videos = [self._tagged(v, known.get(v["id"])) for v in videos]
        likeness = {v["id"]: float(np.dot(known[v["id"]]["vector"], vector)) + SAME_TEMPO * _same_tempo(known[v["id"]]["bpm"], reference["bpm"])
                    + SAME_TAG * len({*genres, *moods} & {*v["genres"], *v["moods"]}) for v in videos if v["id"] in known}
        ranked = sorted((v for v in videos if v["id"] in likeness), key=lambda v: likeness[v["id"]], reverse=True)
        if not named:
            votes: Counter = Counter()
            for place, video in enumerate(ranked[:8]):
                votes.update({a: 1 / (place + 2) for a in artists_in(video["title"])})
            artists = [a for a, _ in votes.most_common(1)]
            reference = {**reference, "artists": artists, "headline": headline(artists, genres, moods)}
        note = "YouTube is not letting more beats be compared right now, so only some are sorted by sound." if blocked else ""
        self._set(job, state="ready", step="", note=note, reference=reference,
                  videos=ranked + [v for v in videos if v["id"] not in likeness])

    def _reference(self, query: str) -> tuple[list[str], str, list[str]]:
        """Artists, a name to show, and the videos to listen to."""
        if "://" in query:
            if core.is_youtube_url(query):
                video = core.video_id(query)
                if not video:
                    raise core.BeatError("This link is not for a single YouTube video.")
                return [], "", [video]
            host = (urlparse(query).hostname or "").lower()
            if host != "open.spotify.com":
                raise core.BeatError("Use a YouTube or Spotify link, or type an artist's name.")
            artists, song = _spotify(query)
        else:
            artists, song = split_song(query)
            if not artists:
                artists, song = [query], ""
        if song:
            name = f"{', '.join(artists)} - {song}"
            found = [v for v in core.search(f"{artists[0]} {song}") if not _BEAT.search(v["title"])]
            if not found:
                raise core.BeatError("This song was not found on YouTube. Try a YouTube link.")
            return artists, name, [found[0]["id"]]
        who = plain(artists[0])
        found = [v for v in core.search(f"{artists[0]} official audio")
                 if who in plain(f"{v['channel']} {v['title']}") and SHORTEST <= (v["duration"] or 0) <= LONGEST and not _BEAT.search(v["title"])]
        return artists, artists[0], [v["id"] for v in found[:2]]

    def _search(self, artists, genres, moods, leave_out) -> tuple[bool, list[dict]]:
        """Whether beats are named after the artist, and the beats found."""
        genre, mood = genres[0] if genres else "", moods[0].lower() if moods else ""
        by_sound = [f"{mood} {genre} type beat", f"{genre} type beat"] if genre else [f"{mood} type beat"] if mood else []
        lists, named = [], False
        if artists:
            who = artists[0]
            own = [v for v in core.search(f"{who} type beat") if plain(who) in plain(v["title"])]
            named = len([v for v in own if _BEAT.search(v["title"])]) >= 4
            if named:
                more = [f"{who} {kind} type beat" for kind in (genre, mood) if kind]
                with ThreadPoolExecutor(2) as pool:
                    lists = [*pool.map(core.search, more), own]
        if not named:
            if not by_sound:
                return False, []
            with ThreadPoolExecutor(2) as pool:
                lists = list(pool.map(core.search, dict.fromkeys(" ".join(q.split()) for q in by_sound)))
        videos, seen, channels = [], set(leave_out), defaultdict(int)
        for place in range(max(map(len, lists), default=0)):
            for found in lists:
                if place >= len(found):
                    continue
                video = found[place]
                if (video["id"] in seen or not _BEAT.search(video["title"]) or channels[video["channel"]] >= 4
                        or not SHORTEST <= (video["duration"] or SHORTEST) <= LONGEST):
                    continue
                seen.add(video["id"])
                channels[video["channel"]] += 1
                videos.append(dict(video))
        return named, videos[:48]

    def _listen(self, job: dict, videos: list[dict]) -> tuple[dict[str, dict], bool]:
        """What is heard in the first results, and whether YouTube refused to go on."""
        wanted = videos[:LISTEN]
        known: dict[str, dict] = {}
        failed = 0
        with ThreadPoolExecutor(WORKERS) as pool:
            def listen(video):
                nonlocal failed
                if failed >= GIVE_UP or self._job is not job:
                    return
                try:
                    known[video["id"]] = self.styles.get(video["id"])
                    failed = 0
                except Exception:
                    failed += 1
            for done, _ in enumerate(pool.map(listen, wanted)):
                self._set(job, step=f"Comparing the sound: {done + 1} of {len(wanted)}")
        return known, failed >= GIVE_UP


class _Replaced(Exception):
    pass


def _shown(found: dict) -> list[str]:
    return [tags.tag(name) for name in found["genres"] + found["moods"]]


def _common(lists) -> list[str]:
    """What the tracks share, most frequent first."""
    lists = list(lists)
    count = Counter(name for names in lists for name in names)
    return [name for name, n in count.most_common(2) if n * 2 >= len(lists)]
