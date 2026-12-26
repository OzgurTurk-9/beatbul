"""Followed channels: from a YouTube sign-in, a Takeout file, or added one by one."""
from __future__ import annotations

import csv
import io
import json
import os
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import certifi

import core
from beats import is_beat
from catalogue import Catalogue

TLS = ssl.create_default_context(cafile=certifi.where())
FEED_KEEP = 600  # seconds during which the newest videos are not asked for again
RETRY = 1  # seconds; the RSS server has short failures, and only RSS has exact dates
SORTS = ("newest", "popular", "trending", "random")
PAGE_SIZE = 48
ALL_KEEP = 7 * 86400  # after this a whole list is read again, for new view counts and deleted videos
READERS = 2  # whole lists read at a time; YouTube blocks computers that ask for much at once
GIVE_UP = 5  # failures in a row after which YouTube is left alone for a while
REST = 1800
SYNC_EVERY = 6 * 3600
MANY = 900  # subscriptions; YouTube lists at most about 985 of them, not always the same ones
NO_MUSIC_KEEP = 7 * 86400  # after this a channel without music gets another look
LARGEST = 10000  # videos of one channel
_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
       "m": "http://search.yahoo.com/mrss/"}


def is_channel_id(value) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=20, context=TLS) as reply:
        return reply.read()


