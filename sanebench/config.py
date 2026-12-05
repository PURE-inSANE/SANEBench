"""Zentrale Pfade, Konstanten und Konfiguration."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SUITES_DIR = ROOT / "suites"
RESULTS_DIR = ROOT / "results"
EXTENSIONS_DIR = ROOT / "extensions"
PROFILES_FILE = ROOT / "profiles.yaml"

STUDIO_URL = (os.environ.get("SANEBENCH_BASE_URL")
              or os.environ.get("UNSLOTH_STUDIO_URL")
              or "http://127.0.0.1:8888").rstrip("/")
HOME = Path(os.environ.get("USERPROFILE", str(Path.home())))
CONFIG_FILE = HOME / ".sanebench" / "config.yaml"
DEFAULT_LANG = (os.environ.get("SANEBENCH_LANG") or "en").strip().lower()
SECRET_FILE = HOME / ".unsloth" / "studio" / "auth" / ".desktop_secret"
TOKEN_FILE = Path(os.environ.get("TEMP", "/tmp")) / "unsloth-token.txt"

# Kategorien -> Suite-Datei
SUITE_FILES = {
    "instruction-format": "instruction_format.yaml",
    "tool-calling": "tool_calling.yaml",
    "coding": "coding_purebasic.yaml",
    "long-context": "long_context.yaml",
    "german": "german.yaml",
    "knowledge": "knowledge.yaml",
    "performance": "performance.yaml",
    "visual": "visual_diffusion.yaml",
}

# Auflösung der Profil-Sets für `run --profile`
RUN_PROFILES = {
    "quick": {"categories": ["instruction-format", "coding"], "limit_per_suite": 2, "canary": 0},
    "full": {"categories": None, "limit_per_suite": None, "canary": 0},
    "smoke": {"categories": ["instruction-format"], "limit_per_suite": 1, "canary": 0},
    "standard": {"categories": None, "limit_per_suite": None, "canary": 2},
    "intense": {"categories": None, "limit_per_suite": None, "canary": 5},
}


def load_yaml(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_profiles() -> dict:
    if not PROFILES_FILE.exists():
        return {}
    return load_yaml(PROFILES_FILE) or {}


def load_suite(category: str) -> dict:
    name = SUITE_FILES[category]
    return load_yaml(SUITES_DIR / name)


def all_categories() -> list[str]:
    return list(SUITE_FILES.keys())
