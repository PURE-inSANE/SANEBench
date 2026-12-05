"""Harness-/Umgebungs-Metadaten: Fingerprint statt Rohinhalt.

Der Fingerprint beantwortet nur eine Frage: Lief dieser Benchmark unter
denselben Randbedingungen? Dafür reichen IDs, Pfade und SHA-256-Hashes.
Prompt-Texte, Schlüssel und Tokens werden **nie** übernommen. Wer mehr
braucht, schaltet ``--share-env details`` ein; die Rohdatei bleibt dann
lokal im Run-Ordner und geht nicht ins Bundle.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import config

SHARE_ENV_MODES = ("none", "fingerprint", "details")
RAW_NAME = "environment.raw.json"
SHARED_NAME = "environment.shared.json"

# --------------------------------------------------------------------------
# Secrets / Warnsignale
# --------------------------------------------------------------------------

# Reihenfolge ist wichtig: spezifische Muster zuerst, damit ein Treffer
# nicht doppelt (und mit anderer Maske) gemeldet wird.
_CRITICAL_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("authorization", re.compile(r"(?i)\bauthorization\s*:")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[a-z0-9._\-]+")),
    ("url_key", re.compile(r"(?i)\?key=[^\s&\"']+")),
    ("secret_assignment",
     re.compile(r"(?i)\b(?:api[_-]?key|secret|password|token)\s*[:=]\s*\S+")),
    ("secret_assignment",
     re.compile(r"(?i)\b(?:api[_-]?key|secret|password|token)\s*[:=]")),
)

_WARNING_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("javascript_url", re.compile(r"(?i)javascript:")),
    ("data_url", re.compile(r"(?i)data:text/html")),
    ("script_tag", re.compile(r"(?i)<script")),
    ("prompt_injection", re.compile(r"(?i)ignore\s+(?:all\s+)?previous\s+instructions")),
    ("windows_path", re.compile(r"\b[A-Z]:\\")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
)

_REDACT_BLOCK_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")
_REDACT_KEY_MARKER = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_REDACT_AUTH = re.compile(r"(?i)(\bauthorization\s*:\s*)\S+")
_REDACT_BEARER = re.compile(r"(?i)(\bbearer\s+)[a-z0-9._\-]+")
_REDACT_URL_KEY = re.compile(r"(?i)(\?key=)[^\s&\"']+")
_REDACT_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|secret|password|token)(\s*[:=]\s*)\S+")

_URL_RE = re.compile(r"(?i)\bhttps?://[^\s\"'<>)\]]+")


def _mask_critical(kind: str, matched: str) -> str:
    """Treffer so darstellen, dass der Wert nicht durchsickert."""
    if kind == "secret_assignment":
        return re.sub(r"([:=]).*$", r"\1[REDACTED]", matched)
    if kind == "authorization":
        return re.sub(r"(?i)(authorization\s*:\s*).*", r"\1[REDACTED]", matched)
    if kind == "bearer_token":
        return "bearer [REDACTED]"
    if kind == "url_key":
        return "?key=[REDACTED]"
    return matched  # private_key: die Markierung selbst ist kein Geheimnis


def _mask_warning(kind: str, matched: str) -> str:
    if kind == "email":
        return "[EMAIL]"
    return matched[:80]


def scan_text(text: str) -> list[dict]:
    """Findings für Secrets (critical) und Warnsignale (warning).

    ``match`` ist bei critical bereits maskiert; die Rohwerte verlassen
    diese Funktion nicht.
    """
    if not isinstance(text, str) or not text:
        return []
    findings: list[dict] = []
    occupied: list[tuple[int, int]] = []
    for severity, patterns in (("critical", _CRITICAL_PATTERNS),
                               ("warning", _WARNING_PATTERNS)):
        for kind, pattern in patterns:
            for match in pattern.finditer(text):
                start, end = match.span()
                if any(s <= start < e or s < end <= e for s, e in occupied):
                    continue
                # Bereits maskierte Werte nicht erneut als Secret melden,
                # sonst ist redact_text nicht idempotent.
                window = text[start:end + 24].lower()
                if "[redacted]" in window or "[email]" in window:
                    continue
                occupied.append((start, end))
                findings.append({
                    "severity": severity,
                    "kind": kind,
                    "line": text.count("\n", 0, start) + 1,
                    "match": (_mask_critical(kind, match.group(0))
                              if severity == "critical"
                              else _mask_warning(kind, match.group(0))),
                })
    findings.sort(key=lambda f: (f["line"], f["severity"], f["kind"]))
    return findings


def summarize_findings(findings: list[dict]) -> list[dict]:
    """Nur ``severity``/``kind``/``count`` – keine Zitate, keine Werte."""
    counts: dict[tuple[str, str], int] = {}
    for finding in findings or []:
        key = (str(finding.get("severity", "")), str(finding.get("kind", "")))
        counts[key] = counts.get(key, 0) + 1
    return [
        {"severity": severity, "kind": kind, "count": count}
        for (severity, kind), count in sorted(counts.items())
    ]


def _replace_home(text: str, home: str | None) -> str:
    if not home:
        return text
    variants = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            text = re.sub(re.escape(variant), "~", text, flags=re.IGNORECASE)
    return text


def sanitize_url(url: str) -> str | None:
    """URL ohne Userinfo, Query und Fragment; nur http/https."""
    if not isinstance(url, str) or not url:
        return None
    trailing = ""
    while url and url[-1] in ".,;:":
        trailing = url[-1] + trailing
        url = url[:-1]
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname
    try:
        port = parts.port
    except ValueError:
        return None
    if port:
        host = f"{host}:{port}"
    return urlunsplit((parts.scheme, host, parts.path, "", "")) + trailing


def _strip_urls(text: str) -> str:
    def _replace(match: re.Match) -> str:
        clean = sanitize_url(match.group(0))
        return clean if clean is not None else "[URL]"
    return _URL_RE.sub(_replace, text)


def redact_text(text: str, home: str | None = None) -> tuple[str, list[dict]]:
    """Maskiert Secrets, kürzt Home-Pfade zu ``~`` und entfernt URL-Query."""
    if not isinstance(text, str):
        return text, []
    findings = scan_text(text)
    if not text:
        return text, findings
    redacted = _REDACT_BLOCK_KEY.sub("[REDACTED]", text)
    redacted = _REDACT_AUTH.sub(r"\1[REDACTED]", redacted)
    redacted = _REDACT_BEARER.sub(r"\1[REDACTED]", redacted)
    redacted = _REDACT_URL_KEY.sub(r"\1[REDACTED]", redacted)
    redacted = _REDACT_SECRET.sub(r"\1\2[REDACTED]", redacted)
    redacted = _REDACT_KEY_MARKER.sub("[REDACTED]", redacted)
    redacted = _strip_urls(redacted)
    redacted = _replace_home(redacted, home)
    return redacted, findings


def _redact_value(value, home: str | None, findings: list[dict]):
    if isinstance(value, str):
        redacted, found = redact_text(value, home=home)
        findings.extend(found)
        return redacted
    if isinstance(value, list):
        return [_redact_value(item, home, findings) for item in value]
    if isinstance(value, dict):
        return {key: _redact_value(item, home, findings)
                for key, item in value.items()}
    return value


def redact_environment(env: dict, home: str | None = None) -> tuple[dict, list[dict]]:
    """Alle Textwerte redigieren; Findings sammeln (Rohwerte bleiben außen vor)."""
    findings: list[dict] = []
    redacted = _redact_value(env, home, findings)
    return redacted, findings


def canonical(env: dict) -> str:
    """Deterministisches JSON: sortierte Schlüssel, keine Zeit, keine Zufallswerte."""
    return json.dumps(env, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def fingerprint(env: dict) -> str:
    """``environment_hash`` – SHA-256 über die kanonische Form."""
    return hashlib.sha256(canonical(env).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Detail-Fassung: Roh lesen, redigiert speichern, gemeinsam vorbereiten
# --------------------------------------------------------------------------

def load_raw(run_dir: Path) -> dict | None:
    """Lokale Rohfassung eines Runs lesen; fehlt/defekt -> ``None``."""
    return _load_json_file(Path(run_dir) / RAW_NAME)


def load_shared(run_dir: Path) -> dict | None:
    """Freigegebene (redigierte/editierte) Fassung lesen; fehlt -> ``None``."""
    return _load_json_file(Path(run_dir) / SHARED_NAME)


def _load_json_file(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_shared(run_dir: Path, data: dict) -> Path:
    """Redigierte Fassung atomar als ``environment.shared.json`` schreiben."""
    if not isinstance(data, dict):
        raise TypeError("environment.shared.json erwartet ein JSON-Objekt")
    path = Path(run_dir) / SHARED_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def _scan_value(value, findings: list[dict]) -> None:
    if isinstance(value, str):
        findings.extend(scan_text(value))
    elif isinstance(value, list):
        for item in value:
            _scan_value(item, findings)
    elif isinstance(value, dict):
        for item in value.values():
            _scan_value(item, findings)


def _merge_findings(*groups: list[dict]) -> list[dict]:
    merged: list[dict] = []
    seen: set[tuple] = set()
    for group in groups:
        for finding in group or []:
            key = (finding.get("severity"), finding.get("kind"),
                   finding.get("line"), finding.get("match"))
            if key in seen:
                continue
            seen.add(key)
            merged.append(finding)
    merged.sort(key=lambda f: (f.get("line", 0), f.get("severity", ""),
                               f.get("kind", "")))
    return merged


def prepare_shared(raw_env: dict, home: str | None = None) -> dict:
    """Redigierte Fassung plus erneuter Scan.

    Rückgabe: ``{"data": dict, "findings": list, "critical": bool}``.
    ``critical`` ist True, sobald mindestens ein Fund ``severity == "critical"``
    hat – dann darf ohne ausdrückliche Entscheidung nichts veröffentlicht werden.
    Die Findings enthalten nur maskierte Treffer, nie Rohwerte.
    """
    if not isinstance(raw_env, dict):
        raise TypeError("prepare_shared erwartet ein JSON-Objekt")
    home_value = home if home is not None else str(config.HOME)
    redacted, found_raw = redact_environment(raw_env, home=home_value)
    # Zweiter Scan auf der redigierten Fassung: harte Reste (z. B. aus einer
    # manuell editierten Datei) werden ebenfalls erkannt.
    residual: list[dict] = []
    _scan_value(redacted, residual)
    findings = _merge_findings(found_raw, residual)
    critical = any(f.get("severity") == "critical" for f in findings)
    return {"data": redacted, "findings": findings, "critical": critical}



# --------------------------------------------------------------------------
# Quellen lesen
# --------------------------------------------------------------------------

def _strip_jsonc(text: str) -> str:
    """BOM, //- und /* */-Kommentare entfernen, Strings bleiben unberührt."""
    text = text.lstrip("\ufeff")
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    escaped = False
    while i < n:
        char = text[i]
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            i += 1
            continue
        if char == '"':
            in_string = True
            out.append(char)
            i += 1
            continue
        if char == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if char == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if char == ",":
            # Trailing Comma vor }/] entfernen, aber nie in Strings.
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(char)
        i += 1
    return "".join(out)


