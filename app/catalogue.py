"""The videos of the followed channels, kept on disk. The app and the FL Studio plugin share the file."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from beats import RULES, is_beat, is_music_channel

_TABLES = """
create table if not exists videos (channel text, id text, title text, published real, views integer, duration real, beat integer, exact integer,
                                   primary key (channel, id)) without rowid;
create table if not exists channels (id text primary key, newest real default 0, everything real default 0, music integer default 1) without rowid;
"""
_FIELDS = "id, title, published, views, duration, beat, exact"


class Catalogue:
    def __init__(self, file: Path):
        self._file = file
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None

    def _open(self) -> sqlite3.Connection:
        if self._db is None:
            try:
                self._db = self._connect(self._file)
            except sqlite3.OperationalError:
                self._db = self._connect(None)  # the file cannot be used now: keep the videos for this run only
            except sqlite3.DatabaseError:  # damaged; everything in it can be read from YouTube again
                self._file.unlink(missing_ok=True)
                self._db = self._connect(self._file)
        return self._db

    @staticmethod
    def _connect(file: Path | None) -> sqlite3.Connection:
        if file:
            file.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(file or ":memory:", timeout=20, check_same_thread=False)
        try:
            with db:
                db.executescript(_TABLES)
                if db.execute("pragma user_version").fetchone()[0] != RULES:
                    rows = db.execute("select channel, id, title from videos").fetchall()
                    db.executemany("update videos set beat = ? where channel = ? and id = ?", [(is_beat(t), c, i) for c, i, t in rows])
                    db.execute(f"pragma user_version = {RULES}")
        except sqlite3.Error:
            db.close()
            raise
        return db

    def videos(self, channels: dict[str, str], beats: bool = False) -> list[dict]:
        """Videos of these channels (ID: name)."""
        one = len(channels) == 1
        with self._lock:
            rows = self._open().execute(f"select channel, {_FIELDS} from videos where (channel = ? or ?) and beat >= ?",
                                        (next(iter(channels), ""), not one, int(beats))).fetchall()
        names = _FIELDS.split(", ")
        return [{**dict(zip(names, row)), "channel": channels[channel], "channel_id": channel} for channel, *row in rows if channel in channels]

    def last_read(self) -> dict[str, tuple[float, float]]:
        """When the newest videos and the whole list of each channel were read."""
        with self._lock:
            return {c: (newest, everything) for c, newest, everything in self._open().execute("select id, newest, everything from channels")}

    def with_beats(self) -> set[str]:
        with self._lock:
            return {c for c, in self._open().execute("select distinct channel from videos where beat")}

    def without_music(self) -> set[str]:
        with self._lock:
            return {c for c, in self._open().execute("select id from channels where not music")}

    def put(self, channel: str, name: str, videos: list[dict], everything: bool = False) -> None:
        """Add or update videos, and see whether the channel has to do with music. With everything, those no longer there are dropped."""
        with self._lock, self._open() as db:
            names = _FIELDS.split(", ")
            old = {row[0]: dict(zip(names, row)) for row in db.execute(f"select {_FIELDS} from videos where channel = ?", (channel,))}
            new = {v["id"]: _merged(old.get(v["id"]), v) for v in videos}
            # A list that is suddenly much shorter was probably cut off on the way.
            if everything and len(new) >= 0.8 * len(old):
                db.executemany("delete from videos where channel = ? and id = ?", [(channel, i) for i in old.keys() - new.keys()])
            db.executemany(f"insert or replace into videos (channel, {_FIELDS}) values (?, ?, ?, ?, ?, ?, ?, ?)",
                           [(channel, *(v[n] for n in names)) for v in new.values() if v != old.get(v["id"])])
            db.execute("insert or ignore into channels (id) values (?)", (channel,))
            music = any(v["beat"] for v in [*old.values(), *new.values()]) or is_music_channel(name, [v["title"] for v in videos])
            db.execute("update channels set music = ? where id = ?", (music, channel))
            db.execute(f"update channels set {'everything' if everything else 'newest'} = ? where id = ?", (time.time(), channel))


def _merged(old: dict | None, new: dict) -> dict:
    if not old:
        return new
    video = {**new, "views": new["views"] or old["views"], "duration": new["duration"] or old["duration"],
             "beat": bool(new["beat"] or old["beat"] and old["title"] == new["title"])}  # only some sources have the description
    # "2 weeks ago" from back then is closer than "3 months ago" from now.
    if not new["exact"] and old["published"] or not new["published"]:
        video.update(published=old["published"], exact=old["exact"])
    return video
