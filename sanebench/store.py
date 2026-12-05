"""Persistenz: Run-Verzeichnis, Event-Log und SQLite-Index.

Dreiklang (siehe KB 04):
  runs/<id>/events.jsonl   append-only Wahrheit (eine Zeile je Ereignis)
  runs/<id>/manifest.json  Hashes/Fingerprints, ohne die der Lauf nicht vergleichbar ist
  results/index.db         SQLite-Index für Abfragen über viele Läufe
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    created_at TEXT,
    model TEXT,
    suite_hash TEXT,
    config_fp TEXT,
    hardware_fp TEXT,
    overall REAL,
    pass1 REAL,
    pass_k REAL,
    repeats INTEGER,
    tests INTEGER,
    errors INTEGER,
    meta_json TEXT,
    elapsed_s REAL,
    total_tokens INTEGER,
    prompt_tokens INTEGER,
    completion_tokens INTEGER
);
CREATE TABLE IF NOT EXISTS attempts (
    run_id TEXT, item_id TEXT, category TEXT, attempt INTEGER,
    score REAL, error TEXT, latency_s REAL, ttft_s REAL, tok_per_s REAL,
    prompt_tokens INTEGER, completion_tokens INTEGER, finish_reason TEXT,
    PRIMARY KEY (run_id, item_id, attempt)
);
CREATE TABLE IF NOT EXISTS checks (
    run_id TEXT, item_id TEXT, category TEXT, attempt INTEGER,
    name TEXT, passed INTEGER, skipped INTEGER, detail TEXT
);
CREATE TABLE IF NOT EXISTS items (
    suite_hash TEXT, category TEXT, item_id TEXT, version INTEGER, file_hash TEXT,
    PRIMARY KEY (suite_hash, category, item_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    run_id TEXT, ext_id TEXT, item_id TEXT, user TEXT, vote TEXT, created_at TEXT,
    PRIMARY KEY (run_id, ext_id, item_id, user)
);
CREATE INDEX IF NOT EXISTS idx_runs_model ON runs(model);
CREATE INDEX IF NOT EXISTS idx_attempts_run ON attempts(run_id);
CREATE INDEX IF NOT EXISTS idx_feedback_ext ON feedback(ext_id);
"""

VALID_VOTES = ("useful", "useless", "broken", "unfair")

#: Lauf-Metriken, die auch in bestehenden Datenbanken nachgezogen werden.
RUN_METRIC_COLUMNS = (
    ("elapsed_s", "REAL"),
    ("total_tokens", "INTEGER"),
    ("prompt_tokens", "INTEGER"),
    ("completion_tokens", "INTEGER"),
)


def db_path() -> Path:
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return config.RESULTS_DIR / "index.db"


def _migrate(con: sqlite3.Connection) -> None:
    """Ergänzt fehlende Spalten idempotent (auch für alte Index-Dateien)."""
    existing = {row[1] for row in con.execute("PRAGMA table_info(runs)")}
    for name, sql_type in RUN_METRIC_COLUMNS:
        if name not in existing:
            con.execute(f"ALTER TABLE runs ADD COLUMN {name} {sql_type}")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path())
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    _migrate(con)
    return con


