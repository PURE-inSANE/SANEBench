"""Mehrsprachigkeit der Produktoberfläche (UI-Texte, nicht Testinhalte).

Kataloge liegen als flache JSON-Dateien in ``locales/{de,en}.json``.
Auflösung: ``--lang`` > ``SANEBENCH_LANG`` > ``config.yaml`` (Feld ``lang``) > ``en``.
"""
from __future__ import annotations

import contextvars
import json
import os
from contextlib import contextmanager
from pathlib import Path

from . import config

LOCALES_DIR = config.ROOT / "locales"
SUPPORTED = ("de", "en")
DEFAULT = "en"

_catalogs: dict[str, dict[str, str]] = {}
_language: str | None = None

# Pro Request (Web-UI) gesetzte Sprache; thread-/task-lokal statt global.
_request_language: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "sanebench_request_lang", default=None)


def _normalize(code) -> str | None:
    """Sprachcode auf einen unterstützten Wert reduzieren (z. B. de-DE -> de)."""
    if not code:
        return None
    value = str(code).strip().lower().replace("_", "-").split("-")[0]
    return value if value in SUPPORTED else None


def _config_lang() -> str | None:
    """Sprache aus ``config.yaml`` lesen, falls die Datei existiert."""
    path = getattr(config, "CONFIG_FILE", None)
    if not path:
        return None
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = config.load_yaml(path) or {}
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    return _normalize(data.get("lang"))


def resolve_language(cli_lang=None) -> str:
    """Sprache nach fester Priorität bestimmen."""
    return (
        _normalize(cli_lang)
        or _normalize(os.environ.get("SANEBENCH_LANG"))
        or _config_lang()
        or _normalize(getattr(config, "DEFAULT_LANG", None))
        or DEFAULT
    )


def set_language(code=None) -> str:
    """Aktive Sprache setzen (``None`` löst ENV/Konfiguration/Default auf)."""
    global _language
    _language = resolve_language(code)
    return _language


def current_language() -> str:
    global _language
    if _language is None:
        _language = resolve_language()
    return _language


def normalize_language(code) -> str | None:
    """Öffentliche Fassung von ``_normalize`` (Sprachcode prüfen)."""
    return _normalize(code)


def active_language() -> str:
    """Sprache des laufenden Requests, sonst die globale Einstellung."""
    return _request_language.get() or current_language()


@contextmanager
def language(code=None):
    """Sprache für den aktuellen Request-Kontext setzen (Web-UI)."""
    token = _request_language.set(normalize_language(code) or current_language())
    try:
        yield active_language()
    finally:
        _request_language.reset(token)


def _catalog(code: str) -> dict[str, str]:
    if code not in _catalogs:
        path = LOCALES_DIR / f"{code}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        _catalogs[code] = data if isinstance(data, dict) else {}
    return _catalogs[code]


def t(key: str, **kwargs) -> str:
    """Text für ``key`` in der aktiven Sprache; Fallback aktuell -> en -> key."""
    code = active_language()
    template = _catalog(code).get(key)
    if template is None:
        template = _catalog(DEFAULT).get(key)
    if template is None:
        template = key
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        # Fehlende Formatfelder dürfen die Ausgabe nicht abbrechen.
        return template
