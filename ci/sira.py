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
