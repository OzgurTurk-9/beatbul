"""YouTube oturum penceresi: giriş yapılınca abonelikler sayfasındaki kanalları okuyup kapanır.

Şifre yalnızca Google'ın sayfasına yazılır; uygulama onu görmez. Oturum, verilen klasördeki tarayıcı profilinde kalır.
Kullanım: giris.py PROFİL_KLASÖRÜ SONUÇ_DOSYASI
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse

CHANNELS = "https://www.youtube.com/feed/channels"
LOGIN = "https://accounts.google.com/ServiceLogin?" + urlencode({
    "service": "youtube", "continue": "https://www.youtube.com/signin?" + urlencode({
        "action_handle_signin": "true", "app": "desktop", "next": "/feed/channels"})})

# YouTube'un sayfa yapısı değişebildiği için kanal kimliği ve adı taşıyan her kayda bakılır.
COLLECT = r"""(() => {
  const found = {};
  const text = (t) => typeof t === "string" ? t : t?.simpleText || t?.content || (t?.runs || []).map((r) => r.text).join("");
  const walk = (o, depth) => {
    if (!o || typeof o !== "object" || depth > 40) return;
    if (Array.isArray(o)) { for (const x of o) walk(x, depth + 1); return; }
    const id = [o.channelId, o.contentId].find((x) => /^UC[\w-]{22}$/.test(x));
    const title = text(o.title) || text(o.metadata?.lockupMetadataViewModel?.title);
    if (id && title) { found[id] = title; return; }
    for (const key in o) walk(o[key], depth + 1);
  };
  walk(window.ytInitialData?.contents, 0);
  for (const node of document.querySelectorAll("ytd-channel-renderer, ytd-rich-item-renderer, yt-lockup-view-model"))
    walk(node.data || node.rawProps?.data?.(), 0);
  window.scrollTo(0, document.documentElement.scrollHeight);
  return { logged: !!window.ytcfg?.get?.("LOGGED_IN"), found,
           more: !!document.querySelector("#contents ytd-continuation-item-renderer") };
})()"""


def watch(window, result: dict, pause: float = 1.0, patience: int = 20) -> None:
    found: dict[str, str] = {}
    quiet = 0
    while not window.events.closed.is_set():
        time.sleep(pause)
        try:
            url = urlparse(window.get_current_url() or "")
            if url.hostname != "www.youtube.com":
                continue  # kullanıcı Google'ın giriş sayfasında
            state = window.run_js(COLLECT)
        except Exception:
            continue  # sayfa değişirken komut yarıda kalabilir
        if not isinstance(state, dict) or not state.get("logged"):
            continue
        if url.path != "/feed/channels":
            window.load_url(CHANNELS)
            continue
        before = len(found)
        found.update(state["found"])
        quiet = 0 if len(found) > before else quiet + 1
        if quiet >= (patience if state.get("more") or not found else 4):
            result["channels"] = found
            window.destroy()
            return


def main() -> None:
    import webview
    profile, output = Path(sys.argv[1]), Path(sys.argv[2])
    profile.mkdir(parents=True, exist_ok=True)
    result: dict = {}
    window = webview.create_window("YouTube oturumu", LOGIN, width=1000, height=760)
    webview.start(watch, (window, result), private_mode=False, storage_path=str(profile))
    output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
