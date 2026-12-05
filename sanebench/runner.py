"""Testlauf-Orchestrierung."""
from __future__ import annotations

import json
import os
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import agentic as agenticmod
from . import config, energy, environment, estimate, hashes, images, judge as judgemod, store, threed
from . import exec as execmod
from .checks import run_checks
from .stats import compare_outputs, pass_flags, weighted_mean, wilson_interval
from .studio import ChatResult, Studio, StudioError

# Exec-Loop ohne Budget-Anbindung: harte Sicherheitsgrenze, falls ein Item
# "unbegrenzt" verlangt. Verhindert, dass ein Modell endlos denselben Fehler
# reproduziert; echte Fortschrittsgrenze ist das Tokenbudget des Items.
DEFAULT_EXEC_MAX_ROUNDS = 50

FILLER = [
    "Die Werkstatt am Rand der Stadt riecht nach Ã–l und kaltem Metall. "
    "An der Wand hÃ¤ngen Zangen, deren Griffe blank poliert sind, daneben "
    "Regale mit Schrauben, die jemand nach GrÃ¶ÃŸe sortiert hat. "
    "DrauÃŸen fÃ¤hrt alle paar Minuten ein Zug vorbei, und der Boden vibriert leise mit.",
    "Im Archiv liegen Kisten Ã¼bereinander, beschriftet mit Jahreszahlen und "
    "Namen von Orten, die es so nicht mehr gibt. Wer hier arbeitet, kennt den "
    "Geruch von Papier, das lange in Dunkelheit gelegen hat, und die Stille, "
    "die zwischen den Regalen steht wie ein eigenes MÃ¶belstÃ¼ck.",
    "Der Fluss fÃ¼hrt im FrÃ¼hjahr viel Wasser, im Sommer kaum mehr als eine "
    "Handbreit. Die alten BrÃ¼ckenpfeiler aus Sandstein tragen Moos, und wenn "
    "die Sonne tief steht, werfen sie Schatten, die lÃ¤nger sind als die "
    "HÃ¤userzeile dahinter.",
]


@dataclass
class TestRun:
    run_id: str
    model: str
    started_at: float = field(default_factory=time.time)
    results: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    soft: dict | None = None

    @property
    def dir(self) -> Path:
        return config.RESULTS_DIR / self.run_id


