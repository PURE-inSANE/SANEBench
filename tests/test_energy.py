"""Tests für Energie- und Kostenmessung (ohne GPU)."""
import unittest
from unittest import mock

from sanebench import energy


def _samples(watt: float, seconds: float, interval: float = 0.5) -> list[tuple[float, float]]:
    count = int(seconds / interval) + 1
    return [(watt, i * interval) for i in range(count)]


class TestSummarize(unittest.TestCase):
    def test_known_values(self):
        # 200 W GPU, 280 W System, 95 W Idle, 60 s, 1200 Tokens, 0,32 €/kWh
        result = energy.summarize(_samples(200.0, 60.0), system_watt=280,
                                 price_per_kwh=0.32, idle_watt=95, tokens=1200)
        self.assertTrue(result["available"])
        self.assertAlmostEqual(result["mean_gpu_w"], 200.0, places=2)
        self.assertAlmostEqual(result["total_w"], 480.0, places=2)
        self.assertAlmostEqual(result["net_w"], 385.0, places=2)
        self.assertAlmostEqual(result["seconds"], 60.0, places=1)
        self.assertAlmostEqual(result["wh"], 6.4167, places=3)
        self.assertAlmostEqual(result["wh_per_1k_tokens"], 5.35, places=2)
        self.assertAlmostEqual(result["eur_per_1m_tokens"], 1.71, places=2)
        self.assertEqual(result["samples_count"], len(_samples(200.0, 60.0)))

    def test_zero_tokens_returns_none(self):
        result = energy.summarize(_samples(200.0, 10.0), system_watt=280,
                                  price_per_kwh=0.32, idle_watt=95, tokens=0)
        self.assertTrue(result["available"])
        self.assertIsNone(result["wh_per_1k_tokens"])
        self.assertIsNone(result["eur_per_1m_tokens"])

    def test_empty_samples_not_available(self):
        result = energy.summarize([], system_watt=280, price_per_kwh=0.32,
                                  idle_watt=95, tokens=1200)
        self.assertFalse(result["available"])
        self.assertIsNone(result["mean_gpu_w"])
        self.assertIsNone(result["wh_per_1k_tokens"])

    def test_no_price_omits_euro(self):
        result = energy.summarize(_samples(200.0, 60.0), system_watt=280,
                                  idle_watt=95, tokens=1200)
        self.assertTrue(result["available"])
        self.assertIsNotNone(result["wh_per_1k_tokens"])
        self.assertIsNone(result["eur_per_1m_tokens"])


class TestPowerSampler(unittest.TestCase):
    def test_without_nvidia_smi(self):
        with mock.patch("shutil.which", return_value=None):
            sampler = energy.PowerSampler()
        self.assertFalse(sampler.available)
        info = sampler.stop()
        self.assertFalse(info["available"])
        self.assertEqual(info["samples_count"], 0)

    def test_sampler_accepts_samples(self):
        sampler = energy.PowerSampler()
        sampler.samples = [(150.0, 1.0), (250.0, 1.5)]
        info = sampler.stop()
        self.assertTrue(info["available"])
        self.assertEqual(info["samples_count"], 2)


if __name__ == "__main__":
    unittest.main()
