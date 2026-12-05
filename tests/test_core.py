"""Tests für Hashes, Statistik und Store (ohne Modell)."""
import json
import tempfile
import unittest
from pathlib import Path

from sanebench import hashes, store
from sanebench.stats import pass_flags, weighted_mean, wilson_interval


class TestStats(unittest.TestCase):
    def test_wilson_bounds(self):
        lo, hi = wilson_interval(10, 10)
        self.assertGreater(lo, 0.6)
        self.assertAlmostEqual(hi, 1.0, places=3)
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))

    def test_pass_flags(self):
        self.assertEqual(pass_flags([1.0, 1.0]), (1.0, 1.0))
        self.assertEqual(pass_flags([1.0, 0.5]), (0.75, 0.0))
        self.assertEqual(pass_flags([]), (0.0, 0.0))
        self.assertEqual(pass_flags([None, 1.0]), (1.0, 1.0))

    def test_weighted_mean(self):
        self.assertAlmostEqual(weighted_mean([(1.0, 1), (0.0, 3)]), 0.25)
        self.assertAlmostEqual(weighted_mean([(0.5, 0), (0.0, 0)]) or 0, 0)
        self.assertIsNone(weighted_mean([]))


class TestHashes(unittest.TestCase):
    def test_suite_hash_stable_and_sensitive(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.yaml").write_text("tests: []", encoding="utf-8")
            h1, files1 = hashes.suite_hashes(root)
            h2, _ = hashes.suite_hashes(root)
            self.assertEqual(h1, h2)
            self.assertIn("a.yaml", files1)
            (root / "a.yaml").write_text("tests: [{id: x}]", encoding="utf-8")
            h3, _ = hashes.suite_hashes(root)
            self.assertNotEqual(h1, h3)

    def test_config_fingerprint_changes_with_offload(self):
        a = {"active_model": "m", "gpu_memory_mode": "manual", "n_cpu_moe": 41}
        b = dict(a, n_cpu_moe=0)
        self.assertNotEqual(hashes.config_fingerprint(a), hashes.config_fingerprint(b))
        c = dict(a, spec_fallback_reason="mtp_partial_offload")
        self.assertNotEqual(hashes.config_fingerprint(a), hashes.config_fingerprint(c))


class TestStore(unittest.TestCase):
    def test_event_log_and_index(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "run1"
            rs = store.RunStore(run_dir)
            rs.event("run_start", model="m")
            rs.event("attempt", item="x", score=1.0)
            lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["kind"], "run_start")

            summary = {
                "run_id": "run1",
                "model": "m",
                "meta": {"started": "now", "suite_hash": "s", "config_fp": "c", "hardware_fp": "h",
                         "repeats": 2},
                "aggregate": {"overall": 0.5, "pass1": 0.5, "pass_k": 0.0, "tests": 1, "errors": 0},
                "results": [{
                    "id": "x", "category": "c", "score": 0.5, "pass_k": 0.0,
                    "attempts": [{
                        "attempt": 1, "score": 1.0, "error": None, "latency_s": 1.0,
                        "ttft_s": 0.2, "tok_per_s": 10.0, "prompt_tokens": 5,
                        "completion_tokens": 10, "finish_reason": "stop",
                        "checks": [{"check": "contains", "passed": True, "skipped": False, "detail": ""}],
                    }],
                }],
            }
            rs.write_summary(summary)
            self.assertTrue((run_dir / "summary.json").exists())


class TestLoopGuard(unittest.TestCase):
    def test_detects_repetition(self):
        from sanebench.studio import _looks_repetitive
        self.assertTrue(_looks_repetitive("abc" * 400))

    def test_normal_text_not_flagged(self):
        from sanebench.studio import _looks_repetitive
        self.assertFalse(_looks_repetitive("Ein normaler Satz ohne Wiederholung. " * 5))

    def test_short_text_not_flagged(self):
        from sanebench.studio import _looks_repetitive
        self.assertFalse(_looks_repetitive("kurz"))


class TestBundle(unittest.TestCase):
    def _make_run(self, root: Path) -> Path:
        run = root / "run1"
        run.mkdir()
        (run / "summary.json").write_text('{"overall": 1.0}', encoding="utf-8")
        (run / "manifest.json").write_text('{"model": "m"}', encoding="utf-8")
        return run

    def test_bundle_roundtrip_and_tamper(self):
        import zipfile
        from sanebench import bundle
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run = self._make_run(root)
            z = bundle.build_bundle(run, root / "b.zip")
            ok, problems = bundle.verify_bundle(z)
            self.assertTrue(ok, problems)
            tampered = root / "bad.zip"
            with zipfile.ZipFile(z) as zin, zipfile.ZipFile(tampered, "w") as zout:
                for name in zin.namelist():
                    data = zin.read(name)
                    if name == "summary.json":
                        data = data.replace(b"1.0", b"0.5")
                    zout.writestr(name, data)
            ok2, problems2 = bundle.verify_bundle(tampered)
            self.assertFalse(ok2)
            self.assertTrue(any("summary.json" in p for p in problems2))


if __name__ == "__main__":
    unittest.main()
