"""Community-Extensions: Manifest, Loader und Sicherheitsprüfung.

Eine Extension ist ein Verzeichnis mit ``manifest.yaml`` und einer Liste
relativer Item-Dateien (YAML mit ``tests:``). Sie wird **neben** die
Core-Suite geladen und verändert diese nicht: Item-IDs werden mit
``<autor>.<name>.`` präfigiert, die Kategorie ist ``<autor>/<name>``.

Harte Regeln:
- kein Netzwerk, keine dynamischen Importe (nur YAML lesen),
- Item-Pfade dürfen das Extension-Verzeichnis nicht verlassen,
- ``exec``-Items nur mit ``safety.exec: true`` **und** ``allow_untrusted``.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path

import yaml

from . import config

MANIFEST_NAME = "manifest.yaml"
MAX_ITEMS = 20
MAX_ITEM_FILE_BYTES = 1_000_000
DIGEST_SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache"}
DIGEST_SKIP_SUFFIXES = {".pyc", ".pyo"}
DIGEST_SKIP_NAMES = {".DS_Store"}

ID_RE = re.compile(r"^[a-z0-9._-]+/[a-z0-9._-]+$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
ITEM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
RANGE_PART_RE = re.compile(r"^(>=|<=|>|<|=|\^|~)?\s*v?\d+(\.\d+){0,3}$")
KNOWN_MANIFEST_KEYS = {
    "id", "version", "suite_range", "license", "author", "items", "safety",
    "requires", "description", "title",
}


class ExtensionError(Exception):
    """Manifest oder Items einer Extension sind ungültig."""


def _read_yaml(path: Path):
    if path.stat().st_size > MAX_ITEM_FILE_BYTES:
        raise ExtensionError(f"{path.name}: Datei zu groß "
                             f"(> {MAX_ITEM_FILE_BYTES // 1000} kB)")
    try:
        with path.open("r", encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise ExtensionError(f"{path.name}: YAML nicht lesbar: {exc}") from exc
    except OSError as exc:
        raise ExtensionError(f"{path.name}: nicht lesbar: {exc}") from exc


# --------------------------------------------------------------------------
# Deterministischer Digest (Registry)
# --------------------------------------------------------------------------
def _digest_files(base: Path) -> list[tuple[str, bytes]]:
    """Alle relevanten Dateien als (POSIX-Pfad, Bytes), sortiert nach Pfad."""
    base = Path(base)
    if not base.is_dir():
        raise ExtensionError(f"{base}: Verzeichnis nicht gefunden")
    files: list[tuple[str, bytes]] = []
    for path in base.rglob("*"):
        rel = path.relative_to(base)
        if any(part in DIGEST_SKIP_DIRS for part in rel.parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() in DIGEST_SKIP_SUFFIXES or path.name in DIGEST_SKIP_NAMES:
            continue
        try:
            files.append((rel.as_posix(), path.read_bytes()))
        except OSError as exc:
            raise ExtensionError(f"{rel.as_posix()}: nicht lesbar: {exc}") from exc
    files.sort(key=lambda item: item[0])
    return files


def extension_digest(path: Path) -> str:
    """SHA-256 über eine deterministische ZIP-Repräsentation des Ordners.

    Dateien werden nach POSIX-Pfad sortiert, mit festem Zeitstempel und ohne
    Kompression in ein ZIP geschrieben. Derselbe Ordner liefert damit immer
    denselben Hash, unabhängig von Zeitstempeln und Dateisystem-Reihenfolge.
    """
    files = _digest_files(Path(path))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for rel, data in files:
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    return hashlib.sha256(buf.getvalue()).hexdigest()


# --------------------------------------------------------------------------
# Manifest-Validierung
# --------------------------------------------------------------------------
def _range_errors(value) -> list[str]:
    if not isinstance(value, str) or not value.strip():
        return ["suite_range: nicht-leerer String erwartet (z. B. '>=1.4,<2.0')"]
    for part in value.split(","):
        if not RANGE_PART_RE.match(part.strip()):
            return [f"suite_range: ungültiger Ausdruck {part.strip()!r} "
                    "(erwartet z. B. '>=1.4,<2.0')"]
    return []


def manifest_errors(manifest, base: Path | None = None) -> list[str]:
    """Prüft Pflichtfelder, Formate und Item-Pfade eines Manifests."""
    if not isinstance(manifest, dict):
        return ["manifest.yaml muss ein Mapping (Schlüssel/Wert) sein"]
    errs: list[str] = []

    ext_id = manifest.get("id")
    if not isinstance(ext_id, str) or not ID_RE.match(ext_id):
        errs.append("id: Format 'autor/name' mit [a-z0-9._-] erwartet")

    version = manifest.get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        errs.append("version: SemVer 'x.y.z' erwartet")

    errs.extend(_range_errors(manifest.get("suite_range")))

    license_ = manifest.get("license")
    if not isinstance(license_, str) or not license_.strip():
        errs.append("license: nicht-leerer String erwartet")

    author = manifest.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) \
            or not author["name"].strip():
        errs.append("author: Mapping mit nicht-leerem 'name' erwartet")

    items = manifest.get("items")
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        errs.append("items: Liste relativer Dateipfade erwartet")
    elif len(items) > MAX_ITEMS:
        errs.append(f"items: {len(items)} Einträge, max {MAX_ITEMS}")
    elif base is not None:
        for rel in items:
            try:
                _safe_item_path(base, rel)
            except ExtensionError as exc:
                errs.append(str(exc))

    safety = manifest.get("safety", {})
    if not isinstance(safety, dict):
        errs.append("safety: Mapping erwartet")
    else:
        for key in ("exec", "network"):
            if key in safety and not isinstance(safety[key], bool):
                errs.append(f"safety.{key}: bool erwartet")
    return errs


def _safe_item_path(base: Path, rel: str) -> Path:
    """Löst einen Item-Pfad auf und verhindert Path-Traversal."""
    raw = Path(rel)
    if not str(rel).strip():
        raise ExtensionError("items: leerer Pfad")
    if raw.is_absolute() or ".." in raw.parts:
        raise ExtensionError(f"items: Pfad verlässt das Extension-Verzeichnis: {rel}")
    if raw.suffix.lower() not in (".yaml", ".yml"):
        raise ExtensionError(f"items: nur .yaml/.yml erlaubt: {rel}")
    root = base.resolve()
    target = (root / raw).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ExtensionError(
            f"items: Pfad verlässt das Extension-Verzeichnis: {rel}") from exc
    return target


def _manifest_dir(path: Path) -> Path:
    path = Path(path)
    if path.is_file():
        if path.name != MANIFEST_NAME:
            raise ExtensionError(f"{path}: erwartet ein Extension-Verzeichnis "
                                 f"oder {MANIFEST_NAME}")
        path = path.parent
    if not path.is_dir():
        raise ExtensionError(f"{path}: Verzeichnis nicht gefunden")
    if not (path / MANIFEST_NAME).exists():
        raise ExtensionError(f"{path}: {MANIFEST_NAME} fehlt")
    return path


# --------------------------------------------------------------------------
# Laden
# --------------------------------------------------------------------------
def _load_items(base: Path, exts: dict, manifest: dict, warnings: list[str]) -> list[dict]:
    author, name = exts["id"].split("/", 1)
    category = f"{author}/{name}"
    seen: dict[str, str] = {}
    tests: list[dict] = []
    for rel in manifest["items"]:
        path = _safe_item_path(base, rel)
        if not path.exists():
            raise ExtensionError(f"Item-Datei fehlt: {rel}")
        doc = _read_yaml(path)
        if not isinstance(doc, dict) or not isinstance(doc.get("tests"), list):
            raise ExtensionError(f"{rel}: Mapping mit 'tests:'-Liste erwartet")
        if not doc["tests"]:
            warnings.append(f"{rel}: keine Tests")
        for raw in doc["tests"]:
            if not isinstance(raw, dict):
                raise ExtensionError(f"{rel}: Test muss ein Mapping sein")
            item_id = raw.get("id")
            if not isinstance(item_id, str) or not ITEM_ID_RE.match(item_id):
                raise ExtensionError(
                    f"{rel}: ungültige Item-ID {item_id!r} "
                    "(erwartet [A-Za-z0-9][A-Za-z0-9._-]*)")
            if item_id in seen:
                raise ExtensionError(
                    f"{rel}: doppelte Item-ID '{item_id}' (schon in {seen[item_id]})")
            seen[item_id] = rel
            if not raw.get("prompt") and not raw.get("generate"):
                raise ExtensionError(f"{rel}: Item '{item_id}' hat weder prompt noch generate")
            checks = raw.get("checks")
            if not checks:
                warnings.append(f"{rel}: Item '{item_id}' ohne checks")
            elif not isinstance(checks, list):
                raise ExtensionError(f"{rel}: Item '{item_id}': checks muss eine Liste sein")
            exec_spec = raw.get("exec")
            if exec_spec is not None:
                if not isinstance(exec_spec, dict) or not isinstance(
                        exec_spec.get("runtime"), str):
                    raise ExtensionError(
                        f"{rel}: Item '{item_id}': exec braucht 'runtime'")

            test = dict(raw)
            test["id"] = f"{author}.{name}.{item_id}"
            test["category"] = category
            test["_extension"] = {
                "id": exts["id"],
                "version": exts["version"],
                "item": item_id,
                "source": str(path),
            }
            tests.append(test)

    if not tests:
        warnings.append(f"{exts['id']}: keine Items geladen")
    return tests


def load_extension(path: Path) -> dict:
    """Lädt und validiert eine Extension aus Manifest + Item-Dateien."""
    base = _manifest_dir(Path(path))
    manifest = _read_yaml(base / MANIFEST_NAME)
    errs = manifest_errors(manifest, base)
    if errs:
        raise ExtensionError(f"{base}: " + "; ".join(errs))

    warnings = [f"unbekanntes Manifest-Feld '{key}'"
                for key in manifest
                if key not in KNOWN_MANIFEST_KEYS]
    safety = {"exec": False, "network": False}
    safety.update({k: v for k, v in (manifest.get("safety") or {}).items()
                   if k in ("exec", "network")})
    ext = {
        "id": manifest["id"],
        "version": manifest["version"],
        "suite_range": manifest["suite_range"],
        "license": manifest["license"],
        "author": manifest["author"],
        "items": list(manifest["items"]),
        "safety": safety,
        "path": str(base),
        "tests": [],
        "warnings": warnings,
    }
    ext["tests"] = _load_items(base, ext, manifest, warnings)
    return ext


def _filter_exec(ext: dict, allow_untrusted: bool) -> tuple[list[dict], list[dict]]:
    declared = bool(ext["safety"].get("exec"))
    kept: list[dict] = []
    skipped: list[dict] = []
    for test in ext["tests"]:
        if test.get("exec"):
            if not declared:
                skipped.append({"id": ext["id"], "item": test["id"],
                                "reason": "exec-Item, aber safety.exec ist nicht true"})
                continue
            if not allow_untrusted:
                skipped.append({"id": ext["id"], "item": test["id"],
                                "reason": "exec-Item ohne --allow-untrusted"})
                continue
        kept.append(test)
    return kept, skipped


def _candidates(root: Path):
    """Extension-Verzeichnisse finden (eine Autor-Ebene wird übersprungen)."""
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith(".") \
                or child.name == "__pycache__":
            continue
        if (child / MANIFEST_NAME).exists():
            yield child
            continue
        nested = [s for s in sorted(child.iterdir())
                  if s.is_dir() and (s / MANIFEST_NAME).exists()]
        if nested:
            yield from nested
        else:
            yield child


def load_all(root: Path, allow_untrusted: bool = False) -> tuple[list[dict], list[dict]]:
    """Lädt alle Extensions unter ``root``.

    Rückgabe: ``(extensions, skipped)``. ``skipped`` enthält pro verworfenem
    Item/Ordner einen Eintrag mit ``id`` und ``reason``. Fehlerhafte
    Extensions brechen den Lauf nicht ab.
    """
    root = Path(root)
    if not root.is_dir():
        raise ExtensionError(f"Extensions-Verzeichnis nicht gefunden: {root}")
    extensions: list[dict] = []
    skipped: list[dict] = []
    for cand in _candidates(root):
        if not (cand / MANIFEST_NAME).exists():
            skipped.append({"id": cand.name, "reason": f"{MANIFEST_NAME} fehlt"})
            continue
        try:
            ext = load_extension(cand)
        except ExtensionError as exc:
            skipped.append({"id": cand.name, "reason": str(exc)})
            continue
        kept, dropped = _filter_exec(ext, allow_untrusted)
        skipped.extend(dropped)
        ext = {**ext, "tests": kept}
        extensions.append(ext)
    return extensions, skipped


def resolve(spec: str, allow_untrusted: bool = False) -> tuple[list[dict], list[dict]]:
    """Löst ``--extensions <dir|name>`` auf.

    ``dir`` ist ein Extension-Verzeichnis, ein Autor-Verzeichnis oder ein
    Wurzelverzeichnis; ``name`` sucht unter ``extensions/`` nach Ordnername
    oder Manifest-ID.
    """
    path = Path(spec)
    if path.exists():
        if (path.is_dir() and (path / MANIFEST_NAME).exists()) \
                or (path.is_file() and path.name == MANIFEST_NAME):
            ext = load_extension(path)
            kept, skipped = _filter_exec(ext, allow_untrusted)
            return [{**ext, "tests": kept}], skipped
        return load_all(path, allow_untrusted)

    root = config.EXTENSIONS_DIR
    for cand in _candidates(root) if root.is_dir() else []:
        if cand.name == spec:
            ext = load_extension(cand)
            kept, skipped = _filter_exec(ext, allow_untrusted)
            return [{**ext, "tests": kept}], skipped
        manifest_file = cand / MANIFEST_NAME
        if not manifest_file.exists():
            continue
        try:
            manifest = _read_yaml(manifest_file)
        except ExtensionError:
            continue
        if isinstance(manifest, dict) and manifest.get("id") == spec:
            ext = load_extension(cand)
            kept, skipped = _filter_exec(ext, allow_untrusted)
            return [{**ext, "tests": kept}], skipped
    raise ExtensionError(f"Extension '{spec}' nicht gefunden "
                         f"(gesucht unter {root})")
