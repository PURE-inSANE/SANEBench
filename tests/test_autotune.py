"""Tests für Autotune-Kandidaten und Cache-Schlüssel (ohne Modell)."""
import unittest

from sanebench import autotune


STATUS = {
    "active_model": "m",
    "gguf_variant": "UD-Q4_K_M",
    "llama_cpp_installed_tag": "b12966",
    "model_identifier": r"C:\models\m.gguf",
    "context_length": 131072,
    "n_moe_layers": 41,
    "requested_load_mode": "mmap",
}


class TestAutotune(unittest.TestCase):
    def test_cache_key_stable(self):
        self.assertEqual(autotune.cache_key(STATUS), autotune.cache_key(dict(STATUS)))
        changed = dict(STATUS, gguf_variant="UD-Q3_K_S")
        self.assertNotEqual(autotune.cache_key(STATUS), autotune.cache_key(changed))

    def test_candidates_quick(self):
        cands = autotune.build_candidates(STATUS, quick=True)
        names = [c["name"] for c in cands]
        self.assertEqual(names, ["auto", "moe_all_cpu"])
        self.assertEqual(cands[1]["n_cpu_moe"], 41)
        self.assertEqual(cands[1]["gpu_memory_mode"], "manual")

    def test_candidates_full(self):
        cands = autotune.build_candidates(STATUS, quick=False)
        names = [c["name"] for c in cands]
        self.assertIn("moe_half_cpu", names)
        self.assertIn("gpu_only", names)
        half = next(c for c in cands if c["name"] == "moe_half_cpu")
        self.assertEqual(half["n_cpu_moe"], 20)

    def test_missing_model_raises(self):
        with self.assertRaises(SystemExit):
            autotune.build_candidates({"active_model": "m"}, quick=True)


if __name__ == "__main__":
    unittest.main()
