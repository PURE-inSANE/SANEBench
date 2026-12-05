"""Tests für Extension-Feedback und die 2-von-2-Regel (ohne Modell)."""
import tempfile
import unittest
from pathlib import Path

from sanebench import config, feedback, store

EXT = "acme/demo"


class FeedbackTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_results = config.RESULTS_DIR
        config.RESULTS_DIR = Path(self._tmp.name) / "results"
        self.addCleanup(setattr, config, "RESULTS_DIR", self._old_results)

    def add_run(self, run_id: str, model: str, scores: dict[str, list[float]]):
        con = store.connect()
        try:
            con.execute(
                "INSERT OR REPLACE INTO runs (id, created_at, model, suite_hash, "
                "config_fp, hardware_fp, overall, pass1, pass_k, repeats, tests, "
                "errors, meta_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, "2026-12-05T10:00:00", model, "", "", "", 0.0, 0.0,
                 0.0, 1, len(scores), 0, "{}"),
            )
            for item_id, values in scores.items():
                for attempt, score in enumerate(values, start=1):
                    con.execute(
                        "INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (run_id, item_id, "acme/demo", attempt, score, None, None,
                         None, None, None, None, "stop"),
                    )
            con.commit()
        finally:
            con.close()

    def votes(self, count_useless: int, user_count: int = 3):
        """Verteilt Stimmen auf Items, damit (run, ext, item, user) eindeutig bleibt."""
        for i in range(count_useless):
            user = f"u{i % user_count}"
            item = f"{EXT.replace('/', '.')}.item{i}"
            store.add_feedback("run1", EXT, item, user, "useless")

    def test_vote_summary_counts(self):
        self.votes(3)
        store.add_feedback("run1", EXT, "acme.demo.x", "u0", "useful")
        store.add_feedback("run1", EXT, "acme.demo.y", "u1", "broken")
        summary = feedback.vote_summary(EXT)
        self.assertEqual(summary["useless"], 3)
        self.assertEqual(summary["useful"], 1)
        self.assertEqual(summary["broken"], 1)
        self.assertEqual(summary["unfair"], 0)
        self.assertEqual(summary["votes_total"], 5)
        self.assertEqual(summary["users_total"], 3)
        self.assertAlmostEqual(summary["useless_ratio"], 0.6)

    def test_duplicate_vote_counts_once(self):
        store.add_feedback("run1", EXT, "acme.demo.x", "u1", "useless")
        store.add_feedback("run1", EXT, "acme.demo.x", "u1", "useful")
        summary = feedback.vote_summary(EXT)
        self.assertEqual(summary["votes_total"], 1)
        self.assertEqual(summary["useful"], 1)
        self.assertEqual(summary["useless"], 0)

    def test_invalid_vote_raises(self):
        with self.assertRaises(ValueError):
            store.add_feedback("run1", EXT, "acme.demo.x", "u1", "great")

    def test_objective_stats_missing_data_is_none(self):
        stats = feedback.objective_stats(["nope"])
        self.assertIsNone(stats["difficulty"])
        self.assertIsNone(stats["discrimination"])

    def test_objective_stats_means_and_spread(self):
        self.add_run("run1", "m1", {"acme.demo.x": [1.0, 0.8]})
        self.add_run("run2", "m2", {"acme.demo.x": [0.4, 0.6]})
        stats = feedback.objective_stats(["acme.demo.x"])
        self.assertAlmostEqual(stats["difficulty"], 0.7)
        self.assertAlmostEqual(stats["discrimination"], 0.4)
        self.assertAlmostEqual(stats["models"]["m1"], 0.9)
        self.assertAlmostEqual(stats["models"]["m2"], 0.5)

    # ---------- 2-von-2-Matrix ----------
    def test_only_community_ranking_down(self):
        self.votes(5, user_count=3)
        result = feedback.evaluate(EXT, ["acme.demo.x"])
        self.assertTrue(result["community_signal"])
        self.assertFalse(result["objective_signal"])
        self.assertEqual(result["status"], "ranking_down")

    def test_only_objective_saturated(self):
        self.add_run("run1", "m1", {"acme.demo.x": [1.0, 1.0]})
        self.add_run("run2", "m2", {"acme.demo.x": [1.0, 1.0]})
        result = feedback.evaluate(EXT, ["acme.demo.x"])
        self.assertFalse(result["community_signal"])
        self.assertTrue(result["objective_signal"])
        self.assertEqual(result["status"], "saturated")

    def test_both_low_value(self):
        self.votes(5, user_count=3)
        self.add_run("run1", "m1", {"acme.demo.x": [1.0, 1.0]})
        result = feedback.evaluate(EXT, ["acme.demo.x"])
        self.assertTrue(result["community_signal"])
        self.assertTrue(result["objective_signal"])
        self.assertEqual(result["status"], "low_value")

    def test_neither_ok(self):
        self.votes(2, user_count=3)
        store.add_feedback("run1", EXT, "acme.demo.z", "u0", "useful")
        store.add_feedback("run1", EXT, "acme.demo.z", "u1", "useful")
        store.add_feedback("run1", EXT, "acme.demo.z", "u2", "useful")
        self.add_run("run1", "m1", {"acme.demo.x": [0.5]})
        self.add_run("run2", "m2", {"acme.demo.x": [0.7]})
        result = feedback.evaluate(EXT, ["acme.demo.x"])
        self.assertFalse(result["community_signal"])
        self.assertFalse(result["objective_signal"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["reasons"], [])


if __name__ == "__main__":
    unittest.main()
