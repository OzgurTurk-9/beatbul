"""Describes how a track sounds: genre, mood, and a short list of numbers for comparing it with other tracks.

Two models listen to the track: Discogs-EffNet, from the Music Technology Group (UPF), and CLAP2-M, from LAION. They are right more often
together than either is alone. style.npz holds what was learned on top of them from about a thousand labelled beats and songs with open
access. Run as a program, this prints the result for one file, so that the memory of the models is given back afterwards.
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

# File name, address and SHA-256 of each model
MODELS = {
    "effnet": ("discogs-effnet.onnx",
               "https://essentia.upf.edu/models/feature-extractors/discogs-effnet/discogs-effnet-bsdynamic-1.onnx",
               "a280825b334797cf677939db8cd5762c0392aedd0ca6415dbc1cd083f045e43c"),
    "clap": ("clap2-medium.onnx",
             "https://raw.githubusercontent.com/OzgurTurk-9/beatbul/28b52ad56c8007e688c628e082fc476706830f0a/clap2-medium-audio-uint8.onnx",
             "ccc093e8c9c131f2628ff4d8ffcc5df312ee9110943e6c25ca2700d3a8bb06b8"),
}

RATE = 16000
FRAME, HOP, BANDS, PATCH = 512, 256, 96, 128
SECONDS = 420
CLAP_RATE, CLAP_FRAME, CLAP_HOP, CLAP_BANDS, CLAP_PATCH = 32000, 1024, 320, 128, 16
CLAP_WINDOW = 20 * CLAP_RATE  # what CLAP2 hears at once: two halves from different places in the first CLAP_SECONDS
CLAP_SECONDS = 200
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


def _clap_filters() -> np.ndarray:
    """The HTK mel scale with triangles of equal height, as CLAP2 was trained with."""
    top = 2595 * np.log10(1 + 16000 / 700)
    edges = 700 * (10 ** (np.linspace(2595 * np.log10(1 + 50 / 700), top, CLAP_BANDS + 2) / 2595) - 1)
    freqs = np.arange(CLAP_FRAME // 2 + 1) * CLAP_RATE / CLAP_FRAME
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0, np.minimum((freqs - low) / (mid - low), (high - freqs) / (high - mid))).astype("f4")


def _clap_patches(audio: np.ndarray) -> np.ndarray:
    """CLAP2's input: squares of 16 bands by 16 frames, the lowest bands first."""
    padded = np.pad(audio, CLAP_FRAME // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, CLAP_FRAME)[::CLAP_HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(CLAP_FRAME + 1)[:-1].astype("f4"), axis=1)).astype("f4") ** 2
    mel = 10 * np.log10(np.maximum(power @ _clap_filters().T, 1e-10))
    missing = -len(mel) % CLAP_PATCH
    mel = np.concatenate([mel, np.full((missing, CLAP_BANDS), mel.min(), "f4")])
    squares = mel.reshape(-1, CLAP_PATCH, CLAP_BANDS // CLAP_PATCH, CLAP_PATCH).transpose(2, 0, 3, 1)
    return squares.reshape(1, -1, CLAP_PATCH ** 2)


def _clap_window(audio: np.ndarray) -> np.ndarray:
    """Two pieces in one window tell as much as two whole windows, in half the time."""
    half = CLAP_WINDOW // 2
    room = len(audio) - half
    if room <= half:
        return np.resize(audio, CLAP_WINDOW)  # repeats a short track
    return np.concatenate([audio[start:start + half] for start in (room // 4, room * 3 // 4)])


def _decode(source: Path, seconds: int = SECONDS, rate: int = RATE) -> np.ndarray:
    raw = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(source), "-map", "0:a:0",
         "-t", str(seconds), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
        capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return np.frombuffer(raw, dtype="<f4")


def fetch_models(folder: Path) -> Path:
    """The folder with the models (86 MB), which are downloaded on first use."""
    with _download:
        for name, address, sha256 in MODELS.values():
            file = folder / name
            if file.exists():
                continue
            import certifi
            import ssl
            with urllib.request.urlopen(address, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as reply:
                data = reply.read()
            if hashlib.sha256(data).hexdigest() != sha256:
                raise OSError("The downloaded sound model is damaged.")
            folder.mkdir(parents=True, exist_ok=True)
            temp = file.with_suffix(f".{os.getpid()}.part")
            temp.write_bytes(data)
            temp.replace(file)
    return folder


def describe(source: Path, models: Path) -> dict:
    """{"genre_chances": {...}, "mood_chances": {...}, "vector": [...]}. Moods are relative to how common they are."""
    found = subprocess.run([sys.executable, "-X", "utf8", __file__, str(source), str(models)], capture_output=True, text=True,
                           encoding="utf-8", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if found.returncode:
        raise OSError((found.stderr.strip().splitlines() or ["The sound could not be analyzed."])[-1])
    return json.loads(found.stdout)


def _unit(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x)


def _chances(score: np.ndarray) -> np.ndarray:
    chance = np.exp(score - score.max())
    return chance / chance.sum()


def judge(effnet: np.ndarray, clap: np.ndarray, head) -> dict:
    """What the two embeddings of a track mean."""
    x = {"effnet": effnet, "clap": clap}
    x = {model: (_unit(e) - head[f"{model}_mean"]) / head[f"{model}_scale"] for model, e in x.items()}
    genre = {model: dict(zip(head[f"{model}_genres"].tolist(),
                             _chances(head[f"{model}_genre_weights"] @ e + head[f"{model}_genre_bias"]).tolist())) for model, e in x.items()}
    # Both have a say in the genres that both know. The others keep the chance that EffNet gives them.
    chance = genre["effnet"]
    both = {g: (chance[g] * c) ** 0.5 for g, c in genre["clap"].items()}
    share = sum(chance[g] for g in both) / sum(both.values())
    chance |= {g: c * share for g, c in both.items()}
    mood = sum(head[f"{model}_mood_weights"] @ e + head[f"{model}_mood_bias"] for model, e in x.items())
    mood = 1 / (1 + np.exp(-mood)) / head["mood_base"]
    vector = _unit(np.concatenate([_unit(head[f"{model}_basis"] @ _unit(e)) for model, e in x.items()]))
    return {"genre_chances": {g: round(c, 4) for g, c in chance.items()},
            "mood_chances": {m: round(float(c), 4) for m, c in zip(head["moods"].tolist(), mood)},
            "vector": [round(float(v), 4) for v in vector]}


def main(source: str, models: str) -> None:
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))  # half of the CPU stays free

    def load(model: str):
        return onnxruntime.InferenceSession(Path(models) / MODELS[model][0], options, providers=["CPUExecutionProvider"])

    patches = _patches(_decode(Path(source)))
    if len(patches) < 4:
        raise ValueError("The track is too short to analyze.")
    effnet = load("effnet").run(["embeddings"], {"melspectrogram": patches})[0].mean(axis=0)
    window = _clap_window(_decode(Path(source), CLAP_SECONDS, CLAP_RATE))
    clap = load("clap").run(["embedding"], {"patches": _clap_patches(window)})[0][0]
    with np.load(Path(__file__).with_name("style.npz")) as head:
        print(json.dumps(judge(effnet, clap, head)))


if __name__ == "__main__":
    main(*sys.argv[1:3])
