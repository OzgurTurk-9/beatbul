"""Transposes downloaded beats and cuts gapless loops from YouTube beats.

Long work runs in the background; the caller asks again until it is ready.
"""
from __future__ import annotations

import hashlib
import io
import re
import subprocess
import tempfile
import threading
import wave
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg
import numpy as np

import analysis
import core
import sections
from store import Store
from wav_tempo import write_tempo

TONES = 12
LOOP_RATE = 44100
LOOP_BARS = (4, 8, 16)
FADE = 0.006
TONE_FOLDER = "Transposed"
_WRITTEN_KEY = re.compile(r" - ([A-G]#?(?:maj|m))(?= |$)")


class Sounds:
    def __init__(self, folder: Path):
        self.folder = folder
        self.store = Store(folder)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(2)
        self._tasks: dict[tuple, Future] = {}
        self._grids: dict[tuple, tuple[float, float]] = {}

    def ask(self, *key) -> dict:
        """key: name and values of the job. {"state": "working"} until it is done; an error is raised once, then forgotten."""
        with self._lock:
            task = self._tasks.get(key)
            if task is None:
                task = self._tasks[key] = self._pool.submit(getattr(self, "_" + key[0]), *key[1:])
            if not task.done():
                return {"state": "working"}
            if task.exception() or not Path(task.result()["file"]).exists():
                del self._tasks[key]
                if task.exception():
                    raise task.exception()
                return {"state": "working"}
            return {"state": "ready", **task.result()}

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # Jobs

    def _tone(self, path: str, semitones: int) -> dict:
        """A transposed WAV with the same tempo. Copied to target only when dragged, so trying keys does not fill the folder."""
        source = Path(path)
        file = self._file("tone", source, str(semitones))
        if not file.exists():
            try:
                bpm = self.grid(source)[0]
            except core.BeatError:
                bpm = None
            _shift(source, file, semitones, bpm)
        return {"file": str(file), "target": str(source.parent / TONE_FOLDER / f"{tone_name(source.stem, semitones)}.wav")}

    def _loop(self, video: str, start: float, end: float) -> dict:
        """A loop of exactly 4, 8 or 16 bars whose end meets its start."""
        source = self.store.get(video)
        if source is None:
            with tempfile.TemporaryDirectory(prefix="loop-", ignore_cleanup_errors=True) as tmp:
                self.store.bring(video, Path(tmp), lambda folder: core.fetch_audio(video, folder, sections.MAX_SECONDS))
            source = self.store.get(video)
            if source is None:
                raise core.BeatError("The audio of this beat could not be stored.")
        length = _length(source)
        try:
            bpm, first = self.grid(source)
            begin, bars = snap(start, end, 240 / bpm, first, length)
            finish = begin + bars * 240 / bpm
        except core.BeatError:  # without a tempo, loop the section as it is
            begin, finish, bars = max(0.0, start), min(end, length), 0
        file = self._file("loop", source, f"{begin:.4f} {finish:.4f}")
        if not file.exists():
            _write_loop(source, file, begin, finish)
        return {"file": str(file), "start": round(begin, 4), "end": round(finish, 4), "bars": bars}

    # Helpers

    def grid(self, source: Path) -> tuple[float, float]:
        """The beat's exact tempo, and the second at which its first audible bar starts."""
        key = _stamp(source)
        if key not in self._grids:
            audio = analysis._decode(source, sections.MAX_SECONDS)
            found = sections.grid(audio, analysis.bpm_from_text(source.stem))
            if not found:
                raise core.BeatError("Could not find the tempo of this beat.")
            self._grids[key] = found
        return self._grids[key]

    def _file(self, kind: str, source: Path, detail: str) -> Path:
        name = hashlib.sha256(repr((_stamp(source), detail)).encode()).hexdigest()[:24]
        self.folder.mkdir(parents=True, exist_ok=True)
        self.store.prune()
        return self.folder / f"{kind}-{name}.wav"


def _stamp(source: Path) -> tuple:
    try:
        stat = source.stat()
    except OSError:
        raise core.BeatError("This beat file is no longer there.") from None
    return str(source), stat.st_mtime_ns, stat.st_size


def snap(start: float, end: float, bar: float, first: float, length: float) -> tuple[float, int]:
    """Move the start to the nearest bar and the length to the longest of 4, 8 or 16 bars that fits."""
    room = int((length - first) / bar + 0.02)  # whole bars in the song
    if room < LOOP_BARS[0]:
        raise core.BeatError("The beat is shorter than four bars.")
    index = max(0, round((start - first) / bar))
    wanted = (end - first) / bar - index
    bars = max([b for b in LOOP_BARS if b <= wanted + 0.5 and b <= room], default=LOOP_BARS[0])
    return first + min(index, room - bars) * bar, bars


def tone_name(stem: str, semitones: int) -> str:
    """Updates the key in the name: "Night - 140 BPM - F#m" two semitones up is "Night - 140 BPM - G#m (+2)"."""
    def move(match):
        key = match[1]
        note = key.rstrip("maj") if key.endswith("maj") else key[:-1]
        return " - " + analysis.key_name(analysis.NOTES.index(note) + semitones, not key.endswith("maj"))
    return f"{_WRITTEN_KEY.sub(move, stem)} ({semitones:+d})"


def _run(*args) -> bytes:
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-y", *map(str, args)],
                            capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise core.BeatError(f"Could not prepare the audio: {result.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    return result.stdout


def _shift(source: Path, target: Path, semitones: int, bpm: float | None) -> None:
    temp = target.with_suffix(f".{threading.get_ident()}.part")
    try:
        _run("-i", source, "-map", "0:a:0", "-map_metadata", "-1",
             "-af", f"rubberband=pitch={2 ** (semitones / 12):.9f}:pitchq=quality:channels=together",
             "-ar", 44100, "-ac", 2, "-c:a", "pcm_s24le", "-f", "wav", temp)
        if bpm:
            write_tempo(temp, bpm)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def _length(source: Path) -> float:
    return len(_run("-i", source, "-map", "0:a:0", "-ac", 1, "-ar", 8000, "-f", "s16le", "-")) / 16000


def _write_loop(source: Path, target: Path, start: float, end: float) -> None:
    raw = _run("-i", source, "-map", "0:a:0", "-ac", 2, "-ar", LOOP_RATE, "-f", "f32le", "-")
    audio = np.frombuffer(raw, "<f4").reshape(-1, 2)
    a, b = round(start * LOOP_RATE), round(end * LOOP_RATE)
    part = np.zeros((b - a, 2), "f4")
    part[:max(0, len(audio) - a)] = audio[a:b]
    # Avoid a click at the seam: the last moments fade into the audio just before the start.
    fade = min(round(FADE * LOOP_RATE), a, len(part))
    if fade:
        mix = np.linspace(0, 1, fade, dtype="f4")[:, None]
        part[-fade:] = part[-fade:] * (1 - mix) + audio[a - fade:a] * mix
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(LOOP_RATE)
        w.writeframes((np.clip(part, -1, 1) * 32767).astype("<i2").tobytes())
    temp = target.with_suffix(f".{threading.get_ident()}.part")
    temp.write_bytes(out.getvalue())
    temp.replace(target)
