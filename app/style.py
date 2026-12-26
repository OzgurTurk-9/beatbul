"""Describes how a track sounds: genre, mood, and a short list of numbers for comparing it with other tracks.

Discogs-EffNet, from the Music Technology Group (UPF), listens to the track. style.npz holds what was learned on top of it
from about a thousand labelled beats and songs with open access. Run as a program, this prints the result for one file, so that the
memory of the model is given back afterwards.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import imageio_ffmpeg
import numpy as np

MODEL = "https://essentia.upf.edu/models/feature-extractors/discogs-effnet/discogs-effnet-bsdynamic-1.onnx"
MODEL_SHA256 = "a280825b334797cf677939db8cd5762c0392aedd0ca6415dbc1cd083f045e43c"

RATE = 16000
FRAME, HOP, BANDS, PATCH = 512, 256, 96, 128
SECONDS = 420
# How sure to be before naming the first genre, and a second one
GENRE_SURE = (0.15, 0.3)
# The same for moods, as a multiple of how common the mood is
MOOD_SURE = (1.3, 1.6)
_download = threading.Lock()


def _mel_filters() -> np.ndarray:
    """Slaney's mel scale with triangles of equal area, as the model was trained with."""
    def to_mel(hz):
        return np.where(hz < 1000, hz * 3 / 200, 15 + np.log(np.maximum(hz, 1e-9) / 1000) / (np.log(6.4) / 27))
    def to_hz(mel):
        return np.where(mel < 15, mel * 200 / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))
    edges = to_hz(np.linspace(0, to_mel(np.array(RATE / 2.0)), BANDS + 2))
    freqs = np.arange(FRAME // 2 + 1) * RATE / FRAME
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    rising, falling = (freqs - low) / (mid - low), (high - freqs) / (high - mid)
    return (np.maximum(0, np.minimum(rising, falling)) * 2 / (high - low)).astype("f4")


def _patches(audio: np.ndarray) -> np.ndarray:
    """The model's input: pieces of about two seconds."""
    if len(audio) < FRAME + HOP * PATCH:
        return np.empty((0, PATCH, BANDS), "f4")
    frames = np.lib.stride_tricks.sliding_window_view(audio, FRAME)[::HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(FRAME).astype("f4"), axis=1)).astype("f4") ** 2
    mel = np.log10(1 + 10000 * power @ _mel_filters().T)
    count = len(mel) // PATCH
    return mel[:count * PATCH].reshape(count, PATCH, BANDS)


def _decode(source: Path, seconds: int = SECONDS) -> np.ndarray:
    raw = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(source), "-map", "0:a:0",
         "-t", str(seconds), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
        capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return np.frombuffer(raw, dtype="<f4")


def fetch_model(folder: Path) -> Path:
    """The model file (18 MB), downloaded on first use."""
    file = folder / "discogs-effnet.onnx"
    with _download:
        if file.exists():
            return file
        import certifi
        import ssl
        with urllib.request.urlopen(MODEL, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as reply:
            data = reply.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise OSError("The downloaded sound model is damaged.")
        folder.mkdir(parents=True, exist_ok=True)
        temp = file.with_suffix(f".{os.getpid()}.part")
        temp.write_bytes(data)
        temp.replace(file)
    return file


def describe(source: Path, model: Path) -> dict:
    """{"genres": [...], "moods": [...], "vector": [...]}, likeliest first. Raises an error if it cannot be done."""
    found = subprocess.run([sys.executable, "-X", "utf8", __file__, str(source), str(model)], capture_output=True, text=True,
                           encoding="utf-8", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if found.returncode:
        raise OSError((found.stderr.strip().splitlines() or ["The sound could not be analyzed."])[-1])
    return json.loads(found.stdout)


def judge(embedding: np.ndarray, head) -> dict:
    x = (embedding / np.linalg.norm(embedding) - head["mean"]) / head["scale"]
    score = head["genre_weights"] @ x + head["genre_bias"]
    chance = np.exp(score - score.max())
    chance /= chance.sum()
    mood = 1 / (1 + np.exp(-(head["mood_weights"] @ x + head["mood_bias"]))) / head["mood_base"]
    def best(names, values, sure):
        return [str(names[i]) for i, least in zip(values.argsort()[::-1], sure) if values[i] >= least]
    vector = head["basis"] @ (x / np.linalg.norm(x))
    return {"genres": best(head["genres"], chance, GENRE_SURE), "moods": best(head["moods"], mood, MOOD_SURE),
            "vector": [round(float(v), 4) for v in vector / np.linalg.norm(vector)]}


def main(source: str, model: str) -> None:
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))  # half of the CPU stays free
    patches = _patches(_decode(Path(source)))
    if len(patches) < 4:
        raise ValueError("The track is too short to analyze.")
    session = onnxruntime.InferenceSession(model, options, providers=["CPUExecutionProvider"])
    embeddings = session.run(["embeddings"], {"melspectrogram": patches})[0]
    with np.load(Path(__file__).with_name("style.npz")) as head:
        print(json.dumps(judge(embeddings.mean(axis=0), head)))


if __name__ == "__main__":
    main(*sys.argv[1:3])
