"""Energie- und Kostenmessung während eines Laufs.

nvidia-smi liefert nur die GPU-Leistung. Der Verbrauch des restlichen Systems
muss der Nutzer über ein Wandmessgerät beisteuern (`system_watt`). Die
Idle-Baseline wird abgezogen, damit das Modell nicht den Leerlauf bezahlt.

Ohne GPU oder ohne nvidia-smi bleibt alles bei `available: False` – es wird
nie eine Ausnahme nach außen gegeben.
"""
from __future__ import annotations

import shutil
import statistics
import subprocess
import threading
import time

# Intervall zwischen zwei Leistungsproben (Sekunden).
SAMPLE_INTERVAL_S = 0.5
_SMI_TIMEOUT_S = 5.0


def _smi_command() -> list[str]:
    return ["nvidia-smi", "--query-gpu=power.draw",
            "--format=csv,noheader,nounits"]


def _read_gpu_watts() -> float | None:
    """Summe der GPU-Leistung in Watt oder None, wenn nicht lesbar."""
    try:
        kwargs = {}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):  # Windows: kein Konsolenfenster
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        proc = subprocess.run(
            _smi_command(),
            capture_output=True, text=True, timeout=_SMI_TIMEOUT_S, **kwargs,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    total = 0.0
    found = False
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            total += float(line)
            found = True
        except ValueError:
            continue
    return total if found else None


class PowerSampler:
    """Liest während eines Laufs im Hintergrund die GPU-Leistung."""

    def __init__(self, interval_s: float = SAMPLE_INTERVAL_S):
        self.interval_s = max(0.05, float(interval_s))
        self.samples: list[tuple[float, float]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.available = shutil.which("nvidia-smi") is not None
        self.reason: str | None = None if self.available else "nvidia-smi nicht gefunden"

    def start(self) -> "PowerSampler":
        if not self.available or self._thread is not None:
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="power-sampler", daemon=True)
        self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stop.is_set():
            watt = _read_gpu_watts()
            if watt is not None:
                self.samples.append((watt, time.time()))
            self._stop.wait(self.interval_s)

    def stop(self) -> dict:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=max(2.0, self.interval_s * 2))
        self._thread = None
        return {
            "available": bool(self.samples),
            "samples": [(round(w, 3), round(t, 3)) for w, t in self.samples],
            "samples_count": len(self.samples),
            "reason": None if self.samples else (self.reason or "keine Leistungswerte gelesen"),
        }


def summarize(samples, *, system_watt: float | None = None,
              price_per_kwh: float | None = None, idle_watt: float | None = None,
              tokens: int = 0) -> dict:
    """Fasst Leistungsproben zu Verbrauch und Kosten zusammen.

    Formeln:
      net  = max(total - idle, 0)
      wh   = net * seconds / 3600
      wh/1k = wh / tokens * 1000
      EUR/1M = wh/1k * price_per_kwh
    """
    pairs = [(float(w), float(t)) for w, t in (samples or [])]
    watts = [w for w, _ in pairs]
    system = float(system_watt or 0.0)
    idle = float(idle_watt or 0.0)

    if not watts:
        return {
            "available": False,
            "mean_gpu_w": None,
            "system_watt": system if system_watt is not None else None,
            "total_w": None,
            "idle_watt": idle if idle_watt is not None else None,
            "net_w": None,
            "seconds": 0.0,
            "wh": None,
            "wh_per_1k_tokens": None,
            "eur_per_1m_tokens": None,
            "price_per_kwh": price_per_kwh,
            "tokens": int(tokens or 0),
            "samples_count": 0,
            "reason": "keine Leistungswerte",
        }

    mean_gpu = statistics.fmean(watts)
    total = mean_gpu + system
    net = max(total - idle, 0.0)
    if len(pairs) > 1:
        seconds = max(pairs[-1][1] - pairs[0][1], 0.0)
    else:
        seconds = SAMPLE_INTERVAL_S
    if seconds <= 0.0:
        seconds = SAMPLE_INTERVAL_S * len(pairs)
    wh = net * seconds / 3600.0

    count = int(tokens or 0)
    if count > 0:
        wh_per_1k = wh / count * 1000.0
        eur_per_1m = (wh_per_1k * price_per_kwh
                      if price_per_kwh is not None else None)
    else:
        wh_per_1k = None
        eur_per_1m = None

    return {
        "available": True,
        "mean_gpu_w": round(mean_gpu, 2),
        "system_watt": system if system_watt is not None else None,
        "total_w": round(total, 2),
        "idle_watt": idle,
        "net_w": round(net, 2),
        "seconds": round(seconds, 2),
        "wh": round(wh, 4),
        "wh_per_1k_tokens": None if wh_per_1k is None else round(wh_per_1k, 3),
        "eur_per_1m_tokens": None if eur_per_1m is None else round(eur_per_1m, 4),
        "price_per_kwh": price_per_kwh,
        "tokens": count,
        "samples_count": len(watts),
        "reason": None,
    }


def measure_idle(seconds: int = 30) -> float:
    """Misst die mittlere GPU-Leistung ohne Last (nur auf ausdrückliche Anforderung)."""
    seconds = max(1, int(seconds))
    sampler = PowerSampler().start()
    if not sampler.available:
        return 0.0
    try:
        time.sleep(seconds)
    finally:
        info = sampler.stop()
    watts = [w for w, _ in info["samples"]]
    return round(statistics.fmean(watts), 2) if watts else 0.0
