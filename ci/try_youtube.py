"""A short try with the real YouTube. GitHub's machines can be blocked, so a failure here does not fail the build."""
import sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
import core
import channels

found = core.search("trap type beat 140 bpm")
print(len(found), "results;", found[0])
for sort, period in (("newest", ""), ("newest", "week"), ("views", ""), ("views", "month"), ("relevance", "year")):
    videos = core.search("trap type beat", 0, sort, period)
    print("sort:", sort, period, len(videos), [(round((time.time() - v["published"]) / 86400, 1) if v["published"] else None, v["views"]) for v in videos[:8]])
print("channel, popular:", [v["views"] for v in channels._popular("UCX6OQ3DkcsbYNE6H8uQQuVA", True)[:5]])
video = next(v for v in found if v["duration"] and v["duration"] < 300)
beat = core.download(f"https://youtu.be/{video['id']}", ["wav", "mp3"], Path(tempfile.mkdtemp()))
print("download:", [(f.name, f.stat().st_size) for f in beat.files], beat.analysis)
