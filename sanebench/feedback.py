"""Extension-Feedback: Nutzerstimmen plus objektive Kennzahlen (2-von-2-Regel).

Feedback beeinflusst **nie** Scores, nur Sichtbarkeit und Kuratierung.
Alle Kennzahlen werden aus ``feedback`` und ``attempts`` gelesen; fehlende
Daten bleiben ``None`` statt geschätzt zu werden (KB 13, Abschnitte 6–7).
"""
from __future__ import annotations

from . import store

#: Community-Signal: Quote und Mindestbeteiligung.
USELESS_RATIO_MIN = 0.5
VOTES_MIN = 5
USERS_MIN = 3
#: Objektives Signal.
DIFFICULTY_MAX = 0.95
DISCRIMINATION_MIN = 0.05
BROKEN_RATIO_MIN = 0.2


def vote_summary(ext_id: str) -> dict:
    """Zählt Stimmen je Vote und liefert Quoten.

    Rückgabe: ``useful``/``useless``/``broken``/``unfair``, ``votes_total``,
    ``users_total`` (distinct user), ``useless_ratio`` und ``broken_ratio``.
    Ohne Stimmen sind die Quoten ``0.0``.
    """
    rows = store.feedback_rows(ext_id)
    counts = {vote: 0 for vote in store.VALID_VOTES}
    users: set[str] = set()
    for row in rows:
        if row["vote"] in counts:
            counts[row["vote"]] += 1
        users.add(row["user"])
    total = len(rows)
    return {
        **counts,
        "votes_total": total,
        "users_total": len(users),
        "useless_ratio": (counts["useless"] / total) if total else 0.0,
        "broken_ratio": (counts["broken"] / total) if total else 0.0,
    }


def objective_stats(item_ids: list[str]) -> dict:
    """Objektive Kennzahlen aus ``attempts`` (join ``runs`` für das Modell).

    ``difficulty``: Mittel aller Scores über alle Läufe und Modelle.
    ``discrimination``: max-min der Modellmittel (0.0 bei nur einem Modell).
    Fehlende Daten → beide ``None``; ``models`` enthält die Modellmittel.
    """
    ids = list(dict.fromkeys(item_ids or []))
    empty = {"difficulty": None, "discrimination": None, "models": {},
             "attempts": 0, "items": len(ids)}
    if not ids or not store.db_path().exists():
        return empty

    placeholders = ",".join("?" for _ in ids)
    con = store.connect()
    try:
        rows = con.execute(
            "SELECT a.score, r.model FROM attempts a JOIN runs r ON r.id = a.run_id "
            f"WHERE a.item_id IN ({placeholders})", ids
        ).fetchall()
    finally:
        con.close()

    scores = [score for score, _ in rows if score is not None]
    if not scores:
        return empty

    per_model: dict[str, list[float]] = {}
    for score, model in rows:
        if score is None:
            continue
        per_model.setdefault(model or "-", []).append(score)
    means = {model: sum(vals) / len(vals) for model, vals in per_model.items()}

    return {
        "difficulty": sum(scores) / len(scores),
        "discrimination": max(means.values()) - min(means.values()) if means else None,
        "models": {m: round(v, 4) for m, v in sorted(means.items())},
        "attempts": len(scores),
        "items": len(ids),
    }


def evaluate(ext_id: str, item_ids: list[str]) -> dict:
    """Wendet die 2-von-2-Regel an und gibt alle Eingangsgrößen zurück.

    Status:
      ``low_value``     beide Signale negativ
      ``saturated``     nur objektiv gesättigt
      ``ranking_down``  nur Community negativ
      ``ok``            keins von beiden
    """
    votes = vote_summary(ext_id)
    obj = objective_stats(item_ids)

    community_signal = (
        votes["useless_ratio"] >= USELESS_RATIO_MIN
        and votes["votes_total"] >= VOTES_MIN
        and votes["users_total"] >= USERS_MIN
    )
    difficulty = obj["difficulty"]
    discrimination = obj["discrimination"]
    broken_ratio = votes["broken_ratio"]
    objective_signal = (
        (difficulty is not None and difficulty > DIFFICULTY_MAX)
        or (discrimination is not None and discrimination < DISCRIMINATION_MIN)
        or (broken_ratio > BROKEN_RATIO_MIN)
    )

    if community_signal and objective_signal:
        status = "low_value"
    elif objective_signal:
        status = "saturated"
    elif community_signal:
        status = "ranking_down"
    else:
        status = "ok"

    reasons = []
    if community_signal:
        reasons.append(
            f"community: useless_ratio {votes['useless_ratio']:.2f} ≥ "
            f"{USELESS_RATIO_MIN:.2f}, {votes['votes_total']} Stimmen, "
            f"{votes['users_total']} Nutzer")
    if difficulty is not None and difficulty > DIFFICULTY_MAX:
        reasons.append(f"objektiv: difficulty {difficulty:.2f} > {DIFFICULTY_MAX:.2f}")
    if discrimination is not None and discrimination < DISCRIMINATION_MIN:
        reasons.append(
            f"objektiv: discrimination {discrimination:.2f} < "
            f"{DISCRIMINATION_MIN:.2f}")
    if broken_ratio > BROKEN_RATIO_MIN:
        reasons.append(f"objektiv: broken_ratio {broken_ratio:.2f} > {BROKEN_RATIO_MIN:.2f}")

    return {
        "ext_id": ext_id,
        "item_ids": list(item_ids or []),
        **votes,
        "difficulty": difficulty,
        "discrimination": discrimination,
        "model_means": obj["models"],
        "attempts": obj["attempts"],
        "community_signal": community_signal,
        "objective_signal": objective_signal,
        "status": status,
        "reasons": reasons,
    }
