"""İndirmeden dinleme: YouTube'un ses akışını parça parça tarayıcıya aktarır."""
from __future__ import annotations

import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import certifi

import beat_core as core

CHUNK = 1024 * 1024  # küçük parçalar: ileri sarma hızlı olur, YouTube akışı yavaşlatmaz
KEEP = 3600
TLS = ssl.create_default_context(cafile=certifi.where())


@dataclass
class Audio:
    url: str
    headers: dict
    kind: str
    until: float


class Streams:
    def __init__(self):
        self._cache: dict[str, Audio] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._lock = threading.Lock()

    def _audio(self, video: str, stale: Audio | None = None) -> Audio:
        with self._lock:
            lock = self._locks.setdefault(video, threading.Lock())
        with lock:  # aynı beat için aynı anda tek çözümleme
            found = self._cache.get(video)
            if not found or found is stale or found.until < time.monotonic():
                url, headers, kind = resolve(video)
                found = self._cache[video] = Audio(url, headers, kind, time.monotonic() + KEEP)
            return found

    def read(self, video: str, range_header: str | None):
        """(gövde, Content-Range, tür) döner."""
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_header or "bytes=0-")
        if not match:
            raise core.BeatError("Geçersiz istek.")
        start = int(match[1])
        end = min(int(match[2] or start + CHUNK - 1), start + CHUNK - 1)
        audio = self._audio(video)
        for attempt in (1, 2):
            request = urllib.request.Request(audio.url, headers={**audio.headers, "Range": f"bytes={start}-{end}"})
            try:
                with urllib.request.urlopen(request, timeout=20, context=TLS) as reply:
                    return reply.read(), reply.headers["Content-Range"], audio.kind
            except urllib.error.HTTPError as exc:
                if attempt == 2 or exc.code not in (403, 404, 410):
                    raise core.BeatError(f"Ses alınamadı ({exc.code}).") from exc
                audio = self._audio(video, stale=audio)  # adresin süresi dolmuş
            except OSError as exc:
                raise core.BeatError("Ses alınamadı. İnternet bağlantını kontrol et.") from exc


def resolve(video: str) -> tuple[str, dict, str]:
    options = {
        "format": "bestaudio[ext=m4a][protocol=https]/bestaudio[protocol=https]/best[protocol=https]",
        "noplaylist": True, "quiet": True, "no_warnings": True,
        "logger": core._Silent(), "js_runtimes": core._js_runtimes(),
    }
    info = core._extract(f"https://www.youtube.com/watch?v={video}", options, download=False, failure="Dinlenemiyor")
    kind = "audio/webm" if info.get("ext") == "webm" else "audio/mp4"
    return info["url"], info.get("http_headers") or {}, kind
