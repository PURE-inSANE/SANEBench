"""Fingerprints: Suite, Items, Modell-Konfiguration, Hardware.

Alles, was einen Lauf mit einem anderen unvergleichbar macht, wird gehasht und im Manifest
festgehalten. Ohne diese Hashes sind Leaderboard-Vergleiche wertlos.
"""
from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

from . import config

# Felder aus /api/inference/status, die das Verhalten des Modells verändern
STATUS_FIELDS = (
    "active_model",
    "gguf_variant",
    "gpu_memory_mode",
    "gpu_layers",
    "n_cpu_moe",
    "context_length",
    "cache_type_kv",
    "llama_cpp_installed_tag",
    "spec_fallback_reason",
    "mmproj_fallback_reason",
    "parallel_slots",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def suite_hashes(suites_dir: Path | None = None) -> tuple[str, dict[str, str]]:
    """Liefert (suite_hash, {relativer_pfad: datei_hash})."""
    root = suites_dir or config.SUITES_DIR
    hashes: dict[str, str] = {}
    for path in sorted(root.glob("*.yaml")):
        hashes[path.name] = file_sha256(path)
    payload = json.dumps(hashes, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return sha256_bytes(payload), hashes


def config_fingerprint(status: dict) -> str:
    relevant = {k: status.get(k) for k in STATUS_FIELDS}
    # Fehlende Werte normalisieren, damit {"a": null} und {} gleich behandelt werden
    relevant = {k: v for k, v in relevant.items() if v not in (None, "", -1)}
    return sha256_bytes(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def hardware_fingerprint(hardware: dict | None) -> str:
    if not hardware:
        hardware = {"platform": platform.platform(), "processor": platform.processor()}
    keep = {k: hardware.get(k) for k in sorted(hardware) if k in {
        "gpu", "gpus", "gpu_name", "vram_mib", "vram_gb", "ram_gb", "total_ram_mib",
        "os", "platform", "cpu", "processor", "driver",
    }}
    if not keep:
        keep = {"platform": platform.platform(), "processor": platform.processor()}
    return sha256_bytes(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def short(value: str, n: int = 10) -> str:
    return (value or "")[:n]
