"""Tests für Backend-Adapter (ohne Modell, nur lokaler Stub)."""
import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sanebench.backends import parse_backend, probe


class _ModelsHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (http.server-Konvention)
        if self.path.rstrip("/") != "/v1/models":
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps({"data": [{"id": "m1"}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # Stub bleibt still
        pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TestParseBackend(unittest.TestCase):
    def test_url_only_uses_host_as_name(self):
        entry = parse_backend("http://127.0.0.1:11434/")
        self.assertEqual(entry["name"], "127.0.0.1")
        self.assertEqual(entry["url"], "http://127.0.0.1:11434")

    def test_named_backend(self):
        entry = parse_backend("ollama=http://127.0.0.1:11434")
        self.assertEqual(entry["name"], "ollama")
        self.assertEqual(entry["url"], "http://127.0.0.1:11434")

    def test_https_allowed(self):
        entry = parse_backend("remote=https://example.test/v1")
        self.assertEqual(entry["name"], "remote")
        self.assertEqual(entry["url"], "https://example.test/v1")

    def test_invalid_raises_value_error(self):
        for spec in ("", "ftp://127.0.0.1", "127.0.0.1:8888", "http://"):
            with self.assertRaises(ValueError, msg=spec):
                parse_backend(spec)


class TestProbe(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _ModelsHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_probe_ok_and_models(self):
        result = probe(self.url, timeout=3)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["models"], ["m1"])
        self.assertIsNone(result["error"])

    def test_probe_unreachable_returns_error(self):
        port = _free_port()
        result = probe(f"http://127.0.0.1:{port}", timeout=2)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["status"])
        self.assertEqual(result["models"], [])
        self.assertTrue(result["error"])


if __name__ == "__main__":
    unittest.main()
