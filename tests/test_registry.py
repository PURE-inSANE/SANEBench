"""Tests für die statische Extensions-Registry (ohne externes Netzwerk)."""
import http.server
import io
import json
import tempfile
import threading
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

from sanebench import extensions, registry
from sanebench.cli import main


def make_extension(base: Path, *, ext_id="acme/demo", version="1.0.0",
                   exec_=False, description="Demo-Extension") -> Path:
    author, name = ext_id.split("/", 1)
    ext_dir = Path(base) / author / name
    (ext_dir / "items").mkdir(parents=True)
    (ext_dir / "items" / "a.yaml").write_text(
        "tests:\n"
        "  - id: simple\n"
        "    prompt: 'Antworte mit OK.'\n"
        "    checks:\n"
        "      - contains: 'OK'\n",
        encoding="utf-8",
    )
    (ext_dir / "manifest.yaml").write_text(
        f"id: {ext_id}\n"
        f"version: {version}\n"
        "suite_range: '>=1.0,<2.0'\n"
        "license: MIT\n"
        "author: {name: 'Acme'}\n"
        f"description: '{description}'\n"
        f"safety: {{exec: {'true' if exec_ else 'false'}, network: false}}\n"
        "items:\n"
        "  - items/a.yaml\n",
        encoding="utf-8",
    )
    (ext_dir / "README.md").write_text("Demo\n", encoding="utf-8")
    return ext_dir


def zip_directory(source: Path, *, prefix: str = "") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                rel = path.relative_to(source).as_posix()
                zf.writestr((prefix + rel) if prefix else rel, path.read_bytes())
    return buf.getvalue()


class RegistryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def _run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()


class TestDigest(RegistryTestCase):
    def test_deterministic_and_sensitive(self):
        ext_dir = make_extension(self.base)
        first = extensions.extension_digest(ext_dir)
        second = extensions.extension_digest(ext_dir)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        (ext_dir / "README.md").write_text("geändert\n", encoding="utf-8")
        self.assertNotEqual(first, extensions.extension_digest(ext_dir))

    def test_registry_reexports_digest(self):
        self.assertIs(registry.extension_digest, extensions.extension_digest)


class TestSearch(RegistryTestCase):
    def test_filter_and_sort(self):
        index = {"schema_version": 1, "extensions": [
            {"id": "zeta/one", "description": "PureBasic IO", "version": "1.0.0",
             "license": "MIT", "author": "Z", "url": "u", "sha256": "a" * 64,
             "safety": {"exec": False}},
            {"id": "alpha/two", "description": "anderes", "version": "1.0.0",
             "license": "MIT", "author": "A", "url": "u", "sha256": "b" * 64,
             "safety": {"exec": True}},
        ]}
        rows = registry.search(index)
        self.assertEqual([r["id"] for r in rows], ["alpha/two", "zeta/one"])
        self.assertEqual([r["id"] for r in registry.search(index, "purebasic")],
                         ["zeta/one"])
        self.assertEqual([r["id"] for r in registry.search(index, "ALPHA")],
                         ["alpha/two"])
        self.assertEqual(registry.search(index, "nichts"), [])


