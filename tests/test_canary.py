"""Tests für den Determinismus-Canary (Whitespace-Normalisierung)."""
import unittest

from sanebench.stats import compare_outputs


class TestCompareOutputs(unittest.TestCase):
    def test_identisch(self):
        self.assertTrue(compare_outputs("Hallo Welt", "Hallo Welt"))

    def test_nur_whitespace(self):
        self.assertTrue(compare_outputs("  Hallo \n\t Welt  ", "Hallo Welt"))

    def test_echte_abweichung(self):
        self.assertFalse(compare_outputs("Hallo Welt", "Hallo Erde"))
        self.assertFalse(compare_outputs("Antwort A", "Antwort B"))

    def test_leere_und_none_werte(self):
        self.assertTrue(compare_outputs("", "   \n"))
        self.assertTrue(compare_outputs(None, ""))


if __name__ == "__main__":
    unittest.main()
