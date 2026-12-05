"""Tests für das statische Leaderboard (JSON + HTML, ohne Netzwerk)."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from sanebench import leaderboard


def _write_run(root: Path, name: str, summary: dict, manifest: dict | None = None) -> Path:
    run_dir = root / name
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if manifest is not None:
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir


class TestLeaderboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.results = Path(self.tmp.name) / "results"
        self.results.mkdir(parents=True)

        _write_run(self.results, "run-alpha", {
            "run_id": "run-alpha",
            "model": "Alpha-7B",
            "meta": {
                "started": "2026-12-01 10:00:00",
                "repeats": 3,
                "profile": "quick",
                "publisher_tier": "editorial",
                "data_status": "audited",
                "backend": "studio",
                "energy": {"available": True, "wh_per_1k_tokens": 2.5},
                "extensions": [{"id": "example/io", "version": "1.2"}],
            },
            "aggregate": {"overall": 0.9, "pass_k": 0.8, "ci": [0.7, 0.9]},
        })
        _write_run(self.results, "run-beta", {
            "run_id": "run-beta",
            "model": "Beta-3B",
            "meta": {
                "started": "2026-12-02 11:00:00",
                "repeats": 1,
                "trust": "community",
                "reproduction": "self_reported",
            },
            "aggregate": {"overall": 0.7},
        })
        _write_run(self.results, "nested/run-gamma", {
            "run_id": "run-gamma",
            "model": "Gamma-1B",
            "meta": {"started": "2026-12-03 12:00:00"},
            "aggregate": {"overall": 0.6, "pass_k": 0.2},
        })
        _write_run(self.results, "run-delta", {
            "run_id": "run-delta",
            "model": "Delta-13B",
            "meta": {"started": "2026-12-04 13:00:00"},
            "aggregate": {"overall": 0.95},
        }, manifest={"publisher_tier": "editorial", "data_status": "audited"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_collect_reads_all_recursively(self):
        entries = leaderboard.collect_entries(self.results)
        self.assertEqual(len(entries), 4)
        self.assertEqual({e["run_id"] for e in entries},
                         {"run-alpha", "run-beta", "run-gamma", "run-delta"})

    def test_collect_fields_and_defaults(self):
        entries = {e["run_id"]: e for e in leaderboard.collect_entries(self.results)}
        alpha = entries["run-alpha"]
        self.assertEqual(alpha["model"], "Alpha-7B")
        self.assertEqual(alpha["profile"], "quick")
        self.assertAlmostEqual(alpha["overall"], 0.9)
        self.assertAlmostEqual(alpha["pass_k"], 0.8)
        self.assertEqual(alpha["ci"], [0.7, 0.9])
        self.assertEqual(alpha["attempts"], 3)
        self.assertEqual(alpha["trust"], "editorial")
        self.assertEqual(alpha["reproduction"], "audited")
        self.assertEqual(alpha["backend"], "studio")
        self.assertEqual(alpha["extensions"][0]["id"], "example/io")
        self.assertEqual(alpha["energy"]["wh_per_1k_tokens"], 2.5)

        beta = entries["run-beta"]
        self.assertIsNone(beta["pass_k"])
        self.assertIsNone(beta["ci"])
        self.assertIsNone(beta["profile"])
        self.assertIsNone(beta["energy"])
        self.assertEqual(beta["trust"], "community")
        self.assertEqual(beta["reproduction"], "self_reported")

        # Trust/Reproduktion aus dem Manifest, wenn die Summary nichts liefert.
        delta = entries["run-delta"]
        self.assertIsNone(delta["pass_k"])
        self.assertEqual(delta["trust"], "editorial")
        self.assertEqual(delta["reproduction"], "audited")

    def test_rank_uses_pass_k_then_overall(self):
        ranked = leaderboard.rank(leaderboard.collect_entries(self.results))
        self.assertEqual([e["run_id"] for e in ranked],
                         ["run-delta", "run-alpha", "run-beta", "run-gamma"])

    def test_rank_is_stable_for_ties(self):
        first = {"model": "Same", "overall": 0.5, "pass_k": 0.5, "run_id": "a"}
        second = {"model": "Same", "overall": 0.5, "pass_k": 0.5, "run_id": "b"}
        ranked = leaderboard.rank([first, second])
        self.assertEqual([e["run_id"] for e in ranked], ["a", "b"])

    def test_to_json_deterministic_and_sorted(self):
        entries = leaderboard.rank(leaderboard.collect_entries(self.results))
        payload = leaderboard.to_json(entries)
        self.assertEqual(payload, leaderboard.to_json(entries))
        self.assertEqual(list(payload.keys()), sorted(payload.keys()))
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(list(payload["entries"][0].keys()),
                         sorted(payload["entries"][0].keys()))
        self.assertEqual(payload["generated_at"], "2026-12-04 13:00:00")

    def test_render_html_contains_models_and_warning(self):
        payload = leaderboard.to_json(
            leaderboard.rank(leaderboard.collect_entries(self.results)))
        page = leaderboard.render_html(payload)
        self.assertIn("Alpha-7B", page)
        self.assertIn("Beta-3B", page)
        self.assertIn("self_reported", page)
        self.assertIn("nicht auditiert", page)
        self.assertIn("community", page)
        # Eigenständig: keine externen Assets, keine URLs.
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("<script src=", page)
        self.assertIsNone(re.search(r"<link[^>]+href=[\"']?https?:", page))

    def test_build_writes_both_files(self):
        out = Path(self.tmp.name) / "site"
        json_path, html_path = leaderboard.build(self.results, out)
        self.assertTrue(json_path.is_file())
        self.assertTrue(html_path.is_file())
        self.assertEqual(json_path.name, "leaderboard.json")
        self.assertEqual(html_path.name, "index.html")

        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["entries"]), 4)
        self.assertEqual(payload["entries"][0]["run_id"], "run-delta")
        self.assertIn("Alpha-7B", html_path.read_text(encoding="utf-8"))

    def test_empty_results_dir(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        self.assertEqual(leaderboard.collect_entries(empty), [])
        json_path, html_path = leaderboard.build(empty, Path(self.tmp.name) / "site-empty")
        self.assertTrue(json_path.is_file())
        self.assertIn("Keine Läufe", html_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
