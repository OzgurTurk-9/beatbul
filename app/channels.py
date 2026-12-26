"""Followed channels: from a YouTube sign-in, a Takeout file, or added one by one."""
from __future__ import annotations

import csv
import io
import json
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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import certifi

import core

TLS = ssl.create_default_context(cafile=certifi.where())
FEED_KEEP = 600
_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_BEAT = re.compile(r"beat|instrumental|enstr[uü]mantal|\bprod\b|\bbpm\b|altyap[ıi]|freestyle|\bloop|sample pack", re.I)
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
        self.login = {"state": "idle", "message": ""}
        self._feeds: dict[str, tuple[float, list[dict]]] = {}
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            self._channels = {k: str(v) for k, v in data["channels"].items() if is_channel_id(k)}
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    def data(self) -> dict:
        with self._lock:
            items = sorted(self._channels.items(), key=lambda c: c[1].casefold())
        return {"channels": [{"id": k, "title": v} for k, v in items],
                "session": self._profile.exists(), "login": self.login}

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps({"channels": self._channels}, ensure_ascii=False),
                        encoding="utf-8")
        temp.replace(self._file)

    def add(self, found: dict[str, str]) -> None:
        with self._lock:
            self._channels.update(found)
            self._save()

    def remove(self, channel: str) -> None:
        with self._lock:
            self._channels.pop(channel, None)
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

    def _log_in(self) -> None:
        with tempfile.TemporaryDirectory(prefix="login-", ignore_cleanup_errors=True) as tmp:
            output = Path(tmp) / "result.json"
            try:
                subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).with_name("login.py")),
                                str(self._profile), str(output)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                found = json.loads(output.read_text(encoding="utf-8")).get("channels")
            except (OSError, ValueError):
                self.login = {"state": "error", "message": "The sign-in window could not be opened."}
                return
            if found is None:
                self.login = {"state": "error", "message": "The window was closed before your channels were read."}
                return
            found = {k: str(v) for k, v in found.items() if is_channel_id(k)}
            if not found:
                self.login = {"state": "error", "message": "You are signed in, but your subscriptions could not be read."}
                return
            self.add(found)
            self.login = {"state": "done", "message": f"{len(found)} channels imported."}

    def log_out(self) -> None:
        if self.login["state"] == "waiting":
            raise core.BeatError("Close the open sign-in window first.")
        if self._profile.exists():
            try:
                shutil.rmtree(self._profile)
            except OSError:
                raise core.BeatError("The sign-in files are still in use. Try again in a few seconds.") from None
        self.login = {"state": "idle", "message": "Your sign-in was removed from this computer."}

    # Videos

    def feed(self, fresh: bool = False, popular: bool = False, only: str | None = None) -> dict:
        """Newest or most viewed videos. With only, just that channel, and a longer list if popular."""
        with self._lock:
            channels = {c: title for c, title in self._channels.items() if only in (None, c)}
        now = time.monotonic()
        deep = popular and only is not None
        keys = {c: (c, popular, deep) for c in channels}
        wanted = [c for c, key in keys.items() if fresh or key not in self._feeds or now - self._feeds[key][0] > FEED_KEEP]
        fetch = (lambda c: _popular(c, deep)) if popular else _videos
        failed = 0
        with ThreadPoolExecutor(12) as pool:
            for channel, videos in zip(wanted, pool.map(fetch, wanted)):
                if videos is None:
                    failed += 1  # an earlier list, if any, stays in use
                else:
                    self._feeds[keys[channel]] = (now, videos)
        videos = [{**v, "channel": channels[c], "channel_id": c}
                  for c in channels for v in self._feeds.get(keys[c], (0, []))[1]]
        videos.sort(key=lambda v: v["views" if popular else "published"] or 0, reverse=True)
        return {"videos": videos, "failed": failed}


def _videos(channel: str) -> list[dict] | None:
    # YouTube's RSS server is often down; the channel page is read instead.
    return _rss("UULF", channel) or _page(f"https://www.youtube.com/channel/{channel}/videos", 15)


def _popular(channel: str, deep: bool) -> list[dict] | None:
    """The channel's own "Popular" order, which YouTube keeps in a playlist whose ID starts with UULP."""
    return (None if deep else _rss("UULP", channel)) or _page(f"https://www.youtube.com/playlist?list=UULP{channel[2:]}", 60 if deep else 15)


def _rss(kind: str, channel: str) -> list[dict] | None:
    try:
        return parse_feed(_get(f"https://www.youtube.com/feeds/videos.xml?playlist_id={kind}{channel[2:]}"))
    except (OSError, ET.ParseError):
        return None


def _page(url: str, count: int) -> list[dict] | None:
    try:
        info = core._extract(url, {
            "extract_flat": True, "playlist_items": f"1:{count}", "quiet": True, "no_warnings": True,
            "extractor_args": {"youtubetab": {"approximate_date": [""]}},
            "logger": core._Silent(), "js_runtimes": core._js_runtimes()}, download=False, failure="")
    except core.BeatError as exc:
        # A channel without regular videos has no such playlist; that is not a failure.
        return [] if "does not exist" in str(exc) else None
    return [_video(e["id"], e.get("title"), e.get("timestamp"), e.get("view_count"), e.get("duration"),
                   e.get("description") or "")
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
            entry.findtext("m:group/m:description", "", _NS)))
    return [v for v in videos if core.is_video_id(v["id"])]


def _video(video, title, published, views, duration, description) -> dict:
    title = title or "Untitled video"
    return {"id": video, "title": title, "published": published, "views": views, "duration": duration,
            "beat": bool(_BEAT.search(title) or core.bpm_from_text(description))}
