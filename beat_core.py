"""İndirme çekirdeği: YouTube linkinden FL Studio'ya hazır MP3 / WAV üretir.

Arayüz (2. adım) da bu modülü kullanacak; burada ekrana yazdırma yoktur.
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import parse_qs, urlencode, urlparse

import imageio_ffmpeg
import yt_dlp

from analiz import Analysis, analyze, bpm_from_text, key_from_text
from depo import Store
from wavtempo import write_tempo

FORMATS = {
    "mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"],
    "wav": ["-c:a", "pcm_s24le"],
}
SAMPLE_RATE = "44100"
PAGE_SIZE = 24
SORTS = ("relevance", "newest", "views")
# YouTube'un tarih süzgeci: kodu ve gün olarak sınırı. Süzgeç eski videoları da kaçırdığı için sınır ayrıca uygulanır.
PERIODS = {"": (0, None), "day": (2, 1.1), "week": (3, 7.9), "month": (4, 31.9), "year": (5, 366)}
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{n}{i}" for n in ("COM", "LPT") for i in range(1, 10))}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BeatError(Exception):
    """Kullanıcıya olduğu gibi gösterilebilecek hata."""


@dataclass
class Beat:
    title: str
    channel: str
    duration: float | None
    files: list[Path]
    analysis: Analysis


def is_youtube_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and (
        host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")
    )


def video_id(url: str) -> str | None:
    """YouTube linkindeki video kimliği; tek bir videoya ait değilse None."""
    if not is_youtube_url(url):
        return None
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if (parsed.hostname or "").lower() == "youtu.be":
        found = parts[0] if parts else ""
    elif parts and parts[0] in ("shorts", "embed", "live") and len(parts) > 1:
        found = parts[1]
    else:
        found = parse_qs(parsed.query).get("v", [""])[0]
    return found if is_video_id(found) else None


def is_video_id(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", value) is not None


REMEMBER = 600  # saniye; bu süre içinde aynı arama YouTube'a yeniden sorulmaz
_kept: dict[tuple, tuple[float, list]] = {}


def _remember(key: tuple, find: Callable[[], list[dict]]) -> list[dict]:
    kept = _kept.get(key)
    if kept and time.monotonic() - kept[0] < REMEMBER:
        return kept[1]
    videos = find()
    if videos:
        if len(_kept) >= 100:
            _kept.clear()
        _kept[key] = (time.monotonic(), videos)
    return videos


def search(query: str, page: int = 0, sort: str = "relevance", period: str = "") -> list[dict]:
    """YouTube araması. Aramaya link yapıştırılırsa yalnızca o video döner. Son aramalar kısa süre saklanır."""
    query = query.strip()
    if sort == "newest" and "://" not in query:  # sayfalar aynı listeden kesilir
        first = page * PAGE_SIZE
        return _remember((query, sort, period), lambda: _newest(query, period))[first:first + PAGE_SIZE]
    return _remember((query, page, sort, period), lambda: _search(query, page, sort, period))


def _search(query: str, page: int, sort: str, period: str) -> list[dict]:
    if "://" in query:
        found = video_id(query)
        if not found:
            raise BeatError("Bu link tek bir YouTube videosuna ait değil.")
        return [] if page else _videos(f"https://www.youtube.com/watch?v={found}", 1, 1)
    first = page * PAGE_SIZE + 1
    videos = _recent(_videos(_results(query, sort, period), first, first + PAGE_SIZE - 1), period)
    # YouTube'un "popüler" sırası izlenmeye yakın ama tam aynı değil.
    return sorted(videos, key=lambda v: v["views"] or 0, reverse=True) if sort == "views" else videos


def _results(query: str, sort: str, period: str) -> str:
    """Arama sayfasının adresi. sp: YouTube'un sıralama ve süzgeç kodu; yalnızca videolar, düzeltmesiz arama."""
    date = PERIODS[period][0]
    wanted = bytes([8, date] if date else []) + bytes([16, 1])
    code = bytes([8, 3] if sort == "views" else []) + bytes([18, len(wanted)]) + wanted + bytes([0xF0, 1, 1])
    return "https://www.youtube.com/results?" + urlencode({"search_query": query, "sp": base64.b64encode(code).decode()})


