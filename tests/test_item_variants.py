"""Tests für Item-Varianten (prompt_en) und Fortschrittsausgabe (ohne Modell)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sanebench import config, runner
from sanebench.studio import ChatResult


class FakeStudio:
    """Minimaler Studio-Ersatz für den Runner-Pfad ohne Netzwerk/Modell."""

    def __init__(self, *args, **kwargs):
        pass

    def status(self):
        return {"active_model": "m", "model_identifier": "dummy-path",
                "context_length": 4096}

    def hardware(self):
        return {}

    def chat(self, messages, **kwargs):
        return ChatResult(text="ok")


class TestResolvePrompt(unittest.TestCase):
    def test_german_uses_prompt(self):
        item = {"prompt": "Deutsch", "prompt_en": "English"}
        self.assertEqual(runner.resolve_prompt(item, "de"), "Deutsch")

    def test_english_uses_variant(self):
        item = {"prompt": "Deutsch", "prompt_en": "English"}
        self.assertEqual(runner.resolve_prompt(item, "en"), "English")

    def test_missing_variant_falls_back(self):
        item = {"prompt": "Deutsch"}
        self.assertEqual(runner.resolve_prompt(item, "en"), "Deutsch")

    def test_empty_variant_falls_back(self):
        item = {"prompt": "Deutsch", "prompt_en": "   "}
        self.assertEqual(runner.resolve_prompt(item, "en"), "Deutsch")


class TestSuiteVariants(unittest.TestCase):
    CATEGORIES = ("instruction-format", "coding")

    def test_every_item_has_english_variant(self):
        for category in self.CATEGORIES:
            suite = config.load_suite(category)
            items = suite.get("tests") or []
            self.assertTrue(items, category)
            for item in items:
                variant = item.get("prompt_en")
                self.assertIsInstance(variant, str, item.get("id"))
                self.assertTrue(variant.strip(), item.get("id"))
                self.assertNotEqual(variant.strip(), str(item.get("prompt", "")).strip(),
                                    item.get("id"))

    def test_ids_and_checks_stay_identical(self):
        for category in self.CATEGORIES:
            suite = config.load_suite(category)
            ids = [t.get("id") for t in suite.get("tests") or []]
            self.assertEqual(len(ids), len(set(ids)), category)
            for item in suite.get("tests") or []:
                checks_before = json.dumps(item.get("checks"), sort_keys=True)
                item_id = item.get("id")
                runner.resolve_prompt(item, "en")
                self.assertEqual(item.get("id"), item_id)
                self.assertEqual(json.dumps(item.get("checks"), sort_keys=True),
                                 checks_before)

    def test_collect_tests_switches_prompt_only(self):
        de = runner.collect_tests(["instruction-format"], 1, item_lang="de")
        en = runner.collect_tests(["instruction-format"], 1, item_lang="en")
        _, de_item = de[0]
        _, en_item = en[0]
        self.assertEqual(de_item["id"], en_item["id"])
        self.assertEqual(de_item["checks"], en_item["checks"])
        self.assertEqual(de_item["prompt"], (config.load_suite("instruction-format")
                                             ["tests"][0]["prompt"]))
        self.assertEqual(en_item["prompt"],
                         config.load_suite("instruction-format")["tests"][0]["prompt_en"])


class TestValidateVariants(unittest.TestCase):
    def test_warns_on_empty_and_identical(self):
        suite = {"tests": [
            {"id": "ok", "prompt": "Deutsch", "prompt_en": "English"},
            {"id": "leer", "prompt": "Deutsch", "prompt_en": "  "},
            {"id": "gleich", "prompt": "Deutsch", "prompt_en": "Deutsch"},
        ]}
        warnings = runner.validate_prompt_variants(suite)
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("leer" in w for w in warnings))
        self.assertTrue(any("gleich" in w for w in warnings))


class TestProgressCallback(unittest.TestCase):
    def test_emit_progress_without_callback_is_silent(self):
        runner.emit_progress(None, 1, 2, "x")  # darf nicht werfen

    def test_run_calls_progress_once_per_item(self):
        calls = []
        items = [
            ("test", {"id": "a", "prompt": "A", "checks": []}),
            ("test", {"id": "b", "prompt": "B", "checks": []}),
        ]
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(runner.config, "RESULTS_DIR", Path(td)), \
                mock.patch.object(runner, "Studio", FakeStudio), \
                mock.patch.object(runner, "collect_tests", return_value=items):
            run_obj = runner.run(
                model="m",
                categories=["test"],
                log=lambda *a, **k: None,
                progress=lambda done, total, item_id: calls.append((done, total, item_id)),
            )
        self.assertEqual(calls, [(1, 2, "a"), (2, 2, "b")])
        self.assertEqual(run_obj.meta["item_lang"], "de")
        self.assertEqual([r["id"] for r in run_obj.results], ["a", "b"])

    def test_meta_records_item_lang_en(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(runner.config, "RESULTS_DIR", Path(td)), \
                mock.patch.object(runner, "Studio", FakeStudio), \
                mock.patch.object(runner, "collect_tests", return_value=[]):
            run_obj = runner.run(model="m", categories=["test"], item_lang="en",
                                 log=lambda *a, **k: None)
        self.assertEqual(run_obj.meta["item_lang"], "en")

    def test_invalid_item_lang_rejected(self):
        with self.assertRaises(SystemExit):
            runner.run(model="m", item_lang="fr", log=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
