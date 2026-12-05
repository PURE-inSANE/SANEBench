"""Dauer-Prognose für einen Testlauf.

Basis: gemessene Token-Mittelwerte aus vergangenen Läufen (SQLite) und die
Decode-/Prefill-Raten aus dem Autotune-Cache. Fehlt beides, gelten konservative Defaults.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config, store

DEFAULT_PREFILL_TPS = 300.0
DEFAULT_DECODE_TPS = 40.0
OVERHEAD = 1.15

# Deadline fuer ein Agentic-Item: aus der erwarteten Item-Dauer, aber nie unter
# 1800 s. Fehlt eine belastbare Schaetzung, gilt genau diese Untergrenze.
DEADLINE_MIN_S = 1800.0
DEADLINE_FACTOR = 3.0
DEADLINE_MARGIN_S = 300.0


def _averages() -> dict[str, tuple[float, float]]:
    """Kategorie -> (Ø prompt_tokens, Ø completion_tokens) aus der Historie."""
    if not store.db_path().exists():
        return {}
    con = store.connect()
    try:
        rows = con.execute(
            "SELECT category, AVG(prompt_tokens), AVG(completion_tokens) FROM attempts "
            "WHERE prompt_tokens IS NOT NULL GROUP BY category"
        ).fetchall()
    finally:
        con.close()
    return {r[0]: (float(r[1] or 0), float(r[2] or 0)) for r in rows}


def _rates() -> tuple[float, float]:
    """(prefill_tps, decode_tps): aus Historie, sonst Autotune-Cache, sonst Defaults."""
    prefill = None
    decode = None
    if store.db_path().exists():
        con = store.connect()
        try:
            rows = con.execute(
                "SELECT prompt_tokens, ttft_s, tok_per_s FROM attempts "
                "WHERE ttft_s > 0.5 AND prompt_tokens > 1000"
            ).fetchall()
            if rows:
                values = sorted(r[0] / r[1] for r in rows if r[1])
                prefill = values[len(values) // 2]
            d = con.execute(
                "SELECT tok_per_s FROM attempts WHERE tok_per_s > 1").fetchall()
            if d:
                vals = sorted(r[0] for r in d)
                decode = vals[len(vals) // 2]
        finally:
            con.close()

    path = config.RESULTS_DIR / "autotune.json"
    if (prefill is None or decode is None) and path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            best = next(iter(data.values())).get("best") or {}
            if decode is None and best.get("decode_tps"):
                decode = float(best["decode_tps"])
        except (ValueError, StopIteration, KeyError):
            pass

    prefill = prefill or DEFAULT_PREFILL_TPS
    decode = decode or DEFAULT_DECODE_TPS
    # Plausibilitätsklammer: Cache-Treffer verzerren TTFT nach oben/unten
    prefill = min(max(prefill, 50.0), 2000.0)
    decode = min(max(decode, 1.0), 200.0)
    return (prefill, decode)


def item_seconds(category: str, repeats: int = 1) -> float | None:
    """Erwartete Dauer eines Items aus vorhandenen Werten.

    Basis sind die gemessenen Token-Mittelwerte der Kategorie (SQLite) und die
    Prefill-/Decode-Raten aus ``_rates`` (Historie, Autotune-Cache, Defaults).
    Ohne Messwerte fuer die Kategorie gibt es bewusst **keine** Schaetzung:
    Rueckgabe ``None`` statt einer erfundenen Zahl.
    """
    averages = _averages()
    if category not in averages:
        return None
    prompt, completion = averages[category]
    prefill_tps, decode_tps = _rates()
    seconds = max(1, int(repeats)) * (
        prompt / prefill_tps + completion / decode_tps) * OVERHEAD
    return seconds if seconds > 0 else None


def auto_deadline_s(category: str, repeats: int = 1) -> tuple[float, str]:
    """Deadline fuer ein Agentic-Item plus Quelle.

    Formel: ``max(1800, 3 * erwartete_item_dauer + 300)``. Ohne Schaetzung
    greift die Untergrenze; die Quelle steht als ``estimate`` or ``fallback``
    im Ergebnis (``deadline_source``).
    """
    seconds = item_seconds(category, repeats)
    if seconds is None:
        return DEADLINE_MIN_S, "fallback"
    return max(DEADLINE_MIN_S, DEADLINE_FACTOR * seconds + DEADLINE_MARGIN_S), "estimate"


def estimate(categories: list[str] | None = None, limit: int | None = None,
             repeats: int = 1) -> dict:
    cats = categories or config.all_categories()
    avg = _averages()
    prefill_tps, decode_tps = _rates()
    total_s = 0.0
    per_cat = {}
    for cat in cats:
        suite = config.load_suite(cat)
        n = len(suite.get("tests") or [])
        if limit:
            n = min(n, limit)
        prompt, completion = avg.get(cat, (600.0, 200.0))
        seconds = n * repeats * (prompt / prefill_tps + completion / decode_tps) * OVERHEAD
        per_cat[cat] = {"tests": n, "seconds": round(seconds, 1)}
        total_s += seconds
    return {
        "categories": per_cat,
        "tests": sum(v["tests"] for v in per_cat.values()),
        "seconds": round(total_s, 1),
        "minutes": round(total_s / 60, 1),
        "assumed_prefill_tps": round(prefill_tps, 1),
        "assumed_decode_tps": round(decode_tps, 1),
        "source": "autotune-cache" if prefill_tps != DEFAULT_PREFILL_TPS else "defaults",
    }
