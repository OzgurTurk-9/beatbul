"""YouTube sign-in window: after sign-in it reads the channels on the subscriptions page, then closes.

The password is typed on Google's own page and never seen by the app. The session stays in the given browser profile.
Usage: login.py [--quiet] PROFILE_FOLDER RESULT_FILE
With --quiet the channels are read again in a hidden window, with the session of an earlier sign-in.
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

# YouTube's page structure changes, so every record that has a channel ID and a name is considered.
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


def watch(window, result: dict, pause: float = 1.0, patience: int = 20, limit: float | None = None) -> None:
    """With limit (seconds), nobody is there to sign in or to close the window, so it gives up by itself."""
    found: dict[str, str] = {}
    quiet = 0
    signed_out = 0
    end = time.monotonic() + limit if limit is not None else None
    while not window.events.closed.is_set():
        time.sleep(pause)
        if end is not None and (time.monotonic() > end or signed_out >= 5):
            if signed_out >= 5:
                result["signed_out"] = True
            window.destroy()
            return
        try:
            url = urlparse(window.get_current_url() or "")
            if url.hostname != "www.youtube.com":
                signed_out += url.hostname == "accounts.google.com"
                continue  # the user is on Google's sign-in page
            state = window.run_js(COLLECT)
        except Exception:
            continue  # a command can be cut off while the page changes
        if not isinstance(state, dict) or not state.get("logged"):
            signed_out += isinstance(state, dict)
            continue
        signed_out = 0
        if url.path != "/feed/channels":
            window.load_url(CHANNELS)
            continue
        before = len(found)
        found.update(state["found"])
        quiet = 0 if len(found) > before else quiet + 1
        if quiet >= (patience if state.get("more") or not found else 4):
            result.update(channels=found, complete=not state.get("more"))
            window.destroy()
            return


def main() -> None:
    import webview
    hidden = sys.argv[1] == "--quiet"
    profile, output = map(Path, sys.argv[-2:])
    profile.mkdir(parents=True, exist_ok=True)
    result: dict = {}
    # pywebview shows a hidden window for a moment, so it is also kept off the screen and away from the keyboard.
    place = {"hidden": True, "x": -8000, "y": -8000, "focus": False} if hidden else {}
    window = webview.create_window("YouTube sign-in", CHANNELS if hidden else LOGIN, width=1000, height=760, **place)
    webview.start(watch, (window, result, 1.0, 20, 120 if hidden else None), private_mode=False, storage_path=str(profile))
    output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
