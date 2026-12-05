"""Tests für den GUI-Sprachumschalter (?lang, Cookie, DE/EN-Navigation)."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from sanebench import config, ui


class TestUII18n(unittest.TestCase):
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

    def _get(self, path: str, cookie: str | None = None):
        req = urllib.request.Request(self.base + path)
        if cookie:
            req.add_header("Cookie", cookie)
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def test_nav_de(self):
        code, _, body = self._get("/?lang=de")
        self.assertEqual(code, 200)
        self.assertIn("Läufe".encode("utf-8"), body)
        self.assertIn(b'<a class="lang on" href="/?lang=de"><b>DE</b></a>', body)
        self.assertIn(b'href="/?lang=en"', body)

    def test_nav_en(self):
        code, _, body = self._get("/?lang=en")
        self.assertEqual(code, 200)
        self.assertIn(b">Runs<", body)
        self.assertNotIn("Läufe".encode("utf-8"), body)

    def test_cookie_set_on_lang_param(self):
        code, headers, _ = self._get("/?lang=de")
        self.assertEqual(code, 200)
        cookies = headers.get_all("Set-Cookie") or []
        self.assertTrue(any("sanebench_lang=de" in c for c in cookies), cookies)
        self.assertTrue(any("Path=/" in c for c in cookies), cookies)
        self.assertTrue(any("SameSite=Lax" in c for c in cookies), cookies)

    def test_cookie_resolution(self):
        code, _, body = self._get("/", cookie="sanebench_lang=de")
        self.assertEqual(code, 200)
        self.assertIn("Läufe".encode("utf-8"), body)

    def test_query_beats_cookie(self):
        code, _, body = self._get("/?lang=en", cookie="sanebench_lang=de")
        self.assertEqual(code, 200)
        self.assertIn(b">Runs<", body)
        self.assertNotIn("Läufe".encode("utf-8"), body)

    def test_api_runs_neutral(self):
        code_de, _, body_de = self._get("/api/runs?lang=de")
        code_en, _, body_en = self._get("/api/runs?lang=en")
        self.assertEqual((code_de, code_en), (200, 200))
        self.assertEqual(json.loads(body_de), json.loads(body_en))

    def test_invalid_lang_falls_back(self):
        code, _, body = self._get("/?lang=xx")
        self.assertEqual(code, 200)
        self.assertIn(b"SANEBench", body)

    def test_all_pages_both_languages(self):
        paths = ("/", "/setup", "/autotune", "/publish")
        with mock.patch.object(config, "STUDIO_URL", "http://127.0.0.1:9"):
            for lang in ("de", "en"):
                for path in paths:
                    sep = "&" if "?" in path else "?"
                    code, _, body = self._get(f"{path}{sep}lang={lang}")
                    self.assertEqual(code, 200, f"{path} ({lang})")
                    self.assertIn(b"SANEBench", body)


if __name__ == "__main__":
    unittest.main()
