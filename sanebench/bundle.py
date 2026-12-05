"""Ergebnis-Bundles: packen, prüfen, weitergeben.

Ein Bundle enthält alles, um einen Lauf nachzuvollziehen:
  manifest.json     Hashes/Fingerprints (Suite, Config, Hardware)
  summary.json      Aggregate (pass@1, pass^k, CI)
  report.md         lesbarer Bericht
  dashboard.html    statische Auswertung
  raw/*.json        Antworten, Checks, Exec-Ausgaben
  checksums.json    sha256 je Datei + Bundle-Hash
"""
from __future__ import annotations

import hashlib
import json
import time
import zipfile
from pathlib import Path

# Lokale Zusatzdateien, die nie in ein veröffentlichbares Bundle gehören.
BUNDLE_EXCLUDE = {"environment.raw.json"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_bundle(run_dir: Path, out_path: Path | None = None) -> Path:
    if not (run_dir / "summary.json").exists():
        raise SystemExit(f"Kein summary.json in {run_dir}")
    out = out_path or run_dir.parent / f"{run_dir.name}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)

    files = [p for p in run_dir.rglob("*")
             if p.is_file() and p.name != "checksums.json"
             and p.name not in BUNDLE_EXCLUDE]
    checksums = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "run_id": run_dir.name,
                 "files": {str(p.relative_to(run_dir)).replace("\\", "/"): _sha256(p) for p in files}}
    (run_dir / "checksums.json").write_text(
        json.dumps(checksums, ensure_ascii=False, indent=2), encoding="utf-8")

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in run_dir.rglob("*"):
            if p.is_file() and p.name not in BUNDLE_EXCLUDE:
                zf.write(p, p.relative_to(run_dir).as_posix())
    return out


def verify_bundle(path: Path) -> tuple[bool, list[str]]:
    problems: list[str] = []
    if not path.exists():
        return False, [f"nicht gefunden: {path}"]
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "checksums.json" not in names:
            return False, ["checksums.json fehlt"]
        checksums = json.loads(zf.read("checksums.json"))
        for rel, want in checksums.get("files", {}).items():
            if rel not in names:
                problems.append(f"fehlt im Bundle: {rel}")
                continue
            got = hashlib.sha256(zf.read(rel)).hexdigest()
            if got != want:
                problems.append(f"Hash abweichend: {rel}")
        extra = names - set(checksums.get("files", {})) - {"checksums.json"}
        for rel in sorted(extra):
            problems.append(f"nicht im Manifest: {rel}")
    return (not problems), problems
