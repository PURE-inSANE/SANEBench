"""Tests für Community-Extensions (Manifest, Loader, Filter; ohne Modell)."""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from sanebench import extensions
from sanebench.checks import run_checks
from sanebench.cli import main
from sanebench.studio import ChatResult

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "extensions" / "example" / "purebasic-hello"


class ExtensionTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def make(self, *, ext_id="acme/demo", version="1.0.0", license_="MIT",
             item_ids=("simple",), manifest_items=("items/a.yaml",),
             exec_item=False, extra_manifest=""):
        ext_dir = self.root / "author" / "demo"
        (ext_dir / "items").mkdir(parents=True)
        exec_block = "    exec:\n      runtime: purebasic\n      timeout_s: 30\n" \
            if exec_item else ""
        tests = ""
        for item_id in item_ids:
            tests += (
                f"  - id: {item_id}\n"
                f"    prompt: 'Antworte mit OK.'\n"
                f"{exec_block}"
                f"    checks:\n"
                f"      - contains: 'OK'\n"
            )
        (ext_dir / "items" / "a.yaml").write_text("tests:\n" + tests, encoding="utf-8")
        manifest = (
            f"id: {ext_id}\n"
            f"version: {version}\n"
            f"suite_range: '>=1.0,<2.0'\n"
            f"license: {license_}\n"
            f"author: {{name: 'Acme'}}\n"
            f"safety: {{exec: {'true' if exec_item else 'false'}, network: false}}\n"
            f"items:\n"
            + "".join(f"  - {p}\n" for p in manifest_items)
            + extra_manifest
        )
        (ext_dir / "manifest.yaml").write_text(manifest, encoding="utf-8")
        return ext_dir

    def _run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()


class TestLoader(ExtensionTestCase):
    def test_valid_manifest_loads(self):
        ext = extensions.load_extension(self.make())
        self.assertEqual(ext["id"], "acme/demo")
        self.assertEqual(ext["license"], "MIT")
        self.assertEqual(ext["safety"], {"exec": False, "network": False})
        self.assertEqual(len(ext["tests"]), 1)
        self.assertEqual(ext["warnings"], [])

    def test_missing_required_field_raises(self):
        ext_dir = self.make()
        manifest = (ext_dir / "manifest.yaml").read_text(encoding="utf-8")
        manifest = manifest.replace("license: MIT\n", "")
        (ext_dir / "manifest.yaml").write_text(manifest, encoding="utf-8")
        with self.assertRaises(extensions.ExtensionError) as ctx:
            extensions.load_extension(ext_dir)
        self.assertIn("license", str(ctx.exception))

    def test_path_traversal_rejected(self):
        ext_dir = self.make(manifest_items=("../x.yaml",))
        with self.assertRaises(extensions.ExtensionError) as ctx:
            extensions.load_extension(ext_dir)
        self.assertIn("verlässt", str(ctx.exception))

    def test_duplicate_item_ids_rejected(self):
        ext_dir = self.make(item_ids=("dup", "dup"))
        with self.assertRaises(extensions.ExtensionError) as ctx:
            extensions.load_extension(ext_dir)
        self.assertIn("doppelte Item-ID", str(ctx.exception))

    def test_category_and_id_prefix(self):
        ext = extensions.load_extension(self.make(item_ids=("eins", "zwei")))
        self.assertEqual(ext["tests"][0]["category"], "acme/demo")
        self.assertEqual(ext["tests"][0]["id"], "acme.demo.eins")
        self.assertEqual(ext["tests"][1]["id"], "acme.demo.zwei")
        self.assertEqual(ext["tests"][0]["_extension"]["item"], "eins")


class TestExecFilter(ExtensionTestCase):
    def test_exec_item_skipped_without_allow_untrusted(self):
        self.make(exec_item=True)
        exts, skipped = extensions.load_all(self.root, allow_untrusted=False)
        self.assertEqual(len(exts), 1)
        self.assertEqual(exts[0]["tests"], [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("--allow-untrusted", skipped[0]["reason"])

    def test_exec_item_runs_with_allow_untrusted(self):
        self.make(exec_item=True)
        exts, skipped = extensions.load_all(self.root, allow_untrusted=True)
        self.assertEqual(skipped, [])
        self.assertEqual(len(exts[0]["tests"]), 1)
        self.assertEqual(exts[0]["tests"][0]["exec"]["runtime"], "purebasic")

    def test_exec_item_without_safety_exec_skipped(self):
        ext_dir = self.make(exec_item=True)
        manifest = (ext_dir / "manifest.yaml").read_text(encoding="utf-8")
        manifest = manifest.replace("{exec: true, network: false}",
                                    "{exec: false, network: false}")
        (ext_dir / "manifest.yaml").write_text(manifest, encoding="utf-8")
        exts, skipped = extensions.load_all(self.root, allow_untrusted=True)
        self.assertEqual(exts[0]["tests"], [])
        self.assertIn("safety.exec", skipped[0]["reason"])


class TestExampleAndCli(unittest.TestCase):
    def _run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()

    def test_example_extension_loads(self):
        ext = extensions.load_extension(EXAMPLE)
        self.assertEqual(ext["id"], "example/purebasic-hello")
        self.assertTrue(ext["safety"]["exec"])
        self.assertEqual(ext["tests"][0]["id"], "example.purebasic-hello.hello")

    def test_ext_validate_example_ok(self):
        code, out = self._run_cli(["ext", "validate", str(EXAMPLE)])
        self.assertEqual(code, 0, out)
        self.assertIn("example/purebasic-hello", out)

    def test_ext_list_shows_example(self):
        code, out = self._run_cli(["ext", "list",
                                   "--root", str(ROOT / "extensions")])
        self.assertEqual(code, 0, out)
        self.assertIn("example/purebasic-hello", out)
        self.assertIn("0.1.0", out)

    def test_ext_validate_broken_returns_1(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "manifest.yaml").write_text("id: broken\n", encoding="utf-8")
            code, out = self._run_cli(["ext", "validate", td])
            self.assertEqual(code, 1)
            self.assertIn("FEHLER", out)


class TestRunIntegration(unittest.TestCase):
    def test_collect_tests_appends_extensions(self):
        from sanebench import runner

        ext = extensions.load_extension(EXAMPLE)
        tests = runner.collect_tests(["instruction-format"], 1, None, [ext])
        cats = [c for c, _ in tests]
        self.assertIn("example/purebasic-hello", cats)
        self.assertEqual(cats[-1], "example/purebasic-hello")

    def test_checks_accept_extension_item(self):
        ext = extensions.load_extension(EXAMPLE)
        test = ext["tests"][0]
        result = ChatResult(text="Hallo")
        checks = run_checks([{"contains": "Hallo"}], result, test)
        self.assertTrue(checks[0]["passed"])


if __name__ == "__main__":
    unittest.main()
