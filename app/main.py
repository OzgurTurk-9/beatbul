"""The Beatbul window."""
import sys
import threading
import time
import webbrowser

from server import UI, Server


def main():
    server = Server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.channels.keep_synced()  # not in the plugin: the hidden window takes the keyboard for a moment
    try:
        import webview
        if sys.platform == "win32":
            # Otherwise the taskbar groups the window under Python and shows its icon.
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Beatbul")
        window = webview.create_window("Beatbul", server.url, width=1280, height=820,
                              min_size=(720, 520), background_color="#0f1012")

        def pick_folder(current):
            start = str(current) if current.is_dir() else ""
            chosen = window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
            return chosen[0] if chosen else None

        server.pick_folder = pick_folder
        webview.start(icon=str(UI / "beatbul.ico"))
    except Exception:
        # If the window component fails, use the browser and exit some time after the page is closed.
        server.pick_folder = None
        webbrowser.open(server.url)
        server.last_seen = time.monotonic()
        while time.monotonic() - server.last_seen < 300:
            time.sleep(5)
    server.jobs.close()


if __name__ == "__main__":
    main()
