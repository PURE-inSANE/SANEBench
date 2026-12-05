"""Eindeutige, sortierbare Arbeitsordner fuer agentic Runs.

Schema::

    agentic_runs/<YYYYMMDD-HHMMSS>_<test-slug>_<modell-slug>[_<4-hex-hash>]

Der Zeitstempel ist lokal (wie ``results/``), UTC steht zusaetzlich in
``run.json``. Kollisionen bekommen einen Hash-Suffix, danach ``-2``, ``-3``.
Jeder Ordner traegt seine eigene ``run.json`` samt Permission-Regel, damit ein
Agent nur diesen einen Ordner lesen und schreiben darf.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import config

SCHEMA_VERSION = 1
SLUG_MAX = 24
# Endungen, die am Testnamen nichts unterscheiden (Kurzname-Regel).
NOISE_SUFFIXES = ("agentic", "purebasic", "html")
MODES = ("single", "delegated")


def _require(value, what: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{what} darf nicht leer sein")
    return text


def _normalize(text: str) -> str:
    """Lowercase, alles ausser ``a-z0-9`` zu ``-``, keine Doppel-/Randstriche."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower())
    return slug.strip("-")


def slugify_test(test_id: str) -> str:
    """Kurzname aus Test-/Item-ID: letztes Pfadsegment, Endungen entfernen."""
    raw = _require(test_id, "Test-ID")
    segment = re.split(r"[\\/]+", raw)[-1]
    slug = _normalize(segment)
    changed = True
    while changed:
        changed = False
        for suffix in NOISE_SUFFIXES:
            tail = "-" + suffix
            if slug.endswith(tail) and len(slug) > len(tail):
                slug = slug[: -len(tail)]
                changed = True
    slug = slug[:SLUG_MAX].strip("-")
    if not slug:
        raise ValueError(f"Test-ID '{test_id}' ergibt keinen gueltigen Slug")
    return slug


def slugify_model(model: str) -> str:
    """Letzter Pfadteil der Modell-ID, ``-GGUF`` entfernen, lowercase."""
    raw = _require(model, "Modell-ID")
    segment = re.split(r"[\\/]+", raw)[-1]
    segment = re.sub(r"-gguf$", "", segment, flags=re.IGNORECASE)
    slug = _normalize(segment)[:SLUG_MAX].strip("-")
    if not slug:
        raise ValueError(f"Modell-ID '{model}' ergibt keinen gueltigen Slug")
    return slug


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else config.ROOT / "agentic_runs"


def _relative_dir(root: Path, name: str) -> str:
    """Ordnerpfad relativ zum Projekt (fuer Permissions und run.json)."""
    candidate = (root / name)
    try:
        return candidate.resolve().relative_to(config.ROOT.resolve()).as_posix()
    except ValueError:
        if root.name == "agentic_runs":
            return f"agentic_runs/{name}"
        return f"{root.name}/{name}"


def run_dir_name(test_id: str, model: str, when: datetime | None = None,
                 root: Path | None = None) -> str:
    """Baut den Ordnernamen und weicht bei Kollision aus (kein Ordner wird angelegt)."""
    base_root = _root(root)
    moment = when or datetime.now()
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    stamp = moment.strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}_{slugify_test(test_id)}_{slugify_model(model)}"
    candidate = base
    if (base_root / candidate).exists():
        digest = hashlib.sha1(base.encode("utf-8")).hexdigest()[:4]
        candidate = f"{base}-{digest}"
        counter = 2
        while (base_root / candidate).exists():
            candidate = f"{base}-{digest}-{counter}"
            counter += 1
    return candidate


