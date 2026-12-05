"""Tests für Sprachkataloge, Fallback und Platzhalter (ohne Modell)."""
import json
import os
import unittest

from sanebench import config, i18n


def _load_keys(name: str) -> set[str]:
    path = config.ROOT / "locales" / f"{name}.json"
    return set(json.loads(path.read_text(encoding="utf-8")).keys())


class TestCatalogs(unittest.TestCase):
    def test_de_en_have_same_keys(self):
        de = _load_keys("de")
        en = _load_keys("en")
        self.assertTrue(de)
        self.assertEqual(de, en)

    def test_required_keys_present(self):
        required = {
            "models.title", "models.offload", "models.none",
            "run.starting", "run.progress", "run.summary", "run.report_paths",
            "estimate.summary", "report.missing", "publish.bundle",
            "verify.ok", "verify.fail",
            "error.studio_unreachable", "error.no_model",
        }
        self.assertLessEqual(required, _load_keys("en"))


class TestTranslation(unittest.TestCase):
    def setUp(self):
        self._old_env = os.environ.get("SANEBENCH_LANG")
        self._old_lang = i18n._language
        i18n.set_language("en")

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("SANEBENCH_LANG", None)
        else:
            os.environ["SANEBENCH_LANG"] = self._old_env
        i18n._language = self._old_lang

    def test_set_language_de(self):
        self.assertEqual(i18n.set_language("de"), "de")
        self.assertEqual(i18n.current_language(), "de")
        self.assertEqual(i18n.t("models.none"), "  (keine)")

    def test_unknown_key_returns_key(self):
        i18n.set_language("de")
        self.assertEqual(i18n.t("does.not.exist"), "does.not.exist")

    def test_placeholders_replaced(self):
        i18n.set_language("de")
        self.assertEqual(i18n.t("models.title", model="abc"), "Aktiv: abc")
        self.assertIn("Portal", i18n.t("verify.ok", bundle="Portal"))

    def test_missing_field_does_not_crash(self):
        i18n.set_language("de")
        self.assertIsInstance(i18n.t("models.title"), str)

    def test_fallback_to_en(self):
        i18n.set_language("de")
        de_catalog = i18n._catalog("de")
        saved = de_catalog.pop("verify.ok")
        try:
            expected = i18n._catalog("en")["verify.ok"].format(bundle="x")
            self.assertEqual(i18n.t("verify.ok", bundle="x"), expected)
        finally:
            de_catalog["verify.ok"] = saved


if __name__ == "__main__":
    unittest.main()
