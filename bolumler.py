"""Beat'in bölümleri: videoda bölüm işaretleri varsa onlar, yoksa sesin kendisi.

Ses, tempoya göre ölçülere bölünür. Hangi frekansların ne kadar dolu olduğu değişince (davul girmesi, bas çıkması)
yeni bölüm başlar; birbirine benzeyen bölümler aynı harfi alır.
"""
from __future__ import annotations

import json
import tempfile
import threading
from pathlib import Path

import numpy as np

import analiz
import beat_core as core

MAX_SECONDS = 900
VERSION = 1  # yöntem değişince eski sonuçlar yeniden hesaplanır
BAR = 8  # ölçüdeki sekizlik sayısı
SAME = 0.012  # bundan az ayrılan bölümler aynı sayılır
FLOOR = -25  # desibel; daha sessizi birbirinden ayrılmaz
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class Sections:
    """Bulunan bölümleri saklar; aynı beat bir daha indirilmez."""

    def __init__(self, file: Path):
        self._file = file
        self._lock = threading.Lock()
        self._work = threading.Lock()  # analizler sırayla: işlemciyi dinlemeye bırak
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            self._known = data["videos"] if data["version"] == VERSION else {}
        except (OSError, ValueError, KeyError, TypeError):
            self._known = {}

    def get(self, video: str) -> dict:
        with self._work:
            with self._lock:
                if video in self._known:
                    return self._known[video]
            result = find(video)
            with self._lock:
                self._known[video] = result
                self._save()
            return result

    def _save(self) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temp = self._file.with_suffix(".tmp")
            temp.write_text(json.dumps({"version": VERSION, "videos": self._known}, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._file)
        except OSError:
            pass  # saklanamazsa bir dahaki sefere yeniden bulunur


def find(video: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="bolum-", ignore_cleanup_errors=True) as tmp:
        info, source = core.fetch_for_sections(video, Path(tmp), MAX_SECONDS)
        chapters = from_chapters(info.get("chapters"), info.get("duration"))
        if chapters:
            return {"source": "youtube", "sections": chapters}
        if not source:
            raise core.BeatError("Video bölüm aramak için çok uzun." if (info.get("duration") or 0) > MAX_SECONDS
                                 else "Bu videonun sesi alınamadı.")
        audio = analiz._decode(source, MAX_SECONDS)
    title, description = info.get("title") or "", info.get("description") or ""
    written = analiz.bpm_from_text(title) or analiz.bpm_from_text(description)
    return {"source": "ses", "sections": analyze(audio, written, info.get("heatmap"))}


def from_chapters(chapters, duration) -> list[dict]:
    found = []
    for c in chapters or []:
        start, end = c.get("start_time"), c.get("end_time") or duration
        if start is None or not end or end - start < 2:
            continue
        name = str(c.get("title") or "").strip()[:60]
        found.append({"start": round(float(start), 3), "end": round(float(end), 3), "name": name or f"Bölüm {len(found) + 1}"})
    if len(found) < 2:
        return []
    names = list(dict.fromkeys(s["name"].casefold() for s in found))
    return [{**s, "group": names.index(s["name"].casefold())} for s in found]


def analyze(audio: np.ndarray, written_bpm: float | None = None, heatmap=None) -> list[dict]:
    """Ses için bölüm listesi; tempo veya belirgin bir değişim bulunamazsa boş."""
    bpm = _tempo(audio, written_bpm)
    if not bpm:
        return []
    unit, phase = _grid(audio, bpm)
    length = len(audio) / analiz.RATE
    levels = _levels(audio, unit, phase)
    if len(levels) < 8 * BAR:
        return []
    offset = _downbeat(levels)
    bars = _group(levels[offset:], BAR)
    cuts = _segment(bars)
    if len(cuts) < 3:
        return []
    groups = _cluster(bars, cuts)
    times = [phase + (offset + c * BAR) * unit for c in cuts]
    times[0], times[-1] = 0.0, length
    names = _names(bars, cuts, groups, times, heatmap)
    return [{"start": round(max(a, 0), 3), "end": round(min(b, length), 3), "name": name, "group": group}
            for a, b, name, group in zip(times, times[1:], names, groups)]


def grid(audio: np.ndarray, written_bpm: float | None = None) -> tuple[float, float] | None:
    """Gerçek tempo ve duyulan ilk ölçü başının saniyesi."""
    bpm = _tempo(audio, written_bpm)
    if not bpm:
        return None
    unit, phase = _grid(audio, bpm)
    levels = _levels(audio, unit, phase)
    if len(levels) < 2 * BAR:
        return None
    loud = 10 * np.log10((10 ** levels).mean(axis=1))
    heard = max(0, int(np.argmax(loud > loud.max() - 18)) - 1)
    offset = _downbeat(levels)
    if heard > offset:
        offset += -(-(heard - offset) // BAR) * BAR
    return 30 / unit, phase + offset * unit


def _tempo(audio: np.ndarray, written: float | None) -> float | None:
    heard = analiz.estimate_bpm(audio[:analiz.SECONDS * analiz.RATE])
    if not written or not heard:
        return written or heard
    # Yazan tempo sesle (yarısı ve iki katı dahil) uyuşmuyorsa sese güven.
    return written if min(abs(written * k / heard - 1) for k in (0.5, 1, 2)) < 0.02 else heard


def _grid(audio: np.ndarray, bpm: float) -> tuple[float, float]:
    """Sekizlik süresi ve ilk sekizliğin zamanı."""
    size, hop = 1024, 256
    energy = np.concatenate([np.add.reduceat(s, np.unique(np.geomspace(1, size // 2, 17).astype(int))[:-1], axis=1)
                             for s in analiz._spectra(audio, size, hop)])
    onset = np.maximum(np.diff(np.log1p(100 * energy / max(energy.max(), 1e-9)), axis=0), 0).sum(axis=1)
    times = (np.arange(1, len(onset) + 1) * hop + size / 2) / analiz.RATE
    speeds = bpm / 30 * (1 + np.linspace(-0.004, 0.004, 81))
    match = np.array([np.sum(onset * np.exp(-2j * np.pi * f * times)) for f in speeds])
    best = int(np.argmax(np.abs(match)))
    if abs(match[best]) < 1.1 * abs(match[len(speeds) // 2]):
        best = len(speeds) // 2
    unit = 1 / speeds[best]
    return unit, float(-np.angle(match[best]) / (2 * np.pi) % 1 * unit)


def _levels(audio: np.ndarray, unit: float, phase: float) -> np.ndarray:
    """Her sekizlik için frekans bantlarının desibel düzeyi."""
    size, hop = 2048, 512
    freqs = np.fft.rfftfreq(size, 1 / analiz.RATE)
    edges = np.unique(np.searchsorted(freqs, np.geomspace(35, 10500, 25)))
    power = np.concatenate([np.add.reduceat(s ** 2, edges, axis=1)[:, :-1] for s in analiz._spectra(audio, size, hop)])
    where = np.floor(((np.arange(len(power)) * hop + size / 2) / analiz.RATE - phase) / unit).astype(int)
    count = where[-1]  # yarım kalan son sekizlik atılır
    keep = (where >= 0) & (where < count)
    total = np.zeros((count, power.shape[1]))
    np.add.at(total, where[keep], power[keep])
    mean = total / np.maximum(np.bincount(where[keep], minlength=count), 1)[:, None]
    top = np.percentile(mean, 98, axis=0)
    # Her bant kendi en gür hâline göre
    return np.maximum(10 * np.log10(mean / np.maximum(top, top.max() * 1e-6) + 1e-12), FLOOR) / 10


def _group(levels: np.ndarray, size: int) -> np.ndarray:
    count = len(levels) // size
    return 10 * np.log10((10 ** levels[:count * size]).reshape(count, size, -1).mean(axis=1) + 1e-12) / 10


def _downbeat(levels: np.ndarray) -> int:
    """Ölçü başı: art arda gelen ölçülerin en çok ayrıştığı ve bas vuruşunun en sık geldiği sekizlik.

    Akorlar ve bölümler ölçü başında değişir; kayık bölünen ölçüler iki tarafı karıştırıp birbirine benzer.
    """
    bass = np.maximum(np.diff(levels[:, :4].mean(axis=1), prepend=levels[0, :4].mean()), 0)
    count = len(bass) // BAR
    pulse = bass[:count * BAR].reshape(count, BAR).mean(axis=0)
    count = len(levels) // BAR - 1
    change = np.array([np.mean(np.diff(_group(levels[o:], BAR)[:count], axis=0) ** 2) for o in range(BAR)])
    return int(np.argmax(change / max(change.max(), 1e-9) + 0.5 * pulse / max(pulse.max(), 1e-6)))


def _segment(bars: np.ndarray) -> list[int]:
    """Ölçüleri kendi içinde benzer parçalara ayırır; 8 ve 4 ölçülük bölümleri yeğler."""
    n, width = bars.shape
    sums = np.vstack([np.zeros(width), np.cumsum(bars, axis=0)])
    squares = np.concatenate([[0], np.cumsum((bars ** 2).sum(axis=1))])
    # Dört ölçü önceki hâline göre olağan oynama: her beat'in kendi gürültüsü.
    noise = float(np.median(np.mean((bars[4:] - bars[:-4]) ** 2, axis=1))) if n > 8 else 0
    price = 0.06 + 2 * min(noise, 0.1)
    best, back = np.full(n + 1, np.inf), np.zeros(n + 1, int)
    best[0] = 0
    for end in range(1, n + 1):
        start = np.arange(end)
        size = end - start
        odd = np.select([size % 8 == 0, size % 4 == 0, size % 2 == 0], [0, 0.02, 0.3], 0.5)
        # Baştaki ve sondaki parça eksik ölçülü olabilir.
        odd = np.where((start == 0) | (end == n), odd * 0.4, odd) + (size < 2) * 0.5
        spread = (squares[end] - squares[start] - ((sums[end] - sums[start]) ** 2).sum(axis=1) / size) / width
        cost = best[start] + spread + price + odd
        back[end] = int(np.argmin(cost))
        best[end] = cost[back[end]]
    cuts = [n]
    while cuts[-1]:
        cuts.append(int(back[cuts[-1]]))
    return cuts[::-1]


def _cluster(bars: np.ndarray, cuts: list[int]) -> list[int]:
    means = np.array([bars[a:b].mean(axis=0) for a, b in zip(cuts, cuts[1:])])
    groups: list[list[int]] = [[i] for i in range(len(means))]
    distance = np.mean((means[:, None] - means[None]) ** 2, axis=2)
    while len(groups) > 1:
        pairs = [(max(distance[i, j] for i in g for j in h), x, y)
                 for x, g in enumerate(groups) for y, h in enumerate(groups) if x < y]
        gap, x, y = min(pairs)
        if gap > SAME:
            break
        groups[x] += groups.pop(y)
    groups.sort(key=min)
    return [next(k for k, g in enumerate(groups) if i in g) for i in range(len(means))]


def _names(bars, cuts, groups, times, heatmap) -> list[str]:
    parts = list(zip(cuts, cuts[1:]))
    energy = np.array([bars[a:b].mean() for a, b in parts])
    count = len(parts)
    names = [""] * count
    full = {g: np.mean([energy[i] for i in range(count) if groups[i] == g]) for g in set(groups)}
    top = max(full.values())
    if count > 2 and parts[0][1] - parts[0][0] <= 9 and energy[0] < top - 0.15:
        names[0] = "Giriş"
    if count > 2 and parts[-1][1] - parts[-1][0] <= 17 and energy[-1] < top - 0.15:
        names[-1] = "Çıkış"

    # Nakarat: en az iki kez gelen ve diğerlerinden belirgin dolu olan bölüm. Belirgin değilse ad verilmez.
    repeats = {g for g in set(groups) if groups.count(g) > 1}
    score = {g: full[g] + _interest(g, groups, times, heatmap) for g in set(groups)}
    order = sorted(score, key=score.get, reverse=True)
    if repeats and order[0] in repeats and (len(order) == 1 or score[order[0]] - score[order[1]] > 0.1):
        names = [n if n else "Nakarat" if groups[i] == order[0] else "" for i, n in enumerate(names)]
    letters: dict[int, str] = {}
    for i in range(count):
        if not names[i]:
            names[i] = "Bölüm " + letters.setdefault(groups[i], LETTERS[len(letters) % 26])
    return names


def _interest(group, groups, times, heatmap) -> float:
    """İzlenme grafiğinde o bölümlerin genel ortalamadan farkı."""
    points = [(p["start_time"], p["value"]) for p in heatmap or [] if p.get("value") is not None]
    points = points[3:]  # ilk saniyeler herkeste yüksek
    if len(points) < 20:
        return 0.0
    inside = [v for t, v in points
              if any(times[i] <= t < times[i + 1] for i in range(len(groups)) if groups[i] == group)]
    return 0.3 * float(np.mean(inside) - np.mean([v for _, v in points])) if inside else 0.0