class TestInstall(RegistryTestCase):
    def test_install_local_folder(self):
        source = make_extension(self.base / "src")
        root = self.base / "target"
        result = registry.install(str(source), root)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["id"], "acme/demo")
        self.assertEqual(result["version"], "1.0.0")
        dest = root / "acme" / "demo"
        self.assertEqual(Path(result["path"]), dest)
        self.assertTrue((dest / "manifest.yaml").exists())
        self.assertEqual(extensions.load_extension(dest)["id"], "acme/demo")
        self.assertEqual(result["sha256"], extensions.extension_digest(dest))
        self.assertFalse(any(p.name.startswith(".install-") for p in root.iterdir()))

    def test_install_by_registry_id(self):
        source = make_extension(self.base / "src")
        digest = extensions.extension_digest(source)
        index = {"schema_version": 1, "extensions": [{
            "id": "acme/demo", "version": "1.0.0", "license": "MIT",
            "author": "Acme", "description": "Demo", "url": str(source),
            "sha256": digest, "safety": {"exec": False, "network": False},
        }]}
        select = registry.load_index(str(self._write_index(index)))
        result = registry.install("acme/demo", self.base / "target", index=select)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["sha256"], digest)

    def _write_index(self, index: dict) -> Path:
        path = self.base / "index.json"
        path.write_text(json.dumps(index), encoding="utf-8")
        return path

    def test_install_zip_over_local_http(self):
        source = make_extension(self.base / "src")
        served = self.base / "served"
        served.mkdir()
        (served / "demo.zip").write_bytes(zip_directory(source, prefix="demo/"))

        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **kw):
                super().__init__(*a, directory=str(served), **kw)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.addCleanup(stop)

        url = f"http://127.0.0.1:{server.server_port}/demo.zip"
        result = registry.install(url, self.base / "target")
        self.assertTrue(result["ok"], result)
        self.assertTrue((self.base / "target" / "acme" / "demo" / "manifest.yaml").exists())

    def test_evil_zip_rejected(self):
        root = self.base / "target"
        root.mkdir()
        for name in ("../evil.txt", "/abs-evil.txt", "C:/drive-evil.txt"):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(name, "boese")
            zip_path = self.base / "evil.zip"
            zip_path.write_bytes(buf.getvalue())
            result = registry.install(str(zip_path), root)
            self.assertFalse(result["ok"], name)
            self.assertIn("ZIP", result["error"])
        self.assertFalse((self.base / "evil.txt").exists())
        self.assertFalse((self.base / "abs-evil.txt").exists())
        self.assertFalse(any(p.name == "evil.txt" for p in self.base.rglob("*")))

    def test_invalid_manifest_leaves_nothing(self):
        source = make_extension(self.base / "src")
        (source / "manifest.yaml").write_text("id: broken\n", encoding="utf-8")
        root = self.base / "target"
        result = registry.install(str(source), root)
        self.assertFalse(result["ok"])
        self.assertFalse((root / "broken").exists())
        self.assertFalse(any(p.name.startswith(".install-")
                             for p in root.iterdir() if p.is_dir()))


class TestSubmitVerify(RegistryTestCase):
    def test_submit_entry_has_hash_and_safety(self):
        source = make_extension(self.base / "src", exec_=True)
        entry = registry.submit_entry(source, "Meine Demo")
        self.assertEqual(entry["id"], "acme/demo")
        self.assertEqual(entry["description"], "Meine Demo")
        self.assertEqual(entry["sha256"], extensions.extension_digest(source))
        self.assertEqual(entry["safety"], {"exec": True, "network": False})
        registry.load_index(str(self._write_index({
            "schema_version": 1, "extensions": [entry]})))

    def _write_index(self, index: dict) -> Path:
        path = self.base / "index.json"
        path.write_text(json.dumps(index), encoding="utf-8")
        return path

    def test_verify_entry_detects_hash_mismatch(self):
        source = make_extension(self.base / "src")
        root = self.base / "target"
        installed = registry.install(str(source), root)
        self.assertTrue(installed["ok"], installed)
        entry = registry.submit_entry(source)
        ok = registry.verify_entry(entry, root)
        self.assertTrue(ok["ok"], ok)
        self.assertTrue(ok["installed"])

        (root / "acme" / "demo" / "README.md").write_text("manipuliert\n",
                                                          encoding="utf-8")
        bad = registry.verify_entry(entry, root)
        self.assertFalse(bad["ok"])
        self.assertIn("SHA-256", bad["error"])

    def test_verify_entry_missing_is_not_ok(self):
        entry = registry.submit_entry(make_extension(self.base / "src"))
        result = registry.verify_entry(entry, self.base / "empty")
        self.assertFalse(result["ok"])
        self.assertFalse(result["installed"])


class TestCli(RegistryTestCase):
    def test_search_and_verify_index(self):
        source = make_extension(self.base / "src")
        entry = registry.submit_entry(source, "Demo")
        index_path = self.base / "index.json"
        index_path.write_text(json.dumps(
            {"schema_version": 1, "extensions": [entry]}), encoding="utf-8")
        root = self.base / "target"
        installed = registry.install(str(source), root)
        self.assertTrue(installed["ok"], installed)

        code, out = self._run_cli(["ext", "search", "demo",
                                   "--index", str(index_path)])
        self.assertEqual(code, 0, out)
        self.assertIn("acme/demo", out)
        self.assertIn("MIT", out)

        code, out = self._run_cli(["ext", "verify-index", "--index",
                                   str(index_path), "--root", str(root)])
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)

    def test_submit_cli_prints_json(self):
        source = make_extension(self.base / "src")
        code, out = self._run_cli(["ext", "submit", str(source),
                                   "--description", "Demo"])
        self.assertEqual(code, 0, out)
        entry = json.loads(out)
        self.assertEqual(entry["id"], "acme/demo")
        self.assertEqual(entry["description"], "Demo")


if __name__ == "__main__":
    unittest.main()
