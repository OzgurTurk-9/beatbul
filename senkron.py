"""İndirilmiş beat'i projeye uydurur (tempo ve ton) ve YouTube beat'inden boşluksuz döngü keser.

Uzun işler arka planda yapılır; soran taraf hazır olana kadar yeniden sorar.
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

import analiz
import beat_core as core
import bolumler
from wavtempo import write_tempo

KEEP = 12  # önbellekte tutulan ses dosyası
TONES = 12
LOOP_RATE = 44100
LOOP_BARS = (4, 8, 16)
FADE = 0.006
TONE_FOLDER = "Tonu değişenler"
_WRITTEN_KEY = re.compile(r" - ([A-G]#?(?:maj|m))(?= |$)")


class Sync:
    def __init__(self, folder: Path):
        self.folder = folder
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(2)
        self._tasks: dict[tuple, Future] = {}
        self._grids: dict[tuple, tuple[float, float]] = {}

    def ask(self, *key) -> dict:
        """key: işin adı ve değerleri. Bitmediyse {"state": "working"}; hata, bir kez bildirilip unutulur."""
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

    # İşler

    def _play(self, path: str, bpm: float, semitones: int, rate: int) -> dict:
        """Projenin temposunda ve seçilen tonda WAV; start: ilk ölçü başının bu dosyadaki saniyesi."""
        source = Path(path)
        own, start = self.grid(source)
        speed = stretch(own, bpm)
        file = self._file("senkron", source, f"{speed:.6f} {semitones} {rate}")
        if not file.exists():
            _convert(source, file, speed, semitones, rate, "pcm_s24le")
        return {"file": str(file), "start": start / speed, "bpm": round(own, 2), "speed": round(speed, 4)}

    def _tone(self, path: str, semitones: int) -> dict:
        """Tonu değişmiş, temposu aynı WAV. Sürüklenince target'a kopyalanır; denenen her ton klasörü doldurmaz."""
        source = Path(path)
        file = self._file("ton", source, str(semitones))
        if not file.exists():
            try:
                bpm = self.grid(source)[0]
            except core.BeatError:
                bpm = None
            _convert(source, file, 1.0, semitones, 44100, "pcm_s24le", bpm)
        return {"file": str(file), "target": str(source.parent / TONE_FOLDER / f"{tone_name(source.stem, semitones)}.wav")}

    def _loop(self, video: str, start: float, end: float) -> dict:
        """Bölümün tam 4, 8 veya 16 ölçülük, başı sonuna oturan döngüsü."""
        source = next(self.folder.glob(f"video-{video}.*"), None)
        if source is None:
            with tempfile.TemporaryDirectory(prefix="dongu-", ignore_cleanup_errors=True) as tmp:
                got = core.fetch_audio(video, Path(tmp), bolumler.MAX_SECONDS)
                source = self.folder / f"video-{video}{got.suffix}"
                self.folder.mkdir(parents=True, exist_ok=True)
                partial = self.folder / f"{threading.get_ident()}.part"
                partial.write_bytes(got.read_bytes())
                partial.replace(source)
            self._prune()
        length = _length(source)
        try:
            bpm, first = self.grid(source)
            begin, bars = snap(start, end, 240 / bpm, first, length)
            finish = begin + bars * 240 / bpm
        except core.BeatError:  # tempo bulunamadıysa bölümün kendisi döner
            begin, finish, bars = max(0.0, start), min(end, length), 0
        file = self._file("dongu", source, f"{begin:.4f} {finish:.4f}")
        if not file.exists():
            _write_loop(source, file, begin, finish)
        return {"file": str(file), "start": round(begin, 4), "end": round(finish, 4), "bars": bars}

    # Yardımcılar

    def grid(self, source: Path) -> tuple[float, float]:
        """Beat'in gerçek temposu ve duyulan ilk ölçü başının saniyesi."""
        key = _stamp(source)
        if key not in self._grids:
            audio = analiz._decode(source, bolumler.MAX_SECONDS)
            found = bolumler.grid(audio, analiz.bpm_from_text(source.stem))
            if not found:
                raise core.BeatError("Bu beat'in temposu bulunamadı.")
            self._grids[key] = found
        return self._grids[key]

    def _file(self, kind: str, source: Path, detail: str) -> Path:
        name = hashlib.sha256(repr((_stamp(source), detail)).encode()).hexdigest()[:24]
        self.folder.mkdir(parents=True, exist_ok=True)
        self._prune()
        return self.folder / f"{kind}-{name}.wav"

    def _prune(self) -> None:
        files = []
        for f in self.folder.iterdir():
            try:
                files.append((f.stat().st_mtime, f))
            except OSError:
                pass
        for _, f in sorted(files, key=lambda x: x[0], reverse=True)[KEEP:]:
            try:
                f.unlink()
            except OSError:
                pass  # başka bir pencere kullanıyor


def _stamp(source: Path) -> tuple:
    try:
        stat = source.stat()
    except OSError:
        raise core.BeatError("Bu beat dosyası artık yerinde değil.") from None
    return str(source), stat.st_mtime_ns, stat.st_size


def stretch(own: float, project: float) -> float:
    """Hız oranı. 70 ile 140 aynı ritimdir: en az esneten yarım, tam veya iki kat seçilir."""
    return min((project * k / own for k in (0.5, 1, 2)), key=lambda r: abs(np.log2(r)))


def snap(start: float, end: float, bar: float, first: float, length: float) -> tuple[float, int]:
    """Bölümün başını en yakın ölçüye, uzunluğunu sığan en uzun 4, 8 veya 16 ölçüye oturtur."""
    room = int((length - first) / bar + 0.02)  # şarkıdaki tam ölçü sayısı
    if room < LOOP_BARS[0]:
        raise core.BeatError("Beat dört ölçüden kısa.")
    index = max(0, round((start - first) / bar))
    wanted = (end - first) / bar - index
    bars = max([b for b in LOOP_BARS if b <= wanted + 0.5 and b <= room], default=LOOP_BARS[0])
    return first + min(index, room - bars) * bar, bars


def tone_name(stem: str, semitones: int) -> str:
    """Dosya adındaki ton da değişir: "Gece - 140 BPM - F#m" iki yarım ton yukarı "Gece - 140 BPM - G#m (+2)"."""
    def move(match):
        key = match[1]
        note = key.rstrip("maj") if key.endswith("maj") else key[:-1]
        return " - " + analiz.key_name(analiz.NOTES.index(note) + semitones, not key.endswith("maj"))
    return f"{_WRITTEN_KEY.sub(move, stem)} ({semitones:+d})"


def _run(*args) -> bytes:
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-y", *map(str, args)],
                            capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise core.BeatError(f"Ses hazırlanamadı: {result.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    return result.stdout


def _convert(source: Path, target: Path, speed: float, semitones: int, rate: int, codec: str, bpm: float | None = None) -> None:
    change = []
    if abs(speed - 1) > 1e-6 or semitones:
        change = ["-af", f"rubberband=tempo={speed:.9f}:pitch={2 ** (semitones / 12):.9f}:pitchq=quality:channels=together"]
    temp = target.with_suffix(f".{threading.get_ident()}.part")
    try:
        _run("-i", source, "-map", "0:a:0", "-map_metadata", "-1", *change, "-ar", rate, "-ac", 2, "-c:a", codec, "-f", "wav", temp)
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
    # Dikişte çıt sesi olmasın: son anlar, başlangıçtan hemen önceki sese karışarak biter.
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
