import http.client
import os
import socket
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from webview.event import Event

from build_windows import launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"LOCALAPPDATA": self.directory.name}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.server = Mock(effective_port=54321)
        self.webview = SimpleNamespace(settings={}, create_window=Mock(), start=Mock())
        self.webview.create_window.return_value.events = SimpleNamespace(closing=Event(None, True))
        self.app = SimpleNamespace(config={})

    def run_launcher(self):
        with patch("build_windows.launcher.create_app", return_value=self.app), \
             patch("build_windows.launcher.create_server", return_value=self.server) as create_server, \
             patch("build_windows.launcher.webview", self.webview), \
             patch.object(launcher.threading, "Thread") as thread:
            launcher.main()
        return create_server, thread

    def test_window_lifecycle_and_downloads(self):
        create_server, thread = self.run_launcher()
        create_server.assert_called_once_with(self.app, host="127.0.0.1", port=0, threads=4)
        thread.assert_called_once_with(target=self.server.run, daemon=True)
        thread.return_value.start.assert_called_once_with()
        self.webview.create_window.assert_called_once_with(
            "NR PDF Workshop", "http://127.0.0.1:54321", width=1200, height=780, maximized=True
        )
        self.assertTrue(self.webview.settings["ALLOW_DOWNLOADS"])
        self.webview.start.assert_called_once_with()
        self.server.close.assert_called_once_with()
        self.server.task_dispatcher.shutdown.assert_called_once_with()
        self.assertEqual(os.environ["PDF_DESKTOP_MODE"], "1")
        self.assertTrue(os.path.isdir(os.environ["PDF_OUTPUT_DIR"]))

    def test_window_state_round_trip_and_exit_callback(self):
        window = self.webview.create_window.return_value
        window.native.WindowState = "Normal"
        window.native.Width = 1050
        window.native.Height = 730
        window.native._scale = 1
        self.run_launcher()
        self.app.config["DESKTOP_SHUTDOWN"]()
        window.destroy.assert_called_once_with()
        window.events.closing.set()
        self.run_launcher()
        self.assertEqual(self.webview.create_window.call_args.kwargs,
                         {"width": 1050, "height": 730, "maximized": False})

    def test_invalid_state_defaults_to_maximized(self):
        path = os.path.join(self.directory.name, "state.json")
        with open(path, "w", encoding="utf-8") as state:
            state.write('{"width": -1, "height": 10, "maximized": false}')
        self.assertEqual(launcher.load_window_state(path), (1200, 780, True))

    def test_maximized_window_saves_restore_bounds_in_logical_pixels(self):
        path = os.path.join(self.directory.name, "state.json")
        native = SimpleNamespace(WindowState="Maximized", _scale=1.5,
                                 RestoreBounds=SimpleNamespace(Width=1500, Height=1050))
        launcher.save_window_state(SimpleNamespace(native=native), path)
        self.assertEqual(launcher.load_window_state(path), (1000, 700, True))

    def test_server_closed_if_window_fails(self):
        self.webview.start.side_effect = RuntimeError("window failed")
        with self.assertRaisesRegex(RuntimeError, "window failed"):
            self.run_launcher()
        self.server.close.assert_called_once_with()
        self.server.task_dispatcher.shutdown.assert_called_once_with()

    def test_real_server_stops_after_window_closes(self):
        ports = []
        def app(_environ, start_response):
            start_response("200 OK", [("Content-Type", "text/plain")])
            return [b"ready"]
        app.config = {}

        def window_loop():
            url = self.webview.create_window.call_args.args[1]
            port = int(url.rsplit(":", 1)[1])
            ports.append(port)
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                connection.request("GET", "/")
                self.assertEqual(connection.getresponse().read(), b"ready")
            finally:
                connection.close()

        self.webview.start.side_effect = window_loop
        with patch("build_windows.launcher.create_app", return_value=app), \
             patch("build_windows.launcher.webview", self.webview):
            launcher.main()
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", ports[0]), timeout=1)


if __name__ == "__main__":
    unittest.main()