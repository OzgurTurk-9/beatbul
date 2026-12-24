import sys, time; sys.path.insert(0, ".")
import beat_core as core
from urllib.parse import quote_plus
for name, sp in [("ilgi", ""), ("tarih", "CAISAhAB"), ("tarih2", "CAI%3D"), ("izlenme", "CAMSAhAB"), ("puan", "CAESAhAB"), ("bugun", "EgQIAhAB"), ("hafta", "EgQIAxAB"), ("ay", "EgQIBBAB"), ("yil", "EgQIBRAB"), ("ay+izlenme", "CAMSBAgEEAE%3D")]:
    for q in ["boom bap type beat"]:
        t = time.time()
        try:
            r = core._extract(f"https://www.youtube.com/results?search_query={quote_plus(q)}&sp={sp}", {"extract_flat": True, "skip_download": True, "playlist_items": "1:12", "quiet": True, "no_warnings": True, "extractor_args": {"youtubetab": {"approximate_date": [""]}}, "logger": core._Silent(), "js_runtimes": core._js_runtimes()}, download=False, failure="x")
            e = [x for x in r["entries"] if x]
            print("SIRA", name, round(time.time() - t, 1), len(e), [((round((time.time() - x["timestamp"]) / 86400, 2) if x.get("timestamp") else None), x.get("view_count"), x.get("live_status")) for x in e], flush=True)
        except Exception as x: print("SIRA", name, "HATA", str(x)[:200], flush=True)
from concurrent.futures import ThreadPoolExecutor
import kanallar
for ch in ["UC64UjJhF7_yGES6W-ElRNTQ", "UC8WbcsA6XrPABff6fRjr7Xg", "UCX6OQ3DkcsbYNE6H8uQQuVA"]:
    for kind in ("UULP", "UULF"):
        url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={kind}{ch[2:]}"
        try: v = kanallar.parse_feed(kanallar._get(url)); print("KANAL rss", ch, kind, len(v), [x["views"] for x in v][:15], flush=True)
        except Exception as x: print("KANAL rss", ch, kind, "HATA", repr(x)[:150], flush=True)
        try:
            t = time.time()
            r = core._extract(f"https://www.youtube.com/playlist?list={kind}{ch[2:]}", {"extract_flat": True, "playlist_items": "1:15", "quiet": True, "no_warnings": True, "extractor_args": {"youtubetab": {"approximate_date": [""]}}, "logger": core._Silent(), "js_runtimes": core._js_runtimes()}, download=False, failure="x")
            print("KANAL liste", ch, kind, round(time.time() - t, 1), [(x.get("view_count"), x.get("timestamp"), x.get("duration")) for x in r["entries"] if x][:15], flush=True)
        except Exception as x: print("KANAL liste", ch, kind, "HATA", str(x)[:150], flush=True)
