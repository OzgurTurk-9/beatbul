"""Local server between the interface and the download code. Reachable from this computer only."""
from __future__ import annotations

import itertools
import json
import os
import re
import secrets
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import clipboard
import core
from channels import SORTS, Channels, is_channel_id
from sections import Sections
from similar import Similar, Styles
from sounds import TONES, Sounds
from store import Store
from tags import GENRES, MOODS, Corrections, tag

FOLDER = Path.home() / "Music" / "Beats"
OLD_FOLDER = FOLDER.with_name("Beatler")  # default before 1.0.0; stays in use where it exists
SETTINGS = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config") / "Beatbul" / "settings.json"
UI = Path(__file__).with_name("ui")
STATIC = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"), "/logo.svg": ("logo.svg", "image/svg+xml")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "img-src 'self' https://i.ytimg.com; frame-src https://www.youtube.com; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Settings:
    def __init__(self, file: Path):
        self._file = file
        self.folder, self.detect = OLD_FOLDER if OLD_FOLDER.is_dir() else FOLDER, True
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            if isinstance(data.get("folder"), str) and data["folder"]:
                self.folder = Path(data["folder"])
            self.detect = data.get("detect") is not False
        except (OSError, ValueError, AttributeError):
            pass  # first start or a damaged file: keep the defaults

    def data(self) -> dict:
        return {"folder": str(self.folder), "detect": self.detect}

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data(), ensure_ascii=False), encoding="utf-8")
        temp.replace(self._file)


class History:
    """Everything downloaded so far. The app and the plugin append to the same file; deleted files are not listed."""

    LIMIT = 500

    def __init__(self, file: Path):
        self._file = file
        self._stamp = None
        self._entries: dict[str, dict] = {}

    def add(self, entry: dict) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        with self._file.open("a", encoding="utf-8") as out:
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _load(self) -> dict[str, dict]:
        try:
            stat = self._file.stat()
            if (stat.st_mtime_ns, stat.st_size) != self._stamp:
                entries = {}
                for line in self._file.read_text(encoding="utf-8").splitlines():
                    try:
                        entry = json.loads(line)
                        entry = {k: str(entry[k]) for k in ("video", "title", "format", "path", "info")}
                        entry["info"] = entry["info"].replace("(tahmini", "(estimated").replace("ton yedek yöntemle", "key by fallback")
                        entries[entry["path"]] = entry  # entries from before 1.0.0 are in Turkish
                    except (ValueError, KeyError, TypeError):
                        pass  # incomplete line
                self._entries, self._stamp = entries, (stat.st_mtime_ns, stat.st_size)
        except OSError:
            pass  # nothing downloaded yet
        return self._entries

    def list(self, folder: Path) -> list[dict]:
        """Newest first. Beats in the folder that have no entry are listed by file name."""
        entries = dict(self._load())
        try:
            with os.scandir(folder) as files:
                for f in files:
                    ext = os.path.splitext(f.name)[1].lower().lstrip(".")
                    if ext in core.FORMATS and f.is_file():
                        path = str(folder / f.name)
                        entries.setdefault(path, {"video": "", "title": Path(f.name).stem, "format": ext, "path": path, "info": ""})
        except OSError:
            pass
        found = []
        for path, entry in entries.items():
            try:
                found.append((os.stat(path).st_mtime, entry))
            except OSError:
                continue
        found.sort(key=lambda pair: pair[0], reverse=True)
        return [{**e, "id": e["path"], "state": "done", "progress": 1.0, "error": ""} for _, e in found[:self.LIMIT]]


class Jobs:
    """Download queue: at most two at a time."""

    def __init__(self, settings: Settings, history: History, store: Store | None = None):
        self.settings = settings
        self.history = history
        self.store = store
        self._jobs: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(2)

    def add(self, video: str, title: str, fmt: str) -> dict:
        with self._lock:
            for job in self._jobs.values():
                if (job["video"], job["format"]) == (video, fmt) and job["state"] in ("queued", "running"):
                    return dict(job)
            for old in [j["id"] for j in self._jobs.values() if (j["video"], j["format"]) == (video, fmt)]:
                del self._jobs[old]  # earlier failed attempt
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
                                 self.settings.detect, self.store)
            done = {"path": str(beat.files[0]), "info": describe(beat.analysis)}
            try:
                self.history.add({**{k: job[k] for k in ("video", "title", "format")}, **done})
            except OSError:
                pass  # the file is there even if this was not recorded
            self._set(job, state="done", progress=1.0, **done)
        except Exception as exc:  # the user should see unexpected errors too
            self._set(job, state="failed", error=str(exc) or type(exc).__name__)

    def list(self) -> list[dict]:
        with self._lock:
            jobs = [dict(job) for job in reversed(self._jobs.values())]
        old = self.history.list(self.settings.folder)
        # Finished ones come from the history, so a deleted file also leaves the list.
        return [job for job in jobs if job["state"] != "done"] + old

    def path(self, job_id) -> Path | None:
        return next((Path(job["path"]) for job in self.list() if job["id"] == job_id and job["path"]), None)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def describe(analysis) -> str:
    text = " · ".join(filter(None, [analysis.bpm and f"{analysis.bpm:g} BPM", analysis.key]))
    if not text or not analysis.estimated:
        return text
    return f"{text} (estimated, key by fallback)" if analysis.backup_key else f"{text} (estimated)"


