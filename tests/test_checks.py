"""Basis-Tests für die Check-Engine (ohne Modell, ohne Netz)."""
import unittest

from ai_testsuite.checks import run_check, parse_json, _schema_errors
from ai_testsuite.studio import ChatResult


def res(text="", tool_calls=None) -> ChatResult:
    return ChatResult(text=text, tool_calls=tool_calls or [], usage={"completion_tokens": 10})


class TestJsonChecks(unittest.TestCase):
    def test_parses_fenced_json(self):
        data, _ = parse_json("Hier:\n```json\n{\"a\": 1}\n```")
        self.assertEqual(data, {"a": 1})

    def test_schema_required(self):
        errs = _schema_errors({"a": 1}, {"type": "object", "required": ["b"]})
        self.assertTrue(errs)

    def test_schema_type_mismatch(self):
        errs = _schema_errors({"a": "x"}, {"type": "object", "properties": {"a": {"type": "integer"}}})
        self.assertTrue(errs)

    def test_schema_ok(self):
        errs = _schema_errors({"a": 3, "b": ["x"]},
                              {"type": "object", "required": ["a", "b"],
                               "properties": {"a": {"type": "integer", "minimum": 1},
                                              "b": {"type": "array", "items": {"type": "string"}}}})
        self.assertEqual(errs, [])

    def test_no_fence_check(self):
        out = run_check({"not_contains": "```"}, res('{"a": 1}'), {})
        self.assertTrue(out["passed"])
        out = run_check({"not_contains": "```"}, res('```json\n{}\n```'), {})
        self.assertFalse(out["passed"])


class TestTextChecks(unittest.TestCase):
    def test_max_words(self):
        self.assertTrue(run_check({"max_words": 3}, res("eins zwei drei"), {})["passed"])
        self.assertFalse(run_check({"max_words": 2}, res("eins zwei drei"), {})["passed"])

    def test_exact_ok(self):
        self.assertTrue(run_check({"regex": r"^\s*OK\s*$"}, res(" OK "), {})["passed"])
        self.assertFalse(run_check({"regex": r"^\s*OK\s*$"}, res("OK, gerne."), {})["passed"])

    def test_lang_german(self):
        text = "Der Test ist nicht bestanden, weil die Funktion nicht korrekt ist und das Ergebnis fehlt."
        self.assertTrue(run_check({"lang": 0.6}, res(text), {})["passed"])

    def test_tool_call_argument(self):
        call = {"id": "1", "type": "function",
                "function": {"name": "get_weather", "arguments": {"city": "Berlin"}}}
        spec = {"tool_call": {"name": "get_weather", "required_args": ["city"], "args": {"city": "Berlin"}}}
        self.assertTrue(run_check(spec, res(tool_calls=[call]), {})["passed"])
        bad = {"tool_call": {"name": "get_weather", "args": {"city": "Hamburg"}}}
        self.assertFalse(run_check(bad, res(tool_calls=[call]), {})["passed"])

    def test_missing_tool_call(self):
        self.assertFalse(run_check({"tool_call": {"name": "x"}}, res("ich kann das nicht"), {})["passed"])
        self.assertTrue(run_check({"no_tool_call": True}, res("Antwort"), {})["passed"])

    def test_unknown_check_is_skipped(self):
        out = run_check({"voellig_unbekannt": 1}, res("x"), {})
        self.assertTrue(out["skipped"])


if __name__ == "__main__":
    unittest.main()