def _recent(videos: list[dict], period: str) -> list[dict]:
    days = PERIODS[period][1]
    if not days:
        return videos
    return [v for v in videos if v["published"] and time.time() - v["published"] < days * 86400]


def _newest(query: str, period: str) -> list[dict]:
    """YouTube 2026 başında aramada tarihe göre sıralamayı kaldırdı: son dönemin sonuçlarını toplayıp kendimiz sıralarız."""
    spans = {"": ("day", "week", "month"), "day": ("day",), "week": ("day", "week"), "month": ("day", "week", "month"),
             "year": ("day", "week", "month", "year")}[period]
    with ThreadPoolExecutor(len(spans)) as pool:
        found = list(pool.map(lambda span: _recent(_videos(_results(query, "relevance", span), 1, 60), span), spans))
    videos = list({v["id"]: v for part in found for v in part}.values())
    if not videos and not period:  # az aranan konu: son ayda video yok
        videos = [v for v in _videos(_results(query, "relevance", ""), 1, 60) if v["published"]]
    videos.sort(key=lambda v: v["published"], reverse=True)
    return videos


def _videos(target: str, first: int, last: int) -> list[dict]:
    options = {
        "extract_flat": True, "skip_download": True, "noplaylist": True, "playlist_items": f"{first}:{last}",
        "extractor_args": {"youtubetab": {"approximate_date": [""]}},
        "quiet": True, "no_warnings": True, "logger": _Silent(), "js_runtimes": _js_runtimes(),
    }
    info = _extract(target, options, download=False, failure="Arama yapılamadı") or {}
    entries = info["entries"] if "entries" in info else [info]
    return [
        {
            "id": e["id"],
            "title": e.get("title") or "Adsız video",
            "channel": e.get("channel") or e.get("uploader") or "",
            "channel_id": e.get("channel_id") or "",
            "duration": e.get("duration"),
            "views": e.get("view_count"),
            "published": e.get("timestamp"),
        }
        for e in entries
        if e and is_video_id(e.get("id")) and e.get("live_status") not in ("is_live", "is_upcoming")
    ]


def _extract(url: str, options: dict, download: bool, failure: str):
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=download)
    except yt_dlp.utils.DownloadError as exc:
        message = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).removeprefix("ERROR: ")
        raise BeatError(f"{failure}: {message}") from exc


