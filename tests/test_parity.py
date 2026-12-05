"""Tests für den Harness-Vergleich (parity), rein synthetisch."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sanebench import parity
from sanebench.parity import ParityError, compare_runs, load_run, render_json, render_text


def make_summary(run_id="run-a", model="modell-a", scores=None, *,
                 overall=0.5, pass_k=0.5, profile="full", backend=None,
                 elapsed_s=10.0, tokens=100, meta_extra=None):
    scores = scores if scores is not None else {"i1": 1.0, "i2": 0.5}
    results = []
    for item_id, score in scores.items():
        results.append({
            "id": item_id,
            "category": "coding",
            "score": score,
            "pass_k": score,
            "tok_per_s": 20.0,
            "ttft_s": 0.5,
            "usage": ({"total_tokens": tokens // max(1, len(scores))}
                      if tokens is not None else {}),
        })
    meta = {"profile": profile}
    if backend is not None:
        meta["backend"] = backend
    if meta_extra:
        meta.update(meta_extra)
    summary = {
        "run_id": run_id,
        "model": model,
        "meta": meta,
        "aggregate": {
            "overall": overall,
            "pass_k": pass_k,
            "tests": len(scores),
        },
        "results": results,
    }
    if elapsed_s is not None:
        summary["elapsed_s"] = elapsed_s
    if tokens is None:
        # Keine Nutzungsdaten: Tokens bleiben None.
        summary["results"] = [{k: v for k, v in r.items() if k != "usage"}
                              for r in results]
    return summary


class TestCompareRuns(unittest.TestCase):
    def test_identische_runs_delta_null(self):
        a = make_summary()
        b = make_summary()
        result = compare_runs(a, b)
        self.assertTrue(result["compatible"])
        self.assertEqual(result["warnings"], [])
        for key, value in result["metrics"]["delta"].items():
            self.assertEqual(value, 0, msg=key)
        for value in result["items"].values():
            self.assertEqual(value["delta"], 0)

    def test_anderes_modell_warning(self):
        a = make_summary(model="modell-a")
        b = make_summary(model="modell-b")
        result = compare_runs(a, b)
        self.assertTrue(result["compatible"])
        self.assertTrue(any("anderes Modell" in w for w in result["warnings"]))

    def test_unterschiedliche_item_menge_nicht_kompatibel(self):
        a = make_summary(scores={"i1": 1.0})
        b = make_summary(scores={"i1": 1.0, "i2": 0.0})
        result = compare_runs(a, b)
        self.assertFalse(result["compatible"])
        self.assertTrue(any("Item-Menge" in w for w in result["warnings"]))

    def test_fehlende_metrik_ist_none(self):
        a = make_summary()
        b = make_summary()
        b["aggregate"].pop("overall")
        b.pop("elapsed_s")
        for entry in b["results"]:
            entry.pop("usage")
        result = compare_runs(a, b)
        self.assertIsNone(result["metrics"]["b"]["overall"])
        self.assertIsNone(result["metrics"]["delta"]["overall"])
        self.assertIsNone(result["metrics"]["b"]["tokens"])
        self.assertIsNone(result["metrics"]["delta"]["tokens"])
        self.assertIsNone(result["metrics"]["b"]["elapsed_s"])
        self.assertTrue(result["compatible"])

    def test_render_text_enthaelt_modellnamen_und_delta_vorzeichen(self):
        a = make_summary(model="modell-a", overall=0.5)
        b = make_summary(model="modell-b", overall=0.75)
        text = render_text(compare_runs(a, b))
        self.assertIn("modell-a", text)
        self.assertIn("modell-b", text)
        self.assertIn("+25.0 pp", text)
        self.assertIn("Items mit Abweichung", text)

    def test_render_json_ist_deterministisch(self):
        result = compare_runs(make_summary(), make_summary())
        first = json.dumps(render_json(result), sort_keys=True)
        second = json.dumps(render_json(result), sort_keys=True)
        self.assertEqual(first, second)
        self.assertTrue(render_json(result)["compatible"])


class TestLoadRun(unittest.TestCase):
    def test_direkter_pfad(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            path.write_text(json.dumps({"run_id": "x"}), encoding="utf-8")
            self.assertEqual(load_run(path)["run_id"], "x")

    def test_fehlende_run_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(parity.config, "RESULTS_DIR", Path(tmp)):
                with self.assertRaises(ParityError):
                    load_run("gibt-es-nicht")

    def test_ungueltiges_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            path.write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(ParityError):
                load_run(path)


if __name__ == "__main__":
    unittest.main()
