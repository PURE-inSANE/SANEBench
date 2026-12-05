"""Backend-Adapter für OpenAI-kompatible Server.

SANEBench misst standardmäßig Unsloth Studio. Jeder Server, der
``GET /v1/models`` und ``POST /v1/chat/completions`` nach OpenAI-Schema
anbietet (llama.cpp, Ollama, LM Studio, vLLM, ...), kann über eine
Basis-URL angesprochen werden. Laden und Autotune bleiben Studio-spezifisch.

Ein Backend wird als ``name=http://host:port`` oder nur als URL beschrieben.
"""
from __future__ import annotations

from urllib.parse import urlparse

import requests

#: Anzeigename des Standard-Backends (Unsloth Studio).
DEFAULT_BACKEND = "studio"


def parse_backend(spec: str) -> dict:
    """Zerlegt ``name=url`` oder ``url`` in ``{"name", "url"}``.

    Nur http/https mit Host sind erlaubt; alles andere löst ``ValueError`` aus.
    Ohne Namen wird der Host der URL verwendet.
    """
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("Backend-Spezifikation ist leer")

    text = spec.strip()
    name = ""
    url = text
    if "=" in text and "://" not in text.split("=", 1)[0]:
        name, url = text.split("=", 1)
        name = name.strip()

    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Backend-URL braucht http/https: {url!r}")
    if not parsed.netloc:
        raise ValueError(f"Backend-URL ohne Host: {url!r}")

    if not name:
        name = parsed.hostname or parsed.netloc
    return {"name": name, "url": url.rstrip("/")}


def probe(url: str, timeout: float = 5) -> dict:
    """Prüft ``{url}/v1/models`` ohne Exception nach außen.

    Rückgabe: ``{"ok": bool, "status": int | None, "models": [ids],
    "error": str | None}``.
    """
    base = (url or "").rstrip("/")
    endpoint = f"{base}/v1/models"
    try:
        response = requests.get(endpoint, timeout=timeout)
    except Exception as exc:  # Netzwerk, DNS, Timeout, ungültige URL
        return {"ok": False, "status": None, "models": [], "error": str(exc)}

    status = response.status_code
    if status in (401, 403):
        # Server läuft, verlangt aber Authentifizierung – erreichbar, Modelle unbekannt.
        return {"ok": True, "status": status, "models": [],
                "error": f"HTTP {status} (Authentifizierung nötig)"}
    if status >= 400:
        return {"ok": False, "status": status, "models": [],
                "error": f"HTTP {status}"}
    try:
        data = response.json()
    except ValueError as exc:
        return {"ok": False, "status": status, "models": [],
                "error": f"ungültiges JSON: {exc}"}

    models = []
    for entry in (data or {}).get("data") or []:
        if isinstance(entry, dict) and entry.get("id"):
            models.append(entry["id"])
    return {"ok": True, "status": status, "models": models, "error": None}
