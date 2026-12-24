"""Gerçek YouTube ile kısa deneme. GitHub makineleri engellenebildiği için sonucu bağlayıcı değil."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import beat_core as core
from dinle import Streams

found = core.search("trap type beat 140 bpm")
print(len(found), "sonuc;", found[0])
video = next(v for v in found if v["duration"] and v["duration"] < 300)
body, content_range, kind = Streams().read(video["id"], "bytes=500000-")
print("dinleme:", len(body), content_range, kind)
beat = core.download(f"https://youtu.be/{video['id']}", ["wav", "mp3"], Path(tempfile.mkdtemp()))
print("indirme:", [(f.name, f.stat().st_size) for f in beat.files], beat.analysis)
