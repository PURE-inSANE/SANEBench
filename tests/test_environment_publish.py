"""Umgebungs-Details veröffentlichen: Redaktion, Vorschau, Edit, Zwei-Hash-Schutz.

Kein Netz, kein Modell: nur Dateien, Zip-Prüfung und lokale HTTP-Endpunkte.
"""
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from sanebench import bundle, cli, config, environment, leaderboard, ui

SECRET = "sk-PUBLISH-TEST-SECRET-987654"

CLEAN = {
    "harness": {"name": "sanebench", "version": "test", "python": "3.12",
                "platform": "Test-Platform"},
    "agents": [{"id": "implementer", "prompt_sha256": "00", "lines": 3}],
}

DIRTY = {
    "harness": {"name": "sanebench", "version": "test", "python": "3.12",
                "platform": "Test-Platform"},
    "plugins": [{"id": "p", "note": "apiKey: " + SECRET}],
}


def _write_run(root: Path, run_id: str = "run-env", raw: dict | None = None,
               mode: str = "details") -> Path:
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    env_hash = environment.fingerprint(raw) if raw is not None else None
    summary = {
        "run_id": run_id,
        "model": "Test-Modell",
        "meta": {"environment_mode": mode, "environment_hash": env_hash,
                 "started": "2026-12-05 10:00:00"},
        "aggregate": {"overall": 0.5, "tests": 0},
        "results": [],
    }
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    (run_dir / "manifest.json").write_text(
        json.dumps({"run_id": run_id, "model": "Test-Modell"}, ensure_ascii=False),
        encoding="utf-8")
    if raw is not None:
        (run_dir / environment.RAW_NAME).write_text(
            json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir


def _zip_names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def _rewrite_zip(src: Path, dst: Path, name: str, blob: bytes) -> None:
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == name:
                data = blob
            zout.writestr(info, data)


class TestPrepareShared(unittest.TestCase):
    def test_secret_is_critical_and_masked(self):
        prepared = environment.prepare_shared(DIRTY)
        self.assertTrue(prepared["critical"])
        blob = json.dumps(prepared["data"], ensure_ascii=False)
        self.assertNotIn(SECRET, blob)
        self.assertIn("[REDACTED]", blob)
        self.assertTrue(any(f["severity"] == "critical"
                            for f in prepared["findings"]))
        self.assertNotIn(SECRET, json.dumps(prepared["findings"]))

    def test_warning_only_for_script_and_javascript(self):
        for value in ("javascript:alert(1)", "<script>alert(1)</script>"):
            prepared = environment.prepare_shared({"note": value})
            self.assertFalse(prepared["critical"], value)
            self.assertTrue(prepared["findings"], value)
            self.assertTrue(all(f["severity"] == "warning"
                                for f in prepared["findings"]), value)

    def test_clean_data_has_no_findings(self):
        prepared = environment.prepare_shared(CLEAN)
        self.assertFalse(prepared["critical"])
        self.assertEqual(prepared["findings"], [])
        self.assertEqual(prepared["data"], CLEAN)


class _RunCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "results"
        self.root.mkdir()
        patcher = mock.patch.object(config, "RESULTS_DIR", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()


class TestPublishPreviewAndEdit(_RunCase):
    def test_preview_masks_and_exits_zero(self):
        _write_run(self.root, raw=DIRTY)
        code, out = self._cli("publish", "run-env", "--preview")
        self.assertEqual(code, 0)
        self.assertNotIn(SECRET, out)
        self.assertIn("[REDACTED]", out)
        self.assertIn("Funde", out)

    def test_edit_env_writes_shared_file(self):
        run_dir = _write_run(self.root, raw=DIRTY)
        code, out = self._cli("publish", "run-env", "--edit-env")
        self.assertEqual(code, 0)
        shared = run_dir / environment.SHARED_NAME
        self.assertTrue(shared.is_file())
        self.assertIn(str(shared), out)
        data = json.loads(shared.read_text(encoding="utf-8"))
        self.assertNotIn(SECRET, json.dumps(data))
        # Original bleibt unverändert.
        raw = json.loads((run_dir / environment.RAW_NAME).read_text(encoding="utf-8"))
        self.assertIn(SECRET, json.dumps(raw))


class TestPublishDetails(_RunCase):
    def test_details_with_critical_aborts_without_bundle(self):
        _write_run(self.root, raw=DIRTY)
        code, out = self._cli("publish", "run-env", "--share-env", "details")
        self.assertEqual(code, 1)
        self.assertIn("--without-env", out)
        self.assertFalse((self.root / "run-env.zip").exists())

    def test_without_env_publishes_run_without_details(self):
        _write_run(self.root, raw=DIRTY)
        code, out = self._cli("publish", "run-env", "--without-env")
        self.assertEqual(code, 0, out)
        path = self.root / "run-env.zip"
        names = _zip_names(path)
        self.assertNotIn("environment.json", names)
        self.assertNotIn(environment.RAW_NAME, names)
        self.assertIn("summary.json", names)
        ok, problems = bundle.verify_bundle(path)
        self.assertTrue(ok, problems)

    def test_use_shared_bundle_has_both_hashes(self):
        run_dir = _write_run(self.root, raw=DIRTY)
        code, _ = self._cli("publish", "run-env", "--edit-env")
        self.assertEqual(code, 0)
        code, out = self._cli("publish", "run-env", "--share-env", "details",
                              "--use-shared")
        self.assertEqual(code, 0, out)
        path = self.root / "run-env.zip"
        self.assertIn("environment.json", _zip_names(path))
        with zipfile.ZipFile(path) as archive:
            checksums = json.loads(archive.read("checksums.json"))
            manifest = json.loads(archive.read("manifest.json"))
            data = json.loads(archive.read("environment.json"))
        self.assertEqual(checksums["environment_mode"], "details")
        self.assertEqual(checksums["environment_shared_hash"],
                         environment.fingerprint(data))
        self.assertTrue(checksums["environment_hash"])
        self.assertEqual(manifest["environment_shared_hash"],
                         checksums["environment_shared_hash"])
        self.assertEqual(manifest["environment_hash"],
                         checksums["environment_hash"])
        self.assertEqual(data, json.loads(
            (run_dir / environment.SHARED_NAME).read_text(encoding="utf-8")))
        code, out = self._cli("verify", str(path))
        self.assertEqual(code, 0, out)

    def test_manipulated_environment_json_fails_verify(self):
        _write_run(self.root, raw=CLEAN)
        code, out = self._cli("publish", "run-env", "--share-env", "details")
        self.assertEqual(code, 0, out)
        original = self.root / "run-env.zip"
        changed = self.root / "changed.zip"
        blob = json.dumps({"harness": {"name": "manipuliert"}},
                          ensure_ascii=False).encode("utf-8")
        _rewrite_zip(original, changed, "environment.json", blob)
        ok, problems = bundle.verify_bundle(changed)
        self.assertFalse(ok)
        self.assertTrue(any("environment.json" in p or "Hash" in p
                            for p in problems), problems)

    def test_details_without_warning_confirmation_aborts(self):
        _write_run(self.root, raw={"harness": {"name": "sanebench"},
                                   "note": "javascript:alert(1)"})
        code, out = self._cli("publish", "run-env", "--share-env", "details")
        self.assertEqual(code, 1)
        self.assertIn("--yes", out)
        code, out = self._cli("publish", "run-env", "--share-env", "details", "--yes")
        self.assertEqual(code, 0, out)


class TestEnvironmentUI(_RunCase):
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

    def _request(self, path: str, payload: dict | None = None,
                 method: str = "GET") -> tuple[int, dict]:
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_get_environment_returns_redacted_and_findings(self):
        _write_run(self.root, raw=DIRTY)
        code, data = self._request("/api/environment/run-env")
        self.assertEqual(code, 200)
        self.assertTrue(data["critical"])
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertEqual(data["environment_hash"],
                         environment.fingerprint(DIRTY))
        self.assertIn("environment_shared_hash", data)

    def test_post_environment_saves_and_rescans(self):
        run_dir = _write_run(self.root, raw=DIRTY)
        clean = {"harness": {"name": "sanebench", "version": "test"}}
        code, data = self._request("/api/environment/run-env", clean, "POST")
        self.assertEqual(code, 200)
        self.assertFalse(data["critical"])
        self.assertEqual(data["environment"], clean)
        shared = run_dir / environment.SHARED_NAME
        self.assertTrue(shared.is_file())
        self.assertEqual(json.loads(shared.read_text(encoding="utf-8")), clean)

    def test_post_environment_rejects_invalid_json(self):
        _write_run(self.root, raw=DIRTY)
        req = urllib.request.Request(
            self.base + "/api/environment/run-env", data=b"{kaputt",
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=15)
            code = 200
        except urllib.error.HTTPError as exc:
            code = exc.code
        self.assertEqual(code, 400)

    def test_publish_details_critical_returns_409(self):
        _write_run(self.root, raw=DIRTY)
        code, data = self._request("/api/publish/run-env?share_env=details",
                                   {}, "POST")
        self.assertEqual(code, 409)
        self.assertIn("options", data)
        self.assertIn("edit", data["options"])
        self.assertIn("without", data["options"])

    def test_publish_details_without_flag_succeeds(self):
        _write_run(self.root, raw=DIRTY)
        code, data = self._request(
            "/api/publish/run-env?share_env=details&without=true", {}, "POST")
        self.assertEqual(code, 200, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["environment_mode"], "fingerprint")
        self.assertNotIn("environment.json", _zip_names(Path(data["bundle"])))

    def test_publish_without_details_always_possible(self):
        _write_run(self.root, raw=DIRTY)
        code, data = self._request("/api/publish/run-env", {}, "POST")
        self.assertEqual(code, 200, data)
        self.assertTrue(data["ok"])
        self.assertNotIn("environment.json", _zip_names(Path(data["bundle"])))

    def test_publish_invalid_run_id(self):
        code, data = self._request("/api/publish/..%2Fetc", {}, "POST")
        self.assertEqual(code, 400)
        self.assertIn("error", data)


class TestLeaderboardEnvironmentBadge(unittest.TestCase):
    def test_badge_open_and_held(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_run(root, "run-open", raw=CLEAN)
            summary_path = root / "run-open" / "summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["meta"]["environment_shared_hash"] = "abc"
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            _write_run(root, "run-held", raw=CLEAN)

            entries = {e["run_id"]: e for e in leaderboard.collect_entries(root)}
            self.assertEqual(entries["run-open"]["environment_mode"], "details")
            self.assertTrue(entries["run-open"]["environment_shared"])
            self.assertTrue(entries["run-held"]["environment_mode"] == "details")
            self.assertFalse(entries["run-held"]["environment_shared"])

            page = leaderboard.render_html(leaderboard.to_json(
                leaderboard.rank(leaderboard.collect_entries(root))))
            self.assertIn("Details offengelegt", page)
            self.assertIn("Details zurückgehalten", page)
            self.assertNotIn("Test-Platform", page)


if __name__ == "__main__":
    unittest.main()
