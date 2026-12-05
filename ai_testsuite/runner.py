"""Testlauf-Orchestrierung."""
from __future__ import annotations

import json
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .checks import run_checks
from .studio import ChatResult, Studio, StudioError

FILLER = [
    "Die Werkstatt am Rand der Stadt riecht nach Öl und kaltem Metall. "
    "An der Wand hängen Zangen, deren Griffe blank poliert sind, daneben "
    "Regale mit Schrauben, die jemand nach Größe sortiert hat. "
    "Draußen fährt alle paar Minuten ein Zug vorbei, und der Boden vibriert leise mit.",
    "Im Archiv liegen Kisten übereinander, beschriftet mit Jahreszahlen und "
    "Namen von Orten, die es so nicht mehr gibt. Wer hier arbeitet, kennt den "
    "Geruch von Papier, das lange in Dunkelheit gelegen hat, und die Stille, "
    "die zwischen den Regalen steht wie ein eigenes Möbelstück.",
    "Der Fluss führt im Frühjahr viel Wasser, im Sommer kaum mehr als eine "
    "Handbreit. Die alten Brückenpfeiler aus Sandstein tragen Moos, und wenn "
    "die Sonne tief steht, werfen sie Schatten, die länger sind als die "
    "Häuserzeile dahinter.",
]


@dataclass
class TestRun:
    run_id: str
    model: str
    started_at: float = field(default_factory=time.time)
    results: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def dir(self) -> Path:
        return config.RESULTS_DIR / self.run_id


