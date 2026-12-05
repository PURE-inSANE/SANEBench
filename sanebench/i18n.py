"""Mehrsprachigkeit der Produktoberfläche (UI-Texte, nicht Testinhalte).

Kataloge liegen als flache JSON-Dateien in ``locales/{de,en}.json``.
Auflösung: ``--lang`` > ``SANEBENCH_LANG`` > ``config.yaml`` (Feld ``lang``) > ``en``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import config

LOCALES_DIR = config.ROOT / "locales"
SUPPORTED = ("de", "en")
DEFAULT = "en"

_catalogs: dict[str, dict[str, str]] = {}
_language: str | None = None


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
    code = current_language()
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
