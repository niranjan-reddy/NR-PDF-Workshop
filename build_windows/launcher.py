import ctypes
import os
import sys
import threading
import traceback

import webview
from waitress.server import create_server

project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import create_app


def main():
    if os.name == "nt":
        console_window = ctypes.windll.kernel32.GetConsoleWindow()
        if console_window:
            ctypes.windll.user32.ShowWindow(console_window, 0)

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        local_app_data = os.path.join(os.path.expanduser("~"), "AppData", "Local")

    data_dir = os.path.join(local_app_data, "NR PDF Workshop")
    os.makedirs(os.path.join(data_dir, "outputs"), exist_ok=True)
    os.environ.setdefault("PDF_OUTPUT_DIR", os.path.join(data_dir, "outputs"))
    os.environ["PDF_DESKTOP_MODE"] = "1"

    server = create_server(create_app(), host="127.0.0.1", port=0, threads=4)
    try:
        threading.Thread(target=server.run, daemon=True).start()
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window("NR PDF Workshop", f"http://127.0.0.1:{server.effective_port}")
        webview.start()
    finally:
        server.close()
        server.task_dispatcher.shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        local_app_data = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        log_path = os.path.join(local_app_data, "NR PDF Workshop", "launcher.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "w", encoding="utf-8") as log:
            log.write(traceback.format_exc())
        raise