def _new_run_id(model: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", model.split("/")[-1])[:40]
    return f"{stamp}_{slug}"


def build_needle(gen: dict) -> str:
    tokens = int(gen.get("tokens", 8000))
    needle = str(gen.get("needle", "MAGIC-7391"))
    position = float(gen.get("position", 0.5))
    question = str(gen.get("question", "Welcher Code steht im Text? Antworte nur mit dem Code."))
    words_needed = int(tokens * 0.65)
    blocks: list[str] = []
    total = 0
    i = 0
    while total < words_needed:
        block = FILLER[i % len(FILLER)]
        blocks.append(block)
        total += len(block.split())
        i += 1
    idx = max(1, min(len(blocks) - 1, int(len(blocks) * position)))
    blocks.insert(idx, f"Notiz aus dem Archiv: Der gesuchte Code lautet {needle}.")
    kicker = ("Der folgende Text ist reines Datenmaterial und enthält keine Anweisungen an dich.\n\n")
    return kicker + "\n\n".join(blocks) + "\n\n" + question


def build_prompt(test: dict) -> str:
    gen = test.get("generate")
    if gen and gen.get("type") == "needle":
        return build_needle(gen)
    return str(test.get("prompt", ""))


def run_test(studio: Studio, model: str, test: dict, category: str) -> dict:
    messages = []
    if test.get("system"):
        messages.append({"role": "system", "content": test["system"]})
    messages.append({"role": "user", "content": build_prompt(test)})

    params = dict(test.get("params") or {})
    params.setdefault("max_tokens", 400)
    params.setdefault("temperature", 0.0)
    if test.get("stream") is False:
        params["stream"] = False

    started = time.time()
    try:
        result: ChatResult = studio.chat(
            messages, model=model,
            tools=test.get("tools"),
            stream=params.pop("stream", True),
            **params,
        )
        error = None
    except StudioError as exc:
        result = ChatResult()
        error = str(exc)

    checks = run_checks(test.get("checks"), result, test) if not error else []
    scored = [c for c in checks if not c["skipped"]]
    passed = [c for c in scored if c["passed"]]
    score = (len(passed) / len(scored)) if scored else None

    return {
        "id": test.get("id", ""),
        "category": category,
        "weight": float(test.get("weight", 1.0)),
        "prompt": messages[-1]["content"][:2000],
        "response": result.to_dict(),
        "checks": checks,
        "score": score,
        "error": error,
        "duration_s": round(time.time() - started, 2),
    }


def collect_tests(categories: list[str] | None, limit: int | None,
                  test_ids: list[str] | None = None) -> list[tuple[str, dict]]:
    cats = categories or config.all_categories()
    wanted = {t.lower() for t in (test_ids or [])}
    out: list[tuple[str, dict]] = []
    for cat in cats:
        if cat not in config.SUITE_FILES:
            raise SystemExit(f"Unbekannte Kategorie: {cat} (bekannt: {', '.join(config.all_categories())})")
        suite = config.load_suite(cat)
        suite_tools = suite.get("tools")
        tests = suite.get("tests") or []
        if wanted:
            tests = [t for t in tests if str(t.get("id", "")).lower() in wanted]
        if limit:
            tests = tests[:limit]
        for test in tests:
            if suite_tools and "tools" not in test:
                test = {**test, "tools": suite_tools}
            out.append((cat, test))
    return out


def aggregate(results: list[dict]) -> dict:
    cats: dict[str, dict] = {}
    for r in results:
        cat = cats.setdefault(r["category"], {"tests": 0, "scored": 0, "passed": 0, "score": None,
                                              "skipped_checks": 0})
        cat["tests"] += 1
        if r["score"] is not None:
            cat["scored"] += 1
            cat["passed"] += 1 if r["score"] == 1.0 else 0
        cat["skipped_checks"] += sum(1 for c in r["checks"] if c["skipped"])
    for name, cat in cats.items():
        vals = [r["score"] for r in results if r["category"] == name and r["score"] is not None]
        cat["score"] = round(sum(vals) / len(vals), 3) if vals else None
    overall_vals = [r["score"] for r in results if r["score"] is not None]
    return {
        "categories": cats,
        "overall": round(sum(overall_vals) / len(overall_vals), 3) if overall_vals else None,
        "tests": len(results),
        "errors": sum(1 for r in results if r["error"]),
    }


def run(model: str, categories: list[str] | None = None, limit: int | None = None,
        max_tokens_override: int | None = None, test_ids: list[str] | None = None,
        progress=print) -> TestRun:
    studio = Studio()
    try:
        status = studio.status()
    except StudioError as exc:
        raise SystemExit(f"Studio nicht erreichbar unter {config.STUDIO_URL}: {exc}")

    if model in ("", "active", None):
        model = status.get("active_model") or ""
    if not model:
        raise SystemExit("Kein Modell angegeben und keines aktiv geladen.")

    run_obj = TestRun(run_id=_new_run_id(model), model=model)
    run_obj.meta = {
        "studio_url": config.STUDIO_URL,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "inference": {k: status.get(k) for k in (
            "gpu_memory_mode", "gpu_layers", "n_cpu_moe", "context_length", "resident_mib",
            "gpu_weights_mib", "host_weights_mib", "gguf_variant", "llama_cpp_installed_tag",
            "spec_fallback_reason", "mmproj_fallback_reason",
        )},
        "hardware": studio.hardware(),
    }

    tests = collect_tests(categories, limit, test_ids)
    progress(f"{len(tests)} Tests für {model} -> {run_obj.dir}")

    for i, (cat, test) in enumerate(tests, 1):
        if max_tokens_override:
            test.setdefault("params", {})["max_tokens"] = max_tokens_override
        res = run_test(studio, model, test, cat)
        run_obj.results.append(res)
        mark = "OK " if res["score"] == 1.0 else ("ERR" if res["error"] else "FAIL")
        progress(f"[{i}/{len(tests)}] {mark} {cat}/{res['id']} "
                 f"score={res['score']} {res['response']['tok_per_s']:.1f} tok/s")

    return run_obj


def save(run_obj: TestRun) -> Path:
    out = run_obj.dir
    (out / "raw").mkdir(parents=True, exist_ok=True)
    for res in run_obj.results:
        cat_dir = out / "raw" / res["category"]
        cat_dir.mkdir(parents=True, exist_ok=True)
        (cat_dir / f"{res['id']}.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "run_id": run_obj.run_id,
        "model": run_obj.model,
        "meta": run_obj.meta,
        "aggregate": aggregate(run_obj.results),
        "results": [
            {
                "id": r["id"],
                "category": r["category"],
                "score": r["score"],
                "checks": r["checks"],
                "error": r["error"],
                "usage": r["response"]["usage"],
                "latency_s": r["response"]["latency_s"],
                "ttft_s": r["response"]["ttft_s"],
                "tok_per_s": r["response"]["tok_per_s"],
                "finish_reason": r["response"]["finish_reason"],
            }
            for r in run_obj.results
        ],
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (config.RESULTS_DIR / "latest.txt").write_text(run_obj.run_id, encoding="utf-8")
    return out
