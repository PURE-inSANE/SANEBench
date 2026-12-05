"""Tests für den Soft-Judge (ohne Netz, ohne Modell, ohne GPU)."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sanebench import judge

VALID = {"aufgabenbezug": 4, "korrektheit": 5, "klarheit": 3,
         "begruendung": "nachvollziehbar"}


class FakeStudio:
    """Minimaler Studio-Ersatz: liefert vorbereitete Texte."""

    def __init__(self, texts):
        self.texts = list(texts)
        self.calls = 0
        self.models = []

    def chat(self, messages, **kwargs):
        self.models.append(kwargs.get("model"))
        text = self.texts[self.calls % len(self.texts)]
        self.calls += 1
        return SimpleNamespace(text=text)


def _results(scores):
    return [{"id": f"item{i:02d}", "score": score}
            for i, score in enumerate(scores)]


class TestParseScores(unittest.TestCase):
    def test_valid_json(self):
        parsed = judge.parse_scores(json.dumps(VALID))
        self.assertEqual(parsed["aufgabenbezug"], 4)
        self.assertEqual(parsed["korrektheit"], 5)
        self.assertEqual(parsed["klarheit"], 3)
        self.assertEqual(parsed["begruendung"], "nachvollziehbar")

    def test_codeblock_and_prose(self):
        text = "Hier das Ergebnis:\n```json\n" + json.dumps(VALID) + "\n```\n"
        parsed = judge.parse_scores(text)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["korrektheit"], 5)

        fenced = "```\n" + json.dumps(VALID) + "\n```"
        self.assertEqual(judge.parse_scores(fenced)["klarheit"], 3)

    def test_invalid_values_return_none(self):
        for broken in (
            {"aufgabenbezug": 6, "korrektheit": 5, "klarheit": 3},
            {"aufgabenbezug": 0, "korrektheit": 5, "klarheit": 3},
            {"aufgabenbezug": "gut", "korrektheit": 5, "klarheit": 3},
            {"aufgabenbezug": True, "korrektheit": 5, "klarheit": 3},
            {"aufgabenbezug": 4, "korrektheit": 5},          # Kriterium fehlt
        ):
            self.assertIsNone(judge.parse_scores(json.dumps(broken)), broken)
        self.assertIsNone(judge.parse_scores("Bewertung: insgesamt gut"))
        self.assertIsNone(judge.parse_scores(""))
        self.assertIsNone(judge.parse_scores(None))

    def test_build_prompt_requires_json(self):
        prompt = judge.build_prompt("Schreibe X", "Antwort Y", judge.RUBRIC)
        self.assertIn("aufgabenbezug", prompt)
        self.assertIn("korrektheit", prompt)
        self.assertIn("klarheit", prompt)
        self.assertIn("Schreibe X", prompt)
        self.assertIn("Antwort Y", prompt)
        self.assertIn("JSON", prompt)
        self.assertIn(f"v{judge.RUBRIC_VERSION}", prompt)


class TestSelectItems(unittest.TestCase):
    def test_off_is_empty(self):
        self.assertEqual(judge.select_items(_results([1.0, 0.0]), "off"), [])

    def test_all(self):
        results = _results([1.0, 0.5])
        self.assertEqual(judge.select_items(results, "all"),
                         ["item00", "item01"])

    def test_failures_contains_all_failures(self):
        results = _results([1.0, 0.5, 0.0, None, 1.0])
        selected = judge.select_items(results, "failures")
        self.assertEqual(selected, ["item01", "item02"])

    def test_sample_is_deterministic_and_sized(self):
        results = _results([0.0] + [1.0] * 19)
        first = judge.select_items(results, "failures+10%", run_id="run-abc")
        second = judge.select_items(results, "failures+10%", run_id="run-abc")
        self.assertEqual(first, second)
        self.assertIn("item00", first)
        # 19 übrige → round(1,9) = 2 Stichproben
        self.assertEqual(len(first), 3)

    def test_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            judge.select_items(_results([1.0]), "bogus")


class TestJudgeSamples(unittest.TestCase):
    def test_median_and_agreement(self):
        texts = [
            json.dumps({"aufgabenbezug": 3, "korrektheit": 4, "klarheit": 4,
                        "begruendung": "ok"}),
            json.dumps({"aufgabenbezug": 4, "korrektheit": 4, "klarheit": 4,
                        "begruendung": "gut"}),
            json.dumps({"aufgabenbezug": 4, "korrektheit": 4, "klarheit": 4,
                        "begruendung": "sehr gut"}),
        ]
        studio = FakeStudio(texts)
        entry = judge.judge_local(studio, "fake-model", "Aufgabe", "Antwort", samples=3)
        self.assertEqual(entry["aufgabenbezug"], 4)
        self.assertEqual(entry["korrektheit"], 4)
        self.assertEqual(entry["klarheit"], 4)
        self.assertEqual(entry["total"], 12)
        self.assertAlmostEqual(entry["agreement"], 2 / 3, places=3)
        self.assertEqual(entry["samples"], 3)
        self.assertEqual(entry["model"], "fake-model")
        self.assertEqual(entry["rubric_version"], judge.RUBRIC_VERSION)
        self.assertTrue(all(m == "fake-model" for m in studio.models))

    def test_batch_collects_errors_without_abort(self):
        texts = [
            json.dumps(VALID),
            "kein JSON",
            json.dumps(VALID),
        ]
        studio = FakeStudio(texts)
        items = [{"id": "a", "prompt": "p", "response": "r"},
                 {"id": "b", "prompt": "p", "response": "r"},
                 {"id": "c", "prompt": "p", "response": "r"}]
        out = judge.judge_batch(studio, "fake-model", items, samples=1)
        self.assertEqual(set(out), {"a", "b", "c"})
        self.assertIn("aufgabenbezug", out["a"])
        self.assertIn("error", out["b"])
        self.assertIn("aufgabenbezug", out["c"])

    def test_cloud_without_url_is_clear_error(self):
        env = {k: v for k, v in os.environ.items() if k != "SANEBENCH_JUDGE_URL"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(judge.JudgeError):
                judge.cloud_config()
            ok, reason = judge.cloud_configured()
            self.assertFalse(ok)
            self.assertIn("SANEBENCH_JUDGE_URL", reason)
            out = judge.judge_batch(None, "cloud-model",
                                    [{"id": "a", "prompt": "p", "response": "r"}],
                                    samples=1, backend="cloud")
            self.assertIn("error", out["a"])


if __name__ == "__main__":
    unittest.main()
