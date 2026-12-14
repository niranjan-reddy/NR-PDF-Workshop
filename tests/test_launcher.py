import http.client
import os
import socket
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
        self.app = object()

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
        self.webview.create_window.assert_called_once_with("NR PDF Workshop", "http://127.0.0.1:54321")
        self.assertTrue(self.webview.settings["ALLOW_DOWNLOADS"])
        self.webview.start.assert_called_once_with()
        self.server.close.assert_called_once_with()
        self.server.task_dispatcher.shutdown.assert_called_once_with()
        self.assertEqual(os.environ["PDF_DESKTOP_MODE"], "1")
        self.assertTrue(os.path.isdir(os.environ["PDF_OUTPUT_DIR"]))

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