def _write_json(path: Path, payload: dict) -> None:
    """Atomar schreiben: temporaere Datei im selben Ordner, dann ``os.replace``."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _iso_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z")


def create_run(test_id: str, model: str, mode: str = "delegated",
               root: Path | None = None, now: datetime | None = None) -> dict:
    """Legt den Run-Ordner an, schreibt ``run.json`` und gibt Pfade zurueck."""
    if mode not in MODES:
        raise ValueError(f"Unbekannter Modus '{mode}' (erlaubt: {', '.join(MODES)})")
    test = _require(test_id, "Test-ID")
    model_id = _require(model, "Modell-ID")
    base_root = _root(root)

    moment = now or datetime.now()
    if moment.tzinfo is not None:
        local = moment.astimezone()
    else:
        local = moment.astimezone()
    name = run_dir_name(test, model_id, when=local, root=base_root)
    run_dir = base_root / name
    run_dir.mkdir(parents=True, exist_ok=False)

    rel = _relative_dir(base_root, name)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "run_dir": rel,
        "test": test,
        "test_slug": slugify_test(test),
        "model": model_id,
        "model_slug": slugify_model(model_id),
        "mode": mode,
        "started_local": local.replace(tzinfo=None).isoformat(timespec="seconds"),
        "started_utc": _iso_utc(local),
        "status": "created",
        "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": f"{rel}/**", "effect": "allow"},
            {"action": "edit", "resource": f"{rel}/**", "effect": "allow"},
            {"action": "glob", "resource": f"{rel}/**", "effect": "allow"},
        ],
        "artifacts": [],
    }
    run_json = run_dir / "run.json"
    _write_json(run_json, payload)
    return {"dir": run_dir, "name": name, "run_json": run_json}


def _scan_artifacts(run_dir: Path) -> list[str]:
    """Alle vorhandenen Dateien relativ zum Run-Ordner (ohne run.json/.tmp)."""
    found = []
    for path in sorted(run_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name == "run.json" or path.name.endswith(".tmp"):
            continue
        found.append(path.relative_to(run_dir).as_posix())
    return found


def finish_run(run_dir: Path | str, status: str = "ok",
               elapsed_s: float | None = None, tokens: int | None = None,
               artifacts: list[str] | None = None) -> dict:
    """Ergaenzt ``run.json`` um Abschlussfelder und schreibt atomar."""
    run_path = Path(run_dir)
    run_json = run_path / "run.json"
    if not run_json.exists():
        raise ValueError(f"Kein Run-Ordner mit run.json: {run_path}")
    payload = json.loads(run_json.read_text(encoding="utf-8"))

    moment = datetime.now()
    payload["finished_local"] = moment.isoformat(timespec="seconds")
    payload["finished_utc"] = _iso_utc(moment)
    payload["status"] = status
    payload["elapsed_s"] = None if elapsed_s is None else round(float(elapsed_s), 3)
    payload["tokens"] = None if tokens is None else int(tokens)
    if artifacts is None:
        payload["artifacts"] = _scan_artifacts(run_path)
    else:
        existing = []
        for entry in artifacts:
            candidate = run_path / str(entry)
            if candidate.is_file():
                existing.append(candidate.relative_to(run_path).as_posix())
        payload["artifacts"] = sorted(dict.fromkeys(existing))

    _write_json(run_json, payload)
    return payload


def _split_frontmatter(text: str) -> tuple[str, str]:
    """Trennt YAML-Frontmatter (ohne ``---``) vom Body."""
    stripped = text.lstrip("\ufeff")
    lines = stripped.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Agent-Datei hat kein YAML-Frontmatter")
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1:])
    raise ValueError("Agent-Datei: Frontmatter nicht geschlossen")


def write_agent_file(run_dir: Path | str, base_agent: str = "voxel-orchestrator",
                     agents_dir: Path | None = None) -> Path:
    """Kopie der Basis-Agent-Datei mit exakter Isolation nur fuer ``run_dir``."""
    run_path = Path(run_dir)
    run_json = run_path / "run.json"
    if not run_json.exists():
        raise ValueError(f"Kein Run-Ordner mit run.json: {run_path}")
    payload = json.loads(run_json.read_text(encoding="utf-8"))
    name = run_path.name
    resource = f"agentic_runs/{name}/**"
    stored = payload.get("permissions") or []
    resource = f"agentic_runs/{name}/**"
    for rule in stored:
        if (isinstance(rule, dict) and rule.get("effect") == "allow"
                and rule.get("resource") not in (None, "*")):
            resource = str(rule["resource"])
            break

    base_dir = Path(agents_dir) if agents_dir is not None else (
        config.HOME / ".config" / "opencode" / "agents")
    base_path = base_dir / f"{base_agent}.md"
    if not base_path.exists():
        raise ValueError(f"Basis-Agent-Datei fehlt: {base_path}")

    front_text, body = _split_frontmatter(
        base_path.read_text(encoding="utf-8-sig"))
    front = yaml.safe_load(front_text) or {}
    if not isinstance(front, dict):
        raise ValueError(f"Agent-Frontmatter ist kein Mapping: {base_path}")

    base_perms = [p for p in (front.get("permissions") or [])
                  if isinstance(p, dict)]
    deny = next((p for p in base_perms if p.get("action") == "*"),
                {"action": "*", "resource": "*", "effect": "deny"})
    # Shell-, Subagent- und Frage-Regeln der Basisdatei bleiben erhalten.
    keep = [p for p in base_perms if p.get("action") not in ("*", "read", "edit", "glob")]
    front["permissions"] = (
        [deny]
        + [{"action": action, "resource": resource, "effect": "allow"}
           for action in ("read", "edit", "glob")]
        + keep
    )

    absolute = str(run_path.resolve())
    workdir = re.compile(r"^Arbeitsverzeichnis:.*$", re.MULTILINE)
    if workdir.search(body):
        body = workdir.sub(lambda _m: f"Arbeitsverzeichnis: `{absolute}`.", body, count=1)
    else:
        body = body.rstrip() + f"\n\nArbeitsverzeichnis: `{absolute}`.\n"

    dumped = yaml.safe_dump(front, sort_keys=False, allow_unicode=True,
                            default_flow_style=False, width=200).rstrip()
    text = f"---\n{dumped}\n---\n{body}"
    if not text.endswith("\n"):
        text += "\n"

    target = base_dir / f"{base_agent}-{name}.md"
    target.write_text(text, encoding="utf-8", newline="\n")
    return target
