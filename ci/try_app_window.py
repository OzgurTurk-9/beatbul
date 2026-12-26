"""Tries the app window with the real YouTube: does the embedded player answer, and can channels be read?"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
import webview

import login
from server import Server

problems = []


def until(window, script, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = window.run_js(script)
        except Exception as exc:
            value = None
            print("while waiting:", exc)
        if value:
            return value
        time.sleep(1)
    return None


def try_all(app, youtube):
    until(app, "document.querySelector('#search') && 1", 30)
    app.run_js("document.querySelector('#query').value = 'boom bap type beat'; document.querySelector('#search').requestSubmit(); 1")
    if not until(app, "document.querySelectorAll('.card').length", 60):
        problems.append("no search results")
    else:
        app.run_js("document.querySelector('.card .cover').click(); 1")
        ready = until(app, "player.ready && 1", 40)
        # Is it one blocked video, or is all playback blocked?
        for index in range(-1, 6):  # -1: YouTube's own sample video
            app.run_js("listen({id: 'M7lc1UVf-VE', title: 'sample', channel: '', duration: 0}); 1" if index < 0 else f"listen(shown[{index}]); 1")
            time.sleep(6)
            print(index, json.dumps(app.run_js("({ ...player, id: current?.id })")))
        state = app.run_js("({ ...player, note: document.querySelector('#now-meta').textContent })")
        print("player:", json.dumps(state, ensure_ascii=False))
        if not ready:
            problems.append("the embedded player did not answer")

    channels = until(youtube, f"(() => {{ const r = {login.COLLECT}; return Object.keys(r.found).length ? r : null }})()", 40)
    print("channels:", youtube.get_current_url(), json.dumps(channels, ensure_ascii=False)[:700])
    if not channels:
        problems.append("channels could not be read")
    youtube.load_url(login.LOGIN)
    time.sleep(8)
    print("sign-in page:", youtube.get_current_url(), "|", youtube.run_js("document.body.innerText.slice(0, 300)"))


def main():
    server = Server(Path(tempfile.mkdtemp()) / "settings.json")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = webview.create_window("app", server.url)
    youtube = webview.create_window("channels", "https://www.youtube.com/results?search_query=type+beat&sp=EgIQAg%3D%3D")

    def work():
        try:
            try_all(app, youtube)
        except Exception as exc:
            problems.append(repr(exc))
        print("Problems:", problems or "none", flush=True)
        os._exit(bool(problems))

    threading.Timer(240, lambda: (print("timeout", flush=True), os._exit(1))).start()
    webview.start(work)


if __name__ == "__main__":
    main()
