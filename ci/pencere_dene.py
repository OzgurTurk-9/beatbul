"""Uygulama penceresini gerçek YouTube ile dener: gömülü oynatıcı yanıt veriyor mu, kanal okuma kodu çalışıyor mu."""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import webview

import giris
from server import Server

problems = []


def until(window, script, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = window.run_js(script)
        except Exception as exc:
            value = None
            print("beklerken:", exc)
        if value:
            return value
        time.sleep(1)
    return None


def try_all(app, youtube):
    until(app, "document.querySelector('#search') && 1", 30)
    app.run_js("document.querySelector('#query').value = 'boom bap type beat'; document.querySelector('#search').requestSubmit(); 1")
    if not until(app, "document.querySelectorAll('.card').length", 60):
        problems.append("arama sonucu gelmedi")
    else:
        app.run_js("document.querySelector('.card .cover').click(); 1")
        ready = until(app, "player.ready && 1", 40)
        # Tek bir kapalı video mu, yoksa bütün oynatmalar mı engelli?
        for index in range(-1, 6):  # -1: YouTube'un kendi örnek videosu
            app.run_js("listen({id: 'M7lc1UVf-VE', title: 'ornek', channel: '', duration: 0}); 1" if index < 0 else f"listen(shown[{index}]); 1")
            time.sleep(6)
            print(index, json.dumps(app.run_js("({ ...player, id: current?.id })")))
        state = app.run_js("({ ...player, note: document.querySelector('#now-meta').textContent })")
        print("oynatici:", json.dumps(state, ensure_ascii=False))
        if not ready:
            problems.append("gömülü oynatıcı yanıt vermedi")

    channels = until(youtube, f"(() => {{ const r = {giris.COLLECT}; return Object.keys(r.found).length ? r : null }})()", 40)
    print("kanal okuma:", youtube.get_current_url(), json.dumps(channels, ensure_ascii=False)[:700])
    if not channels:
        problems.append("kanallar okunamadı")
    # Karşılaştırma: aynı oynatıcı, gerçek bir https sitesinin içinde
    youtube.load_url("https://example.com/")
    time.sleep(5)
    youtube.run_js("""(() => { window.got = []; const f = document.createElement("iframe");
      addEventListener("message", (e) => { if (/onError|playerState|onReady/.test(e.data)) got.push(String(e.data).slice(0, 160)); });
      f.allow = "autoplay"; f.width = 400; f.height = 300; f.referrerPolicy = "strict-origin-when-cross-origin";
      f.src = "https://www.youtube.com/embed/M7lc1UVf-VE?autoplay=1&enablejsapi=1&origin=https://example.com"; document.body.append(f);
      const tell = (d) => f.contentWindow.postMessage(JSON.stringify({ id: 1, channel: "widget", ...d }), "*");
      setInterval(() => { tell({ event: "listening" }); tell({ event: "command", func: "addEventListener", args: ["onError"] }); }, 1000); })(); 1""")
    time.sleep(12)
    print("karsilastirma:", youtube.get_current_url(), json.dumps(youtube.run_js("got.filter((x) => /onError/.test(x)).concat(got).slice(0, 4)")))
    youtube.load_url(giris.LOGIN)
    time.sleep(8)
    print("giris sayfasi:", youtube.get_current_url(), "|", youtube.run_js("document.body.innerText.slice(0, 300)"))


def main():
    server = Server(Path(tempfile.mkdtemp()) / "ayarlar.json")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = webview.create_window("deneme", server.url)
    youtube = webview.create_window("kanallar", "https://www.youtube.com/results?search_query=type+beat&sp=EgIQAg%3D%3D")

    def work():
        try:
            try_all(app, youtube)
        except Exception as exc:
            problems.append(repr(exc))
        print("Sorunlar:", problems or "yok", flush=True)
        os._exit(bool(problems))

    threading.Timer(240, lambda: (print("zaman aşımı", flush=True), os._exit(1))).start()
    webview.start(work)


if __name__ == "__main__":
    main()
