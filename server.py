"""Arayüz ile indirme çekirdeği arasındaki yerel sunucu. Yalnızca bu bilgisayardan erişilir."""
from __future__ import annotations

import itertools
import json
import os
import secrets
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import beat_core as core
from dinle import Streams
from kanallar import Channels, is_channel_id

FOLDER = Path.home() / "Music" / "Beatler"
SETTINGS = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config") / "BeatIndirici" / "ayarlar.json"
UI = Path(__file__).with_name("ui")
STATIC = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "img-src https://i.ytimg.com; media-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Settings:
    def __init__(self, file: Path):
        self._file = file
        self.folder, self.detect = FOLDER, True
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            if isinstance(data.get("folder"), str) and data["folder"]:
                self.folder = Path(data["folder"])
            self.detect = data.get("detect") is not False
        except (OSError, ValueError, AttributeError):
            pass  # ilk açılış veya bozuk dosya: varsayılanlar

    def data(self) -> dict:
        return {"folder": str(self.folder), "detect": self.detect}

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data(), ensure_ascii=False), encoding="utf-8")
        temp.replace(self._file)


class Jobs:
    """İndirme kuyruğu: aynı anda en fazla iki indirme."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._jobs: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(2)

    def add(self, video: str, title: str, fmt: str) -> dict:
        with self._lock:
            for job in self._jobs.values():
                if (job["video"], job["format"]) == (video, fmt) and job["state"] in ("queued", "running"):
                    return dict(job)
            job = {"id": next(self._ids), "video": video, "title": title, "format": fmt,
                   "state": "queued", "progress": 0.0, "error": "", "path": "", "info": ""}
            self._jobs[job["id"]] = job
            snapshot = dict(job)
        self._pool.submit(self._run, job)
        return snapshot

    def _set(self, job: dict, **changes) -> None:
        with self._lock:
            job.update(changes)

    def _run(self, job: dict) -> None:
        self._set(job, state="running")
        try:
            beat = core.download(f"https://www.youtube.com/watch?v={job['video']}", [job["format"]],
                                 self.settings.folder, lambda ratio: self._set(job, progress=ratio),
                                 self.settings.detect)
            self._set(job, state="done", progress=1.0, path=str(beat.files[0]),
                      info=describe(beat.analysis))
        except Exception as exc:  # beklenmeyen hata da kullanıcıya görünmeli
            self._set(job, state="failed", error=str(exc) or type(exc).__name__)

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(job) for job in reversed(self._jobs.values())]

    def path(self, job_id) -> Path | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return Path(job["path"]) if job and job["path"] else None

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def describe(analysis) -> str:
    text = " · ".join(filter(None, [analysis.bpm and f"{analysis.bpm:g} BPM", analysis.key]))
    if not text or not analysis.estimated:
        return text
    return f"{text} (tahmini, ton yedek yöntemle)" if analysis.backup_key else f"{text} (tahmini)"


def open_folder(folder: Path, file: Path | None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        return
    if file and file.exists():
        subprocess.Popen(f'explorer /select,"{file}"')  # dosya adında tırnak olamaz
    else:
        os.startfile(folder)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, settings_file: Path = SETTINGS):
        super().__init__(("127.0.0.1", 0), Handler)
        self.settings = Settings(settings_file)
        self.jobs = Jobs(self.settings)
        self.streams = Streams()
        self.channels = Channels(settings_file.with_name("kanallar.json"))
        self.pick_folder = None  # pencere açılınca uygulama.py atar
        self.token = secrets.token_urlsafe(24)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}/"
        self.last_seen = time.monotonic()

    def handle_error(self, request, client_address):
        pass  # ileri sarınca oynatıcı bağlantıyı yarıda keser; bu bir hata değil


class Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, *args):
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _allowed(self, api: bool) -> bool:
        # Başka bir web sitesinin bu sunucuyu kullanmasını engeller.
        if self.headers.get("Host") != self.server.host:
            return False
        return not api or secrets.compare_digest(
            self.headers.get("X-Token", "").encode(), self.server.token.encode())

    def _stream(self, query: dict) -> None:
        # <audio> başlık gönderemediği için anahtar adreste gelir.
        if not secrets.compare_digest(query.get("t", [""])[0].encode(), self.server.token.encode()):
            return self._json({"error": "Erişim yok."}, 403)
        video = query.get("id", [""])[0]
        if not core.is_video_id(video):
            return self._json({"error": "Geçersiz istek."}, 400)
        try:
            body, content_range, kind = self.server.streams.read(video, self.headers.get("Range"))
        except core.BeatError as exc:
            return self._json({"error": str(exc)}, 502)
        self.send_response(206)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Range", content_range)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _google_return(self, query: dict) -> None:
        done = self.server.channels.finish(query)
        text = ("Kanalların alındı. Bu sekmeyi kapatıp Beat İndirici'ye dönebilirsin." if done
                else "Bağlantı tamamlanamadı. Ayrıntı Beat İndirici penceresinde.")
        self._send(200, f'<!DOCTYPE html><html lang="tr"><meta charset="utf-8"><title>Beat İndirici</title><p>{text}'.encode(),
                   "text/html")

    def do_GET(self):
        url = urlparse(self.path)
        api = url.path.startswith("/api/")
        if not self._allowed(api):
            return self._json({"error": "Erişim yok."}, 403)
        self.server.last_seen = time.monotonic()
        query = parse_qs(url.query)
        if url.path == "/stream":
            return self._stream(query)
        if url.path == "/" and "state" in query:
            return self._google_return(query)
        if url.path in STATIC:
            name, kind = STATIC[url.path]
            body = (UI / name).read_text(encoding="utf-8").replace("{{TOKEN}}", self.server.token)
            return self._send(200, body.encode(), kind)
        if url.path == "/api/jobs":
            return self._json(self.server.jobs.list())
        if url.path == "/api/settings":
            return self._json(self.server.settings.data())
        if url.path == "/api/channels":
            return self._json(self.server.channels.data())
        if url.path == "/api/feed":
            return self._json(self.server.channels.feed("fresh" in query))
        if url.path == "/api/search":
            text, page = query.get("q", [""])[0], query.get("page", ["0"])[0]
            if not text.strip() or not page.isdecimal():
                return self._json({"error": "Aranacak bir şey yaz."}, 400)
            try:
                return self._json(core.search(text[:200], min(int(page), 20)))
            except core.BeatError as exc:
                return self._json({"error": str(exc)}, 502)
        self._json({"error": "Bulunamadı."}, 404)

    def _change_settings(self, data: dict) -> None:
        settings = self.server.settings
        try:
            if data.get("pick"):
                if not self.server.pick_folder:
                    return self._json({"error": "Klasör seçimi yalnızca uygulama penceresinde çalışır."}, 400)
                chosen = self.server.pick_folder(settings.folder)
                if chosen:
                    settings.folder = Path(chosen)
            if isinstance(data.get("detect"), bool):
                settings.detect = data["detect"]
            settings.save()
        except Exception as exc:
            return self._json({"error": f"Ayar kaydedilemedi: {exc}"}, 500)
        self._json(settings.data())

    def _change_channels(self, data: dict) -> None:
        channels = self.server.channels
        try:
            if isinstance(data.get("csv"), str):
                channels.import_csv(data["csv"])
            elif is_channel_id(data.get("follow")):
                channels.add({data["follow"]: str(data.get("title") or data["follow"])[:200]})
            elif is_channel_id(data.get("unfollow")):
                channels.remove(data["unfollow"])
            elif data.get("connect"):
                if isinstance(data.get("client"), str):
                    channels.set_client(data["client"])
                channels.connect(self.server.url)
            else:
                return self._json({"error": "Geçersiz istek."}, 400)
        except core.BeatError as exc:
            return self._json({"error": str(exc)}, 400)
        except OSError as exc:
            return self._json({"error": f"Kaydedilemedi: {exc}"}, 500)
        self._json(channels.data())

    def do_POST(self):
        if not self._allowed(True):
            return self._json({"error": "Erişim yok."}, 403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(min(length, 2_000_000)) or b"{}")
            assert isinstance(data, dict)
        except (ValueError, AssertionError):
            return self._json({"error": "Geçersiz istek."}, 400)
        if self.path == "/api/download":
            if not core.is_video_id(data.get("id")) or data.get("format") not in core.FORMATS:
                return self._json({"error": "Geçersiz istek."}, 400)
            return self._json(self.server.jobs.add(data["id"], str(data.get("title", ""))[:300], data["format"]))
        if self.path == "/api/open":
            open_folder(self.server.settings.folder, self.server.jobs.path(data.get("job")))
            return self._json({})
        if self.path == "/api/settings":
            return self._change_settings(data)
        if self.path == "/api/channels":
            return self._change_channels(data)
        self._json({"error": "Bulunamadı."}, 404)
