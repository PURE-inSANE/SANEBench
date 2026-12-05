"""Tests für den Agentic-Ablauf (Orchestrator/Worker) – ohne Netz und Modell."""
import json
import unittest

from sanebench.agentic import (
    build_integration_prompt,
    build_orchestrator_prompt,
    build_worker_prompt,
    parse_plan,
    run_agentic,
)
from sanebench.runner import aggregate, run_attempt, run_test
from sanebench.studio import ChatResult


def plan(*goals: str) -> str:
    return json.dumps({"subtasks": [
        {"id": f"s{i}", "goal": goal} for i, goal in enumerate(goals, 1)
    ]})


class ScriptedChat:
    """Fake-Chat: gibt der Reihe nach Antworten aus, zeichnet Aufrufe auf."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages, max_tokens=0, temperature=0.0):
        self.calls.append({"messages": list(messages), "max_tokens": max_tokens,
                           "temperature": temperature})
        reply = self.replies.pop(0) if self.replies else ""
        if isinstance(reply, Exception):
            raise reply
        return {"text": reply,
                "usage": {"prompt_tokens": 5, "completion_tokens": 10,
                          "total_tokens": 15}}


class FakeStudio:
    """Minimaler Studio-Ersatz: nur ``chat``, keine Netzwerkaufrufe."""

    def __init__(self, replies):
        self.script = ScriptedChat(replies)

    def chat(self, messages, **kwargs):
        response = self.script(messages, max_tokens=kwargs.get("max_tokens", 0),
                               temperature=kwargs.get("temperature", 0.0))
        return ChatResult(text=response["text"], usage=response["usage"])


class TestParsePlan(unittest.TestCase):
    def test_valid_json(self):
        parsed = parse_plan(plan("Projektion", "Voxel", "PNG"))
        self.assertEqual([s["id"] for s in parsed["subtasks"]], ["s1", "s2", "s3"])
        self.assertEqual(parsed["subtasks"][1]["goal"], "Voxel")

    def test_codeblock_with_prose(self):
        text = "Hier der Plan:\n```json\n" + plan("A", "B") + "\n```\nFertig."
        parsed = parse_plan(text)
        self.assertEqual(len(parsed["subtasks"]), 2)

    def test_too_many_subtasks_are_capped(self):
        parsed = parse_plan(plan("a", "b", "c", "d", "e", "f"), max_subtasks=4)
        self.assertIsNotNone(parsed)
        self.assertEqual(len(parsed["subtasks"]), 4)

    def test_duplicate_and_missing_ids_become_unique(self):
        text = json.dumps({"subtasks": [
            {"id": "s1", "goal": "a"},
            {"id": "s1", "goal": "b"},
            {"goal": "c"},
        ]})
        parsed = parse_plan(text)
        ids = [s["id"] for s in parsed["subtasks"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 3)

    def test_garbage_returns_none(self):
        self.assertIsNone(parse_plan("kein JSON, nur Prosa"))
        self.assertIsNone(parse_plan(""))
        self.assertIsNone(parse_plan('{"subtasks": []}'))
        self.assertIsNone(parse_plan('{"subtasks": [{"goal": ""}]}'))


class TestPrompts(unittest.TestCase):
    def test_orchestrator_asks_for_json_only(self):
        prompt = build_orchestrator_prompt("Baue X", "Nur Code")
        self.assertIn("Orchestrator", prompt)
        self.assertIn('"subtasks"', prompt)
        self.assertIn("Nur Code", prompt)
        self.assertIn("Baue X", prompt)

    def test_worker_gets_goal_and_context(self):
        prompt = build_worker_prompt("Gesamt", {"id": "s2", "goal": "Teil B"},
                                     "### s1\nCode A")
        self.assertIn("Gesamt", prompt)
        self.assertIn("Teil B", prompt)
        self.assertIn("Code A", prompt)

    def test_integration_merges_contributions(self):
        prompt = build_integration_prompt("Gesamt", {"s1": "TEIL-A", "s2": "TEIL-B"})
        self.assertIn("TEIL-A", prompt)
        self.assertIn("TEIL-B", prompt)
        self.assertIn("EINEM", prompt)


class TestRunAgentic(unittest.TestCase):
    def test_plan_workers_integration(self):
        chat = ScriptedChat([plan("Projektion", "Voxel", "PNG"),
                             "w1", "w2", "w3", "FINAL"])
        out = run_agentic(chat, {"prompt": "Baue Pagode"}, max_subtasks=4,
                          max_rounds=2)
        self.assertEqual(out["final_text"], "FINAL")
        self.assertEqual(len(out["workers"]), 3)
        self.assertEqual(out["rounds"], 1)
        self.assertEqual(out["calls"], 5)
        self.assertFalse(out["degraded"])
        self.assertIsNone(out["error"])
        self.assertEqual(out["usage"]["completion_tokens"], 50)
        self.assertEqual([s["id"] for s in out["plan"]["subtasks"]],
                         ["s1", "s2", "s3"])

    def test_invalid_plan_gets_one_repair(self):
        chat = ScriptedChat(["kein json", plan("Nur eins"), "w", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_subtasks=4)
        self.assertEqual(out["final_text"], "FINAL")
        self.assertEqual(out["calls"], 4)
        self.assertFalse(out["degraded"])

    def test_invalid_plan_twice_degrades_without_crash(self):
        chat = ScriptedChat(["nein", "immer noch kein json", "w", "FINAL"])
        out = run_agentic(chat, {"prompt": "Gesamtaufgabe"})
        self.assertTrue(out["degraded"])
        self.assertEqual(len(out["plan"]["subtasks"]), 1)
        self.assertEqual(out["plan"]["subtasks"][0]["goal"], "Gesamtaufgabe")
        self.assertEqual(out["calls"], 4)
        self.assertTrue(out["errors"])

    def test_budget_caps_workers(self):
        chat = ScriptedChat([plan("a", "b", "c", "d"), "w1", "w2", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_subtasks=2)
        self.assertEqual(len(out["workers"]), 2)
        self.assertEqual(out["calls"], 4)

    def test_worker_error_is_collected(self):
        chat = ScriptedChat([plan("a", "b", "c"), "w1",
                             RuntimeError("Worker kaputt"), "w3", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"})
        self.assertEqual(out["final_text"], "FINAL")
        self.assertTrue(any(e["step"] == "worker:s2" for e in out["errors"]))
        self.assertIn("w1", out["final_text"] + str(chat.calls[-1]["messages"]))
        self.assertIn("w3", str(chat.calls[-1]["messages"]))

    def test_validate_triggers_exactly_one_repair(self):
        chat = ScriptedChat([plan("Teil"), "w", "SCHLECHT", "GUT"])
        rounds = []

        def validate(text):
            rounds.append(text)
            return text == "GUT"

        out = run_agentic(chat, {"prompt": "X"}, max_rounds=2, validate=validate)
        self.assertEqual(out["final_text"], "GUT")
        self.assertEqual(out["rounds"], 2)
        self.assertEqual(out["calls"], 4)
        self.assertEqual(rounds, ["SCHLECHT", "GUT"])

    def test_validate_rejection_is_bounded(self):
        chat = ScriptedChat([plan("Teil"), "w", "A", "B", "C"])
        out = run_agentic(chat, {"prompt": "X"}, max_rounds=2,
                          validate=lambda text: False)
        self.assertEqual(out["rounds"], 2)
        self.assertEqual(out["final_text"], "B")
        self.assertEqual(out["calls"], 4)


class TestRunnerAgentic(unittest.TestCase):
    FINAL = "PAGODE als Code"

    def _item(self, agentic: bool) -> dict:
        item = {
            "id": "agentic-test",
            "category": "visual",
            "prompt": "Baue eine Pagode",
            "params": {"max_tokens": 200},
            "checks": [{"contains": "PAGODE"}],
        }
        if agentic:
            item["agentic"] = {"max_subtasks": 3, "max_rounds": 2}
        return item

    def test_agentic_item_reaches_checks(self):
        studio = FakeStudio([plan("A", "B", "C"), "w1", "w2", "w3", self.FINAL])
        res = run_attempt(studio, "fake/model", self._item(True), "visual", 1)
        self.assertEqual(res["score"], 1.0)
        self.assertTrue(all(c["passed"] for c in res["checks"]))
        self.assertIn("agentic", res)
        self.assertEqual(res["agentic"]["calls"], 5)
        self.assertEqual(res["agentic"]["tokens"], 50)
        self.assertEqual(len(res["agentic"]["plan"]["subtasks"]), 3)
        self.assertFalse(res["agentic"]["degraded"])

    def test_overall_unchanged_with_same_final_text(self):
        agentic = run_test(
            FakeStudio([plan("A", "B", "C"), "w1", "w2", "w3", self.FINAL]),
            "fake/model", self._item(True), "coding", 1)
        plain = run_test(
            FakeStudio([self.FINAL]),
            "fake/model", self._item(False), "coding", 1)
        self.assertNotIn("agentic", plain)
        self.assertIn("agentic", agentic)
        self.assertEqual(agentic["score"], plain["score"])
        self.assertEqual(aggregate([agentic])["overall"],
                         aggregate([plain])["overall"])

    def test_agentic_not_in_scores(self):
        studio = FakeStudio([plan("A"), "w1", "FALSCH"])
        res = run_attempt(studio, "fake/model", self._item(True), "visual", 1)
        self.assertEqual(res["score"], 0.0)
        self.assertTrue(res["agentic"]["calls"])


if __name__ == "__main__":
    unittest.main()
