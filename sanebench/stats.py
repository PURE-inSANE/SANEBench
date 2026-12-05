"""Kleine Statistik-Helfer: Wilson-Intervall und pass^k."""
from __future__ import annotations

import math
import re
from typing import Iterable


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 %-Konfidenzintervall für einen Anteil (Wilson, robuster als Normal-Approx.)."""
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def pass_flags(scores: Iterable[float | None]) -> tuple[float, float]:
    """(pass@1, pass^k) für die Versuche eines Items.

    pass@1 = Mittel der Versuchsscores (Qualität),
    pass^k  = 1.0 nur wenn *alle* k Versuche voll bestanden (Zuverlässigkeit).
    """
    values = [s for s in scores if s is not None]
    if not values:
        return (0.0, 0.0)
    pass1 = sum(values) / len(values)
    passk = 1.0 if all(v >= 0.999 for v in values) else 0.0
    return (pass1, passk)


def compare_outputs(a: str, b: str) -> bool:
    """True, wenn sich zwei Antworten nach Whitespace-Normalisierung gleichen.

    Whitespace wird kollabiert und getrimmt; echte Textabweichungen bleiben sichtbar.
    Grundlage für den Determinismus-Canary (Harness-Befund, kein Modell-Score).
    """
    norm_a = re.sub(r"\s+", " ", str(a or "")).strip()
    norm_b = re.sub(r"\s+", " ", str(b or "")).strip()
    return norm_a == norm_b


def weighted_mean(pairs: Iterable[tuple[float, float]]) -> float | None:
    """pairs = [(wert, gewicht)]; None wenn keine Werte."""
    total_w = 0.0
    total = 0.0
    for value, weight in pairs:
        w = float(weight or 0)
        if w <= 0:
            continue
        total += value * w
        total_w += w
    if total_w <= 0:
        return None
    return total / total_w