def open_folder(folder: Path, file: Path | None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        return
    if file and file.exists():
        subprocess.Popen(f'explorer /select,"{file}"')  # a file name cannot contain quotes
    else:
        os.startfile(folder)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, settings_file: Path = SETTINGS):
        super().__init__(("127.0.0.1", 0), Handler)
        self.settings = Settings(settings_file)
        self.sounds = Sounds(settings_file.with_name("audio-cache"))
        self.jobs = Jobs(self.settings, History(settings_file.with_name("downloads.jsonl")), self.sounds.store)
        self.sections = Sections(settings_file.with_name("sections.json"))
        self.channels = Channels(settings_file.with_name("channels.json"))
        self.similar = Similar(Styles(settings_file.with_name("styles.json"), settings_file.with_name("models")),
                               Corrections(settings_file.with_name("corrections.json")))
        self.pick_folder = None  # set by main.py or headless.py
        self.token = secrets.token_urlsafe(24)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}/"
        self.last_seen = time.monotonic()

    def handle_error(self, request, client_address):
        pass  # requests cut off by a closing window are not errors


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
        # The YouTube player refuses pages that send no referrer.
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _allowed(self, api: bool) -> bool:
        # Keeps other websites from using this server.
        if self.headers.get("Host") != self.server.host:
            return False
        return not api or secrets.compare_digest(
            self.headers.get("X-Token", "").encode(), self.server.token.encode())

    def do_GET(self):
        url = urlparse(self.path)
        api = url.path.startswith("/api/")
        if not self._allowed(api):
            return self._json({"error": "Access denied."}, 403)
        self.server.last_seen = time.monotonic()
        query = parse_qs(url.query)
        if url.path in STATIC:
            name, kind = STATIC[url.path]
            body = (UI / name).read_text(encoding="utf-8").replace("{{TOKEN}}", self.server.token)
            return self._send(200, body.encode(), kind)
        if url.path == "/api/jobs":
            return self._json(self.server.jobs.list())
        if url.path == "/api/settings":
            return self._json(self.server.settings.data())
        if url.path == "/api/clipboard":
            try:
                return self._json({"text": clipboard.read()})
            except OSError as exc:
                return self._json({"error": str(exc)}, 502)
        if url.path == "/api/tags":
            return self._json({kind: [[n, tag(n)] for n in names] for kind, names in (("genres", GENRES), ("moods", MOODS))})
        if url.path == "/api/channels":
            return self._json(self.server.channels.data())
        if url.path == "/api/reading":
            return self._json(self.server.channels.reading())
        if url.path == "/api/feed":
            only = query.get("channel", [""])[0]
            sort = query.get("sort", ["newest"])[0]
            start = query.get("start", ["0"])[0]
            if sort not in SORTS or not start.isdecimal():
                return self._json({"error": "Invalid request."}, 400)
            return self._json(self.server.channels.feed(sort, only if is_channel_id(only) else None, "beats" in query, int(start)))
        if url.path == "/api/sections":
            video = query.get("id", [""])[0]
            if not core.is_video_id(video):
                return self._json({"error": "Invalid request."}, 400)
            try:
                return self._json(self.server.sections.get(video))
            except Exception as exc:  # the user should see unexpected errors too
                return self._json({"error": str(exc) or type(exc).__name__}, 502)
        if url.path == "/api/audio":
            name = query.get("file", [""])[0]
            file = self.server.sounds.folder / name
            if not re.fullmatch(r"loop-[0-9a-f]{24}\.wav", name) or not file.exists():
                return self._json({"error": "Not found."}, 404)
            return self._send(200, file.read_bytes(), "audio/wav")
        if url.path == "/api/search":
            text, page = query.get("q", [""])[0], query.get("page", ["0"])[0]
            if not text.strip() or not page.isdecimal():
                return self._json({"error": "Type something to search for."}, 400)
            sort, period = query.get("sort", ["relevance"])[0], query.get("period", [""])[0]
            if sort not in core.SORTS or period not in core.PERIODS:
                return self._json({"error": "Invalid request."}, 400)
            try:
                return self._json(core.search(text[:200], min(int(page), 20), sort, period))
            except core.BeatError as exc:
                return self._json({"error": str(exc)}, 502)
        self._json({"error": "Not found."}, 404)

    def _change_settings(self, data: dict) -> None:
        settings = self.server.settings
        try:
            if data.get("pick"):
                if not self.server.pick_folder:
                    return self._json({"error": "Folders can only be chosen in the app window."}, 400)
                chosen = self.server.pick_folder(settings.folder)
                if chosen:
                    settings.folder = Path(chosen)
            if isinstance(data.get("detect"), bool):
                settings.detect = data["detect"]
            settings.save()
        except Exception as exc:
            return self._json({"error": f"Could not save the setting: {exc}"}, 500)
        self._json(settings.data())

    def _change_channels(self, data: dict) -> None:
        channels = self.server.channels
        try:
            if isinstance(data.get("csv"), str):
                channels.import_csv(data["csv"])
            elif is_channel_id(data.get("follow")):
                channels.add({data["follow"]: str(data.get("title") or data["follow"])[:200]}, by_hand=True)
            elif is_channel_id(data.get("unfollow")):
                channels.remove(data["unfollow"])
            elif data.get("login"):
                channels.log_in()
            elif data.get("logout"):
                channels.log_out()
            else:
                return self._json({"error": "Invalid request."}, 400)
        except core.BeatError as exc:
            return self._json({"error": str(exc)}, 400)
        except OSError as exc:
            return self._json({"error": f"Could not save: {exc}"}, 500)
        self._json(channels.data())

    def _ask_sound(self, kind: str, data: dict) -> None:
        """tone: a transposed file. loop: a gapless loop."""
        def number(name, low, high):
            value = data.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(name)
            return value
        try:
            if kind == "loop":
                if not core.is_video_id(data.get("id")):
                    raise ValueError("id")
                key = (data["id"], float(number("start", 0, 36000)), float(number("end", 0, 36000)))
            else:
                path = Path(str(data.get("path", "")))
                if not path.is_absolute() or path.suffix.lower().lstrip(".") not in core.FORMATS:
                    raise ValueError("path")
                key = (str(path), int(number("semitones", -TONES, TONES)))
        except ValueError:
            return self._json({"error": "Invalid request."}, 400)
        try:
            self._json(self.server.sounds.ask(kind, *key))
        except Exception as exc:  # the user should see unexpected errors too
            self._json({"error": str(exc) or type(exc).__name__}, 502)

    def do_POST(self):
        if not self._allowed(True):
            return self._json({"error": "Access denied."}, 403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(min(length, 2_000_000)) or b"{}")
            assert isinstance(data, dict)
        except (ValueError, AssertionError):
            return self._json({"error": "Invalid request."}, 400)
        if self.path == "/api/download":
            if not core.is_video_id(data.get("id")) or data.get("format") not in core.FORMATS:
                return self._json({"error": "Invalid request."}, 400)
            return self._json(self.server.jobs.add(data["id"], str(data.get("title", ""))[:300], data["format"]))
        if self.path == "/api/similar":
            text = data.get("q")
            if not isinstance(text, str) or not text.strip():
                return self._json({"error": "Type an artist or paste a link."}, 400)
            return self._json(self.server.similar.ask(text[:300]))
        if self.path == "/api/tags":
            genres, moods = data.get("genres"), data.get("moods")
            if (not core.is_video_id(data.get("id")) or not isinstance(genres, list) or not isinstance(moods, list)
                    or not {*map(str, genres)} <= {*GENRES} or not {*map(str, moods)} <= {*MOODS}):
                return self._json({"error": "Invalid request."}, 400)
            try:
                return self._json(self.server.similar.correct(data["id"], genres, moods))
            except Exception as exc:  # the user should see unexpected errors too
                return self._json({"error": str(exc) or type(exc).__name__}, 502)
        if self.path in ("/api/tone", "/api/loop"):
            return self._ask_sound(self.path.rpartition("/")[2], data)
        if self.path == "/api/open":
            open_folder(self.server.settings.folder, self.server.jobs.path(data.get("job")))
            return self._json({})
        if self.path == "/api/settings":
            return self._change_settings(data)
        if self.path == "/api/channels":
            return self._change_channels(data)
        self._json({"error": "Not found."}, 404)