def safe_name(title: str) -> str:
    """Windows'ta geçerli, okunabilir bir dosya adı."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    name = re.sub(r"\s+", " ", name).strip()[:120].strip(" .")
    if not name:
        return "beat"
    if name.split(".")[0].strip().upper() in _RESERVED:
        name = "_" + name
    return name


def file_name(title: str, analysis: Analysis) -> str:
    """Başlıkta zaten yazan BPM veya tonu tekrarlamaz."""
    parts = [safe_name(title)]
    if analysis.bpm and not bpm_from_text(title):
        parts.append(f"{analysis.bpm:g} BPM")
    if analysis.key and not key_from_text(title):
        parts.append(analysis.key)
    return " - ".join(parts)


def _free_path(folder: Path, name: str, ext: str) -> Path:
    path, n = folder / f"{name}.{ext}", 2
    while path.exists():
        path, n = folder / f"{name} ({n}).{ext}", n + 1
    return path


def _convert(source: Path, target: Path, fmt: str, title: str, channel: str, bpm: float | None) -> None:
    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-i", str(source),
         "-map", "0:a:0", "-map_metadata", "-1", "-ar", SAMPLE_RATE, "-ac", "2", *FORMATS[fmt],
         "-metadata", f"title={title}", "-metadata", f"artist={channel}",
         *(["-metadata", f"TBPM={round(bpm)}"] if bpm and fmt == "mp3" else []), str(target)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    if result.returncode:
        raise BeatError(f"{fmt.upper()} dosyasına çevrilemedi: {result.stderr.strip()[-300:]}")
    if bpm and fmt == "wav":
        write_tempo(target, bpm)


def _js_runtimes() -> dict:
    try:
        import deno
        return {"deno": {"path": deno.find_deno_bin()}}
    except (ImportError, FileNotFoundError):
        return {"deno": {}}


def download(url: str, formats: Iterable[str], folder: Path,
             progress: Callable[[float], None] | None = None, detect: bool = True, store: Store | None = None) -> Beat:
    """Tek videonun sesini indirir. progress, 0 ile 1 arasında değer alır.

    detect açıksa BPM ve ton dosya adına, tempo ayrıca dosyanın içine yazılır.
    store verilirse daha önce inen ses oradan alınır.
    """
    formats = list(dict.fromkeys(formats))
    if not formats or any(f not in FORMATS for f in formats):
        raise BeatError("Format mp3 veya wav olmalı.")
    url = url.strip()
    if not is_youtube_url(url):
        raise BeatError("Bu bir YouTube linkine benzemiyor.")
    return _download(url, formats, Path(folder), progress, detect, store)


def _download(url, formats, folder, progress, detect=False, store=None) -> Beat:
    def fetch(tmp: Path):
        return _fetch(url, tmp, "!is_live & live_status!=?is_upcoming", progress)

    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="beat-", ignore_cleanup_errors=True) as tmp:
        video = video_id(url)
        info, source = store.bring(video, Path(tmp), fetch) if store and video else fetch(Path(tmp))
        title = info.get("title") or "beat"
        channel = info.get("channel") or info.get("uploader") or ""
        analysis = analyze(source, title, info.get("description") or "") if detect else Analysis()
        name = file_name(title, analysis)
        files = []
        for fmt in formats:
            converted = Path(tmp) / f"out.{fmt}"
            _convert(source, converted, fmt, title, channel, analysis.bpm)
            target = _free_path(folder, name, fmt)
            shutil.move(converted, target)
            files.append(target)
        return Beat(title, channel, info.get("duration"), files, analysis)


def _fetch(url: str, folder: Path, wanted: str, progress: Callable[[float], None] | None = None) -> tuple[dict, Path]:
    """Videonun bilgileri ve olduğu gibi sesi."""
    def hook(d):
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if progress and d["status"] == "downloading" and total:
            progress(min(d.get("downloaded_bytes", 0) / total, 1.0))

    options = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(folder, "source.%(ext)s"),
        "noplaylist": True,
        "playlist_items": "1",
        "match_filter": yt_dlp.utils.match_filter_func(wanted),
        "progress_hooks": [hook],
        "quiet": True, "no_warnings": True, "noprogress": True,
        "logger": _Silent(),
        "js_runtimes": _js_runtimes(),
    }
    info = _extract(url, options, download=True, failure="İndirilemedi")
    source = next((p for p in folder.glob("source.*") if p.suffix != ".part"), None)
    if not info or not source:
        raise BeatError("Bu linkte indirilebilir ses yok (canlı yayın veya liste olabilir).")
    return info, source


def fetch_audio(video: str, folder: Path, limit: int) -> tuple[dict, Path]:
    """Döngü için videonun sesi; limit saniyeden uzunsa inmez."""
    return _fetch(f"https://www.youtube.com/watch?v={video}", folder,
                  f"!is_live & live_status!=?is_upcoming & duration<=?{limit}")


def fetch_for_sections(video: str, folder: Path, limit: int) -> tuple[dict, Path | None]:
    """Videonun bilgileri ve bölüm aramaya yetecek küçük boy sesi. Videoda bölüm işaretleri varsa ses inmez."""
    def skip(info, *, incomplete=False):
        if info.get("live_status") in ("is_live", "is_upcoming"):
            return "canlı"
        if len(info.get("chapters") or []) > 1:
            return "bölümler hazır"
        return "uzun" if (info.get("duration") or 0) > limit else None

    options = {
        "format": "bestaudio[abr<=80]/worstaudio/worst", "outtmpl": os.path.join(folder, "source.%(ext)s"),
        "noplaylist": True, "match_filter": skip, "quiet": True, "no_warnings": True, "noprogress": True,
        "logger": _Silent(), "js_runtimes": _js_runtimes(),
    }
    info = _extract(f"https://www.youtube.com/watch?v={video}", options, download=True, failure="Bölümler bulunamadı") or {}
    return info, next((p for p in folder.glob("source.*") if p.suffix != ".part"), None)


class _Silent:
    def debug(self, msg): pass
    info = warning = error = debug