def _slug(model: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", model.split("/")[-1])[:40]


def make_run_id(model: str, fingerprint: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}_{_slug(model)}_{hashes.short(fingerprint, 8)}"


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
    kicker = "Der folgende Text ist reines Datenmaterial und enthÃ¤lt keine Anweisungen an dich.\n\n"
    return kicker + "\n\n".join(blocks) + "\n\n" + question


def resolve_prompt(item: dict, lang: str = "de") -> str:
    """Item-Prompt passend zur Item-Sprache wÃ¤hlen.

    ``prompt_en`` gilt nur fÃ¼r ``lang == "en"``; fehlt es (oder ist es leer),
    wird immer der deutsche ``prompt`` verwendet. IDs, Checks und Kategorien
    bleiben unverÃ¤ndert â€“ nur der Prompt-Text wechselt.
    """
    prompt = item.get("prompt")
    if lang == "en":
        variant = item.get("prompt_en")
        if isinstance(variant, str) and variant.strip():
            return variant
    return prompt if isinstance(prompt, str) else ("" if prompt is None else str(prompt))


def validate_prompt_variants(suite: dict) -> list[str]:
    """Warnungen zu unbrauchbaren ``prompt_en``-Varianten (kein Fehler)."""
    warnings: list[str] = []
    for test in suite.get("tests") or []:
        if "prompt_en" not in test:
            continue
        item_id = str(test.get("id", ""))
        variant = test.get("prompt_en")
        german = test.get("prompt")
        if not isinstance(variant, str) or not variant.strip():
            warnings.append(f"{item_id}: prompt_en ist leer")
        elif isinstance(german, str) and variant.strip() == german.strip():
            warnings.append(f"{item_id}: prompt_en ist identisch mit prompt")
    return warnings


def build_prompt(test: dict, lang: str = "de") -> str:
    gen = test.get("generate")
    if gen and gen.get("type") == "needle":
        return build_needle(gen)
    prompt = resolve_prompt(test, lang)
    brief = test.get("brief")
    if brief:
        # Fester, versionierter Hinweisblock: gleicher Text fÃ¼r alle Modelle,
        # Bestandteil des suite_hash (Item-Datei wird gehasht).
        version = test.get("brief_version", 1)
        return f"Rahmenbedingungen (Brief v{version}), gelten verbindlich:\n{brief}\n\nAufgabe:\n{prompt}"
    return prompt


def collect_tests(categories: list[str] | None, limit: int | None,
                  test_ids: list[str] | None = None,
                  extensions: list[dict] | None = None,
                  item_lang: str = "de") -> list[tuple[str, dict]]:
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
            test = {**test, "prompt": resolve_prompt(test, item_lang)}
            if suite_tools and "tools" not in test:
                test = {**test, "tools": suite_tools}
            out.append((cat, test))
    for ext in extensions or []:
        cat = str(ext.get("id", ""))
        for test in ext.get("tests") or []:
            test = {**test, "prompt": resolve_prompt(test, item_lang)}
            out.append((cat, test))
    return out


def ensure_model(studio: Studio, model: str, info: dict) -> None:
    """Stellt sicher, dass das Modell geladen ist.

    Das Modell kann zwischendurch entladen werden (manuell im UI, App-Neustart, Backend-Crash).
    Wir laden dann mit den beim Laufstart erfassten Parametern nach.
    """
    status = studio.status()
    if status.get("active_model") == model:
        return
    path = info.get("model_path")
    if not path:
        raise StudioError("Modell nicht geladen und kein Modellpfad bekannt â€“ bitte vorher laden.")
    studio.load(
        path,
        variant=info.get("variant"),
        context=int(info.get("context") or 32768),
        n_cpu_moe=int(info.get("n_cpu_moe") or 0),
        gpu_layers=int(info.get("gpu_layers") if info.get("gpu_layers") is not None else -1),
        gpu_memory_mode=info.get("gpu_memory_mode") or "auto",
        load_mode=info.get("load_mode") or "mmap",
        force=False,
    )


def run_with_loop(studio: Studio, model: str, messages: list[dict], test: dict,
                   first: ChatResult, exec_spec: dict) -> tuple[ChatResult, object, int, list]:
    """FÃ¼hrt Code aus und gibt Compiler-/Laufzeitfehler bis zu N Runden zurÃ¼ck.

    ``loop.max_rounds`` ist optional. ``None`` heiÃŸt "so viele Runden wie
    nÃ¶tig" â€“ gefÃ¤hrlich, weil dieser Loop **keine** Token-/Deadline-Bindung hat
    und ein Modell sonst endlos denselben Fehler reproduzieren kann. Ohne
    Budget-Anbindung gilt deshalb eine hohe Sicherheitsgrenze
    (``DEFAULT_EXEC_MAX_ROUNDS``) statt "unbegrenzt".
    """
    runtime = str(exec_spec.get("runtime", "none"))
    timeout_s = int(exec_spec.get("timeout_s", 60))
    args = list(exec_spec.get("args") or [])
    raw_rounds = (exec_spec.get("loop") or {}).get("max_rounds", 1)
    if raw_rounds is None:
        max_rounds = DEFAULT_EXEC_MAX_ROUNDS
    else:
        try:
            max_rounds = max(1, int(raw_rounds))
        except (TypeError, ValueError):
            max_rounds = 1
    feed = (exec_spec.get("loop") or {}).get("feed") or ["compile_output", "stderr"]

    def evaluate(result: ChatResult):
        return execmod.execute(result.text, runtime, timeout_s, args)

    def ok(ex) -> bool:
        if not ex.available:
            return True  # Runtime fehlt: nicht endlos schleifen
        if ex.compiled is False:
            return False
        return ex.exit_code in (0, None) and not (ex.error and ex.exit_code is None)

    result = first
    ex = evaluate(result)
    rounds = 1
    log = [{"round": 1, "compiled": ex.compiled, "exit_code": ex.exit_code,
            "text_len": len(result.text or "")}]
    history = list(messages)
    while rounds < max(1, max_rounds) and not ok(ex) and not result.aborted:
        parts = []
        for key in feed:
            value = getattr(ex, key, None)
            if value:
                parts.append(f"{key}:\n{value}")
        if not parts:
            break
        feedback = ("Der Code scheitert. Ausgabe des Compilers/Programms:\n\n"
                    + "\n\n".join(parts)
                    + "\n\nKorrigiere den Code. Antworte nur mit dem vollstÃ¤ndigen korrigierten Code.")
        history = history + [
            {"role": "assistant", "content": result.text},
            {"role": "user", "content": feedback},
        ]
        try:
            budget = int((test.get("params") or {}).get("max_tokens", 1200))
            result = studio.chat(history, model=model, stream=True,
                                 max_tokens=max(1200, budget),
                                 temperature=0.0, reasoning_effort="none")
        except StudioError:
            break
        if not (result.text or "").strip():
            log.append({"round": rounds + 1, "compiled": None, "exit_code": None,
                        "text_len": 0, "stopped": "leere Antwort"})
            break
        ex = evaluate(result)
        rounds += 1
        log.append({"round": rounds, "compiled": ex.compiled, "exit_code": ex.exit_code,
                    "text_len": len(result.text or "")})
    return result, ex, rounds, log


def _run_image_attempt(studio: Studio, test: dict, category: str, attempt: int,
                       workdir: Path | None) -> dict:
    """Bild-Item Ã¼ber den Visual-Pfad; ohne Backend sauber als skipped."""
    started = time.time()
    target = Path(workdir) if workdir else (config.RESULTS_DIR / "_artifacts_tmp")
    outcome = images.run_image_item(studio, test, target)
    skipped = bool(outcome.get("skipped"))
    if skipped:
        reason = outcome.get("reason") or "kein Bild-Backend"
        checks = [{"check": "image_backend", "passed": False, "skipped": True,
                   "detail": reason}]
        score = None
        error = None
    else:
        checks = outcome.get("checks") or []
        scored = [c for c in checks if not c["skipped"]]
        passed = [c for c in scored if c["passed"]]
        score = (len(passed) / len(scored)) if scored else None
        error = outcome.get("error")
    response = ChatResult()
    return {
        "attempt": attempt,
        "response": response.to_dict(),
        "checks": checks,
        "exec": None,
        "rounds": 0,
        "score": score,
        "error": error,
        "duration_s": round(time.time() - started, 2),
        "skipped": skipped,
        "image": outcome.get("image"),
        "similarity": outcome.get("similarity"),
    }


def _run_3d_attempt(studio: Studio, test: dict, category: str, attempt: int,
                    workdir: Path | None) -> dict:
    """3D-Item Ã¼ber den Silhouetten-Pfad; ohne Grafik sauber als skipped."""
    started = time.time()
    target = Path(workdir) if workdir else (config.RESULTS_DIR / "_artifacts_tmp")
    outcome = threed.run_3d_item(studio, test, target)
    skipped = bool(outcome.get("skipped"))
    if skipped:
        reason = outcome.get("reason") or "headless"
        checks = [{"check": "threed", "passed": False, "skipped": True,
                   "detail": reason}]
        score = None
        error = None
    else:
        checks = outcome.get("checks") or []
        scored = [c for c in checks if not c["skipped"]]
        passed = [c for c in scored if c["passed"]]
        score = (len(passed) / len(scored)) if scored else None
        error = outcome.get("error")
    return {
        "attempt": attempt,
        "response": ChatResult().to_dict(),
        "checks": checks,
        "exec": None,
        "rounds": 0,
        "score": score,
        "error": error,
        "duration_s": round(time.time() - started, 2),
        "skipped": skipped,
        "silhouette": outcome.get("silhouette"),
        "render": outcome.get("render"),
    }


def _skipped_image_test(test: dict, category: str, repeats: int, reason: str) -> dict:
    """Ergebnis fÃ¼r ein Bild-Item, wenn das Backend fehlt (Status skipped)."""
    attempts = []
    for i in range(1, max(1, repeats) + 1):
        attempts.append({
            "attempt": i,
            "response": ChatResult().to_dict(),
            "checks": [{"check": "image_backend", "passed": False, "skipped": True,
                        "detail": reason}],
            "exec": None,
            "rounds": 0,
            "score": None,
            "error": None,
            "duration_s": 0.0,
            "skipped": True,
        })
    return {
        "id": test.get("id", ""),
        "category": category,
        "version": int(test.get("version", 1)),
        "weight": float(test.get("weight", 1.0)),
        "prompt": str(test.get("prompt") or "")[:2000],
        "attempts": attempts,
        "score": None,
        "pass_k": None,
        "skipped": True,
        "skip_reason": reason,
    }


def _agentic_config(test: dict) -> dict | None:
    """Normalisiert ``agentic`` am Item: ``true``/``false`` oder Dict."""
    cfg = test.get("agentic")
    if cfg is True:
        return {}
    if isinstance(cfg, dict):
        return cfg
    return None


def _agentic_chat_adapter(studio: Studio, model: str, model_info: dict | None):
    """Chat-Adapter: normalisiert Studio-``ChatResult`` auf ``{text, usage}``."""
    def _chat(messages: list[dict], max_tokens: int = 4096,
              temperature: float = 0.0) -> dict:
        def call() -> object:
            return studio.chat(messages, model=model, stream=True,
                               max_tokens=max_tokens, temperature=temperature,
                               reasoning_effort="none")
        try:
            result = call()
        except StudioError as exc:
            if "No model loaded" in str(exc) and model_info:
                ensure_model(studio, model, model_info)
                result = call()
            else:
                raise
        if isinstance(result, dict):
            return {"text": str(result.get("text") or ""),
                    "usage": result.get("usage") or {}}
        return {"text": str(getattr(result, "text", "") or ""),
                "usage": getattr(result, "usage", None) or {}}
    return _chat


def _agentic_int(cfg: dict, key: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(cfg.get(key, default)))
    except (TypeError, ValueError):
        return default


def _agentic_optional_int(cfg: dict, key: str) -> int | None:
    """Optionaler Zaehler: fehlt, ``None`` oder <=0 -> kein Limit (``None``)."""
    if key not in cfg or cfg.get(key) is None:
        return None
    try:
        value = int(cfg.get(key))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _agentic_deadline(cfg: dict, category: str,
                      repeats: int = 1) -> tuple[float | None, str]:
    """Deadline und Quelle fuer ein Agentic-Item.

    Item-Feld ``deadline_s`` gewinnt: Zahl > 0 = fester Wert, ``null``/``0`` =
    keine Deadline, ``auto`` oder fehlend = aus ``estimate.auto_deadline_s``.
    """
    if "deadline_s" in cfg:
        value = cfg.get("deadline_s")
        if value is None:
            return None, "item"
        if isinstance(value, str) and value.strip().lower() == "auto":
            return estimate.auto_deadline_s(category, repeats)
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            seconds = 0.0
        return (seconds if seconds > 0 else None), "item"
    return estimate.auto_deadline_s(category, repeats)


def _run_agentic_attempt(studio: Studio, model: str, test: dict, category: str,
                         attempt: int, workdir: Path | None) -> dict:
    """Orchestrator/Worker-Lauf; das Ergebnis geht durch die normalen Checks."""
    started = time.time()
    cfg = _agentic_config(test) or {}
    params = dict(test.get("params") or {})
    max_subtasks = _agentic_int(cfg, "max_subtasks", 3)
    max_rounds = _agentic_int(cfg, "max_rounds", 2)
    try:
        max_tokens = max(1, int(cfg.get("max_tokens") or params.get("max_tokens") or 4096))
    except (TypeError, ValueError):
        max_tokens = 4096
    deadline_s, deadline_source = _agentic_deadline(cfg, category)
    max_calls = _agentic_optional_int(cfg, "max_calls")
    max_total_tokens = _agentic_int(cfg, "max_total_tokens",
                                    agenticmod.DEFAULT_MAX_TOTAL_TOKENS)
    max_context_tokens = _agentic_int(cfg, "max_context_tokens",
                                      agenticmod.DEFAULT_MAX_CONTEXT_TOKENS)
    stalled_after = _agentic_int(cfg, "stalled_after",
                                 agenticmod.DEFAULT_STALLED_AFTER, minimum=0)

    task = build_prompt(test)
    item = {**test, "prompt": task}
    chat = _agentic_chat_adapter(studio, model, test.get("_model_info"))
    outcome = agenticmod.run_agentic(
        chat, item, max_subtasks=max_subtasks, max_rounds=max_rounds,
        max_tokens=max_tokens, deadline_s=deadline_s, max_calls=max_calls,
        max_total_tokens=max_total_tokens,
        max_context_tokens=max_context_tokens, stalled_after=stalled_after)

    final_text = str(outcome.get("final_text") or "")
    usage = dict(outcome.get("usage") or {})
    result = ChatResult(text=final_text, usage=usage)
    stopped_reason = outcome.get("stopped_reason")
    # Abbruch vor der Integration: kein stiller Score 0, sondern skipped.
    skip_reason = (f"agentic:{stopped_reason}"
                   if stopped_reason and not final_text.strip() else None)
    error = None if final_text.strip() else (outcome.get("error")
                                             or "Agentic-Lauf ohne Ergebnis")
    exec_result = None
    rounds = 0
    exec_spec = test.get("exec")
    if exec_spec and not error:
        messages = [{"role": "user", "content": task}]
        result, ex, rounds, round_log = run_with_loop(
            studio, model, messages, test, result, exec_spec)
        exec_result = ex.to_dict()
        exec_result["rounds"] = rounds
        exec_result["round_log"] = round_log
    ctx = {"exec": ex} if exec_result is not None else None

    checks = run_checks(test.get("checks"), result, test, ctx) if not error else []
    if not error and result.aborted:
        checks.append({"check": "no_loop", "passed": False, "skipped": False,
                       "detail": f"abgebrochen: {result.aborted} (Endlosschleife oder Zeitlimit)"})
    scored = [c for c in checks if not c["skipped"]]
    passed = [c for c in scored if c["passed"]]
    score = (len(passed) / len(scored)) if scored else None

    completion = 0
    try:
        completion = int(usage.get("completion_tokens") or 0)
    except (TypeError, ValueError):
        completion = 0
    elapsed = float(outcome.get("elapsed_s") or (time.time() - started) or 0.0)
    tok_s = round(completion / elapsed, 2) if elapsed > 0 and completion else None
    return {
        "attempt": attempt,
        "response": result.to_dict(),
        "checks": checks,
        "exec": exec_result,
        "rounds": rounds,
        "score": score,
        "error": error,
        "duration_s": round(time.time() - started, 2),
        "latency_s": round(elapsed, 2),
        "ttft_s": None,
        "tok_per_s": tok_s,
        "finish_reason": "stop" if final_text.strip() else (stopped_reason or "stop"),
        "skipped": bool(skip_reason),
        "skip_reason": skip_reason,
        "agentic": {
            "plan": outcome.get("plan") or {"subtasks": []},
            "workers": outcome.get("workers") or [],
            "rounds": outcome.get("rounds", 0),
            "calls": outcome.get("calls", 0),
            "usage": usage,
            "tokens": completion,
            "degraded": bool(outcome.get("degraded")),
            "errors": outcome.get("errors") or [],
            "stopped_reason": stopped_reason,
            "stopped_at": outcome.get("stopped_at"),
            "deadline_s": deadline_s,
            "deadline_source": deadline_source,
            "elapsed_s": outcome.get("elapsed_s"),
            "tokens_total": outcome.get("tokens_total", sum(usage.values())),
            "remaining_budget": outcome.get("remaining_budget") or {},
            "budgets": {
                "deadline_s": deadline_s,
                "deadline_source": deadline_source,
                "max_calls": max_calls,
                "max_total_tokens": max_total_tokens,
                "max_context_tokens": max_context_tokens,
                "stalled_after": stalled_after,
            },
        },
    }


def run_attempt(studio: Studio, model: str, test: dict, category: str, attempt: int,
                workdir: Path | None = None) -> dict:
    if _agentic_config(test) is not None:
        return _run_agentic_attempt(studio, model, test, category, attempt, workdir)
    if threed.is_3d_item(test):
        return _run_3d_attempt(studio, test, category, attempt, workdir)
    if category == "visual" and str(test.get("type") or "").lower() not in ("code", "3d"):
        return _run_image_attempt(studio, test, category, attempt, workdir)
    messages = []
    if test.get("system"):
        messages.append({"role": "system", "content": test["system"]})
    messages.append({"role": "user", "content": build_prompt(test)})

    params = dict(test.get("params") or {})
    params.setdefault("max_tokens", 400)
    params.setdefault("temperature", 0.0)
    stream = params.pop("stream", True)

    started = time.time()

    def _call():
        return studio.chat(messages, model=model, tools=test.get("tools"), stream=stream, **params)

    try:
        try:
            result = _call()
        except StudioError as exc:
            if "No model loaded" in str(exc) and test.get("_model_info"):
                ensure_model(studio, model, test["_model_info"])
                result = _call()
            else:
                raise
        error = None
    except StudioError as exc:
        result = ChatResult()
        error = str(exc)

    exec_result = None
    ctx = None
    rounds = 0
    exec_spec = test.get("exec")
    if exec_spec and not error and (result.text or "").strip():
        result, ex, rounds, round_log = run_with_loop(studio, model, messages, test, result, exec_spec)
        exec_result = ex.to_dict()
        exec_result["rounds"] = rounds
        exec_result["round_log"] = round_log
        ctx = {"exec": ex}

    checks = run_checks(test.get("checks"), result, test, ctx) if not error else []
    if not error and result.aborted:
        checks.append({"check": "no_loop", "passed": False, "skipped": False,
                       "detail": f"abgebrochen: {result.aborted} (Endlosschleife oder Zeitlimit)"})
    scored = [c for c in checks if not c["skipped"]]
    passed = [c for c in scored if c["passed"]]
    score = (len(passed) / len(scored)) if scored else None

    return {
        "attempt": attempt,
        "response": result.to_dict(),
        "checks": checks,
        "exec": exec_result,
        "rounds": rounds,
        "score": score,
        "error": error,
        "duration_s": round(time.time() - started, 2),
    }


def run_test(studio: Studio, model: str, test: dict, category: str, repeats: int,
             log=None, workdir: Path | None = None) -> dict:
    attempts = []
    for i in range(1, max(1, repeats) + 1):
        att = run_attempt(studio, model, test, category, i, workdir=workdir)
        attempts.append(att)
        if log:
            log("attempt", item=test.get("id", ""), attempt=i, score=att["score"],
                error=att["error"], tok_per_s=att["response"].get("tok_per_s"))
    all_skipped = bool(attempts) and all(a.get("skipped") for a in attempts)
    if all_skipped:
        pass1, passk = None, None
    else:
        pass1, passk = pass_flags([a["score"] for a in attempts])
    test_result = {
        "id": test.get("id", ""),
        "category": category,
        "version": int(test.get("version", 1)),
        "weight": float(test.get("weight", 1.0)),
        "prompt": (test.get("prompt") or build_prompt(test))[:2000],
        "attempts": attempts,
        "score": pass1,
        "pass_k": passk,
        "skipped": all_skipped,
        "skip_reason": (attempts[0].get("skip_reason")
                        or next((c.get("detail") for c in attempts[0]["checks"]
                                 if c.get("skipped")), None)) if all_skipped else None,
    }
    runs = [a["agentic"] for a in attempts if a.get("agentic")]
    if runs:
        stopped = next((r for r in runs if r.get("stopped_reason")), None)
        test_result["agentic"] = {
            "runs": runs,
            "calls": sum(int(r.get("calls") or 0) for r in runs),
            "tokens": sum(int(r.get("tokens") or 0) for r in runs),
            "rounds": [r.get("rounds", 0) for r in runs],
            "degraded": any(r.get("degraded") for r in runs),
            "stopped_reason": stopped.get("stopped_reason") if stopped else None,
            "stopped_at": stopped.get("stopped_at") if stopped else None,
            "elapsed_s": round(sum(float(r.get("elapsed_s") or 0) for r in runs), 3),
            "tokens_total": sum(int(r.get("tokens_total") or 0) for r in runs),
        }
    return test_result


def _usage_int(usage: dict, key: str) -> int:
    """Tokenzahl aus ``usage``; fehlende oder unbrauchbare Werte ergeben 0."""
    try:
        value = int(usage.get(key) or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def _attempt_usage(attempt: dict) -> dict:
    """``usage`` eines Attempts, egal ob roh (``response``) oder flach."""
    response = attempt.get("response")
    if isinstance(response, dict):
        usage = response.get("usage")
    else:
        usage = attempt.get("usage")
    return usage if isinstance(usage, dict) else {}


def _attempt_latency(attempt: dict) -> float:
    response = attempt.get("response")
    value = (response.get("latency_s") if isinstance(response, dict)
             else attempt.get("latency_s"))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return max(0.0, float(value))


def aggregate(results: list[dict]) -> dict:
    cats: dict[str, dict] = {}
    for r in results:
        cat = cats.setdefault(r["category"], {
            "tests": 0, "scored": 0, "skipped_checks": 0,
            "scores": [], "passk": [], "passed_items": 0,
        })
        cat["tests"] += 1
        cat["skipped_checks"] += sum(
            1 for a in r["attempts"] for c in a["checks"] if c["skipped"])
        if r["score"] is not None:
            cat["scored"] += 1
            cat["scores"].append((r["score"], r["weight"]))
            cat["passk"].append((r["pass_k"], r["weight"]))
            if r["pass_k"] >= 0.999:
                cat["passed_items"] += 1

    for cat in cats.values():
        score = weighted_mean(cat.pop("scores"))
        passk = weighted_mean(cat.pop("passk"))
        passed = cat.pop("passed_items")
        ci = wilson_interval(passed, cat["scored"])
        cat["pass1"] = None if score is None else round(score, 4)
        cat["score"] = cat["pass1"]
        cat["pass_k"] = None if passk is None else round(passk, 4)
        cat["ci"] = [round(ci[0], 3), round(ci[1], 3)]

    all_scores = [(r["score"], r["weight"]) for r in results if r["score"] is not None]
    all_pk = [(r["pass_k"], r["weight"]) for r in results if r["score"] is not None]
    passed_items = sum(1 for r in results if r["score"] is not None and r["pass_k"] >= 0.999)
    scored_items = sum(1 for r in results if r["score"] is not None)
    overall = weighted_mean(all_scores)
    overall_pk = weighted_mean(all_pk)
    ci = wilson_interval(passed_items, scored_items)

    usage_totals = {"prompt_tokens": 0, "completion_tokens": 0,
                    "total_tokens": 0, "reasoning_tokens": 0}
    latency_total = 0.0
    for r in results:
        for attempt in r.get("attempts") or []:
            usage = _attempt_usage(attempt)
            prompt = _usage_int(usage, "prompt_tokens")
            completion = _usage_int(usage, "completion_tokens")
            total = _usage_int(usage, "total_tokens")
            usage_totals["prompt_tokens"] += prompt
            usage_totals["completion_tokens"] += completion
            usage_totals["total_tokens"] += total if total else prompt + completion
            usage_totals["reasoning_tokens"] += _usage_int(usage, "reasoning_tokens")
            latency_total += _attempt_latency(attempt)

    return {
        "categories": cats,
        "overall": None if overall is None else round(overall, 4),
        "pass1": None if overall is None else round(overall, 4),
        "pass_k": None if overall_pk is None else round(overall_pk, 4),
        "ci": [round(ci[0], 3), round(ci[1], 3)],
        "tests": len(results),
        "scored": scored_items,
        "errors": sum(1 for r in results if any(a["error"] for a in r["attempts"])),
        # Summen nur Ã¼ber Test-Attempts; Canary-/Judge-Aufrufe fehlen hier,
        # ihre Dauer steckt in meta.elapsed_s.
        "usage": usage_totals,
        "latency_s": round(latency_total, 3),
        "tokens_per_s": (round(usage_totals["completion_tokens"] / latency_total, 2)
                         if latency_total > 0 else None),
    }


def _canary_messages(test: dict) -> list[dict]:
    messages = []
    if test.get("system"):
        messages.append({"role": "system", "content": test["system"]})
    messages.append({"role": "user", "content": build_prompt(test)})
    return messages


def run_canary(studio: Studio, model: str, tests: list[tuple[str, dict]],
               repeats: int) -> dict:
    """Wiederholt die ersten Items bei temperature 0 und vergleicht die Texte.

    Ergebnis ist ein Harness-Befund (`meta["canary"]`), kein Modell-Score.
    """
    repeats = max(1, int(repeats))
    items: list[dict] = []
    diff: list[dict] = []
    deterministic = True
    for _cat, test in tests:
        messages = _canary_messages(test)
        params = dict(test.get("params") or {})
        params.setdefault("max_tokens", 400)
        params["temperature"] = 0.0
        stream = params.pop("stream", True)
        samples: list[str] = []
        try:
            for _ in range(repeats):
                result = studio.chat(messages, model=model, tools=test.get("tools"),
                                     stream=stream, **params)
                samples.append(str(result.text or ""))
        except StudioError as exc:
            items.append({"item": test.get("id", ""), "identical": None,
                          "sample_a": "", "sample_b": "", "error": str(exc)})
            continue
        if len(samples) < 2:
            items.append({"item": test.get("id", ""), "identical": None,
                          "sample_a": (samples[0].strip()[:200] if samples else ""),
                          "sample_b": "", "error": "zu wenige Wiederholungen"})
            continue
        a, b = samples[0], samples[1]
        identical = compare_outputs(a, b)
        entry = {
            "item": test.get("id", ""),
            "identical": identical,
            "sample_a": a.strip()[:200],
            "sample_b": b.strip()[:200],
        }
        items.append(entry)
        if not identical:
            deterministic = False
            diff.append(entry)
    return {"enabled": True, "items": items, "deterministic": deterministic, "diff": diff}


def _soft_judge(studio: Studio, model: str, results: list[dict], run_id: str,
                mode: str, samples: int, judge_model: str | None,
                log=None) -> dict:
    """Bewertet eine Stichprobe; Ergebnis ist `soft`, nie Teil des Hauptscores."""
    targets = judgemod.select_items(results, "failures+10%", run_id=run_id)
    soft: dict = {
        "rubric_version": judgemod.RUBRIC_VERSION,
        "mode": mode,
        "model": "",
        "items": {},
    }
    if not targets:
        soft["model"] = judge_model or model
        return soft

    by_id = {str(r.get("id", "")): r for r in results}
    items: list[dict] = []
    for item_id in targets:
        res = by_id.get(item_id, {})
        response = ""
        for attempt in res.get("attempts") or []:
            text = str((attempt.get("response") or {}).get("text") or "")
            if text.strip():
                response = text
                break
        items.append({"id": item_id, "prompt": res.get("prompt", ""),
                      "response": response})
    if log:
        log("soft_judge_start", mode=mode, items=len(items),
            samples=max(1, samples))

    if mode == "local":
        effective = judge_model or model
        soft["model"] = effective
        soft["items"] = judgemod.judge_batch(studio, effective, items, samples,
                                             backend="local")
    elif mode == "cloud":
        effective = judge_model or os.environ.get("SANEBENCH_JUDGE_MODEL") or ""
        soft["model"] = effective
        soft["items"] = judgemod.judge_batch(None, effective, items, samples,
                                             backend="cloud")
    else:  # both
        local_model = judge_model or model
        cloud_model = judge_model or os.environ.get("SANEBENCH_JUDGE_MODEL") or ""
        local_items = judgemod.judge_batch(studio, local_model, items, samples,
                                           backend="local")
        cloud_items = judgemod.judge_batch(None, cloud_model, items, samples,
                                           backend="cloud")
        for item_id in set(local_items) | set(cloud_items):
            soft["items"][item_id] = {
                "local": local_items.get(item_id),
                "cloud": cloud_items.get(item_id),
            }
        soft["model"] = f"local:{local_model} + cloud:{cloud_model}"
        soft["models"] = {"local": local_model, "cloud": cloud_model}
    return soft


def emit_progress(progress: Callable[..., None] | None, done: int, total: int,
                  item_id: str) -> None:
    """Einzel-Item-Fortschritt melden; ohne Callback still bleiben."""
    if progress is not None:
        progress(done, total, item_id)


def run(model: str, categories: list[str] | None = None, limit: int | None = None,
        max_tokens_override: int | None = None, test_ids: list[str] | None = None,
        repeats: int = 1, log=print, progress: Callable[..., None] | None = None,
        item_lang: str = "de", system_watt: float | None = None,
        price_kwh: float | None = None, measure_energy: bool = False,
        canary: int = 0, canary_repeats: int = 2,
        extensions: list[dict] | None = None,
        judge_mode: str = "off", judge_samples: int = 3,
        judge_model: str | None = None,
        share_env: str = "fingerprint") -> TestRun:
    started = time.perf_counter()
    if item_lang not in ("de", "en"):
        raise SystemExit(f"Unbekannte Item-Sprache: {item_lang}")
    if judge_mode not in ("off", "local", "cloud", "both"):
        raise SystemExit(f"Unbekannter Judge-Modus: {judge_mode}")
    if share_env not in environment.SHARE_ENV_MODES:
        raise ValueError(
            f"Unbekannter share_env-Modus: {share_env} "
            f"(erlaubt: {', '.join(environment.SHARE_ENV_MODES)})")
    if judge_mode in ("cloud", "both"):
        ok, reason = judgemod.cloud_configured()
        if not ok:
            raise SystemExit(reason)

    env = environment.collect_environment()
    env_hash = environment.fingerprint(env)
    _env_redacted, env_findings = environment.redact_environment(env)
    env_warnings = environment.summarize_findings(env_findings)

    studio = Studio()
    visual_only = bool(categories) and set(categories) == {"visual"}
    try:
        status = studio.status()
    except StudioError as exc:
        if not visual_only:
            raise SystemExit(f"Studio nicht erreichbar unter {config.STUDIO_URL}: {exc}")
        log(f"Studio-Status nicht verfÃ¼gbar ({exc}); prÃ¼fe nur das Bild-Backend.")
        status = {}

    if model in ("", "active", None):
        model = status.get("active_model") or ("diffusion" if visual_only else "")
    if not model:
        raise SystemExit("Kein Modell angegeben und keines aktiv geladen.")

    model_info = {
        "model_path": status.get("model_identifier"),
        "variant": status.get("gguf_variant"),
        "context": status.get("context_length"),
        "n_cpu_moe": status.get("n_cpu_moe"),
        "gpu_layers": status.get("gpu_layers"),
        "gpu_memory_mode": status.get("gpu_memory_mode"),
        "load_mode": status.get("requested_load_mode"),
    }
    if not model_info["model_path"] and not visual_only:
        raise SystemExit("Kein Modellpfad im Status (model_identifier fehlt) â€“ Modell bitte vorher laden.")

    suite_hash, item_hashes = hashes.suite_hashes()
    config_fp = hashes.config_fingerprint(status)
    hardware = studio.hardware()
    hardware_fp = hashes.hardware_fingerprint(hardware)

    run_obj = TestRun(run_id=make_run_id(model, config_fp), model=model)
    run_obj.meta = {
        "studio_url": config.STUDIO_URL,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "suite_hash": suite_hash,
        "config_fp": config_fp,
        "hardware_fp": hardware_fp,
        "environment_hash": env_hash,
        "environment_mode": share_env,
        "environment_warnings": env_warnings,
        "repeats": max(1, repeats),
        "item_lang": item_lang,
        "item_hashes": item_hashes,
        "inference": {k: status.get(k) for k in hashes.STATUS_FIELDS},
        "hardware": hardware,
        "judge": {
            "mode": judge_mode,
            "samples": max(1, judge_samples),
            "model": judge_model or (model if judge_mode != "off" else None),
            "rubric_version": judgemod.RUBRIC_VERSION,
        } if judge_mode != "off" else None,
    }
    if share_env == "none":
        harness = env.get("harness") or {}
        run_obj.meta["environment"] = {
            "harness": {"name": harness.get("name"),
                        "version": harness.get("version")}}
    else:
        # Fingerprint: nur IDs/Hashes. Rohinhalte stehen nie in summary.json.
        run_obj.meta["environment"] = env

    store.RunStore(run_obj.dir)  # Verzeichnis anlegen
    if share_env == "details":
        # Rohfassung nur lokal; bundle.py schließt die Datei aus.
        (run_obj.dir / "environment.raw.json").write_text(
            json.dumps(env, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8")
    run_handle = store.RunStore(run_obj.dir)
    run_handle.event("run_start", model=model, suite_hash=suite_hash,
                     config_fp=config_fp, hardware_fp=hardware_fp, repeats=max(1, repeats))

    tests = collect_tests(categories, limit, test_ids, extensions,
                          item_lang=item_lang)
    image_state: dict | None = None
    visual_items = [t for c, t in tests
                    if c == "visual" and not threed.is_3d_item(t)
                    and _agentic_config(t) is None]
    threed_items = [t for c, t in tests if threed.is_3d_item(t)]
    if visual_items:
        image_state = images.image_backend_available(studio)
        if not image_state.get("available"):
            log(f"Bild-Track: {len(visual_items)} Items skipped "
                     f"(kein Bild-Backend: {image_state.get('reason')})")
    if threed_items:
        graphics_state = threed.graphics_available()
        if not graphics_state.get("available"):
            log(f"3D-Track: {len(threed_items)} Items skipped "
                     f"(headless: {graphics_state.get('detail') or graphics_state.get('reason')})")
    if extensions:
        # Extensions sind nicht Teil des Core-Scores; Versionen werden im
        # Manifest des Laufs festgehalten.
        run_obj.meta["extensions"] = [
            {"id": e.get("id"), "version": e.get("version"),
             "items": len(e.get("tests") or []),
             "license": e.get("license")}
            for e in extensions
        ]
    log(f"{len(tests)} Tests Ã— {max(1, repeats)} Versuch(e) fÃ¼r {model} -> {run_obj.dir}")

    sampler = energy.PowerSampler() if measure_energy else None
    if sampler is not None:
        sampler.start()
    try:
        for i, (cat, test) in enumerate(tests, 1):
            test["_model_info"] = model_info
            if cat == "visual" and not threed.is_3d_item(test) \
                    and _agentic_config(test) is None \
                    and image_state is not None \
                    and not image_state.get("available"):
                res = _skipped_image_test(test, cat, max(1, repeats), "kein Bild-Backend")
                run_obj.results.append(res)
                log(f"[{i}/{len(tests)}] SKIP {cat}/{res['id']} "
                         f"(kein Bild-Backend)")
                emit_progress(progress, i, len(tests), res["id"])
                continue
            if cat != "visual":
                try:
                    ensure_model(studio, model, model_info)
                except StudioError as exc:
                    log(f"[{i}/{len(tests)}] WARNUNG: {exc}")
            if max_tokens_override:
                test.setdefault("params", {})["max_tokens"] = max_tokens_override
            res = run_test(studio, model, test, cat, max(1, repeats),
                           log=run_handle.event,
                           workdir=run_obj.dir / "artifacts" / cat)
            run_obj.results.append(res)
            if res["score"] is None and res.get("skipped"):
                mark = "SKIP"
            elif res["pass_k"] is not None and res["pass_k"] >= 0.999:
                mark = "OK "
            elif res["score"]:
                mark = "P1"
            else:
                mark = "ERR"
            tok = res["attempts"][-1]["response"].get("tok_per_s", 0)
            log(f"[{i}/{len(tests)}] {mark} {cat}/{res['id']} "
                     f"pass@1={res['score']} pass^k={res['pass_k']} {tok:.1f} tok/s")
            emit_progress(progress, i, len(tests), res["id"])
    finally:
        sam = sampler.stop() if sampler is not None else None

    agentic_runs = [r["agentic"] for r in run_obj.results if r.get("agentic")]
    if agentic_runs:
        run_obj.meta["agentic"] = {
            "items": len(agentic_runs),
            "calls": sum(int(a.get("calls") or 0) for a in agentic_runs),
            "tokens": sum(int(a.get("tokens") or 0) for a in agentic_runs),
            "stopped": sum(1 for a in agentic_runs
                           if a.get("stopped_reason")
                           or any(r.get("stopped_reason")
                                  for r in (a.get("runs") or []))),
        }

    if canary > 0 and tests:
        log(f"Determinismus-Canary: {min(canary, len(tests))} Items Ã— {max(1, canary_repeats)} LÃ¤ufe")
        run_obj.meta["canary"] = run_canary(
            studio, model, tests[:canary], max(1, canary_repeats))
        if not run_obj.meta["canary"]["deterministic"]:
            log(f"WARNUNG: nicht deterministisch "
                     f"({len(run_obj.meta['canary']['diff'])} Items)")

    if sam is not None and sam.get("available"):
        tokens = sum(
            int((a.get("response") or {}).get("usage", {}).get("completion_tokens") or 0)
            for r in run_obj.results for a in r["attempts"]
        )
        run_obj.meta["energy"] = energy.summarize(
            sam["samples"],
            system_watt=system_watt,
            price_per_kwh=price_kwh,
            tokens=tokens,
        )

    if judge_mode != "off":
        try:
            run_obj.soft = _soft_judge(
                studio, model, run_obj.results, run_obj.run_id,
                judge_mode, max(1, judge_samples), judge_model,
                log=run_handle.event)
            count = len(run_obj.soft.get("items") or {})
            log(f"Soft-Judge ({judge_mode}): {count} Items bewertet â€“ "
                     f"nicht im Gesamtwert")
        except judgemod.JudgeError as exc:
            log(f"WARNUNG: Soft-Judge fehlgeschlagen: {exc}")
            run_obj.soft = {
                "rubric_version": judgemod.RUBRIC_VERSION,
                "mode": judge_mode,
                "model": judge_model or model,
                "items": {},
                "error": str(exc),
            }
        run_handle.event("soft_judge", mode=judge_mode,
                         items=len(run_obj.soft.get("items") or {}),
                         model=run_obj.soft.get("model"))

    run_obj.meta["elapsed_s"] = round(time.perf_counter() - started, 3)
    run_obj.meta["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    run_handle.event("run_end", tests=len(run_obj.results),
                     elapsed_s=run_obj.meta["elapsed_s"])
    return run_obj


def save(run_obj: TestRun) -> Path:
    out = run_obj.dir
    run_handle = store.RunStore(out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    for res in run_obj.results:
        cat_dir = out / "raw" / res["category"]
        cat_dir.mkdir(parents=True, exist_ok=True)
        (cat_dir / f"{res['id']}.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_results = []
    for r in run_obj.results:
        attempts = [
            {
                "attempt": a["attempt"],
                "score": a["score"],
                "error": a["error"],
                "skipped": bool(a.get("skipped")),
                "checks": a["checks"],
                "exec": a.get("exec"),
                "usage": a["response"].get("usage", {}),
                "latency_s": a["response"].get("latency_s"),
                "ttft_s": a["response"].get("ttft_s"),
                "tok_per_s": a["response"].get("tok_per_s"),
                "finish_reason": a["response"].get("finish_reason"),
            }
            for a in r["attempts"]
        ]
        first = attempts[0] if attempts else {}
        summary_results.append({
            "id": r["id"],
            "category": r["category"],
            "version": r["version"],
            "weight": r["weight"],
            "score": r["score"],
            "pass_k": r["pass_k"],
            "skipped": bool(r.get("skipped")),
            "skip_reason": r.get("skip_reason"),
            "attempts": attempts,
            # KompatibilitÃ¤tsfelder fÃ¼r Report/Dashboard (erster Versuch, Mittel fÃ¼r Durchsatz)
            "checks": first.get("checks", []),
            "usage": first.get("usage", {}),
            "latency_s": first.get("latency_s"),
            "ttft_s": first.get("ttft_s"),
            "tok_per_s": round(sum(a.get("tok_per_s") or 0 for a in attempts) / max(1, len(attempts)), 2),
            "finish_reason": first.get("finish_reason"),
            "agentic": r.get("agentic"),
        })

    summary = {
        "run_id": run_obj.run_id,
        "model": run_obj.model,
        "meta": run_obj.meta,
        "aggregate": aggregate(run_obj.results),
        "results": summary_results,
    }
    if run_obj.soft:
        summary["soft"] = run_obj.soft
    run_handle.write_manifest({
        "run_id": run_obj.run_id,
        "model": run_obj.model,
        "created": run_obj.meta.get("started"),
        "suite_hash": run_obj.meta.get("suite_hash"),
        "config_fp": run_obj.meta.get("config_fp"),
        "hardware_fp": run_obj.meta.get("hardware_fp"),
        "repeats": run_obj.meta.get("repeats"),
        "item_hashes": run_obj.meta.get("item_hashes"),
        "inference": run_obj.meta.get("inference"),
        "judge": run_obj.meta.get("judge"),
        "client": {"python": run_obj.meta.get("python"), "platform": run_obj.meta.get("platform")},
    })
    run_handle.write_summary(summary)
    run_handle.index(summary)

    items = [{
        "category": r["category"],
        "id": r["id"],
        "version": r["version"],
        "file_hash": run_obj.meta.get("item_hashes", {}).get(
            config.SUITE_FILES.get(r["category"], ""), ""),
    } for r in run_obj.results]
    store.record_items(run_obj.meta.get("suite_hash", ""), items)

    if (config.RESULTS_DIR / "latest.txt").parent.exists():
        (config.RESULTS_DIR / "latest.txt").write_text(run_obj.run_id, encoding="utf-8")
    return out
