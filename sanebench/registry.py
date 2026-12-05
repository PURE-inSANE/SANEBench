"""Statische Registry für Community-Extensions.

Die Registry ist eine JSON-Datei (``registry/index.json``), die lokal oder über
HTTP(S) gelesen wird. ``install`` lädt eine Extension aus der Registry, einer
direkten ZIP-URL oder einem lokalen Ordner und entpackt sie mit harten Grenzen.
Es gibt **keinen** dynamischen Import und keine Ausführung von Extension-Code.

Harte Regeln:
- nur HTTP(S) oder lokale Pfade, kein ``file://``,
- ZIP-Mitglieder ohne absolute Pfade, ``..``, Symlinks oder Laufwerksbuchstaben,
- maximal 20 MB entpackt, maximal 200 Dateien,
- Manifest-Validierung vor dem Verschieben ins Ziel; bei Fehler bleibt nichts zurück.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import config
from .extensions import (
    ID_RE,
    MANIFEST_NAME,
    VERSION_RE,
    ExtensionError,
    extension_digest,
    load_extension,
)

SCHEMA_VERSION = 1
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_FILES = 200
MAX_INDEX_BYTES = 2 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DEFAULT_INDEX = "registry/index.json"


class RegistryError(Exception):
    """Registry-Index oder Installation ist ungültig."""


# --------------------------------------------------------------------------
# Index laden und durchsuchen
# --------------------------------------------------------------------------
def _is_url(value: str) -> bool:
    return value.lower().startswith(("http://", "https://"))


def _local_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() and not path.exists():
        fallback = config.ROOT / path
        if fallback.exists():
            return fallback
    return path


def _read_local_bytes(path: Path, what: str) -> bytes:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise RegistryError(f"{what} nicht lesbar: {path}: {exc}") from exc
    if size > MAX_INDEX_BYTES:
        raise RegistryError(f"{what} zu groß: {path} (> {MAX_INDEX_BYTES // 1000} kB)")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise RegistryError(f"{what} nicht lesbar: {path}: {exc}") from exc


def _read_url_bytes(url: str, timeout: float, limit: int, what: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "SANEBench-Registry/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(limit + 1)
    except (urllib.error.URLError, urllib.error.HTTPError, http.client.HTTPException,
            TimeoutError, OSError, ValueError) as exc:
        raise RegistryError(f"{what} nicht abrufbar: {url}: {exc}") from exc
    if len(data) > limit:
        raise RegistryError(f"{what} zu groß: {url} (> {limit // 1000} kB)")
    return data


def _validate_entry(entry, position: int) -> list[str]:
    where = f"extensions[{position}]"
    if not isinstance(entry, dict):
        return [f"{where}: Mapping erwartet"]
    errs: list[str] = []
    ext_id = entry.get("id")
    if not isinstance(ext_id, str) or not ID_RE.match(ext_id):
        errs.append(f"{where}.id: Format 'autor/name' erwartet")
    version = entry.get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        errs.append(f"{where}.version: SemVer 'x.y.z' erwartet")
    for key in ("license", "author", "url"):
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            errs.append(f"{where}.{key}: nicht-leerer String erwartet")
    sha = entry.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        errs.append(f"{where}.sha256: 64 Hex-Zeichen erwartet")
    if "description" in entry and not isinstance(entry["description"], str):
        errs.append(f"{where}.description: String erwartet")
    safety = entry.get("safety")
    if not isinstance(safety, dict):
        errs.append(f"{where}.safety: Mapping erwartet")
    else:
        for key in ("exec", "network"):
            if key in safety and not isinstance(safety[key], bool):
                errs.append(f"{where}.safety.{key}: bool erwartet")
    return errs


def load_index(path_or_url: str, timeout: float = 5) -> dict:
    """Liest und validiert ``registry/index.json`` (Pfad oder HTTP(S)-URL)."""
    value = str(path_or_url)
    if _is_url(value):
        raw = _read_url_bytes(value, timeout, MAX_INDEX_BYTES, "Registry-Index")
        source = value
    else:
        path = _local_path(value)
        raw = _read_local_bytes(path, "Registry-Index")
        source = str(path)
    try:
        index = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RegistryError(f"Registry-Index ist kein gültiges JSON: {exc}") from exc
    if not isinstance(index, dict):
        raise RegistryError("Registry-Index muss ein JSON-Objekt sein")
    if index.get("schema_version") != SCHEMA_VERSION:
        raise RegistryError(f"schema_version {SCHEMA_VERSION} erwartet")
    entries = index.get("extensions")
    if not isinstance(entries, list):
        raise RegistryError("extensions: Liste erwartet")
    errs: list[str] = []
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        errs.extend(_validate_entry(entry, i))
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            if entry["id"] in seen:
                errs.append(f"extensions[{i}].id: doppelt ({entry['id']})")
            seen.add(entry["id"])
    if errs:
        raise RegistryError("Registry-Index ungültig: " + "; ".join(errs))
    result = {"schema_version": SCHEMA_VERSION, "extensions": entries}
    result["_source"] = source
    return result


def search(index: dict, query: str = "") -> list[dict]:
    """Filtert Einträge nach id/description und sortiert nach id."""
    needle = (query or "").strip().lower()
    rows = [e for e in (index.get("extensions") or []) if isinstance(e, dict)]
    if needle:
        rows = [e for e in rows
                if needle in str(e.get("id", "")).lower()
                or needle in str(e.get("description", "")).lower()]
    return sorted(rows, key=lambda e: str(e.get("id", "")))


def _find_entry(index: dict | None, ext_id: str) -> dict | None:
    for entry in (index or {}).get("extensions") or []:
        if isinstance(entry, dict) and entry.get("id") == ext_id:
            return entry
    return None


def _load_default_index() -> dict:
    for path in (Path(DEFAULT_INDEX), config.ROOT / DEFAULT_INDEX):
        if path.exists():
            return load_index(str(path))
    raise RegistryError(f"Registry-Index nicht gefunden ({DEFAULT_INDEX})")


# --------------------------------------------------------------------------
# ZIP-Sicherheit
# --------------------------------------------------------------------------
def _member_parts(name: str) -> list[str] | None:
    """Normalisiert ein ZIP-Mitglied; ``None`` für reine Verzeichniseinträge."""
    if "\x00" in name:
        raise RegistryError("ZIP-Mitglied mit Null-Byte")
    raw = name.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise RegistryError(f"ZIP-Mitglied mit absolutem Pfad: {name}")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise RegistryError(f"ZIP-Mitglied verlässt das Zielverzeichnis: {name}")
    if any(":" in part for part in parts):
        raise RegistryError(f"ZIP-Mitglied mit ungültigem Pfad: {name}")
    return parts or None


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _strip_prefix(nodes: list[tuple[list[str], zipfile.ZipInfo]]) -> int:
    """Erkennt einen gemeinsamen Top-Level-Ordner (GitHub-ZIP)."""
    if not nodes:
        return 0
    firsts = {parts[0] for parts, _ in nodes}
    if len(firsts) == 1 and all(len(parts) >= 2 for parts, _ in nodes):
        return 1
    return 0


def _extract_zip(data: bytes, target: Path) -> None:
    target = target.resolve()
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise RegistryError(f"ZIP nicht lesbar: {exc}") from exc
    with zf:
        nodes: list[tuple[list[str], zipfile.ZipInfo]] = []
        total = 0
        for info in zf.infolist():
            if _is_symlink(info):
                raise RegistryError(f"ZIP enthält Symlink: {info.filename}")
            if info.flag_bits & 0x1:
                raise RegistryError(f"ZIP ist verschlüsselt: {info.filename}")
            parts = _member_parts(info.filename)
            if parts is None or info.is_dir():
                continue
            if len(nodes) >= MAX_FILES:
                raise RegistryError(f"ZIP enthält mehr als {MAX_FILES} Dateien")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise RegistryError(
                    f"ZIP ist entpackt zu groß (> {MAX_TOTAL_BYTES // 1024 // 1024} MB)")
            nodes.append((parts, info))
        if not nodes:
            raise RegistryError("ZIP enthält keine Dateien")

        strip = _strip_prefix(nodes)
        seen: set[str] = set()
        for parts, info in nodes:
            rel = parts[strip:]
            key = "/".join(rel)
            if not key:
                raise RegistryError(f"ZIP-Mitglied ohne Dateinamen: {info.filename}")
            if key in seen:
                raise RegistryError(f"ZIP enthält doppelten Pfad: {key}")
            seen.add(key)
            destination = target.joinpath(*rel)
            try:
                destination.resolve().relative_to(target)
            except ValueError as exc:
                raise RegistryError(
                    f"ZIP-Mitglied verlässt das Zielverzeichnis: {info.filename}") from exc
            destination.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            try:
                with zf.open(info) as source, destination.open("wb") as out:
                    while True:
                        chunk = source.read(64 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > info.file_size or written > MAX_TOTAL_BYTES:
                            raise RegistryError(
                                f"ZIP-Mitglied zu groß: {info.filename}")
                        out.write(chunk)
            except zipfile.BadZipFile as exc:
                raise RegistryError(f"ZIP-Mitglied defekt: {info.filename}: {exc}") from exc


def _copy_local(source: Path, target: Path) -> None:
    source = Path(source)
    if source.is_file():
        try:
            if source.stat().st_size > MAX_ARCHIVE_BYTES:
                raise RegistryError(f"{source}: ZIP zu groß (> 20 MB)")
            data = source.read_bytes()
        except OSError as exc:
            raise RegistryError(f"{source}: nicht lesbar: {exc}") from exc
        if len(data) > MAX_ARCHIVE_BYTES:
            raise RegistryError(f"{source}: ZIP zu groß (> 20 MB)")
        _extract_zip(data, target)
        return
    if not source.is_dir():
        raise RegistryError(f"{source}: Ordner nicht gefunden")
    for path in source.rglob("*"):
        if path.is_symlink():
            raise RegistryError(f"{source}: Symlink nicht erlaubt: {path}")
    target.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copytree(
            source, target / "src",
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo", ".git", ".pytest_cache", ".DS_Store"),
        )
    except OSError as exc:
        raise RegistryError(f"{source}: Kopieren fehlgeschlagen: {exc}") from exc


def _locate_extension_root(base: Path) -> Path:
    base = Path(base)
    if (base / MANIFEST_NAME).exists():
        return base
    candidates = [child for child in sorted(base.iterdir())
                  if child.is_dir() and (child / MANIFEST_NAME).exists()]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise RegistryError(f"{MANIFEST_NAME} im Archiv/Ordner nicht gefunden")
    raise RegistryError("mehrere Extension-Ordner im Archiv gefunden")


def _destination(root: Path, ext_id: str) -> Path:
    author, name = ext_id.split("/", 1)
    dest = (Path(root) / author / name).resolve()
    try:
        dest.relative_to(Path(root).resolve())
    except ValueError as exc:
        raise RegistryError(f"Zielpfad verlässt {root}: {ext_id}") from exc
    return dest


# --------------------------------------------------------------------------
# Installation
# --------------------------------------------------------------------------
def install(target: str, root: Path, index: dict | None = None,
            timeout: float = 10) -> dict:
    """Installiert eine Extension aus Registry-ID, HTTP(S)-ZIP oder Ordner."""
    root = Path(root)
    value = str(target)
    target_id: str | None = None
    entry: dict | None = None
    source: str | Path

    if _is_url(value) or Path(value).exists():
        source = value
    else:
        target_id = value
        if index is None:
            try:
                index = _load_default_index()
            except RegistryError as exc:
                return {"ok": False, "id": target_id, "version": None,
                        "path": None, "error": str(exc)}
        entry = _find_entry(index, target_id)
        if entry is None:
            return {"ok": False, "id": target_id, "version": None,
                    "path": None, "error": f"ID nicht in der Registry: {target_id}"}
        url = entry["url"]
        if _is_url(url):
            source = url
        else:
            path = Path(url)
            if not path.is_absolute():
                candidates = [Path.cwd() / path]
                origin = index.get("_source") if index else None
                if origin and not _is_url(origin):
                    candidates.append(Path(origin).resolve().parent / path)
                candidates.append(config.ROOT / path)
                path = next((c for c in candidates if c.exists()), path)
            source = path

    staging_parent = root
    try:
        staging_parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".install-", dir=staging_parent))
    except OSError as exc:
        return {"ok": False, "id": target_id, "version": None,
                "path": None, "error": f"Zielordner nicht nutzbar: {exc}"}

    dest: Path | None = None
    try:
        if isinstance(source, str) and _is_url(source):
            data = _read_url_bytes(source, timeout, MAX_ARCHIVE_BYTES, "Extension-ZIP")
            _extract_zip(data, staging)
        else:
            _copy_local(Path(source), staging)

        ext_root = _locate_extension_root(staging)
        ext = load_extension(ext_root)
        ext_id = ext["id"]
        if target_id is not None and ext_id != target_id:
            raise RegistryError(
                f"Manifest-ID '{ext_id}' passt nicht zur Registry-ID '{target_id}'")
        if entry is not None and ext["version"] != entry["version"]:
            raise RegistryError(
                f"Version {ext['version']} passt nicht zum Registry-Eintrag "
                f"({entry['version']})")
        dest = _destination(root, ext_id)
        if dest.exists():
            raise RegistryError(f"Ziel existiert bereits: {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(ext_root), str(dest))
        except OSError as exc:
            raise RegistryError(f"Verschieben nach {dest} fehlgeschlagen: {exc}") from exc

        digest = extension_digest(dest)
        if entry is not None and entry.get("sha256") and digest != entry["sha256"]:
            raise RegistryError(
                f"SHA-256 weicht ab: Registry {entry['sha256']}, installiert {digest}")
        return {
            "ok": True,
            "id": ext_id,
            "version": ext["version"],
            "path": str(dest),
            "error": None,
            "sha256": digest,
            "safety": dict(ext["safety"]),
        }
    except (RegistryError, ExtensionError, OSError) as exc:
        if dest is not None and dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        return {"ok": False, "id": target_id, "version": None,
                "path": None, "error": str(exc)}
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# --------------------------------------------------------------------------
# Einreichen und Prüfen
# --------------------------------------------------------------------------
def _repo_relative(path: Path) -> str:
    path = Path(path).resolve()
    try:
        return path.relative_to(config.ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def submit_entry(path: Path, description: str = "") -> dict:
    """Erzeugt einen Registry-Eintrag (inkl. Hash und safety) für einen PR."""
    ext = load_extension(Path(path))
    base = Path(ext["path"])
    manifest = {}
    try:
        import yaml

        with (base / MANIFEST_NAME).open("r", encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh) or {}
    except (OSError, ValueError):
        manifest = {}
    text = description.strip()
    if not text:
        text = str(manifest.get("description") or manifest.get("title") or "").strip()
    author = ext["author"]
    author_name = author.get("name", "") if isinstance(author, dict) else str(author)
    return {
        "id": ext["id"],
        "version": ext["version"],
        "license": ext["license"],
        "author": author_name,
        "description": text,
        "url": _repo_relative(base),
        "sha256": extension_digest(base),
        "safety": {
            "exec": bool(ext["safety"].get("exec")),
            "network": bool(ext["safety"].get("network")),
        },
    }


def verify_entry(entry: dict, root: Path) -> dict:
    """Prüft eine installierte Extension gegen einen Registry-Eintrag."""
    ext_id = str(entry.get("id", ""))
    result = {
        "ok": False, "id": ext_id, "installed": False, "path": None,
        "expected": entry.get("sha256"), "actual": None,
        "version": None, "error": None,
    }
    try:
        path = _destination(Path(root), ext_id)
    except (RegistryError, ValueError) as exc:
        result["error"] = str(exc)
        return result
    if not path.is_dir():
        result["error"] = f"nicht installiert: {path}"
        return result
    result["installed"] = True
    result["path"] = str(path)
    try:
        ext = load_extension(path)
        actual = extension_digest(path)
    except (ExtensionError, OSError) as exc:
        result["error"] = str(exc)
        return result
    result["actual"] = actual
    result["version"] = ext["version"]
    if ext["version"] != entry.get("version"):
        result["error"] = (f"Version {ext['version']} != "
                           f"{entry.get('version')}")
        return result
    if actual != entry.get("sha256"):
        result["error"] = f"SHA-256 {actual} != {entry.get('sha256')}"
        return result
    result["ok"] = True
    return result
