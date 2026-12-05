"""Tests fÃ¼r die Agentic-Budgets â€“ ohne Netz und Modell, mit Fake-Chat/Uhr."""
import json
import unittest
from unittest import mock

from sanebench import estimate as estimatemod
from sanebench.agentic import run_agentic
from sanebench.runner import _agentic_deadline, aggregate, run_attempt, run_test
from sanebench.studio import ChatResult

USAGE_15 = {"prompt_tokens": 5, "completion_tokens": 10, "total_tokens": 15}


def plan(*goals: str) -> str:
    return json.dumps({"subtasks": [
        {"id": f"s{i}", "goal": goal} for i, goal in enumerate(goals, 1)
    ]})


class BudgetChat:
    """Fake-Chat: Antworten als Text oder ``(text, usage)``; zeichnet Aufrufe auf."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages, max_tokens=0, temperature=0.0):
        self.calls.append({"messages": list(messages), "max_tokens": max_tokens})
        reply = self.replies.pop(0) if self.replies else ""
        if isinstance(reply, tuple):
            text, usage = reply
        else:
            text, usage = reply, USAGE_15
        return {"text": text, "usage": dict(usage)}


class FakeClock:
    """Fake-Uhr: liefert die Werte der Reihe nach, danach den letzten erneut."""

    def __init__(self, values):
        self.values = list(values)
        self.index = 0

    def __call__(self):
        if not self.values:
            return 0.0
        value = self.values[min(self.index, len(self.values) - 1)]
        self.index += 1
        return value


class FakeStudio:
    """Minimaler Studio-Ersatz: nur ``chat``, keine Netzwerkaufrufe."""

    def __init__(self, replies):
        self.script = BudgetChat(replies)

    def chat(self, messages, **kwargs):
        response = self.script(messages, max_tokens=kwargs.get("max_tokens", 0),
                               temperature=kwargs.get("temperature", 0.0))
        return ChatResult(text=response["text"], usage=response["usage"])


class TestBudgetDeadline(unittest.TestCase):
    def test_deadline_stops_before_next_call(self):
        chat = BudgetChat([plan("A", "B"), "w1", "w2", "FINAL"])
        clock = FakeClock([0.0, 0.0, 1000.0])
        out = run_agentic(chat, {"prompt": "X"}, deadline_s=900, clock=clock)
        self.assertEqual(len(chat.calls), 1)
        self.assertEqual(out["stopped_reason"], "deadline")
        self.assertEqual(out["stopped_at"], "worker:s1")
        self.assertEqual(out["final_text"], "")
        self.assertIn("deadline", out["error"])
        self.assertIn("worker:s1", out["error"])


class TestBudgetCalls(unittest.TestCase):
    def test_max_calls_is_never_exceeded(self):
        chat = BudgetChat([plan("A", "B"), "w1", "w2", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_calls=2,
                          clock=FakeClock([0.0]))
        self.assertEqual(len(chat.calls), 2)
        self.assertEqual(out["calls"], 2)
        self.assertEqual(out["stopped_reason"], "max_calls")
        self.assertEqual(out["stopped_at"], "worker:s2")


class TestBudgetTokens(unittest.TestCase):
    def test_total_tokens_stop_after_breaching_call(self):
        big = {"prompt_tokens": 900, "completion_tokens": 100,
               "total_tokens": 30000}
        chat = BudgetChat([(plan("A", "B"), big), "w1", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_total_tokens=20000,
                          clock=FakeClock([0.0]))
        self.assertEqual(len(chat.calls), 1)
        self.assertEqual(out["stopped_reason"], "max_tokens")
        self.assertEqual(out["stopped_at"], "worker:s1")
        self.assertEqual(out["tokens_total"], 30000)
        self.assertEqual(out["remaining_budget"]["tokens"], 0)

    def test_context_stop_before_next_call(self):
        wide = {"prompt_tokens": 50000, "completion_tokens": 10,
                "total_tokens": 50010}
        chat = BudgetChat([(plan("A", "B"), wide), "w1", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_context_tokens=40000,
                          max_total_tokens=100000, clock=FakeClock([0.0]))
        self.assertEqual(len(chat.calls), 1)
        self.assertEqual(out["stopped_reason"], "max_context")
        self.assertEqual(out["stopped_at"], "worker:s1")


class TestBudgetStall(unittest.TestCase):
    def test_identical_text_twice_stalls(self):
        chat = BudgetChat([plan("A", "B", "C"), "gleich", "gleich  ", "w3", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, stalled_after=2,
                          clock=FakeClock([0.0]))
        self.assertEqual(out["stopped_reason"], "stalled")
        self.assertEqual(out["stopped_at"], "worker:s2")
        self.assertEqual(out["final_text"], "")
        self.assertEqual(len(chat.calls), 3)


class TestBudgetNormal(unittest.TestCase):
    def test_without_limits_everything_runs(self):
        chat = BudgetChat([plan("A", "B", "C"), "w1", "w2", "w3", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, clock=FakeClock([0.0, 0.0]))
        self.assertIsNone(out["stopped_reason"])
        self.assertIsNone(out["stopped_at"])
        self.assertEqual(out["calls"], 5)
        self.assertEqual(out["final_text"], "FINAL")
        self.assertEqual(out["tokens_total"], 75)
        self.assertIsNone(out["remaining_budget"]["calls"])
        self.assertIsNone(out["remaining_budget"]["deadline_s"])
        self.assertIsInstance(out["elapsed_s"], float)


class TestBudgetUnlimited(unittest.TestCase):
    def test_max_calls_none_never_stops_on_calls(self):
        chat = BudgetChat([plan("A", "B", "C"), "w1", "w2", "w3", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_calls=None,
                          clock=FakeClock([0.0]))
        self.assertIsNone(out["stopped_reason"])
        self.assertEqual(out["calls"], 5)
        self.assertIsNone(out["remaining_budget"]["calls"])

    def test_token_limit_still_stops_without_call_limit(self):
        big = {"prompt_tokens": 900, "completion_tokens": 100,
               "total_tokens": 30000}
        chat = BudgetChat([(plan("A", "B"), big), "w1", "FINAL"])
        out = run_agentic(chat, {"prompt": "X"}, max_calls=None,
                          max_total_tokens=20000, clock=FakeClock([0.0]))
        self.assertEqual(len(chat.calls), 1)
        self.assertEqual(out["stopped_reason"], "max_tokens")
        self.assertEqual(out["stopped_at"], "worker:s1")

    def test_deadline_none_never_stops_on_time(self):
        chat = BudgetChat([plan("A", "B"), "w1", "w2", "FINAL"])
        clock = FakeClock([0.0, 1_000_000.0])
        out = run_agentic(chat, {"prompt": "X"}, deadline_s=None, clock=clock)
        self.assertIsNone(out["stopped_reason"])
        self.assertEqual(out["calls"], 4)
        self.assertIsNone(out["remaining_budget"]["deadline_s"])

    def test_deadline_zero_means_no_deadline(self):
        chat = BudgetChat([plan("A", "B"), "w1", "w2", "FINAL"])
        clock = FakeClock([0.0, 1_000_000.0])
        out = run_agentic(chat, {"prompt": "X"}, deadline_s=0, clock=clock)
        self.assertIsNone(out["stopped_reason"])


class TestAutoDeadline(unittest.TestCase):
    def test_estimate_formula_and_minimum(self):
        with mock.patch.object(estimatemod, "item_seconds", return_value=1000.0):
            value, source = estimatemod.auto_deadline_s("coding")
        self.assertEqual(value, 3 * 1000.0 + 300.0)
        self.assertEqual(source, "estimate")
        with mock.patch.object(estimatemod, "item_seconds", return_value=100.0):
            value, source = estimatemod.auto_deadline_s("coding")
        self.assertEqual(value, estimatemod.DEADLINE_MIN_S)
        self.assertEqual(source, "estimate")

    def test_no_estimate_falls_back_to_minimum(self):
        with mock.patch.object(estimatemod, "item_seconds", return_value=None):
            value, source = estimatemod.auto_deadline_s("coding")
        self.assertEqual(value, 1800.0)
        self.assertEqual(source, "fallback")

    def test_item_override_wins(self):
        with mock.patch.object(estimatemod, "auto_deadline_s",
                               return_value=(4321.0, "estimate")):
            self.assertEqual(_agentic_deadline({"deadline_s": 120}, "coding"),
                             (120.0, "item"))
            self.assertEqual(_agentic_deadline({"deadline_s": None}, "coding"),
                             (None, "item"))
            self.assertEqual(_agentic_deadline({"deadline_s": 0}, "coding"),
                             (None, "item"))
            self.assertEqual(_agentic_deadline({"deadline_s": "auto"}, "coding"),
                             (4321.0, "estimate"))
            self.assertEqual(_agentic_deadline({}, "coding"),
                             (4321.0, "estimate"))

    def test_runner_records_deadline_source(self):
        studio = FakeStudio([plan("A"), "PAGODE"])
        item = {
            "id": "agentic-auto",
            "category": "coding",
            "prompt": "Baue eine Pagode",
            "checks": [{"contains": "PAGODE"}],
            "agentic": {"max_subtasks": 1},
        }
        with mock.patch.object(estimatemod, "item_seconds", return_value=100.0):
            res = run_attempt(studio, "fake/model", item, "coding", 1)
        self.assertEqual(res["agentic"]["deadline_source"], "estimate")
        self.assertEqual(res["agentic"]["deadline_s"], 1800.0)
        self.assertEqual(res["agentic"]["budgets"]["deadline_source"], "estimate")
        self.assertIsNone(res["agentic"]["budgets"]["max_calls"])


class TestRunnerBudget(unittest.TestCase):
    def _item(self, agentic: dict) -> dict:
        return {
            "id": "agentic-budget",
            "category": "coding",
            "prompt": "Baue eine Pagode",
            "params": {"max_tokens": 200},
            "checks": [{"contains": "PAGODE"}],
            "agentic": agentic,
        }

    def test_abort_before_integration_is_skipped(self):
        studio = FakeStudio([plan("A", "B", "C"), "w1", "w2", "w3", "FINAL"])
        item = self._item({"max_subtasks": 3, "max_rounds": 2, "max_calls": 4})
        res = run_attempt(studio, "fake/model", item, "coding", 1)
        self.assertTrue(res["skipped"])
        self.assertTrue(res["skip_reason"].startswith("agentic:"))
        self.assertEqual(res["skip_reason"], "agentic:max_calls")
        self.assertIsNotNone(res["error"])
        self.assertIsNone(res["score"])
        self.assertEqual(res["agentic"]["stopped_reason"], "max_calls")
        self.assertEqual(res["agentic"]["stopped_at"], "integration")

        test_result = run_test(
            FakeStudio([plan("A", "B", "C"), "w1", "w2", "w3", "FINAL"]),
            "fake/model", item, "coding", 1)
        self.assertTrue(test_result["skipped"])
        self.assertEqual(test_result["agentic"]["stopped_reason"], "max_calls")
        agg = aggregate([test_result])
        self.assertEqual(agg["scored"], 0)
        self.assertEqual(agg["errors"], 1)

    def test_final_text_with_stop_is_still_scored(self):
        studio = FakeStudio([plan("A"), "w1", "PAGODE", "PAGODE2"])
        item = self._item({"max_subtasks": 1, "max_rounds": 2, "max_calls": 3,
                           "validate": None})
        item["validate"] = lambda text: False
        res = run_attempt(studio, "fake/model", item, "coding", 1)
        self.assertFalse(res["skipped"])
        self.assertIsNone(res["skip_reason"])
        self.assertIsNone(res["error"])
        self.assertEqual(res["score"], 1.0)
        self.assertTrue(all(c["passed"] for c in res["checks"]))
        self.assertEqual(res["agentic"]["stopped_reason"], "max_calls")
        self.assertEqual(res["agentic"]["stopped_at"], "repair:2")
        self.assertEqual(res["agentic"]["calls"], 3)


if __name__ == "__main__":
    unittest.main()
