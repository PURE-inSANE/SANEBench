"""Harness-Vergleich zweier Läufe (Backend-Parität).

Der Vergleich liest ausschließlich gespeicherte Werte aus ``summary.json``.
Es wird nichts geschätzt: fehlt eine Metrik, bleibt sie ``None``. Ein
Unterschied in ``meta`` ist ein Harness-Effekt, keine Aussage über
Modellqualität.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config

#: Vergleichbare Metriken (Reihenfolge bestimmt die deterministische Ausgabe).
METRIC_KEYS = ("overall", "pass_k", "elapsed_s", "tokens", "tokens_per_s", "ttft_ms")

#: Harness-Felder, deren Unterschied als ``differences`` gemeldet wird.
HARNESS_KEYS = ("streaming", "reasoning_effort", "temperature", "max_tokens",
                "check_engine_version")

#: Anteilige Metriken werden in Prozentpunkten dargestellt.
_PERCENT_KEYS = {"overall", "pass_k"}


class ParityError(RuntimeError):
    """Fehlender oder unlesbarer Lauf."""


def _summary_path(run_id_or_path: str | Path) -> Path:
    value = Path(str(run_id_or_path)).expanduser()
    if value.exists():
        return value / "summary.json" if value.is_dir() else value

    run_id = str(run_id_or_path)
    if run_id == "latest":
        latest = config.RESULTS_DIR / "latest.txt"
        if latest.exists():
            run_id = latest.read_text(encoding="utf-8").strip()
    candidate = config.RESULTS_DIR / run_id
    if candidate.is_dir():
        candidate = candidate / "summary.json"
    if not candidate.exists():
        raise ParityError(
            f"Run nicht gefunden: {run_id!r} "
            f"(erwartet: {config.RESULTS_DIR / run_id / 'summary.json'})")
    return candidate


def load_run(run_id_or_path: str | Path) -> dict:
    """Lädt ``results/<id>/summary.json`` oder einen direkten Pfad.

    Akzeptiert eine Run-ID, ``latest``, ein Run-Verzeichnis oder die
    ``summary.json`` selbst. Fehler werden als :class:`ParityError` gemeldet.
    """
    path = _summary_path(run_id_or_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ParityError(f"Lauf nicht lesbar: {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ParityError(f"Ungültiges JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ParityError(f"summary.json enthält kein Objekt: {path}")
    return data


def _number(value) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _items(summary: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for entry in summary.get("results") or []:
        if not isinstance(entry, dict) or entry.get("id") is None:
            continue
        out[str(entry["id"])] = entry
    return out


def _item_score(entry: dict) -> float | None:
    return _number(entry.get("score"))


def _total_tokens(summary: dict) -> int | None:
    aggregate = summary.get("aggregate") or {}
    usage = aggregate.get("usage") if isinstance(aggregate.get("usage"), dict) else {}
    value = _number(usage.get("total_tokens"))
    if value is not None:
        return int(value)
    total = 0
    found = False
    for entry in summary.get("results") or []:
        usage = entry.get("usage") or {}
        if not isinstance(usage, dict):
            continue
        value = _number(usage.get("total_tokens"))
        if value is None:
            completion = _number(usage.get("completion_tokens"))
            prompt = _number(usage.get("prompt_tokens"))
            if completion is None and prompt is None:
                continue
            value = (completion or 0) + (prompt or 0)
        total += int(value)
        found = True
    return total if found else None


def _mean_item_metric(summary: dict, key: str) -> float | None:
    values = []
    for entry in summary.get("results") or []:
        value = _number(entry.get(key))
        if value is not None:
            values.append(float(value))
    return _mean(values)


def metrics_of(summary: dict) -> dict:
    """Sammelt die Vergleichsmetriken eines Laufs (nur gespeicherte Werte)."""
    meta = summary.get("meta") or {}
    aggregate = summary.get("aggregate") or {}
    ttft_s = _mean_item_metric(summary, "ttft_s")
    return {
        "overall": _number(aggregate.get("overall")),
        "pass_k": _number(aggregate.get("pass_k")),
        "elapsed_s": _number(summary.get("elapsed_s",
                                         meta.get("elapsed_s"))),
        "tokens": _total_tokens(summary),
        "tokens_per_s": _mean_item_metric(summary, "tok_per_s"),
        "ttft_ms": None if ttft_s is None else ttft_s * 1000.0,
    }


def _profile(summary: dict) -> str | None:
    meta = summary.get("meta") or {}
    for value in (summary.get("profile"), meta.get("profile"),
                  meta.get("run_profile")):
        if value not in (None, ""):
            return str(value)
    return None


def _backend(summary: dict) -> object:
    return (summary.get("meta") or {}).get("backend")


def _suite_version(summary: dict) -> str | None:
    meta = summary.get("meta") or {}
    for value in (meta.get("suite_version"), meta.get("suite_hash"),
                  summary.get("suite_version")):
        if value not in (None, ""):
            return str(value)
    return None


def _harness_value(meta: dict, key: str):
    if key in meta:
        return meta.get(key)
    harness = meta.get("harness")
    if isinstance(harness, dict) and key in harness:
        return harness.get(key)
    return None


def _delta(a, b):
    if a is None or b is None:
        return None
    return b - a


def compare_runs(a: dict, b: dict) -> dict:
    """Vergleicht zwei geladene ``summary``-Dicts.

    ``compatible`` ist nur wahr bei gleicher Item-Menge und gleichem Profil.
    Alle übrigen Beobachtungen landen in ``warnings`` bzw. ``harness``.
    """
    meta_a = a.get("meta") or {}
    meta_b = b.get("meta") or {}
    model_a = a.get("model")
    model_b = b.get("model")
    profile_a = _profile(a)
    profile_b = _profile(b)

    items_a = _items(a)
    items_b = _items(b)
    ids_a = set(items_a)
    ids_b = set(items_b)
    common = sorted(ids_a & ids_b)

    warnings: list[str] = []
    if model_a != model_b:
        warnings.append(f"anderes Modell: {model_a!r} != {model_b!r}")
    if _backend(a) != _backend(b):
        warnings.append(f"anderes Backend: {_backend(a)!r} != {_backend(b)!r}")
    if ids_a != ids_b:
        only_a = sorted(ids_a - ids_b)
        only_b = sorted(ids_b - ids_a)
        parts = []
        if only_a:
            parts.append(f"nur A: {', '.join(only_a)}")
        if only_b:
            parts.append(f"nur B: {', '.join(only_b)}")
        warnings.append(f"unterschiedliche Item-Menge ({'; '.join(parts)})")
    suite_a = _suite_version(a)
    suite_b = _suite_version(b)
    if suite_a != suite_b:
        warnings.append(f"unterschiedliche Suite-Version: {suite_a!r} != {suite_b!r}")
    if profile_a != profile_b:
        warnings.append(f"unterschiedliches Profil: {profile_a!r} != {profile_b!r}")

    comparable = ids_a == ids_b and profile_a == profile_b

    metrics_a = metrics_of(a)
    metrics_b = metrics_of(b)
    metrics = {
        "a": metrics_a,
        "b": metrics_b,
        "delta": {key: _delta(metrics_a.get(key), metrics_b.get(key))
                  for key in METRIC_KEYS},
    }

    items = {}
    for item_id in common:
        score_a = _item_score(items_a[item_id])
        score_b = _item_score(items_b[item_id])
        items[item_id] = {
            "score_a": score_a,
            "score_b": score_b,
            "delta": _delta(score_a, score_b),
        }

    differences = []
    for key in HARNESS_KEYS:
        value_a = _harness_value(meta_a, key)
        value_b = _harness_value(meta_b, key)
        if value_a != value_b:
            differences.append({"key": key, "a": value_a, "b": value_b})

    return {
        "run_a": a.get("run_id"),
        "run_b": b.get("run_id"),
        "model_a": model_a,
        "model_b": model_b,
        "compatible": comparable,
        "warnings": warnings,
        "metrics": metrics,
        "items": items,
        "backend": {"a": _backend(a), "b": _backend(b)},
        "harness": {
            "differences": differences,
            "profile_a": profile_a,
            "profile_b": profile_b,
        },
    }


def _fmt_value(key: str, value) -> str:
    if value is None:
        return "-"
    if key in _PERCENT_KEYS:
        return f"{value * 100:.1f} %"
    if key == "tokens":
        return f"{value:.0f}"
    if key == "elapsed_s":
        return f"{value:.2f} s"
    if key == "tokens_per_s":
        return f"{value:.1f}"
    if key == "ttft_ms":
        return f"{value:.0f} ms"
    return str(value)


def _fmt_delta(key: str, value) -> str:
    if value is None:
        return "-"
    sign = "+" if value >= 0 else ""
    if key in _PERCENT_KEYS:
        return f"{sign}{value * 100:.1f} pp"
    if key == "tokens":
        return f"{sign}{value:.0f}"
    if key == "elapsed_s":
        return f"{sign}{value:.2f} s"
    if key == "tokens_per_s":
        return f"{sign}{value:.1f}"
    if key == "ttft_ms":
        return f"{sign}{value:.0f} ms"
    return f"{sign}{value}"


def _fmt_score(value) -> str:
    return "-" if value is None else f"{value * 100:.0f} %"


def _fmt_score_delta(value) -> str:
    if value is None:
        return "-"
    sign = "+" if value >= 0 else ""
    return f"{sign}{value * 100:.0f} pp"


def render_text(result: dict) -> str:
    """Kompakte Textdarstellung für die CLI."""
    lines = [
        f"Vergleich: {result.get('run_a')} vs {result.get('run_b')}",
        f"Modell A: {result.get('model_a')}",
        f"Modell B: {result.get('model_b')}",
    ]
    backend = result.get("backend") or {}
    if backend.get("a") is not None or backend.get("b") is not None:
        lines.append(f"Backend: {backend.get('a')} / {backend.get('b')}")
    lines.append(f"Kompatibel: {'ja' if result.get('compatible') else 'nein'}")
    lines.append("")
    lines.append("| Metrik | A | B | Delta (B-A) |")
    lines.append("|---|---:|---:|---:|")
    metrics = result.get("metrics") or {}
    m_a = metrics.get("a") or {}
    m_b = metrics.get("b") or {}
    delta = metrics.get("delta") or {}
    for key in METRIC_KEYS:
        lines.append(
            f"| {key} | {_fmt_value(key, m_a.get(key))} "
            f"| {_fmt_value(key, m_b.get(key))} "
            f"| {_fmt_delta(key, delta.get(key))} |")

    lines.append("")
    changed = [(item_id, value) for item_id, value in (result.get("items") or {}).items()
               if value.get("delta") not in (None, 0)]
    if changed:
        lines.append(f"Items mit Abweichung ({len(changed)}):")
        lines.append("")
        lines.append("| Item | A | B | Delta |")
        lines.append("|---|---:|---:|---:|")
        for item_id, value in changed:
            lines.append(
                f"| {item_id} | {_fmt_score(value.get('score_a'))} "
                f"| {_fmt_score(value.get('score_b'))} "
                f"| {_fmt_score_delta(value.get('delta'))} |")
    else:
        lines.append("Items mit Abweichung: keine")

    warnings = result.get("warnings") or []
    if warnings:
        lines.append("")
        lines.append("Warnungen:")
        lines.extend(f"- {warning}" for warning in warnings)

    differences = (result.get("harness") or {}).get("differences") or []
    if differences:
        lines.append("")
        lines.append("Harness-Unterschiede (meta):")
        for entry in differences:
            lines.append(f"- {entry['key']}: {entry['a']!r} != {entry['b']!r}")

    return "\n".join(lines)


def render_json(result: dict) -> dict:
    """JSON-sichere, deterministische Fassung des Vergleichs.

    Dict-Reihenfolge folgt der Definition, Item-IDs sind sortiert.
    """
    metrics = result.get("metrics") or {}
    delta = metrics.get("delta") or {}
    return {
        "run_a": result.get("run_a"),
        "run_b": result.get("run_b"),
        "model_a": result.get("model_a"),
        "model_b": result.get("model_b"),
        "compatible": bool(result.get("compatible")),
        "warnings": list(result.get("warnings") or []),
        "metrics": {
            "a": {key: (metrics.get("a") or {}).get(key) for key in METRIC_KEYS},
            "b": {key: (metrics.get("b") or {}).get(key) for key in METRIC_KEYS},
            "delta": {key: delta.get(key) for key in METRIC_KEYS},
        },
        "items": {
            item_id: {
                "score_a": value.get("score_a"),
                "score_b": value.get("score_b"),
                "delta": value.get("delta"),
            }
            for item_id, value in sorted((result.get("items") or {}).items())
        },
        "backend": {
            "a": (result.get("backend") or {}).get("a"),
            "b": (result.get("backend") or {}).get("b"),
        },
        "harness": {
            "differences": [
                {"key": entry.get("key"), "a": entry.get("a"), "b": entry.get("b")}
                for entry in (result.get("harness") or {}).get("differences") or []
            ],
            "profile_a": (result.get("harness") or {}).get("profile_a"),
            "profile_b": (result.get("harness") or {}).get("profile_b"),
        },
    }