class Channels:
    def __init__(self, file: Path):
        self._file = file
        self._lock = threading.Lock()
        self._channels: dict[str, str] = {}
        self._subscribed: set[str] = set()  # those that came from YouTube, so that an ended subscription can be followed
        self._removed: set[str] = set()  # taken off the list here although the subscription goes on
        self._kept: set[str] = set()  # added by hand, so shown whether they have music or not
        self._synced = 0.0
        self._read_at = None  # the version of the file that was read; the app and the plugin share it
        self.login = {"state": "idle", "message": ""}
        self._catalogue = Catalogue(file.with_name("videos.db"))
        self._list: tuple[tuple, list[dict]] = ((), [])  # the order that is being paged through
        self._seen: set[str] = set()  # shown by random
        self._reading = {"what": "", "done": 0, "total": 0, "failed": 0}
        self._wanted: set[str] = set()  # channels whose whole list was asked for
        self._reader: threading.Thread | None = None
        self._rest_until = 0.0
        with self._lock:
            self._load()

    def _version(self) -> tuple:
        now = self._file.stat()
        return now.st_mtime_ns, now.st_size, now.st_ino  # Windows gives files written within 15 ms the same time

    def _load(self) -> None:
        """Reads the file again if the other program changed it."""
        try:
            changed = self._version()
            if changed == self._read_at:
                return
            data = json.loads(self._file.read_text(encoding="utf-8"))
            self._channels = {k: str(v) for k, v in data["channels"].items() if is_channel_id(k)}
            self._subscribed, self._removed = set(data.get("subscribed", [])), set(data.get("removed", []))
            self._kept = set(data.get("kept", []))
            self._synced = float(data.get("synced", 0))
            self._read_at = changed
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    def data(self) -> dict:
        with self._lock:
            self._load()
            items = sorted(self._channels.items(), key=lambda c: c[1].casefold())
            left_out = self._left_out()
        return {"channels": [{"id": k, "title": v, "music": k not in left_out} for k, v in items],
                "session": self._profile.exists(), "login": self.login}

    def reading(self) -> dict:
        return self._reading

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(json.dumps({"channels": self._channels, "subscribed": sorted(self._subscribed), "removed": sorted(self._removed),
                                    "kept": sorted(self._kept), "synced": self._synced}, ensure_ascii=False), encoding="utf-8")
        temp.replace(self._file)
        self._read_at = self._version()

    def _left_out(self) -> set[str]:
        return self._catalogue.without_music() - self._kept

    def add(self, found: dict[str, str], by_hand: bool = False) -> None:
        with self._lock:
            self._load()
            if by_hand:
                self._kept |= found.keys()
            self._channels.update(found)
            self._removed -= found.keys()
            self._save()

    def remove(self, channel: str) -> None:
        with self._lock:
            self._load()
            self._channels.pop(channel, None)
            self._kept.discard(channel)
            if channel in self._subscribed:
                self._removed.add(channel)
            self._save()

    def _subscriptions(self, found: dict[str, str], complete: bool, asked: bool) -> None:
        """Takes over the subscriptions on YouTube. Channels removed here come back only if the user asked for the update."""
        with self._lock:
            self._load()
            if asked:
                self._removed.clear()
            ended = self._subscribed - found.keys()
            if complete and len(found) < MANY and len(ended) <= max(3, len(self._subscribed) // 10):  # more at once looks like a list that was cut off
                for channel in ended:
                    self._channels.pop(channel, None)
                self._subscribed = set(found)
            else:
                self._subscribed |= found.keys()
            self._channels.update({k: v for k, v in found.items() if k not in self._removed})
            self._synced = time.time()
            self._save()

    def import_csv(self, text: str) -> int:
        """Takeout's subscriptions file. Column names depend on the language, so rows are matched by channel ID."""
        found = {}
        for row in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
            ids = [cell.strip() for cell in row if is_channel_id(cell.strip())]
            if ids:
                found[ids[0]] = row[-1].strip() or ids[0]
        if not found:
            raise core.BeatError("No subscriptions found in this file. Choose the subscriptions CSV from Takeout.")
        self.add(found)
        return len(found)

    # YouTube sign-in

    @property
    def _profile(self) -> Path:
        return self._file.with_name("youtube-session")

    def log_in(self) -> None:
        with self._lock:
            if self.login["state"] == "waiting":
                return
            self.login = {"state": "waiting", "message": "Sign in with your Google account in the window that opened."}
        threading.Thread(target=self._log_in, daemon=True).start()

    def _read_subscriptions(self, *options: str) -> dict | None:
        """What login.py found, or None if its window could not be opened."""
        with tempfile.TemporaryDirectory(prefix="login-", ignore_cleanup_errors=True) as tmp:
            output = Path(tmp) / "result.json"
            try:
                subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).with_name("login.py")), *options,
                                str(self._profile), str(output)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                result = json.loads(output.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
        if "channels" in result:
            result["channels"] = {k: str(v) for k, v in result["channels"].items() if is_channel_id(k)}
        return result

    def _log_in(self) -> None:
        result = self._read_subscriptions()
        if result is None:
            self.login = {"state": "error", "message": "The sign-in window could not be opened."}
        elif "channels" not in result:
            self.login = {"state": "error", "message": "The window was closed before your channels were read."}
        elif not result["channels"]:
            self.login = {"state": "error", "message": "You are signed in, but your subscriptions could not be read."}
        else:
            self._subscriptions(result["channels"], result.get("complete", False), asked=True)
            self.login = {"state": "done", "message": f"{len(result['channels'])} channels imported. From now on your subscriptions are updated automatically."}

    def keep_synced(self) -> None:
        """Repeats the update for as long as the app runs. Only for someone who signed in."""
        def work():
            time.sleep(20)  # the start of the app comes first
            while True:
                self.sync()
                time.sleep(600)
        threading.Thread(target=work, daemon=True).start()

    def sync(self) -> None:
        with self._lock:
            self._load()
            if not self._profile.exists() or time.time() - self._synced < SYNC_EVERY or self.login["state"] == "waiting":
                return
            self._synced = time.time()  # a failure is not repeated right away either, and the plugin does not do the same now
            self._save()
            before, self.login = self.login, {"state": "waiting", "message": "Updating your subscriptions…"}
        try:
            result = self._read_subscriptions("--quiet") or {}
            if result.get("channels"):
                self._subscriptions(result["channels"], result.get("complete", False), asked=False)
                before = {"state": "idle", "message": "Your subscriptions are updated automatically."}
            elif result.get("signed_out"):
                before = {"state": "error", "message": "YouTube signed you out. Sign in again to keep your subscriptions up to date."}
        finally:
            self.login = before

    def log_out(self) -> None:
        if self.login["state"] == "waiting":
            raise core.BeatError("Close the sign-in window, or wait until your subscriptions are updated.")
        if self._profile.exists():
            try:
                shutil.rmtree(self._profile)
            except OSError:
                raise core.BeatError("The sign-in files are still in use. Try again in a few seconds.") from None
        self.login = {"state": "idle", "message": "Your sign-in was removed from this computer."}

    # Videos

    def feed(self, sort: str = "newest", only: str | None = None, beats: bool = False, start: int = 0) -> dict:
        """One page of the videos known of all channels, or of one. The next pages come from the order made for the first.
        What is missing or old is read in the background; reading() tells how far that is."""
        with self._lock:
            self._load()
            left_out = self._left_out()
            channels = {c: title for c, title in self._channels.items() if c == only or only is None and c not in left_out}
        if not start or self._list[0] != (sort, only, beats):
            self._read(only)
            self._list = (sort, only, beats), self._ordered(self._catalogue.videos(channels, beats) if channels else [], sort)
        videos = self._list[1]
        page = videos[start:start + PAGE_SIZE]
        if sort == "random":
            self._seen.update(v["id"] for v in page)
        return {"videos": page, "total": len(videos)}

    def _ordered(self, videos: list[dict], sort: str) -> list[dict]:
        if sort == "random":
            return self._mixed(videos)
        if sort == "trending":
            return core.trending(videos)
        return sorted(videos, key=lambda v: v["views" if sort == "popular" else "published"] or 0, reverse=True)

    def _mixed(self, videos: list[dict]) -> list[dict]:
        """A random order in which videos not shown yet come first and no channel fills the screen."""
        if all(v["id"] in self._seen for v in videos):
            self._seen -= {v["id"] for v in videos}
        piles: dict[str, list[dict]] = {}
        for video in random.sample(videos, len(videos)):
            piles.setdefault(video["channel_id"], []).append(video)
        mixed = []
        rest = list(piles.values())
        while rest:
            random.shuffle(rest)
            mixed += [pile.pop() for pile in rest]
            rest = [pile for pile in rest if pile]
        return sorted(mixed, key=lambda v: v["id"] in self._seen)

    def _read(self, only: str | None) -> None:
        """Starts reading in the background, unless that is going on. The channel being looked at gets its whole list too."""
        with self._lock:
            if only in self._channels:
                self._wanted.add(only)
            if self._reader and self._reader.is_alive():
                return
            self._reading = {**self._reading, "what": "new", "done": 0, "total": 0}
            self._reader = threading.Thread(target=self._read_due, daemon=True)
            self._reader.start()

    def _read_due(self) -> None:
        with self._lock:
            channels, left_out = list(self._channels), self._left_out() - self._wanted
        read, now = self._catalogue.last_read(), time.time()
        due = [c for c in channels if now - read.get(c, (0, 0))[0] > (NO_MUSIC_KEEP if c in left_out else FEED_KEEP)]
        self._read_these("new", due, _videos, 12, None)
        while time.monotonic() > self._rest_until:
            # Whole lists only of channels that make beats. Others, such as news channels, can have tens of thousands of videos.
            read, now, beats = self._catalogue.last_read(), time.time(), self._catalogue.with_beats()
            with self._lock:
                wanted, self._wanted = self._wanted & self._channels.keys(), set()
                due = [c for c in [*wanted, *(c for c in self._channels if c in beats and c not in wanted)]
                       if now - read.get(c, (0, 0))[1] > ALL_KEEP]
            if not due:
                break
            if not self._read_these("all", due, _all, READERS, GIVE_UP):
                self._rest_until = time.monotonic() + REST
        self._reading = {**self._reading, "what": ""}

    def _read_these(self, what: str, due: list[str], fetch, workers: int, give_up: int | None) -> bool:
        """Returns whether every channel could be read. What is known of the others stays in use."""
        if what == "all":
            self._reading = {**self._reading, "what": what, "done": 0, "total": len(due)}
        elif due:
            self._reading = {"what": what, "done": 0, "total": len(due), "failed": 0}
        waiting = iter(due)
        failed = in_a_row = 0

        def work() -> None:
            nonlocal failed, in_a_row
            while give_up is None or in_a_row < give_up:
                with self._lock:
                    channel = next(waiting, None)
                if channel is None:
                    return
                videos = fetch(channel)
                if videos is not None:
                    self._catalogue.put(channel, self._channels.get(channel, ""), videos, everything=what == "all")
                with self._lock:
                    in_a_row = in_a_row + 1 if videos is None else 0
                    failed += videos is None
                    self._reading["done"] += 1
                    if what == "new":
                        self._reading["failed"] = failed
        # Not a thread pool, because Python waits for its queue before it exits.
        readers = [threading.Thread(target=work, daemon=True) for _ in range(min(workers, len(due)))]
        for reader in readers:
            reader.start()
        for reader in readers:
            reader.join()
        return not failed


def _videos(channel: str) -> list[dict] | None:
    # YouTube's RSS server is often down; the channel page is read instead, whose dates are only like "2 days ago".
    return _rss(channel) or _page(f"https://www.youtube.com/channel/{channel}/videos", 15)


def _all(channel: str) -> list[dict] | None:
    """Every regular video of the channel, from the playlist that YouTube keeps of them."""
    return _page(f"https://www.youtube.com/playlist?list=UULF{channel[2:]}", LARGEST)


def _rss(channel: str) -> list[dict] | None:
    for wait in (RETRY, None):
        try:
            return parse_feed(_get(f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{channel[2:]}"))
        except (OSError, ET.ParseError):
            if wait is not None:
                time.sleep(wait)
    return None


def _page(url: str, count: int) -> list[dict] | None:
    try:
        info = core._extract(url, {
            "extract_flat": True, "playlist_items": f"1:{count}", "quiet": True, "no_warnings": True,
            "extractor_args": {"youtubetab": {"approximate_date": [""]}},
            "logger": core._Silent(), "js_runtimes": core._js_runtimes()}, download=False, failure="")
    except core.BeatError as exc:
        # A channel without regular videos has no such playlist; that is not a failure.
        return [] if re.search("does not (exist|have a)", str(exc)) else None
    now = time.time()
    return [_video(e["id"], e.get("title"), core.likely_date(e.get("timestamp"), now), e.get("view_count"), e.get("duration"))
            for e in info.get("entries") or [] if e and core.is_video_id(e.get("id"))]


def parse_feed(xml: bytes) -> list[dict]:
    videos = []
    for entry in ET.fromstring(xml).findall("a:entry", _NS):
        views = entry.find("m:group/m:community/m:statistics", _NS)
        published = entry.findtext("a:published", "", _NS)
        videos.append(_video(
            entry.findtext("yt:videoId", "", _NS), entry.findtext("a:title", "", _NS),
            datetime.fromisoformat(published).timestamp() if published else None,
            int(views.get("views", 0)) if views is not None else None, None,
            entry.findtext("m:group/m:description", "", _NS), exact=bool(published)))
    return [v for v in videos if core.is_video_id(v["id"])]


def _video(video, title, published, views, duration, description="", exact=False) -> dict:
    title = title or "Untitled video"
    return {"id": video, "title": title, "published": published, "views": views, "duration": duration,
            "beat": is_beat(title, description), "exact": exact}
