"""Ergebnis-Bundles: packen, prüfen, weitergeben.

Ein Bundle enthält alles, um einen Lauf nachzuvollziehen:
  manifest.json     Hashes/Fingerprints (Suite, Config, Hardware, Umgebung)
  summary.json      Aggregate (pass@1, pass^k, CI)
  report.md         lesbarer Bericht
  dashboard.html    statische Auswertung
  raw/*.json        Antworten, Checks, Exec-Ausgaben
  environment.json  nur bei freigegebenen Details (redigierte Fassung)
  checksums.json    sha256 je Datei, Umgebungsmodus und Bundle-Hashes

Lokal bleiben immer ``environment.raw.json`` (unredigiert) und
``environment.shared.json`` (Arbeitsstand der Redaktion).
"""
from __future__ import annotations

import hashlib
import json
import time
import zipfile
from pathlib import Path

from . import environment

# Lokale Zusatzdateien, die nie in ein veröffentlichbares Bundle gehören.
BUNDLE_EXCLUDE = {"environment.raw.json"}
_LOCAL_ONLY = BUNDLE_EXCLUDE | {"environment.shared.json", "environment.json"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dump(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


def _manifest(run_dir: Path) -> dict:
    try:
        data = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def build_bundle(run_dir: Path, out_path: Path | None = None, *,
                 environment_payload: dict | None = None,
                 environment_mode: str | None = None,
                 environment_hash: str | None = None,
                 environment_shared_hash: str | None = None) -> Path:
    """Bundle bauen; Details nur über eine bereits redigierte Fassung.

    ``environment.raw.json`` wird nie übernommen. Ist ``environment_payload``
    gesetzt, landet ausschließlich diese (geprüfte) Fassung als
    ``environment.json`` im Zip; ``environment_mode`` sowie beide Hashes
    stehen in ``manifest.json`` und ``checksums.json``.
    """
    run_dir = Path(run_dir)
    if not (run_dir / "summary.json").exists():
        raise SystemExit(f"Kein summary.json in {run_dir}")
    out = Path(out_path) if out_path else run_dir.parent / f"{run_dir.name}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)

    files = [p for p in run_dir.rglob("*")
             if p.is_file() and p.name not in _LOCAL_ONLY
             and p.name not in {"checksums.json", "manifest.json"}]
    contents: dict[str, bytes] = {}

    if environment_payload is not None:
        if environment_shared_hash is None:
            environment_shared_hash = environment.fingerprint(environment_payload)
        contents["environment.json"] = _dump(environment_payload)

    manifest = _manifest(run_dir)
    if environment_mode:
        manifest["environment_mode"] = environment_mode
    if environment_hash:
        manifest["environment_hash"] = environment_hash
    if environment_shared_hash:
        manifest["environment_shared_hash"] = environment_shared_hash
    contents["manifest.json"] = _dump(manifest)

    checksums: dict = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "run_id": run_dir.name,
        "files": {str(p.relative_to(run_dir)).replace("\\", "/"): _sha256(p)
                  for p in files},
    }
    if environment_mode:
        checksums["environment_mode"] = environment_mode
    if environment_hash:
        checksums["environment_hash"] = environment_hash
    if environment_shared_hash:
        checksums["environment_shared_hash"] = environment_shared_hash
    for rel, blob in contents.items():
        checksums["files"][rel] = hashlib.sha256(blob).hexdigest()
    checksums_bytes = _dump(checksums)
    (run_dir / "checksums.json").write_bytes(checksums_bytes)

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            zf.write(p, p.relative_to(run_dir).as_posix())
        for rel in sorted(contents):
            zf.writestr(rel, contents[rel])
        zf.writestr("checksums.json", checksums_bytes)
    return out


def verify_bundle(path: Path) -> tuple[bool, list[str]]:
    problems: list[str] = []
    if not path.exists():
        return False, [f"nicht gefunden: {path}"]
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "checksums.json" not in names:
            return False, ["checksums.json fehlt"]
        try:
            checksums = json.loads(zf.read("checksums.json"))
        except ValueError:
            return False, ["checksums.json ist kein gültiges JSON"]
        if "environment.raw.json" in names:
            problems.append("Rohumgebung im Bundle: environment.raw.json")
        files = checksums.get("files", {})
        for rel, want in files.items():
            if rel not in names:
                problems.append(f"fehlt im Bundle: {rel}")
                continue
            got = hashlib.sha256(zf.read(rel)).hexdigest()
            if got != want:
                problems.append(f"Hash abweichend: {rel}")
        extra = names - set(files) - {"checksums.json"}
        for rel in sorted(extra):
            problems.append(f"nicht im Manifest: {rel}")

        shared = checksums.get("environment_shared_hash")
        original = checksums.get("environment_hash")
        if shared:
            if "environment.json" not in names:
                problems.append("environment_shared_hash gesetzt, environment.json fehlt")
            else:
                try:
                    data = json.loads(zf.read("environment.json"))
                except ValueError:
                    data = None
                if not isinstance(data, dict):
                    problems.append("environment.json ist kein JSON-Objekt")
                elif environment.fingerprint(data) != shared:
                    problems.append("environment_shared_hash weicht ab")
        if "environment.json" in names and not shared:
            problems.append("environment.json ohne environment_shared_hash")
        try:
            manifest = json.loads(zf.read("manifest.json"))
        except (KeyError, ValueError):
            manifest = None
        if isinstance(manifest, dict):
            for key, value in (("environment_hash", original),
                               ("environment_shared_hash", shared),
                               ("environment_mode", checksums.get("environment_mode"))):
                if value and manifest.get(key) and manifest.get(key) != value:
                    problems.append(f"Manifest/Hashliste uneinig: {key}")
    return (not problems), problems
