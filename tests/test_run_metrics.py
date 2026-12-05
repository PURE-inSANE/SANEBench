"""Tests für Lauf-Metriken (Dauer, Token-Summen) über summary, DB und Ausgaben."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sanebench import leaderboard, report, runner, store


def _attempt(response_usage=None, latency=None, attempt=1):
    response = {}
    if response_usage is not None:
        response["usage"] = response_usage
    if latency is not None:
        response["latency_s"] = latency
    return {"attempt": attempt, "response": response, "checks": [],
            "score": 1.0, "error": None}


def _result(attempts, item_id="item-1"):
    return {
        "id": item_id, "category": "coding", "version": 1, "weight": 1.0,
        "attempts": attempts, "score": 1.0, "pass_k": 1.0,
    }


def _summary(run_id="run-metrics", elapsed=12.345, usage=None, results=None):
    meta = {"started": "2026-12-05 10:00:00"}
    if elapsed is not None:
        meta["elapsed_s"] = elapsed
    aggregate = {"overall": 1.0, "pass_k": 1.0, "tests": 1, "scored": 1,
                 "errors": 0, "categories": {}}
    if usage is not None:
        aggregate["usage"] = usage
    return {
        "run_id": run_id,
        "model": "Testmodell",
        "meta": meta,
        "aggregate": aggregate,
        "results": results if results is not None else [],
    }


class TestAggregation(unittest.TestCase):
    def test_sums_from_attempts(self):
        results = [_result([
            _attempt({"prompt_tokens": 10, "completion_tokens": 5,
                      "total_tokens": 15, "reasoning_tokens": 2}, latency=2.0),
            _attempt({"prompt_tokens": 10, "completion_tokens": 5}, latency=1.0,
                     attempt=2),
        ])]
        agg = runner.aggregate(results)
        self.assertEqual(agg["usage"], {
            "prompt_tokens": 20, "completion_tokens": 10,
            "total_tokens": 30, "reasoning_tokens": 2,
        })
        self.assertAlmostEqual(agg["latency_s"], 3.0)
        self.assertAlmostEqual(agg["tokens_per_s"], round(10 / 3, 2))

    def test_missing_usage_and_latency_are_zero(self):
        results = [_result([_attempt(None, None)])]
        agg = runner.aggregate(results)
        self.assertEqual(agg["usage"], {
            "prompt_tokens": 0, "completion_tokens": 0,
            "total_tokens": 0, "reasoning_tokens": 0,
        })
        self.assertEqual(agg["latency_s"], 0.0)
        self.assertIsNone(agg["tokens_per_s"])

    def test_no_attempts_does_not_crash(self):
        agg = runner.aggregate([])
        self.assertEqual(agg["usage"]["total_tokens"], 0)
        self.assertIsNone(agg["tokens_per_s"])


class TestStoreMigration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.results = Path(self.tmp.name) / "results"
        self.results.mkdir(parents=True)
        # Alte Datenbank ohne die neuen Lauf-Spalten.
        con = sqlite3.connect(self.results / "index.db")
        con.execute(
            "CREATE TABLE runs (id TEXT PRIMARY KEY, created_at TEXT, model TEXT, "
            "suite_hash TEXT, config_fp TEXT, hardware_fp TEXT, overall REAL, "
            "pass1 REAL, pass_k REAL, repeats INTEGER, tests INTEGER, errors INTEGER, "
            "meta_json TEXT)")
        con.commit()
        con.close()
        self.patch = mock.patch("sanebench.store.config.RESULTS_DIR", self.results)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_columns_added_and_values_saved(self):
        run_dir = Path(self.tmp.name) / "run-dir"
        summary = _summary(
            usage={"prompt_tokens": 20, "completion_tokens": 10,
                   "total_tokens": 30, "reasoning_tokens": 0})
        store.RunStore(run_dir).index(summary)

        con = store.connect()
        try:
            columns = {row[1] for row in con.execute("PRAGMA table_info(runs)")}
            self.assertTrue({"elapsed_s", "total_tokens", "prompt_tokens",
                             "completion_tokens"} <= columns)
            row = con.execute(
                "SELECT elapsed_s, total_tokens, prompt_tokens, completion_tokens "
                "FROM runs WHERE id = ?", ("run-metrics",)).fetchone()
        finally:
            con.close()
        self.assertAlmostEqual(row[0], 12.345)
        self.assertEqual(row[1:], (30, 20, 10))

    def test_migration_is_idempotent(self):
        first = store.connect()
        first.close()
        second = store.connect()
        columns = [row[1] for row in second.execute("PRAGMA table_info(runs)")]
        second.close()
        self.assertEqual(columns.count("elapsed_s"), 1)


class TestReport(unittest.TestCase):
    def test_duration_and_tokens_line_present(self):
        summary = _summary(
            usage={"prompt_tokens": 20, "completion_tokens": 10,
                   "total_tokens": 30, "reasoning_tokens": 0},
            results=[{
                "id": "item-1", "category": "coding", "score": 1.0,
                "pass_k": 1.0, "tok_per_s": 3.3, "ttft_s": 0.2,
                "latency_s": 3.0, "usage": {"completion_tokens": 10},
                "checks": [],
            }])
        md = report.build_markdown(summary)
        self.assertIn("**Dauer:** 12.3 s", md)
        self.assertIn("**Tokens:** 30 (20 + 10)", md)
        self.assertIn("| Tok | Dauer |", md)
        self.assertIn("| 10 | 3.0 |", md)

    def test_no_line_without_values(self):
        md = report.build_markdown(_summary(elapsed=None))
        self.assertNotIn("**Dauer:**", md)
        self.assertNotIn("**Tokens:**", md)


class TestLeaderboardMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.results = Path(self.tmp.name) / "results"
        self.results.mkdir(parents=True)
        full = _summary(
            run_id="run-full", elapsed=12.3,
            usage={"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30})
        empty = _summary(run_id="run-empty", elapsed=None)
        for summary in (full, empty):
            run_dir = self.results / summary["run_id"]
            run_dir.mkdir()
            (run_dir / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_entries_read_elapsed_and_tokens(self):
        entries = {e["run_id"]: e for e in leaderboard.collect_entries(self.results)}
        self.assertAlmostEqual(entries["run-full"]["elapsed_s"], 12.3)
        self.assertEqual(entries["run-full"]["tokens"], 30)
        self.assertIsNone(entries["run-empty"]["elapsed_s"])
        self.assertIsNone(entries["run-empty"]["tokens"])

    def test_html_has_time_tokens_column(self):
        payload = leaderboard.to_json(
            leaderboard.rank(leaderboard.collect_entries(self.results)))
        page = leaderboard.render_html(payload)
        self.assertIn("Zeit/Tokens", page)
        self.assertIn("12.3 s", page)
        self.assertIn("30 Tok", page)


if __name__ == "__main__":
    unittest.main()
