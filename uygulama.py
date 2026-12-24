"""Beat İndirici penceresi."""
import threading
import time
import webbrowser

from server import Server


def main():
    server = Server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        import webview
        window = webview.create_window("Beat İndirici", server.url, width=1280, height=820,
                              min_size=(720, 520), background_color="#0f1012")

        def pick_folder(current):
            start = str(current) if current.is_dir() else ""
            chosen = window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
            return chosen[0] if chosen else None

        server.pick_folder = pick_folder
        webview.start()
    except Exception:
        # Pencere bileşeni çalışmazsa tarayıcıda aç; sayfa kapandıktan bir süre sonra kapan.
        server.pick_folder = None
        webbrowser.open(server.url)
        server.last_seen = time.monotonic()
        while time.monotonic() - server.last_seen < 300:
            time.sleep(5)
    server.jobs.close()


if __name__ == "__main__":
    main()
