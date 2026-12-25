"""Bir kez inen sesleri ve onlardan hazırlananları saklar; aynı video ikinci kez indirilmez."""
from __future__ import annotations

import json
import shutil
import threading
from collections import defaultdict
from pathlib import Path
from typing import Callable

KEEP = 12  # her türden tutulan dosya
KEEP_VIDEOS = 20
LARGEST = 60_000_000  # bayt; saatlik karışımlar saklanmaz
INFO = ("title", "channel", "uploader", "description", "duration")


class Store:
    def __init__(self, folder: Path):
        self.folder = folder
        self._lock = threading.Lock()
        self._busy: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def get(self, video: str) -> Path | None:
        """Videonun saklanan sesi."""
        return next(self.folder.glob(f"video-{video}.*"), None)

    def bring(self, video: str, folder: Path, fetch: Callable[[Path], tuple[dict, Path]]) -> tuple[dict, Path]:
        """Videonun bilgisini ve sesini folder'a getirir. Aynı video o sırada iniyorsa bitmesini bekler."""
        with self._lock:
            busy = self._busy[video]
        with busy:
            try:
                kept = self.get(video)
                if kept:
                    info = json.loads(self._info(video).read_text(encoding="utf-8"))
                    return info, Path(shutil.copyfile(kept, folder / f"source{kept.suffix}"))
            except (OSError, ValueError):
                pass  # silinmiş veya bozuk: yeniden iner
            info, source = fetch(folder)
            try:
                self._keep(video, info, source)
            except OSError:
                pass  # disk dolu olabilir; ses yine de indi
            return info, source

    def _info(self, video: str) -> Path:
        return self.folder / f"bilgi-{video}.json"

    def _keep(self, video: str, info: dict, source: Path) -> None:
        if source.stat().st_size > LARGEST:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = self.folder / f"{threading.get_ident()}.part"
        try:
            partial.write_text(json.dumps({k: info.get(k) for k in INFO}, ensure_ascii=False), encoding="utf-8")
            partial.replace(self._info(video))
            shutil.copyfile(source, partial)
            partial.replace(self.folder / f"video-{video}{source.suffix}")
        finally:
            partial.unlink(missing_ok=True)
        self.prune()

    def prune(self) -> None:
        kinds = defaultdict(list)
        for f in self.folder.iterdir():
            try:
                kinds[f.name.partition("-")[0]].append((f.stat().st_mtime, f))
            except OSError:
                pass
        for kind, files in kinds.items():
            files.sort(key=lambda x: x[0], reverse=True)
            for _, f in files[KEEP_VIDEOS if kind in ("video", "bilgi") else KEEP:]:
                try:
                    f.unlink()
                except OSError:
                    pass  # başka bir pencere kullanıyor
