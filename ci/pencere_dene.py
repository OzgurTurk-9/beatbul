import json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import webview

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin"); self.end_headers()
        self.wfile.write(b"<!DOCTYPE html><title>x</title><body>x")

JS = """(() => { window.err = []; window.last = {}; const f = document.createElement("iframe");
 addEventListener("message", (e) => { let d; try { d = JSON.parse(e.data) } catch { return }
   if (d.event === "onError") err.push(d.info);
   if (d.info && typeof d.info === "object") for (const k of ["playerState", "currentTime", "videoData"]) if (k in d.info) last[k] = d.info[k]; });
 f.allow = "autoplay; encrypted-media"; f.width = 400; f.height = 300; f.referrerPolicy = "strict-origin-when-cross-origin";
 f.src = "https://HOST/embed/M7lc1UVf-VE?EXTRA" + (ORIGIN ? "&origin=" + encodeURIComponent(location.origin) : ""); document.body.append(f);
 const tell = (d) => f.contentWindow.postMessage(JSON.stringify({ id: 1, channel: "widget", ...d }), "*");
 setInterval(() => { tell({ event: "listening" }); tell({ event: "command", func: "addEventListener", args: ["onError"] }); }, 500);
 setInterval(() => { tell({ event: "command", func: "mute", args: [] }); tell({ event: "command", func: "playVideo", args: [] }); }, 3000); })(); 1"""

def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), H); port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    w = webview.create_window("d", f"http://127.0.0.1:{port}/")
    def work():
        try:
            for page, host, extra, origin in [
                ("https://example.com/", "www.youtube.com", "autoplay=1&enablejsapi=1", True),
                (f"http://127.0.0.1:{port}/", "www.youtube.com", "autoplay=1&enablejsapi=1", True),
                (f"http://127.0.0.1:{port}/", "www.youtube.com", "autoplay=1&enablejsapi=1", False),
                (f"http://localhost:{port}/", "www.youtube.com", "autoplay=1&enablejsapi=1", True),
                (f"http://127.0.0.1:{port}/", "www.youtube-nocookie.com", "autoplay=1&enablejsapi=1", True),
                (f"http://127.0.0.1:{port}/", "www.youtube.com", "enablejsapi=1", True),
                ("https://example.com/", "www.youtube.com", "autoplay=1&enablejsapi=1", True)]:
                w.load_url(page); time.sleep(4)
                w.run_js(JS.replace("HOST", host).replace("EXTRA", extra).replace("ORIGIN", str(origin).lower()))
                time.sleep(13)
                print("SONUC", page[:20], host, extra, origin, json.dumps(w.run_js("({ err, last })")), flush=True)
        except Exception as e: print("SONUC hata", repr(e), flush=True)
        os._exit(0)
    threading.Timer(280, lambda: os._exit(1)).start()
    webview.start(work)
main()
