"""Tests für die lokale Web-UI (Stufe 2), ohne laufendes Studio."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from sanebench import config, ui


class TestUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ui.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def _get(self, path: str) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(self.base + path, timeout=15) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def _post(self, path: str) -> tuple[int, bytes]:
        req = urllib.request.Request(self.base + path, data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def test_index(self):
        code, body = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"SANEBench", body)
        self.assertIn(b"Setup", body)

    def test_api_runs(self):
        code, body = self._get("/api/runs")
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertIn("runs", data)
        self.assertIsInstance(data["runs"], list)

    def test_setup_page_without_studio(self):
        with mock.patch.object(config, "STUDIO_URL", "http://127.0.0.1:9"):
            code, body = self._get("/setup?lang=de")
        self.assertEqual(code, 200)
        self.assertIn(b"Werkzeuge", body)
        self.assertIn(b"Pfade", body)

    def test_api_setup_without_studio(self):
        with mock.patch.object(config, "STUDIO_URL", "http://127.0.0.1:9"):
            code, body = self._get("/api/setup")
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertIn("tools", data)
        for key in ("pbcompiler", "node", "python"):
            self.assertIn(key, data["tools"])
        self.assertFalse(data["studio"]["ok"])
        self.assertIn("paths", data)

    def test_run_path_traversal(self):
        code, body = self._get("/run/../etc")
        self.assertIn(code, (400, 404))
        self.assertNotIn(b"etc", body)
        data = json.loads(body)
        self.assertIn("error", data)

    def test_publish_unknown_run(self):
        code, body = self._post("/api/publish/doesnotexist")
        self.assertEqual(code, 404)
        data = json.loads(body)
        self.assertIn("error", data)

    def test_publish_invalid_run_id(self):
        code, body = self._post("/api/publish/..%2Fetc")
        self.assertEqual(code, 400)
        data = json.loads(body)
        self.assertIn("error", data)

    def test_autotune_endpoints(self):
        code, body = self._get("/autotune")
        self.assertEqual(code, 200)
        code, body = self._get("/api/autotune")
        self.assertEqual(code, 200)
        self.assertIn("entries", json.loads(body))
        code, body = self._get("/api/autotune/status")
        self.assertEqual(code, 200)
        status = json.loads(body)
        self.assertIn("running", status)
        self.assertIn("log", status)
        self.assertFalse(status["running"])

    def test_publish_page(self):
        code, body = self._get("/publish")
        self.assertEqual(code, 200)
        self.assertIn(b"Publish", body)


if __name__ == "__main__":
    unittest.main()
