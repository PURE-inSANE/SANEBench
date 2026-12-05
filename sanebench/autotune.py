"""Autotune: beste Ladekonfiguration je (Modell, Hardware) finden und cachen.

Vorgehen (bewusst messend statt ratend):
  1. Kandidaten aus dem aktuellen Status ableiten (auto, alle MoE auf CPU, halb, GPU-only)
  2. je Kandidat laden, 3x kurz generieren, Median der Decode-Rate
  3. Gewinner nach Decode-Rate, Constraint: resident <= 85 % RAM
  4. Ergebnis in results/autotune.json cachen (Schlüssel: Modell + Quant + llama.cpp-Tag)
"""
from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from . import config
from .studio import Studio, StudioError

CACHE_FILE = config.RESULTS_DIR / "autotune.json"
PROMPT = "Schreibe einen kurzen Satz über Handwerkzeuge."
FILLER = ("Die Werkstatt am Rand der Stadt riecht nach Öl und kaltem Metall. "
          "An der Wand hängen Zangen, deren Griffe blank poliert sind. ")


def cache_key(status: dict) -> str:
    return "|".join(str(status.get(k) or "") for k in (
        "active_model", "gguf_variant", "llama_cpp_installed_tag"))


def load_cache() -> dict:
    if not CACHE_FILE.exists():
        return {}
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def save_cache(data: dict) -> None:
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def build_candidates(status: dict, quick: bool = False) -> list[dict]:
    model_path = status.get("model_identifier")
    if not model_path:
        raise SystemExit("Kein Modell geladen – erst laden, dann autotunen.")
    moe = int(status.get("n_moe_layers") or 0) or 41
    ctx = int(status.get("context_length") or 32768)
    base = {"model_path": model_path, "variant": status.get("gguf_variant"),
            "context": ctx, "load_mode": status.get("requested_load_mode") or "mmap"}
    cands = [
        dict(base, name="auto", gpu_memory_mode="auto", gpu_layers=-1, n_cpu_moe=0),
        dict(base, name="moe_all_cpu", gpu_memory_mode="manual", gpu_layers=99, n_cpu_moe=moe),
    ]
    if not quick:
        cands += [
            dict(base, name="moe_half_cpu", gpu_memory_mode="manual", gpu_layers=99,
                 n_cpu_moe=max(1, moe // 2)),
            dict(base, name="gpu_only", gpu_memory_mode="manual", gpu_layers=99, n_cpu_moe=0),
        ]
    return cands


def measure(studio: Studio, model: str, runs: int = 3,
            prefill_blocks: int = 40) -> dict:
    """Misst Decode-Rate und Prefill mit einem realistischen Prompt.

    Ein 10-Token-Prompt trifft nur den Cache und sagt nichts über den Prefill.
    Deshalb wird ein Fülltext (~40 Blöcke ≈ 1.200 Tokens) vorangestellt.
    """
    filler = "\n\n".join([FILLER] * max(1, prefill_blocks)) + "\n\n" + PROMPT
    rates: list[float] = []
    ttfts: list[float] = []
    resident = 0.0
    for _ in range(runs):
        res = studio.chat(
            [{"role": "user", "content": filler}], model=model, stream=True,
            max_tokens=96, temperature=0.0, reasoning_effort="none",
        )
        if res.completion_tokens and res.latency_s:
            rates.append(res.tok_per_s)
        if res.ttft_s is not None:
            ttfts.append(res.ttft_s)
        st = studio.status()
        resident = float(st.get("resident_mib") or 0)
    tps = statistics.median(rates) if rates else 0.0
    ttft = statistics.median(ttfts) if ttfts else 0.0
    return {"decode_tps": round(tps, 2), "ttft_s": round(ttft, 3),
            "resident_mib": resident}


def tune(model: str | None = None, quick: bool = False, force: bool = False,
         progress=print) -> dict:
    studio = Studio()
    status = studio.status()
    model = model or status.get("active_model")
    model_path = status.get("model_identifier")
    if not model:
        raise SystemExit("Kein Modell aktiv – bitte zuerst laden.")
    key = cache_key(status)
    cache = load_cache()
    if key in cache and not force:
        progress(f"Autotune-Cache vorhanden für {key} – mit --force neu messen.")
        return cache[key]

    ram_mib = 0.0
    hw = studio.hardware() or {}
    for cand_key in ("ram_mib", "total_ram_mib"):
        if hw.get(cand_key):
            ram_mib = float(hw[cand_key])
            break
    limit = 0.85 * ram_mib if ram_mib else None

    results = []
    for cand in build_candidates(status, quick=quick):
        progress(f"  teste {cand['name']} …")
        try:
            studio.load(
                model_path=model_path,
                variant=cand.get("variant"),
                context=cand["context"],
                n_cpu_moe=cand["n_cpu_moe"],
                gpu_layers=cand["gpu_layers"],
                gpu_memory_mode=cand["gpu_memory_mode"],
                load_mode=cand["load_mode"],
                force=True,
            )
            m = measure(studio, model)
            after = studio.status()
            fits = (limit is None) or (m["resident_mib"] <= limit)
            results.append({**cand, **m,
                            "actual_context": after.get("context_length"),
                            "actual_mode": after.get("gpu_memory_mode"),
                            "actual_n_cpu_moe": after.get("n_cpu_moe"),
                            "fits_ram": fits})
            progress(f"    {cand['name']}: {m['decode_tps']} tok/s, "
                     f"TTFT {m['ttft_s']*1000:.0f} ms, resident {m['resident_mib']/1024:.1f} GB, "
                     f"ctx {after.get('context_length')}, fits={fits}")
        except StudioError as exc:
            results.append({**cand, "error": str(exc)[:300]})
            progress(f"    {cand['name']}: FEHLER {exc}")

    usable = [r for r in results if r.get("decode_tps") and r.get("fits_ram", True)]
    best = max(usable, key=lambda r: r["decode_tps"]) if usable else None
    entry = {
        "key": key,
        "model": model,
        "measured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "candidates": results,
        "best": best,
    }
    cache[key] = entry
    save_cache(cache)
    if best:
        progress(f"  Sieger: {best['name']} mit {best['decode_tps']} tok/s")
    return entry