class RunStore:
    """Schreibt Ereignisse und indiziert den Lauf am Ende."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.dir / "events.jsonl"
        self._events = 0

    def event(self, kind: str, **payload) -> None:
        record = {"ts": round(time.time(), 3), "kind": kind, **payload}
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._events += 1

    def write_manifest(self, manifest: dict) -> None:
        (self.dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    def write_summary(self, summary: dict) -> None:
        (self.dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    def index(self, summary: dict) -> None:
        con = connect()
        try:
            agg = summary.get("aggregate", {})
            meta = summary.get("meta", {})
            usage = agg.get("usage") if isinstance(agg.get("usage"), dict) else {}
            con.execute(
                "INSERT OR REPLACE INTO runs (id, created_at, model, suite_hash, "
                "config_fp, hardware_fp, overall, pass1, pass_k, repeats, tests, errors, "
                "meta_json, elapsed_s, total_tokens, prompt_tokens, completion_tokens) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    summary["run_id"], meta.get("started", ""), summary["model"],
                    meta.get("suite_hash", ""), meta.get("config_fp", ""),
                    meta.get("hardware_fp", ""), agg.get("overall"),
                    agg.get("pass1"), agg.get("pass_k"),
                    meta.get("repeats", 1), agg.get("tests", 0), agg.get("errors", 0),
                    json.dumps(meta, ensure_ascii=False),
                    meta.get("elapsed_s"), usage.get("total_tokens"),
                    usage.get("prompt_tokens"), usage.get("completion_tokens"),
                ),
            )
            con.execute("DELETE FROM attempts WHERE run_id = ?", (summary["run_id"],))
            con.execute("DELETE FROM checks WHERE run_id = ?", (summary["run_id"],))
            for res in summary.get("results", []):
                for att in res.get("attempts", []):
                    con.execute(
                        "INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            summary["run_id"], res["id"], res["category"], att["attempt"],
                            att.get("score"), att.get("error"), att.get("latency_s"),
                            att.get("ttft_s"), att.get("tok_per_s"),
                            att.get("prompt_tokens"), att.get("completion_tokens"),
                            att.get("finish_reason"),
                        ),
                    )
                    for chk in att.get("checks", []):
                        con.execute(
                            "INSERT INTO checks VALUES (?,?,?,?,?,?,?,?)",
                            (
                                summary["run_id"], res["id"], res["category"], att["attempt"],
                                chk["check"], int(bool(chk["passed"])), int(bool(chk["skipped"])),
                                chk.get("detail", ""),
                            ),
                        )
            con.commit()
        finally:
            con.close()


def record_items(suite_hash: str, items: list[dict]) -> None:
    con = connect()
    try:
        for it in items:
            con.execute(
                "INSERT OR REPLACE INTO items VALUES (?,?,?,?,?)",
                (suite_hash, it["category"], it["id"], it.get("version", 1), it.get("file_hash", "")),
            )
        con.commit()
    finally:
        con.close()


def run_exists(run_id: str) -> bool:
    """True, wenn der Lauf im Index steht (Voraussetzung für Feedback)."""
    if not db_path().exists():
        return False
    con = connect()
    try:
        row = con.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone()
    finally:
        con.close()
    return row is not None


def add_feedback(run_id: str, ext_id: str, item_id: str, user: str, vote: str,
                 created_at: str | None = None) -> None:
    """Speichert eine Stimme; gleicher Schlüssel (run, ext, item, user) ersetzt."""
    if vote not in VALID_VOTES:
        raise ValueError(f"Ungültiger Vote '{vote}'. Erwartet: {', '.join(VALID_VOTES)}")
    con = connect()
    try:
        con.execute(
            "INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?,?)",
            (run_id, ext_id, item_id, user, vote,
             created_at or time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        con.commit()
    finally:
        con.close()


def feedback_rows(ext_id: str) -> list[dict]:
    """Alle Stimmen einer Extension (über alle Runs und Nutzer)."""
    con = connect()
    try:
        rows = con.execute(
            "SELECT run_id, ext_id, item_id, user, vote, created_at FROM feedback "
            "WHERE ext_id = ? ORDER BY created_at, user", (ext_id,)
        ).fetchall()
    finally:
        con.close()
    return [
        {"run_id": r[0], "ext_id": r[1], "item_id": r[2], "user": r[3],
         "vote": r[4], "created_at": r[5]}
        for r in rows
    ]


def recent_runs(limit: int = 20) -> list[dict]:
    if not db_path().exists():
        return []
    con = connect()
    try:
        rows = con.execute(
            "SELECT id, model, created_at, overall, pass1, pass_k, tests FROM runs "
            "ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        con.close()
    return [
        {"run_id": r[0], "model": r[1], "started": r[2], "overall": r[3],
         "pass1": r[4], "pass_k": r[5], "tests": r[6]}
        for r in rows
    ]
