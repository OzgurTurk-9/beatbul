"""Writes the tempo that FL Studio reads (the "acid" chunk) into a WAV file."""
from __future__ import annotations

import shutil
import struct
from pathlib import Path

STRETCH = 0x04  # a loop that can be stretched to the project tempo


def write_tempo(path: Path, bpm: float) -> None:
    """Adds less than a beat of silence at the end: with a whole number of beats, length and tempo agree."""
    temp = path.with_suffix(".tempo")
    with path.open("rb") as src, temp.open("wb") as dst:
        riff, _, wave = struct.unpack("<4sI4s", src.read(12))
        if (riff, wave) != (b"RIFF", b"WAVE"):
            raise ValueError("not a WAV file")
        dst.write(b"RIFF\0\0\0\0WAVE")
        rate = align = 0
        while True:
            name, size = struct.unpack("<4sI", src.read(8))
            if name == b"data":
                break
            body = src.read(size + size % 2)
            if name == b"fmt ":
                rate, align = struct.unpack("<I", body[4:8])[0], struct.unpack("<H", body[12:14])[0]
            dst.write(struct.pack("<4sI", name, size) + body)
        frames = size // align
        beat = rate * 60 / bpm
        beats = max(1, -(-frames // beat))
        padding = (max(frames, round(beats * beat)) - frames) * align
        dst.write(struct.pack("<4sIIHHfIHHf", b"acid", 24, STRETCH, 60, 0x8000, 0.0, int(beats), 4, 4, bpm))
        total = frames * align + padding
        dst.write(struct.pack("<4sI", b"data", total))
        shutil.copyfileobj(_Limited(src, frames * align), dst, 1 << 20)
        dst.write(bytes(padding + total % 2))
        end = dst.tell()
        dst.seek(4)
        dst.write(struct.pack("<I", end - 8))
    temp.replace(path)


class _Limited:
    def __init__(self, file, left: int):
        self._file, self._left = file, left

    def read(self, size: int) -> bytes:
        data = self._file.read(min(size, self._left))
        self._left -= len(data)
        return data
