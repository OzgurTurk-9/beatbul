"""Transposes downloaded beats and cuts gapless loops from YouTube beats.

Long work runs in the background; the caller asks again until it is ready.
"""
from __future__ import annotations

import hashlib
import io
import os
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
PIECES = 4  # at most, when changing the key; half of the CPU's cores stay free
SHORTEST_PIECE = 15  # seconds
OVERLAP = 2  # seconds on each side of a seam
SEAM = 1323  # samples (30 ms) over which one piece fades into the next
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


def _run(*args, data: bytes | None = None) -> bytes:
    """Runs FFmpeg. data goes to its input "-"."""
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-y", *map(str, args)],
                            input=data, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise core.BeatError(f"Could not prepare the audio: {result.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    return result.stdout


def _shift(source: Path, target: Path, semitones: int, bpm: float | None) -> None:
    """Changing the key is slow and uses one CPU core, so long beats are split and the pieces are done side by side."""
    temp = target.with_suffix(f".{threading.get_ident()}.part")
    raw = _run("-i", source, "-map", "0:a:0", "-ac", 2, "-ar", LOOP_RATE, "-f", "f32le", "-")
    audio = np.frombuffer(raw, "<f4").reshape(-1, 2)
    pieces = max(1, min(PIECES, (os.cpu_count() or 2) // 2, len(audio) // (SHORTEST_PIECE * LOOP_RATE)))
    edges = [len(audio) * n // pieces for n in range(pieces + 1)]
    lead = OVERLAP * LOOP_RATE
    starts = [max(0, edge - lead) for edge in edges[:-1]]
    with ThreadPoolExecutor(pieces) as pool:
        done = list(pool.map(lambda a, b: _shift_piece(audio[a:b + lead], semitones), starts, edges[1:]))
    try:
        _run("-f", "f32le", "-ar", LOOP_RATE, "-ac", 2, "-i", "-", "-c:a", "pcm_s24le", "-f", "wav", temp,
             data=_join(done, starts, edges).tobytes())
        if bpm:
            write_tempo(temp, bpm)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def _shift_piece(audio: np.ndarray, semitones: int) -> np.ndarray:
    raw = _run("-f", "f32le", "-ar", LOOP_RATE, "-ac", 2, "-i", "-",
               "-af", f"rubberband=pitch={2 ** (semitones / 12):.9f}:pitchq=quality:channels=together",
               "-f", "f32le", "-", data=audio.tobytes())
    return np.frombuffer(raw, "<f4").reshape(-1, 2)


def _join(pieces: list[np.ndarray], starts: list[int], edges: list[int]) -> np.ndarray:
    """Neighbouring pieces overlap. Each pair is joined where the two sound the most alike, so the seam is not heard."""
    parts, begin = [], 0  # begin: where the current piece takes over, in the whole song
    for n, piece in enumerate(pieces[:-1]):
        after, seam = pieces[n + 1], _best_seam(piece, starts[n], pieces[n + 1], starts[n + 1], edges[n + 1])
        parts.append(piece[begin - starts[n]:seam - starts[n]])
        mix = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, SEAM, dtype="f4")))[:, None]
        parts.append(piece[seam - starts[n]:][:SEAM] * (1 - mix) + after[seam - starts[n + 1]:][:SEAM] * mix)
        begin = seam + SEAM
    parts.append(pieces[-1][begin - starts[-1]:])
    return np.concatenate(parts)


def _best_seam(a: np.ndarray, a_start: int, b: np.ndarray, b_start: int, edge: int) -> int:
    # The first moments of a piece and the last of the one before are left out: they were made without their surroundings.
    first, last = edge - OVERLAP * LOOP_RATE // 2, edge + OVERLAP * LOOP_RATE // 2 - SEAM
    x, y = (p[first - s:last + SEAM - s].astype("f8") for p, s in ((a, a_start), (b, b_start)))
    def energy(values):
        total = np.concatenate([[0], np.cumsum((values ** 2).sum(axis=1))])
        return total[SEAM:] - total[:-SEAM]
    # The difference that would be heard, compared with how loud the beat is there. Near silence, any place is good.
    loud = energy(x) + energy(y)
    return first + int(np.argmin(energy(x - y) / (loud + 1e-4 * loud.max() + 1e-12)))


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
