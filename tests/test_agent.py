"""Tests für den Agenten-Modus (ohne Modell, ohne GPU)."""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from sanebench import agent
from sanebench.cli import main

ROOT = Path(__file__).resolve().parent.parent


def _all_keys(obj):
    """Alle Objekt-Schlüssel rekursiv einsammeln."""
    keys = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            keys.add(key)
            keys |= _all_keys(value)
    elif isinstance(obj, list):
        for value in obj:
            keys |= _all_keys(value)
    return keys


class TestAgentCommand(unittest.TestCase):
    def _run(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()

    def test_agent_json_is_valid_and_complete(self):
        code, out = self._run(["agent", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("version", data)
        self.assertIn("commands", data)
        self.assertIn("rules", data)
        self.assertIn("next_steps", data)
        self.assertEqual(data["review_schema"], "review.schema.json")
        self.assertIsInstance(data["commands"], list)
        self.assertTrue(data["commands"])
        self.assertIsInstance(data["rules"], list)
        self.assertTrue(data["rules"])
        self.assertTrue(all("name" in c and "usage" in c for c in data["commands"]))

    def test_agent_text_and_plan(self):
        code, out = self._run(["agent"])
        self.assertEqual(code, 0)
        self.assertIn("detect", out)
        self.assertIn("review.schema.json", out)

        code, out = self._run(["agent", "--plan"])
        self.assertEqual(code, 0)
        self.assertIn("Dry-Run", out)

        code, out = self._run(["agent", "--plan", "--json"])
        self.assertEqual(code, 0)
        plan = json.loads(out)
        self.assertEqual(plan["mode"], "plan")
        self.assertIn("steps", plan)

    def test_agent_commands_match_cli(self):
        names = {cmd["name"] for cmd in agent.COMMANDS}
        for expected in ("models", "autotune", "load", "run", "replay",
                         "report", "publish", "verify", "agent"):
            self.assertIn(expected, names)


class TestReviewSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = ROOT / "review.schema.json"
        cls.schema = json.loads(cls.path.read_text(encoding="utf-8"))

    def test_schema_is_valid_json_and_draft07(self):
        self.assertEqual(self.schema["$schema"], "http://json-schema.org/draft-07/schema#")
        self.assertIn("findings", self.schema["properties"])
        self.assertIn("run_id", self.schema["required"])
        self.assertIn("model", self.schema["required"])
        self.assertIn("findings", self.schema["required"])

    def test_finding_fields(self):
        item = self.schema["properties"]["findings"]["items"]
        self.assertEqual(set(item["required"]),
                         {"item", "category", "verdict", "evidence", "recommendation", "confidence"})
        self.assertEqual(set(item["properties"]["verdict"]["enum"]),
                         {"harness", "test", "model", "unclear"})
        self.assertEqual(item["properties"]["confidence"]["minimum"], 0)
        self.assertEqual(item["properties"]["confidence"]["maximum"], 1)

    def test_no_score_field(self):
        keys = {key.lower() for key in _all_keys(self.schema)}
        self.assertNotIn("score", keys)
        # Auch keine Varianten wie overall_score/soft_score.
        self.assertFalse(any("score" in key for key in keys), sorted(keys))


if __name__ == "__main__":
    unittest.main()
