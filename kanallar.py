"""Takip edilen kanallar: Google hesabından, Takeout dosyasından veya elle.

Google'dan yalnızca abonelik listesi okunur. Erişim anahtarı liste alınınca unutulur, diske yazılmaz.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import certifi

import beat_core as core

TLS = ssl.create_default_context(cafile=certifi.where())
SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
FEED_KEEP = 600
_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_BEAT = re.compile(r"beat|instrumental|enstr[uü]mantal|\bprod\b|\bbpm\b|altyap[ıi]|freestyle|\bloop|sample pack", re.I)
_NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
       "m": "http://search.yahoo.com/mrss/"}


def is_channel_id(value) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _get(url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
    request = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(request, timeout=20, context=TLS) as reply:
        return reply.read()


class Channels:
    def __init__(self, file: Path):
        self._file = file
        self._lock = threading.Lock()
        self._channels: dict[str, str] = {}
        self._client: dict | None = None
        self._pending: dict | None = None
        self.google = {"state": "idle", "message": ""}
        self._feeds: dict[str, tuple[float, list[dict]]] = {}
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            self._channels = {k: str(v) for k, v in data["channels"].items() if is_channel_id(k)}
            self._client = data.get("client")
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    def data(self) -> dict:
        with self._lock:
            items = sorted(self._channels.items(), key=lambda c: c[1].casefold())
        return {"channels": [{"id": k, "title": v} for k, v in items],
                "client": bool(self._client), "google": self.google}

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps({"channels": self._channels, "client": self._client}, ensure_ascii=False),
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
        """Takeout'un abonelik dosyası. Sütun adları dile göre değiştiği için kimliğe bakılır."""
        found = {}
        for row in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
            ids = [cell.strip() for cell in row if is_channel_id(cell.strip())]
            if ids:
                found[ids[0]] = row[-1].strip() or ids[0]
        if not found:
            raise core.BeatError("Bu dosyada abonelik bulunamadı. Takeout'taki abonelikler CSV dosyasını seç.")
        self.add(found)
        return len(found)

    # Google

    def set_client(self, text: str) -> None:
        try:
            client = json.loads(text)["installed"]
            self._client = {"id": str(client["client_id"]), "secret": str(client.get("client_secret", ""))}
        except (ValueError, KeyError, TypeError) as exc:
            raise core.BeatError("Bu dosya uygun değil. Google'da istemci türünü \"Masaüstü uygulaması\" seçip "
                                 "indirdiğin JSON dosyasını ver.") from exc
        with self._lock:
            self._save()

    def connect(self, redirect: str) -> None:
        if not self._client:
            raise core.BeatError("Önce Google'dan indirdiğin JSON dosyasını seç.")
        verifier = secrets.token_urlsafe(64)
        self._pending = {"state": secrets.token_urlsafe(24), "verifier": verifier, "redirect": redirect}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.google = {"state": "waiting", "message": "Tarayıcında açılan Google sayfasında izin ver."}
        webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
            "client_id": self._client["id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "state": self._pending["state"], "code_challenge": challenge, "code_challenge_method": "S256"}))

    def finish(self, query: dict) -> bool:
        """Google'ın geri dönüşü. Beklenmeyen istekler yok sayılır."""
        pending = self._pending
        if not pending or not secrets.compare_digest(query.get("state", [""])[0].encode(), pending["state"].encode()):
            return False
        self._pending = None
        code = query.get("code", [""])[0]
        if not code:
            self.google = {"state": "error", "message": "İzin verilmedi."}
            return False
        try:
            token = json.loads(_get("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
                "client_id": self._client["id"], "client_secret": self._client["secret"], "code": code,
                "code_verifier": pending["verifier"], "grant_type": "authorization_code",
                "redirect_uri": pending["redirect"]}).encode()))["access_token"]
            found = self._subscriptions(token)
            self.add(found)
            self.google = {"state": "done", "message": f"{len(found)} kanal alındı."}
            return True
        except urllib.error.HTTPError as exc:
            self.google = {"state": "error", "message": _google_error(exc)}
        except (OSError, ValueError, KeyError) as exc:
            self.google = {"state": "error", "message": f"Google'a bağlanılamadı: {exc}"}
        return False

    @staticmethod
    def _subscriptions(token: str) -> dict[str, str]:
        found, page = {}, ""
        while True:
            query = {"part": "snippet", "mine": "true", "maxResults": 50} | ({"pageToken": page} if page else {})
            data = json.loads(_get("https://www.googleapis.com/youtube/v3/subscriptions?" + urllib.parse.urlencode(query),
                                   {"Authorization": f"Bearer {token}"}))
            for item in data.get("items", []):
                snippet = item["snippet"]
                found[snippet["resourceId"]["channelId"]] = snippet["title"]
            page = data.get("nextPageToken", "")
            if not page:
                return found

    # Yeni videolar

    def feed(self, fresh: bool = False) -> dict:
        with self._lock:
            channels = dict(self._channels)
        now = time.monotonic()
        wanted = [c for c in channels if fresh or c not in self._feeds or now - self._feeds[c][0] > FEED_KEEP]
        failed = 0
        with ThreadPoolExecutor(12) as pool:
            for channel, videos in zip(wanted, pool.map(_videos, wanted)):
                if videos is None:
                    failed += 1  # varsa eski liste gösterilmeye devam eder
                else:
                    self._feeds[channel] = (now, videos)
        videos = [{**v, "channel": channels[c], "channel_id": c}
                  for c in channels for v in self._feeds.get(c, (0, []))[1]]
        videos.sort(key=lambda v: v["published"] or 0, reverse=True)
        return {"videos": videos, "failed": failed}


def _google_error(exc: urllib.error.HTTPError) -> str:
    text = exc.read().decode("utf-8", "replace")
    if "accessNotConfigured" in text or "SERVICE_DISABLED" in text:
        return "Google projende \"YouTube Data API v3\" açık değil. Etkinleştirip tekrar dene."
    if "invalid_client" in text:
        return "Google istemci dosyası geçersiz. JSON dosyasını yeniden indirip seç."
    return f"Google hata verdi ({exc.code})."


def _videos(channel: str) -> list[dict] | None:
    try:
        return parse_feed(_get(f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{channel[2:]}"))
    except (OSError, ET.ParseError):
        pass  # YouTube'un RSS sunucusu sık sık kapanıyor; kanal sayfasını dene
    try:
        info = core._extract(f"https://www.youtube.com/channel/{channel}/videos", {
            "extract_flat": True, "playlist_items": "1:15", "quiet": True, "no_warnings": True,
            "extractor_args": {"youtubetab": {"approximate_date": [""]}},
            "logger": core._Silent(), "js_runtimes": core._js_runtimes()}, download=False, failure="")
        return [_video(e["id"], e.get("title"), e.get("timestamp"), e.get("view_count"), e.get("duration"),
                       e.get("description") or "")
                for e in info.get("entries") or [] if e and core.is_video_id(e.get("id"))]
    except core.BeatError:
        return None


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
    title = title or "Adsız video"
    return {"id": video, "title": title, "published": published, "views": views, "duration": duration,
            "beat": bool(_BEAT.search(title) or core.bpm_from_text(description))}
