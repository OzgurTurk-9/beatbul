"""BPM and key: taken from the video's title and description, otherwise estimated from the audio."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import numpy as np

RATE = 22050
SECONDS = 180
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
WEIGHTS = ((0.5, 1.0), (1, 1.0), (2, 1.0), (4, 1.5), (8, 0.5))
MINOR_BONUS = 0.15
# Key profiles tuned for electronic music (KeyFinder).
MAJOR = np.array([6.6, 2.0, 3.5, 2.3, 4.6, 4.0, 2.5, 5.2, 2.4, 3.7, 2.3, 3.4])
MINOR = np.array([6.5, 2.7, 3.5, 5.4, 2.6, 3.5, 2.5, 5.2, 4.0, 2.7, 4.3, 3.2])

_BPM = re.compile(r"(?<![\d.,])(\d{2,3}(?:[.,]\d{1,2})?)\s*-?\s*bpm\b|\b(?:bpm|tempo)\s*[:=\-]?\s*(\d{2,3}(?:[.,]\d{1,2})?)(?!\d)", re.I)
_KEY = r"([A-G])\s*(#|♯|b|♭|[Ss]harp|[Ff]lat)?\s*"
_LONG_KEY = re.compile(rf"(?<![A-Za-z]){_KEY}([Mm]inor|[Mm]ajor|MINOR|MAJOR|[Mm]in|[Mm]aj)(?![A-Za-z])")
_LABELLED_KEY = re.compile(
    rf"\b(?:[Kk]ey|KEY|[Tt]on|[Ss]cale)\s*[:=\-]\s*{_KEY}([Mm]inor|[Mm]ajor|MINOR|MAJOR|[Mm]in|[Mm]aj|m)?(?![A-Za-z])")


@dataclass
class Analysis:
    bpm: float | None = None
    key: str | None = None
    estimated: bool = False
    backup_key: bool = False  # Keysh failed, so the key comes from the fallback method


def bpm_from_text(text: str) -> float | None:
    for match in _BPM.finditer(text):
        value = float((match[1] or match[2]).replace(",", "."))
        if 50 <= value <= 220:
            return value
    return None


def key_from_text(text: str, labelled_only: bool = False) -> str | None:
    match = _LABELLED_KEY.search(text) or (None if labelled_only else _LONG_KEY.search(text))
    if not match:
        return None
    shift = {"#": 1, "♯": 1, "sharp": 1, "b": -1, "♭": -1, "flat": -1}.get((match[2] or "").lower(), 0)
    minor = (match[3] or "").lower() in ("m", "min", "minor")
    return key_name(NOTES.index(match[1]) + shift, minor)


def key_name(note: int, minor: bool) -> str:
    return NOTES[note % 12] + ("m" if minor else "maj")


def analyze(source: Path, title: str, description: str = "") -> Analysis:
    bpm = bpm_from_text(title) or bpm_from_text(description)
    key = key_from_text(title) or key_from_text(description, labelled_only=True)
    if bpm and key:
        return Analysis(bpm, key)
    try:
        audio = _decode(source)
        bpm = bpm or estimate_bpm(audio)
        key = key or keysh_key(source)
        backup = None if key else estimate_key(audio)
        return Analysis(bpm, key or backup, True, backup is not None)
    except Exception:  # a failed estimate must not fail the download
        return Analysis(bpm, key)


_keysh_lock = threading.Lock()


def keysh_key(source: Path) -> str | None:
    """Key from the Keysh model. None if it cannot run, in which case the fallback method is used."""
    try:
        with _keysh_lock, tempfile.TemporaryDirectory(prefix="key-", ignore_cleanup_errors=True) as tmp:
            wav = Path(tmp) / "audio.wav"  # Keysh cannot read YouTube's webm/m4a files
            subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(source), "-map", "0:a:0",
                 "-t", "900", "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(wav)],
                capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            found = subprocess.run(
                [sys.executable, "-X", "utf8", str(Path(__file__).with_name("key_model.py")), str(wav)],
                capture_output=True, check=True, text=True, encoding="utf-8", timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            return key_from_text(found)
    except Exception:
        return None


def _decode(source: Path, seconds: int = SECONDS) -> np.ndarray:
    raw = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(source), "-map", "0:a:0",
         "-t", str(seconds), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
        capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return np.frombuffer(raw, dtype="<f4")


def _spectra(audio: np.ndarray, size: int, hop: int):
    """Yield the magnitude spectrum in chunks to keep memory use low."""
    if len(audio) < size:
        return
    frames = np.lib.stride_tricks.sliding_window_view(audio, size)[::hop]
    window = np.hanning(size).astype("f4")
    for start in range(0, len(frames), 512):
        yield np.abs(np.fft.rfft(frames[start:start + 512] * window, axis=1)).astype("f4")


def estimate_bpm(audio: np.ndarray) -> int | None:
    size, hop = 1024, 256
    edges = np.unique(np.geomspace(1, size // 2, 33).astype(int))
    bands = [np.add.reduceat(s, edges[:-1], axis=1) for s in _spectra(audio, size, hop)]
    if not bands:
        return None
    energy = np.concatenate(bands)
    if len(energy) < 8 * RATE / hop or energy.max() < 1e-3:
        return None
    flux = np.maximum(np.diff(np.log1p(100 * energy / energy.max()), axis=0), 0).sum(axis=1)
    width = int(RATE / hop)
    onset = np.maximum(flux - np.convolve(flux, np.ones(width) / width, "same"), 0)
    onset -= onset.mean()

    n = len(onset)
    acf = np.fft.irfft(np.abs(np.fft.rfft(onset, 2 * n)) ** 2)[:n]
    if acf[0] <= 0:
        return None
    acf = acf / acf[0] * n / np.arange(n, 0, -1)
    bpms = np.arange(60, 200, 0.25)
    beat = 60 * RATE / hop / bpms
    lags = np.arange(n)
    # Every layer from half a beat to two bars has to agree; the half beat prevents 3:2 mix-ups.
    score = sum(w * np.interp(beat * k, lags, acf) for k, w in WEIGHTS)
    prior = np.exp(-0.5 * (np.log2(bpms / 115) / 0.75) ** 2)
    best = int(np.argmax(score * prior))
    if score[best] < 0.15:
        return None

    # Long lags magnify small tempo differences, so use them to pick the best whole BPM.
    near = np.arange(np.floor(bpms[best] * 0.98), np.ceil(bpms[best] * 1.02) + 1)
    beat = 60 * RATE / hop / near
    total = sum(np.interp(beat * k, lags, acf) for k in (4, 8, 16, 32) if beat.max() * k < n * 0.8)
    return int(near[int(np.argmax(total))])


def estimate_key(audio: np.ndarray) -> str | None:
    size = 8192
    freqs = np.fft.rfftfreq(size, 1 / RATE)
    low, high = np.searchsorted(freqs, [60, 2000])
    pitch = 69 + 12 * np.log2(freqs[low:high] / 440)
    chroma = np.zeros(12)
    for spec in _spectra(audio, size, size // 2):
        part = spec[:, low:high]
        # Only distinct peaks: this drops the broadband noise of the drums.
        peak = (part > spec[:, low - 1:high - 1]) & (part >= spec[:, low + 1:high + 1])
        peak &= part > 0.05 * part.max(axis=1, keepdims=True) + 1e-6
        weight = np.sqrt(np.where(peak, part, 0)).sum(axis=0)
        chroma += np.bincount(np.round(pitch).astype(int) % 12, weight, 12)
    if chroma.sum() <= 0:
        return None
    # Most rap beats are minor, so minor wins when it is close to its relative major.
    scores = {(note, minor): np.corrcoef(np.roll(profile, note), chroma)[0, 1] + MINOR_BONUS * minor
              for note in range(12) for profile, minor in ((MAJOR, False), (MINOR, True))}
    best = max(scores, key=scores.get)
    return key_name(*best) if scores[best] > 0.5 else None