def _load_jsonc(path: Path, warnings: list[str], label: str) -> dict | None:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        warnings.append(f"{label}: nicht lesbar ({exc.__class__.__name__})")
        return None
    try:
        data = json.loads(_strip_jsonc(raw))
    except ValueError as exc:
        warnings.append(f"{label}: JSONC ungültig ({exc.msg})")
        return None
    return data if isinstance(data, dict) else None


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _line_count(text: str) -> int:
    return len(text.splitlines())


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.splitlines()
    if not parts or parts[0].strip() != "---":
        return {}
    values: dict[str, str] = {}
    for line in parts[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def _instructions(root: Path) -> list[dict]:
    entries: list[dict] = []
    project = root / "AGENTS.md"
    if project.is_file():
        text = project.read_text(encoding="utf-8", errors="replace")
        entries.append({
            "path": project.relative_to(root).as_posix(),
            "sha256": _sha256_text(text),
            "lines": _line_count(text),
        })
    return entries


def _home_instructions(home: Path) -> list[dict]:
    path = home / ".config" / "opencode" / "AGENTS.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    return [{
        "path": "~/.config/opencode/AGENTS.md",
        "sha256": _sha256_text(text),
        "lines": _line_count(text),
    }]


def _agents(home: Path) -> list[dict]:
    base = home / ".config" / "opencode" / "agents"
    if not base.is_dir():
        return []
    entries: list[dict] = []
    for path in sorted(base.glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        entry = {
            "id": path.stem,
            "prompt_sha256": _sha256_text(text),
            "lines": _line_count(text),
        }
        model = _frontmatter(text).get("model")
        if model:
            entry["model"] = model
        entries.append(entry)
    return entries


def _skills(root: Path, home: Path) -> list[dict]:
    bases = (
        home / ".config" / "opencode" / "skills",
        root / ".opencode" / "skills",
    )
    entries: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for base in bases:
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*/SKILL.md")):
            text = path.read_text(encoding="utf-8", errors="replace")
            digest = _sha256_text(text)
            key = (path.parent.name, digest)
            if key in seen:
                continue
            seen.add(key)
            entries.append({
                "id": path.parent.name,
                "sha256": digest,
                "lines": _line_count(text),
            })
    entries.sort(key=lambda entry: (entry["id"], entry["sha256"]))
    return entries


def _as_entries(section) -> list:
    if isinstance(section, dict):
        return [{"name": name, "value": value} for name, value in section.items()]
    if isinstance(section, list):
        return list(section)
    return []


def _plugins(data: dict, root: Path, home: Path) -> list[dict]:
    entries: list[dict] = []
    for key in ("plugins", "plugin"):
        for item in _as_entries(data.get(key)):
            if isinstance(item, str):
                plugin_id = item
                path_value = item
            elif isinstance(item, dict):
                plugin_id = (item.get("id") or item.get("name")
                             or item.get("path") or item.get("module"))
                path_value = item.get("path") or item.get("module") or plugin_id
            else:
                continue
            if not plugin_id:
                continue
            entry = {"id": str(plugin_id)}
            digest = _plugin_sha256(path_value, root, home)
            if digest:
                entry["sha256"] = digest
            entries.append(entry)
    for key in ("providers", "provider"):
        for item in _as_entries(data.get(key)):
            name = item.get("name") if isinstance(item, dict) else item
            if name:
                entries.append({"id": str(name)})
    unique: dict[str, dict] = {}
    for entry in entries:
        unique.setdefault(entry["id"], entry)
    return [unique[key] for key in sorted(unique)]


def _plugin_sha256(value, root: Path, home: Path) -> str | None:
    if not isinstance(value, (str, Path)) or not value:
        return None
    candidate = Path(value)
    if candidate.is_absolute():
        return _sha256_file(candidate) if candidate.is_file() else None
    for base in (root, home):
        path = base / candidate
        if path.is_file():
            return _sha256_file(path)
    return None


def _mcp_servers(data: dict) -> list[dict]:
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        return []
    entries: list[dict] = []
    for item in _as_entries(mcp.get("servers")):
        if isinstance(item, dict) and "value" in item and "name" in item:
            name, server = item["name"], item["value"]
        else:
            server = item
            name = server.get("name") if isinstance(server, dict) else None
        if not name or not isinstance(server, dict):
            continue
        entry = {"name": str(name)}
        kind = server.get("type")
        if not kind:
            kind = "local" if server.get("command") else (
                "remote" if server.get("url") else "unknown")
        entry["type"] = str(kind)
        tools = server.get("tools")
        if isinstance(tools, (list, dict)):
            entry["tool_count"] = len(tools)
        elif isinstance(server.get("tool_count"), int):
            entry["tool_count"] = server["tool_count"]
        url = sanitize_url(server.get("url"))
        if url:
            entry["url"] = url
        entries.append(entry)
    entries.sort(key=lambda entry: entry["name"])
    return entries


def _agents_config(data: dict) -> list[dict]:
    entries: list[dict] = []
    for key in ("agents", "agent"):
        for item in _as_entries(data.get(key)):
            if isinstance(item, dict) and "value" in item and "name" in item:
                name, cfg = item["name"], item["value"]
            elif isinstance(item, dict):
                cfg = item
                name = cfg.get("id") or cfg.get("name")
            else:
                continue
            if not name:
                continue
            entry = {"id": str(name)}
            model = cfg.get("model") if isinstance(cfg, dict) else None
            if isinstance(model, str) and model.strip():
                entry["model"] = model.strip()
            entries.append(entry)
    unique: dict[str, dict] = {}
    for entry in entries:
        unique.setdefault(entry["id"], entry)
    return [unique[key] for key in sorted(unique)]


def collect_environment(root: Path | None = None,
                        home: Path | None = None) -> dict:
    """Vorhandene Quellen lesen; fehlende Abschnitte werden ausgelassen."""
    project_root = Path(root) if root is not None else config.ROOT
    home_dir = Path(home) if home is not None else config.HOME
    warnings: list[str] = []

    try:
        from . import __version__ as version
    except Exception:  # pragma: no cover – nur bei kaputtem Paket
        version = "dev"

    env: dict = {
        "harness": {
            "name": "sanebench",
            "version": str(version or "dev"),
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
    }

    instructions = _instructions(project_root) + _home_instructions(home_dir)
    if instructions:
        env["instructions"] = instructions

    agents = _agents(home_dir)
    if agents:
        env["agents"] = agents

    skills = _skills(project_root, home_dir)
    if skills:
        env["skills"] = skills

    config_path = home_dir / ".config" / "opencode" / "opencode.jsonc"
    data = None
    if config_path.is_file():
        data = _load_jsonc(config_path, warnings, "opencode.jsonc")
    if data is not None:
        plugins = _plugins(data, project_root, home_dir)
        if plugins:
            env["plugins"] = plugins
        mcp = _mcp_servers(data)
        if mcp:
            env["mcp"] = mcp
        agents_config = _agents_config(data)
        if agents_config:
            env["agents_config"] = agents_config

    if warnings:
        env["warnings"] = warnings
    return env
