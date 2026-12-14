import ctypes
import json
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


def load_window_state(path):
    try:
        with open(path, encoding="utf-8") as state_file:
            state = json.load(state_file)
        width, height, maximized = state["width"], state["height"], state["maximized"]
        if (type(width) is int and type(height) is int and type(maximized) is bool
                and 200 <= width <= 10000 and 100 <= height <= 10000):
            return width, height, maximized
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return 1200, 780, True


def save_window_state(window, path):
    native = window.native
    state = str(native.WindowState)
    bounds = native.RestoreBounds if state != "Normal" else native
    scale = getattr(native, "_scale", 1)
    width, height = int(bounds.Width / scale), int(bounds.Height / scale)
    if not (200 <= width <= 10000 and 100 <= height <= 10000):
        return
    try:
        with open(path, "w", encoding="utf-8") as state_file:
            json.dump({"width": width, "height": height, "maximized": state == "Maximized"}, state_file)
    except OSError:
        pass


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

    app = create_app()
    server = create_server(app, host="127.0.0.1", port=0, threads=4)
    try:
        threading.Thread(target=server.run, daemon=True).start()
        webview.settings["ALLOW_DOWNLOADS"] = True
        state_path = os.path.join(data_dir, "window-state.json")
        width, height, maximized = load_window_state(state_path)
        window = webview.create_window("NR PDF Workshop", f"http://127.0.0.1:{server.effective_port}",
                                       width=width, height=height, maximized=maximized)
        if window is None:
            raise RuntimeError("Desktop window initialization was cancelled")
        window.events.closing += lambda: save_window_state(window, state_path)
        app.config["DESKTOP_SHUTDOWN"] = window.destroy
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
