"""Kommandozeile der SANEBench."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import agentic_run, backends, config, environment, i18n, parity, report, runner
from .i18n import t
from .studio import Studio, StudioError


def _studio() -> Studio:
    """Studio-Client mit aktuell konfigurierter Basis-URL (ENV/--base-url)."""
    return Studio()


def cmd_models(args) -> int:
    studio = Studio()
    try:
        status = studio.status()
        models = studio.loaded_models()
    except StudioError as exc:
        print(t("error.studio_unreachable", error=exc))
        return 1
    inf = status or {}
    print(t("models.title", model=inf.get("active_model") or "-"))
    print(t("models.offload", mode=inf.get("gpu_memory_mode"), n_cpu_moe=inf.get("n_cpu_moe"),
            ctx=inf.get("context_length"),
            resident=round((inf.get("resident_mib") or 0)/1024, 1)))
    print(t("models.loaded"))
    for m in models:
        print(t("models.item", id=m.get("id"), quant=m.get("quant"), ctx=m.get("context_length")))
    if not models:
        print(t("models.none"))
    return 0


def cmd_backends(args) -> int:
    """OpenAI-kompatible Backends prüfen (Erreichbarkeit, Modelle)."""
    specs = args.probe or [config.STUDIO_URL]
    rows = []
    for spec in specs:
        try:
            entry = backends.parse_backend(spec)
        except ValueError as exc:
            print(f"Ungültiges Backend '{spec}': {exc}")
            return 2
        result = backends.probe(entry["url"])
        rows.append({
            "name": entry["name"],
            "url": entry["url"],
            "ok": result["ok"],
            "count": len(result["models"]),
            "first": result["models"][0] if result["models"] else "-",
            "error": result["error"],
        })

    name_w = max([len("Name")] + [len(r["name"]) for r in rows])
    first_w = max([len("erstes Modell")] + [len(r["first"]) for r in rows])
    print(f"{'Name':<{name_w}}  {'erreichbar':<10}  {'Modelle':>7}  {'erstes Modell':<{first_w}}")
    print(f"{'-' * name_w}  {'-' * 10}  {'-' * 7}  {'-' * first_w}")
    for r in rows:
        reachable = "ja" if r["ok"] else "nein"
        print(f"{r['name']:<{name_w}}  {reachable:<10}  {r['count']:>7}  {r['first']:<{first_w}}")
        if r["error"]:
            print(f"  {r['url']}: {r['error']}")
    return 0 if all(r["ok"] for r in rows) else 1


def cmd_parity(args) -> int:
    """Vergleicht zwei Runs inklusive Metrik-, Item- und meta-Deltas."""
    if not args.runs or len(args.runs) < 2:
        print("Fehlermeldung: --runs braucht mindestens zwei Run-IDs.")
        print("Beispiel: sanebench parity --runs 2026-01-01_1200_modell 2026-01-01_1300_modell")
        return 2
    try:
        result = parity.compare_runs(
            parity.load_run(args.runs[0]), parity.load_run(args.runs[1]))
    except parity.ParityError as exc:
        print(f"Fehlermeldung: {exc}")
        return 2

    if args.json:
        print(json.dumps(parity.render_json(result), ensure_ascii=False,
                         indent=2, sort_keys=True))
    else:
        print(parity.render_text(result))
        print()
        print("Hinweis: Vergleich nur bei identischem Modell sinnvoll; "
              "Unterschiede in meta = Harness-Effekte, nicht Modellqualitaet.")
    return 0 if result["compatible"] else 1


def cmd_load(args) -> int:
    profiles = config.load_profiles().get("models", {})
    profile = profiles.get(args.profile)
    if not profile:
        print(f"Unbekanntes Profil '{args.profile}'. Verfügbar: {', '.join(profiles)}")
        return 2
    studio = Studio()
    try:
        prog = studio.load(
            profile["model_path"],
            variant=profile.get("variant"),
            context=int(profile.get("context", 131072)),
            n_cpu_moe=int(profile.get("n_cpu_moe", 41)),
            gpu_layers=int(profile.get("gpu_layers", 99)),
            gpu_memory_mode=profile.get("gpu_memory_mode", "manual"),
            load_mode=profile.get("load_mode", "mmap"),
            force=not args.no_force,
            timeout_s=args.timeout,
        )
    except StudioError as exc:
        print(f"Laden fehlgeschlagen: {exc}")
        return 1
    st = studio.status()
    print(f"Geladen: {st.get('active_model')} | mode={st.get('gpu_memory_mode')} "
          f"n_cpu_moe={st.get('n_cpu_moe')} ctx={st.get('context_length')} "
          f"resident={round((st.get('resident_mib') or 0)/1024, 1)} GB")
    return 0


def _env_float(name: str) -> float | None:
    value = os.environ.get(name)
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def cmd_run(args) -> int:
    cats = args.categories
    limit = args.limit
    profile_canary = 0
    if args.profile:
        prof = config.RUN_PROFILES.get(args.profile)
        if not prof:
            print(f"Unbekanntes Laufprofil '{args.profile}'. Verfügbar: {', '.join(config.RUN_PROFILES)}")
            return 2
        cats = prof["categories"]
        limit = limit or prof["limit_per_suite"]
        profile_canary = int(prof.get("canary", 0))
    canary = args.canary if args.canary is not None else profile_canary

    system_watt = args.system_watt if args.system_watt is not None else _env_float("SANEBENCH_SYSTEM_WATT")
    price_kwh = args.price_kwh if args.price_kwh is not None else _env_float("SANEBENCH_PRICE_KWH")

    cats_label = ", ".join(cats) if cats else "all"
    print(t("run.starting", categories=cats_label,
            limit=limit if limit is not None else "-", repeats=args.repeat))

    def _item_progress(done: int, total: int, item: str) -> None:
        print(t("run.progress", done=done, total=total, item=item),
              end="\r", flush=True)

    exts: list[dict] = []
    if args.extensions:
        from . import extensions as extmod
        try:
            exts, skipped = extmod.resolve(args.extensions,
                                           allow_untrusted=args.allow_untrusted)
        except extmod.ExtensionError as exc:
            print(f"Extensions-Fehler: {exc}")
            return 2
        for entry in skipped:
            item = f" [{entry['item']}]" if entry.get("item") else ""
            print(f"Extension übersprungen: {entry.get('id')}{item}: {entry.get('reason')}")
        for ext in exts:
            print(f"Extension: {ext['id']} v{ext['version']} "
                  f"({len(ext['tests'])} Items, exec={ext['safety'].get('exec')})")
        if not exts:
            print("WARNUNG: keine Extension-Items geladen – es laufen nur Core-Tests.")
    elif args.allow_untrusted:
        print("Hinweis: --allow-untrusted ohne --extensions hat keine Wirkung.")

    run_obj = runner.run(
        model=args.model or "active",
        categories=cats,
        limit=limit,
        max_tokens_override=args.max_tokens,
        test_ids=args.test,
        repeats=args.repeat,
        item_lang=args.item_lang,
        progress=None if args.quiet else _item_progress,
        system_watt=system_watt,
        price_kwh=price_kwh,
        measure_energy=args.energy,
        canary=canary,
        canary_repeats=args.canary_repeats,
        extensions=exts,
        judge_mode=args.judge,
        judge_samples=args.judge_samples,
        judge_model=args.judge_model,
        share_env=args.share_env,
    )
    if not args.quiet:
        print()  # Fortschrittszeile abschließen
    out = runner.save(run_obj)
    md_path, html_path = report.write_reports(run_obj.run_id)
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    print()
    print(t("run.summary", overall=summary['aggregate']['overall'],
            pass_k=summary['aggregate']['pass_k'], ci=summary['aggregate']['ci']))
    soft = summary.get("soft") or {}
    if soft.get("items"):
        print(f"Soft-Judge ({soft.get('mode')}, {soft.get('model')}, "
              f"Rubric v{soft.get('rubric_version')}): {len(soft['items'])} Items – "
              f"nicht im Gesamtwert.")
    elif soft.get("error"):
        print(f"Soft-Judge nicht ausgeführt: {soft['error']}")
    print(t("run.report_paths", md=md_path, html=html_path))
    return 0 if not summary["aggregate"]["errors"] else 3


def cmd_suites_validate(args) -> int:
    """Item-Varianten prüfen: prompt_en darf nicht leer oder identisch sein."""
    cats = args.categories or config.all_categories()
    warnings = 0
    for cat in cats:
        if cat not in config.SUITE_FILES:
            print(f"Unbekannte Kategorie: {cat}")
            return 2
        suite = config.load_suite(cat)
        for message in runner.validate_prompt_variants(suite):
            warnings += 1
            print(t("suites.warning", category=cat, message=message))
    if not warnings:
        print(t("suites.ok"))
    return 0


def cmd_replay(args) -> int:
    """Bewertet gespeicherte Antworten mit der aktuellen Check-Engine neu (ohne Modell)."""
    from .checks import run_checks
    from .runner import aggregate
    from .stats import pass_flags
    from .studio import ChatResult

    run_dir = report.find_run(args.run)
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    old_overall = summary["aggregate"]["overall"]
    changes = []
    new_results = []

    for res in summary["results"]:
        try:
            suite = config.load_suite(res["category"])
        except KeyError:
            # Community-Extension: Items liegen nicht in suites/, Replay offen.
            continue
        test = next((t for t in suite["tests"] if t["id"] == res["id"]), None)
        if not test:
            continue
        raw_path = run_dir / "raw" / res["category"] / f"{res['id']}.json"
        if not raw_path.exists():
            continue
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        scores = []
        for att in raw.get("attempts", []):
            resp = att.get("response", {})
            cr = ChatResult(text=resp.get("text", ""), reasoning=resp.get("reasoning", ""),
                            tool_calls=resp.get("tool_calls") or [],
                            usage=resp.get("usage") or {})
            checks = run_checks(test.get("checks"), cr, test)
            scored = [c for c in checks if not c["skipped"]]
            passed = [c for c in scored if c["passed"]]
            scores.append((len(passed) / len(scored)) if scored else None)
        pass1, passk = pass_flags(scores)
        if abs((res.get("score") or 0) - pass1) > 1e-9 or abs((res.get("pass_k") or 0) - passk) > 1e-9:
            changes.append((res["category"], res["id"], res.get("score"), pass1, res.get("pass_k"), passk))
        new_results.append({"id": res["id"], "category": res["category"],
                            "weight": res.get("weight", 1.0), "score": pass1, "pass_k": passk,
                            "attempts": []})

    agg = aggregate(new_results)
    print(f"Replay: {run_dir.name}")
    print(f"  alt: {old_overall}   neu: {agg['overall']}   pass^k: {agg['pass_k']}")
    soft = summary.get("soft") or {}
    if soft.get("items"):
        print(f"  Soft-Judge ({soft.get('mode')}, {soft.get('model')}, "
              f"Rubric v{soft.get('rubric_version')}) – nicht im Gesamtwert:")
        for item_id, entry in sorted(soft["items"].items())[:25]:
            print(f"    {item_id}: {report.soft_cell(entry)}")
    elif soft.get("error"):
        print(f"  Soft-Judge: {soft['error']}")
    if not changes:
        print("  keine Änderung – Checks und Antworten sind konsistent.")
        return 0
    print(f"  {len(changes)} geänderte Tests:")
    for cat, tid, old1, new1, oldk, newk in changes[:25]:
        print(f"    {cat}/{tid}: pass@1 {old1} -> {new1:.3f}, pass^k {oldk} -> {newk:.0f}")
    return 0


def cmd_autotune(args) -> int:
    from . import autotune

    studio = Studio()
    try:
        status = studio.status()
    except StudioError as exc:
        print(f"Studio nicht erreichbar: {exc}")
        return 1
    model = args.model or status.get("active_model")
    if not model:
        print("Kein Modell aktiv – bitte zuerst laden.")
        return 1

    if args.dry_run:
        print(f"Autotune-Plan für {model} (key={autotune.cache_key(status)}):")
        for cand in autotune.build_candidates(status, quick=args.quick):
            print(f"  {cand['name']:<14} mode={cand['gpu_memory_mode']:<6} "
                  f"gpu_layers={cand['gpu_layers']:<3} n_cpu_moe={cand['n_cpu_moe']:<3} "
                  f"ctx={cand['context']}")
        print("(Dry-Run: nichts geladen, nichts gemessen)")
        return 0

    entry = autotune.tune(model=model, quick=args.quick, force=args.force)
    best = entry.get("best") or {}
    if best:
        print(f"Best: {best['name']} – {best['decode_tps']} tok/s, "
              f"resident {best['resident_mib']/1024:.1f} GB")
        print(f"  mode={best['gpu_memory_mode']}, n_cpu_moe={best['n_cpu_moe']}, "
              f"ctx={best['context']}, load_mode={best['load_mode']}")
        print(f"  zum Übernehmen: sanebench load --profile <profil> mit diesen Werten")
    else:
        print("Kein Kandidat bestand die RAM-Grenze – siehe results/autotune.json")
    return 0


def _print_findings(findings: list[dict], limit: int = 20) -> None:
    for finding in findings[:limit]:
        print(f"  - {finding.get('severity')}/{finding.get('kind')} "
              f"(Zeile {finding.get('line')}): {finding.get('match')}")
    if len(findings) > limit:
        print(f"  … {len(findings) - limit} weitere")


def cmd_publish(args) -> int:
    from . import bundle

    run_dir = report.find_run(args.run)
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    meta = summary.get("meta") or {}
    meta_mode = meta.get("environment_mode") or "fingerprint"
    original_hash = meta.get("environment_hash")
    # Details nie automatisch: nur ein explizites --share-env details gibt sie frei.
    mode = args.share_env or (meta_mode if meta_mode in ("none", "fingerprint")
                              else "fingerprint")

    raw = environment.load_raw(run_dir)
    shared = environment.load_shared(run_dir)

    if args.preview:
        source = shared if (args.use_shared and shared is not None) else (raw or shared)
        if source is None:
            print("Keine Detail-Fassung vorhanden (environment.raw.json fehlt).")
            return 2
        prepared = environment.prepare_shared(source)
        lines = json.dumps(prepared["data"], ensure_ascii=False,
                           indent=2, sort_keys=True).splitlines()
        print("\n".join(lines[:200]))
        if len(lines) > 200:
            print(f"… {len(lines) - 200} Zeilen gekürzt")
        print(f"Funde: {len(prepared['findings'])}"
              f"{' (kritisch)' if prepared['critical'] else ''}")
        _print_findings(prepared["findings"])
        return 0

    if args.edit_env:
        if raw is None:
            print("Keine Rohfassung vorhanden (environment.raw.json fehlt).")
            return 2
        prepared = environment.prepare_shared(raw)
        path = environment.save_shared(run_dir, prepared["data"])
        print(f"Redigierte Fassung geschrieben: {path}")
        print("Bitte extern bearbeiten, dann mit --use-shared veröffentlichen.")
        _print_findings(prepared["findings"])
        return 0

    payload = None
    prepared = None
    if not args.without_env and mode == "details":
        if args.use_shared:
            if shared is None:
                print("Keine environment.shared.json vorhanden – zuerst --edit-env.")
                return 2
            source = shared
        else:
            if raw is None:
                print("Keine Rohfassung vorhanden (environment.raw.json fehlt).")
                print("Details nur mit --share-env details und vorhandener Rohfassung.")
                return 2
            source = raw
        prepared = environment.prepare_shared(source)
        if prepared["critical"]:
            print("Kritischer Fund in den Umgebungs-Details – keine Veröffentlichung.")
            _print_findings(prepared["findings"])
            print("Optionen: --edit-env (Details bearbeiten) oder "
                  "--without-env (ohne Details veröffentlichen).")
            return 1
        if prepared["findings"] and not args.yes:
            print("Warnungen in den Umgebungs-Details:")
            _print_findings(prepared["findings"])
            print("Mit --yes bestätigen oder --without-env wählen.")
            return 1
        payload = prepared["data"]

    published_mode = "details" if payload is not None else (
        "fingerprint" if mode == "details" else mode)
    out = Path(args.out) if args.out else None
    path = bundle.build_bundle(
        run_dir, out,
        environment_payload=payload,
        environment_mode=published_mode,
        environment_hash=original_hash,
        environment_shared_hash=(environment.fingerprint(payload)
                                 if payload is not None else None),
    )
    ok, problems = bundle.verify_bundle(path)
    size = path.stat().st_size / 1024
    print(f"Modus: {published_mode}")
    print(f"environment_hash: {original_hash or '–'}")
    if payload is not None:
        print(f"environment_shared_hash: {environment.fingerprint(payload)}")
    print(t("publish.bundle", path=path, size=f"{size:.0f}"))
    print(t("publish.check_ok") if ok else t("publish.check_problems", count=len(problems)))
    for p in problems[:10]:
        print(t("publish.problem", problem=p))
    if args.public:
        print(t("publish.public_hint"))
    return 0 if ok else 1



def cmd_verify(args) -> int:
    from . import bundle

    if not Path(args.bundle).exists():
        print(t("verify.missing", bundle=args.bundle))
        return 2
    ok, problems = bundle.verify_bundle(Path(args.bundle))
    if ok:
        print(t("verify.ok", bundle=args.bundle))
        return 0
    print(t("verify.fail", count=len(problems), bundle=args.bundle))
    for p in problems[:20]:
        print(t("verify.problem", problem=p))
    return 1


def cmd_estimate(args) -> int:
    from . import estimate as est

    cats = args.categories
    if args.profile:
        prof = config.RUN_PROFILES.get(args.profile)
        if not prof:
            print(f"Unbekanntes Profil '{args.profile}'")
            return 2
        cats = prof["categories"]
    result = est.estimate(cats, limit=args.limit, repeats=args.repeat)
    print(t("estimate.tests", tests=result['tests'], repeats=args.repeat))
    print(t("estimate.summary", minutes=f"{result['minutes']:.0f}",
            prefill=f"{result['assumed_prefill_tps']:.0f}",
            decode=f"{result['assumed_decode_tps']:.1f}", source=result['source']))
    for cat, data in sorted(result["categories"].items()):
        print(t("estimate.category", category=cat, tests=data['tests'],
                minutes=f"{data['seconds']/60:.1f}"))
    return 0


def cmd_ui(args) -> int:
    from .ui import serve
    serve(port=args.port, host=args.host, open_browser=not args.no_browser)
    return 0


def cmd_agent(args) -> int:
    """Anleitung für fremde Agenten ausgeben (Text, JSON oder Dry-Run-Plan)."""
    from . import agent

    if args.plan:
        print(json.dumps(agent.plan_json(), ensure_ascii=False, indent=2)
              if args.json else agent.plan_text())
        return 0
    if args.json:
        print(json.dumps(agent.guide_json(), ensure_ascii=False, indent=2))
    else:
        print(agent.guide_text())
    return 0


def _agentic_duration(value) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.0f}s"
    except (TypeError, ValueError):
        return "-"


def _agentic_tokens(value) -> str:
    return "-" if value is None else str(value)


def cmd_agentic_new(args) -> int:
    """Neuen Run-Ordner mit run.json anlegen (optional Agent-Datei)."""
    try:
        run = agentic_run.create_run(args.test_id, args.model, mode=args.mode,
                                     root=Path(args.root))
    except ValueError as exc:
        print(f"Fehlermeldung: {exc}")
        return 2
    run_json = json.loads(Path(run["run_json"]).read_text(encoding="utf-8"))

    agent = None
    if args.agent_file:
        try:
            path = agentic_run.write_agent_file(Path(run["dir"]))
        except (ValueError, OSError) as exc:
            print(f"Agent-Datei nicht erstellt: {exc}")
            return 2
        agent = {"id": path.stem, "path": str(path)}

    if args.json:
        payload = {"dir": str(run["dir"]), "name": run["name"],
                   "run": run_json, "agent": agent}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    print(f"Run-Ordner: {run_json['run_dir']}")
    print(f"run.json:   {run_json['run_dir']}/run.json")
    if agent:
        print(f"Agent:      {agent['id']}  ({agent['path']})")
    return 0


def cmd_agentic_finish(args) -> int:
    """run.json eines Runs um Abschlussfelder ergaenzen."""
    try:
        payload = agentic_run.finish_run(args.run_dir, status=args.status,
                                         elapsed_s=args.elapsed, tokens=args.tokens)
    except (ValueError, OSError) as exc:
        print(f"Fehlermeldung: {exc}")
        return 2
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    print(f"Run:      {payload.get('run_dir')}")
    print(f"Status:   {payload.get('status')}")
    print(f"Dauer:    {_agentic_duration(payload.get('elapsed_s'))}")
    print(f"Tokens:   {_agentic_tokens(payload.get('tokens'))}")
    print(f"Artefakte: {len(payload.get('artifacts') or [])}")
    return 0


def cmd_agentic_list(args) -> int:
    """Alle Runs mit run.json tabellarisch zeigen (nur Werte aus run.json)."""
    root = Path(args.root)
    entries = []
    if root.is_dir():
        for path in sorted(root.iterdir(), key=lambda p: p.name):
            run_json = path / "run.json"
            if not run_json.is_file():
                continue
            try:
                entries.append(json.loads(run_json.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    if args.json:
        print(json.dumps(entries, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    rows = [{
        "time": str(e.get("started_local") or "-"),
        "test": str(e.get("test_slug") or e.get("test") or "-"),
        "model": str(e.get("model_slug") or e.get("model") or "-"),
        "status": str(e.get("status") or "-"),
        "elapsed": _agentic_duration(e.get("elapsed_s")),
        "tokens": _agentic_tokens(e.get("tokens")),
    } for e in entries]
    header = {"time": "Zeit", "test": "Test", "model": "Modell",
              "status": "Status", "elapsed": "Dauer", "tokens": "Tokens"}
    widths = {key: max([len(header[key])] + [len(r[key]) for r in rows])
              for key in header}
    print(f"{header['time']:<{widths['time']}}  {header['test']:<{widths['test']}}  "
          f"{header['model']:<{widths['model']}}  {header['status']:<{widths['status']}}  "
          f"{header['elapsed']:>{widths['elapsed']}}  {header['tokens']:>{widths['tokens']}}")
    print(f"{'-' * widths['time']}  {'-' * widths['test']}  {'-' * widths['model']}  "
          f"{'-' * widths['status']}  {'-' * widths['elapsed']}  {'-' * widths['tokens']}")
    for r in rows:
        print(f"{r['time']:<{widths['time']}}  {r['test']:<{widths['test']}}  "
              f"{r['model']:<{widths['model']}}  {r['status']:<{widths['status']}}  "
              f"{r['elapsed']:>{widths['elapsed']}}  {r['tokens']:>{widths['tokens']}}")
    if not rows:
        print("(keine Runs mit run.json)")
    return 0


def cmd_ext_list(args) -> int:
    """Verfügbare Community-Extensions tabellarisch anzeigen."""
    from . import extensions as extmod

    root = Path(args.root)
    try:
        exts, skipped = extmod.load_all(root, allow_untrusted=True)
    except extmod.ExtensionError as exc:
        print(f"Extensions-Fehler: {exc}")
        return 2

    rows = [{"id": e["id"], "version": e["version"],
             "items": len(e["tests"]), "license": e["license"],
             "exec": e["safety"].get("exec", False)} for e in exts]
    id_w = max([len("Extension")] + [len(r["id"]) for r in rows])
    ver_w = max([len("Version")] + [len(r["version"]) for r in rows])
    lic_w = max([len("Lizenz")] + [len(r["license"]) for r in rows])
    print(f"{'Extension':<{id_w}}  {'Version':<{ver_w}}  {'Items':>5}  "
          f"{'Lizenz':<{lic_w}}  exec")
    print(f"{'-' * id_w}  {'-' * ver_w}  {'-' * 5}  {'-' * lic_w}  ----")
    for r in rows:
        print(f"{r['id']:<{id_w}}  {r['version']:<{ver_w}}  {r['items']:>5}  "
              f"{r['license']:<{lic_w}}  {'ja' if r['exec'] else 'nein'}")
    if not rows:
        print("(keine Extensions gefunden)")
    for s in skipped:
        print(f"  übersprungen: {s.get('id')}: {s.get('reason')}")
    return 0 if not skipped else 1


def cmd_ext_validate(args) -> int:
    """Manifest und Items prüfen; Exit 1 bei Fehlern."""
    from . import extensions as extmod

    path = Path(args.path)
    if (path / extmod.MANIFEST_NAME).exists() or path.name == extmod.MANIFEST_NAME:
        targets = [path]
    elif path.is_dir():
        targets = list(extmod._candidates(path))
    else:
        print(f"Pfad nicht gefunden: {path}")
        return 2
    if not targets:
        print(f"Keine Extension unter {path} gefunden")
        return 1

    code = 0
    for target in targets:
        try:
            ext = extmod.load_extension(target)
        except extmod.ExtensionError as exc:
            print(f"FEHLER  {target}: {exc}")
            code = 1
            continue
        for warning in ext["warnings"]:
            print(f"WARNUNG {ext['id']}: {warning}")
        print(f"OK      {ext['id']} {ext['version']} "
              f"({len(ext['tests'])} Items, Lizenz {ext['license']})")
        if ext["safety"].get("exec"):
            print(f"        exec-Items: nur mit --allow-untrusted ausführbar")
    return code


def _resolve_run_id(spec: str) -> str:
    """'latest' über den Zeiger auflösen, sonst unverändert zurückgeben."""
    if spec != "latest":
        return spec
    pointer = config.RESULTS_DIR / "latest.txt"
    if pointer.exists():
        return pointer.read_text(encoding="utf-8").strip()
    return spec


def cmd_ext_rate(args) -> int:
    """Nutzerstimme zu einem Extension-Item speichern (an einen Run gebunden)."""
    from . import store

    run_id = _resolve_run_id(args.run)
    if not store.run_exists(run_id):
        print(f"Fehlermeldung: Run '{run_id}' existiert nicht – erst "
              f"`sanebench run` ausführen.")
        return 2
    try:
        store.add_feedback(run_id, args.ext, args.item, args.user, args.vote)
    except ValueError as exc:
        print(f"Fehlermeldung: {exc}")
        return 2
    print(f"Stimme gespeichert: {args.ext} / {args.item} = {args.vote} "
          f"(Run {run_id}, Nutzer {args.user})")
    return 0


def _status_item_ids(ext_id: str, item_id: str | None) -> list[str]:
    if item_id:
        return [item_id]
    from . import extensions as extmod

    try:
        exts, _ = extmod.resolve(ext_id)
        ids = [t["id"] for e in exts for t in e["tests"]]
        if ids:
            return ids
    except extmod.ExtensionError:
        pass
    # Fallback: bereits gelaufene Items dieser Extension aus dem Index.
    from . import store

    prefix = ext_id.replace("/", ".", 1) + ".%"
    con = store.connect()
    try:
        rows = con.execute(
            "SELECT DISTINCT item_id FROM attempts WHERE item_id LIKE ? ORDER BY item_id",
            (prefix,),
        ).fetchall()
    finally:
        con.close()
    return [r[0] for r in rows]


def cmd_ext_status(args) -> int:
    """Stimmen und objektive Kennzahlen einer Extension als Tabelle zeigen."""
    from . import feedback

    item_ids = _status_item_ids(args.ext, args.item)
    result = feedback.evaluate(args.ext, item_ids)

    def pct(value):
        return "–" if value is None else f"{value * 100:.0f} %"

    rows = [
        ("Stimmen", f"{result['votes_total']} "
         f"(nützlich {result['useful']}, nutzlos {result['useless']}, "
         f"defekt {result['broken']}, unfair {result['unfair']})"),
        ("Nutzer", str(result["users_total"])),
        ("useless_ratio", pct(result["useless_ratio"])),
        ("broken_ratio", pct(result["broken_ratio"])),
        ("difficulty", "–" if result["difficulty"] is None
         else f"{result['difficulty']:.3f}"),
        ("discrimination", "–" if result["discrimination"] is None
         else f"{result['discrimination']:.3f}"),
        ("Items", f"{len(item_ids)} (Versuche {result['attempts']})"),
        ("Status", result["status"]),
    ]
    label_w = max(len(label) for label, _ in rows)
    print(f"Extension: {args.ext}")
    for label, value in rows:
        print(f"{label:<{label_w}}  {value}")
    if result["reasons"]:
        print(f"Begründung: {'; '.join(result['reasons'])}")
    else:
        print("Begründung: keine Auffälligkeit (weder Community noch objektiv).")
    return 0


def cmd_ext_search(args) -> int:
    """Registry-Einträge tabellarisch anzeigen."""
    from . import registry

    try:
        index = registry.load_index(args.index)
    except registry.RegistryError as exc:
        print(f"Registry-Fehler: {exc}")
        return 2
    rows = registry.search(index, args.query or "")
    id_w = max([len("Extension")] + [len(r["id"]) for r in rows])
    ver_w = max([len("Version")] + [len(str(r["version"])) for r in rows])
    lic_w = max([len("Lizenz")] + [len(str(r["license"])) for r in rows])
    print(f"{'Extension':<{id_w}}  {'Version':<{ver_w}}  "
          f"{'Lizenz':<{lic_w}}  exec")
    print(f"{'-' * id_w}  {'-' * ver_w}  {'-' * lic_w}  ----")
    for row in rows:
        exec_ = "ja" if (row.get("safety") or {}).get("exec") else "nein"
        print(f"{row['id']:<{id_w}}  {str(row['version']):<{ver_w}}  "
              f"{str(row['license']):<{lic_w}}  {exec_}")
    if not rows:
        print("(keine Einträge gefunden)")
    return 0


def cmd_ext_install(args) -> int:
    """Extension aus Registry-ID, ZIP-URL oder Ordner installieren."""
    from . import registry

    index = None
    target = args.target
    if not target.lower().startswith(("http://", "https://")) \
            and not Path(target).exists():
        try:
            index = registry.load_index(args.index)
        except registry.RegistryError as exc:
            print(f"Registry-Fehler: {exc}")
            return 2
    result = registry.install(target, Path(args.root), index=index)
    if not result.get("ok"):
        print(f"Installation fehlgeschlagen: {result.get('error')}")
        return 1
    print(f"Installiert: {result['id']} {result['version']}")
    print(f"Pfad: {result['path']}")
    print(f"SHA-256: {result['sha256']}")
    safety = result.get("safety") or {}
    if safety.get("exec"):
        if args.allow_untrusted:
            print("exec-Items: freigegeben (--allow-untrusted); Code vorher prüfen.")
        else:
            print("WARNUNG: Extension enthält exec-Items. Ausführung nur mit "
                  "--allow-untrusted.")
    if safety.get("network"):
        print("WARNUNG: Extension erklärt Netzwerkbedarf.")
    return 0


def cmd_ext_submit(args) -> int:
    """Registry-Eintrag als JSON für einen PR ausgeben."""
    from . import extensions as extmod
    from . import registry

    try:
        entry = registry.submit_entry(Path(args.path), args.description or "")
    except (registry.RegistryError, extmod.ExtensionError) as exc:
        print(f"Einreichen fehlgeschlagen: {exc}")
        return 2
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    return 0


def cmd_ext_verify_index(args) -> int:
    """Alle Registry-Einträge gegen installierte Ordner prüfen."""
    from . import registry

    try:
        index = registry.load_index(args.index)
    except registry.RegistryError as exc:
        print(f"Registry-Fehler: {exc}")
        return 2
    failures = 0
    installed = 0
    for entry in index["extensions"]:
        result = registry.verify_entry(entry, Path(args.root))
        if not result.get("installed"):
            print(f"SKIP    {result['id']} (nicht installiert)")
            continue
        installed += 1
        if result.get("ok"):
            print(f"OK      {result['id']} {result['version']}")
        else:
            failures += 1
            print(f"FEHLER  {result['id']}: {result.get('error')}")
    print(f"{installed} installiert geprüft, {failures} Abweichung(en)")
    return 1 if failures else 0


def cmd_report(args) -> int:
    if args.compare:
        print(report.compare(args.compare))
        return 0
    if args.list:
        for row in report.list_runs():
            score = row["overall"]
            score = "–" if score is None else f"{score*100:.0f} %"
            print(f"{row['run_id']}  {score:>6}  {row['model']}")
        return 0
    md_path, html_path = report.write_reports(args.run)
    print(t("run.report_paths", md=md_path, html=html_path))
    return 0


def cmd_leaderboard(args) -> int:
    from . import leaderboard

    results = Path(args.results)
    if args.json:
        payload = leaderboard.to_json(leaderboard.rank(leaderboard.collect_entries(results)))
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    json_path, html_path = leaderboard.build(results, Path(args.out))
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    print(t("leaderboard.paths", json=json_path, html=html_path))
    print(t("leaderboard.count", count=len(payload.get("entries") or [])))
    return 0


def main(argv=None) -> int:
    # Windows-Konsole auf UTF-8 schalten, sonst scheitern Umlaute/Pfeile in Reports.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--lang", choices=["de", "en"], default=None,
                        help="UI-Sprache (Default: SANEBENCH_LANG, config.yaml oder en)")
    common.add_argument("--base-url", default=None,
                        help="Basis-URL des OpenAI-kompatiblen Backends "
                             "(überschreibt SANEBENCH_BASE_URL/Default für diesen Aufruf)")
    common.add_argument("--share-env", choices=list(environment.SHARE_ENV_MODES),
                        default="fingerprint",
                        help="Umgebungs-Metadaten im Lauf: none, fingerprint oder details "
                             "(Default fingerprint; nur run wertet das Flag aus)")
    p = argparse.ArgumentParser(prog="sanebench", parents=[common],
                                description="KI-Modell-Test-Suite (Unsloth Studio)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("models", help="Aktives Modell und Offload-Status anzeigen")
    sp.set_defaults(func=cmd_models)

    sp = sub.add_parser("backends", help="OpenAI-kompatible Backends prüfen")
    sp.add_argument("--probe", action="append", metavar="SPEC",
                    help="Backend prüfen, z. B. http://127.0.0.1:11434 oder name=URL "
                         "(mehrfach angebbar; ohne Angabe: konfiguriertes Backend)")
    sp.set_defaults(func=cmd_backends)

    sp = sub.add_parser("load", help="Modell mit gespeichertem Profil laden")
    sp.add_argument("--profile", required=True, help="Profilname aus profiles.yaml")
    sp.add_argument("--no-force", action="store_true", help="Nicht neu laden, wenn schon aktiv")
    sp.add_argument("--timeout", type=int, default=1200)
    sp.set_defaults(func=cmd_load)

    sp = sub.add_parser("run", help="Tests ausführen")
    sp.add_argument("--model", default="active", help="Modell-ID (Default: aktives Modell)")
    sp.add_argument("--profile", choices=list(config.RUN_PROFILES), help="Laufprofil (quick/full/smoke)")
    sp.add_argument("--categories", help="Kommagetrennte Kategorien")
    sp.add_argument("--limit", type=int, help="Max. Tests pro Kategorie")
    sp.add_argument("--test", help="Kommagetrennte Test-IDs (Filter innerhalb der Kategorien)")
    sp.add_argument("--repeat", type=int, default=1, help="Versuche je Test für pass^k (Default 1)")
    sp.add_argument("--canary", type=int, default=None,
                    help="Determinismus-Canary: Anzahl Items (überschreibt Profilwert)")
    sp.add_argument("--canary-repeats", type=int, default=2,
                    help="Wiederholungen je Canary-Item (Default 2)")
    sp.add_argument("--max-tokens", type=int, help="max_tokens für alle Tests überschreiben")
    sp.add_argument("--item-lang", choices=["de", "en"], default="de",
                    help="Sprache der Test-Prompts (Default de; unabhängig von --lang)")
    sp.add_argument("--quiet", action="store_true",
                    help="Fortschrittszeile unterdrücken")
    sp.add_argument("--share-env", choices=list(environment.SHARE_ENV_MODES),
                    default=argparse.SUPPRESS,
                    help="Umgebungs-Metadaten: none, fingerprint (Default) oder details")
    sp.add_argument("--system-watt", type=float,
                    help="Verbrauch des restlichen Systems in W (Wandmessgerät; Env: SANEBENCH_SYSTEM_WATT)")
    sp.add_argument("--price-kwh", type=float,
                    help="Strompreis in €/kWh (Env: SANEBENCH_PRICE_KWH)")
    sp.add_argument("--energy", action=argparse.BooleanOptionalAction, default=True,
                    help="Energiemessung über nvidia-smi (Default: an)")
    sp.add_argument("--extensions", metavar="DIR|NAME",
                    help="Community-Extensions laden (Verzeichnis oder Name unter extensions/)")
    sp.add_argument("--allow-untrusted", action="store_true",
                    help="exec-Items aus Extensions ausführen (nur nach Prüfung des Codes)")
    sp.add_argument("--judge", choices=["off", "local", "cloud", "both"], default="off",
                    help="Optionaler Soft-Judge: lokales Modell, Cloud-URL oder beides "
                         "(Default: off; nie im Hauptscore)")
    sp.add_argument("--judge-samples", type=int, default=3,
                    help="Antworten je Item für Median/agreement (Default 3)")
    sp.add_argument("--judge-model", metavar="ID",
                    help="Richter-Modell (Default: getestetes Modell bzw. SANEBENCH_JUDGE_MODEL)")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("suites", help="Testdefinitionen prüfen")
    suitesub = sp.add_subparsers(dest="suites_cmd", required=True)
    sel = suitesub.add_parser("validate", help="Item-Varianten (prompt_en) prüfen")
    sel.add_argument("--categories", help="Kommagetrennte Kategorien")
    sel.set_defaults(func=cmd_suites_validate)

    sp = sub.add_parser("autotune", help="Beste Ladekonfiguration messen (gecacht)")
    sp.add_argument("--model", help="Modell-ID (Default: aktives Modell)")
    sp.add_argument("--quick", action="store_true", help="nur auto und 'alle MoE auf CPU'")
    sp.add_argument("--force", action="store_true", help="Cache ignorieren")
    sp.add_argument("--dry-run", action="store_true", help="nur Kandidaten anzeigen")
    sp.set_defaults(func=cmd_autotune)

    sp = sub.add_parser("replay", help="Gespeicherte Antworten offline neu bewerten")
    sp.add_argument("--run", default="latest")
    sp.set_defaults(func=cmd_replay)

    sp = sub.add_parser("estimate", help="Dauer eines Laufs schätzen")
    sp.add_argument("--profile", choices=list(config.RUN_PROFILES))
    sp.add_argument("--categories")
    sp.add_argument("--limit", type=int)
    sp.add_argument("--repeat", type=int, default=1)
    sp.set_defaults(func=cmd_estimate)

    sp = sub.add_parser("ui", help="Lokale Web-Oberfläche starten")
    sp.add_argument("--port", type=int, default=8420)
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--no-browser", action="store_true")
    sp.set_defaults(func=cmd_ui)

    sp = sub.add_parser("publish", help="Run als prüfbares Bundle packen")
    sp.add_argument("run", help="Run-ID oder 'latest'")
    sp.add_argument("--out", help="Zielpfad der Zip-Datei")
    sp.add_argument("--public", action="store_true", help="öffentliche Sichtung markieren")
    sp.add_argument("--share-env", choices=list(environment.SHARE_ENV_MODES),
                    help="Umgebungs-Details: details nur explizit (Default: meta.environment_mode)")
    sp.add_argument("--preview", action="store_true",
                    help="redigierte Detail-Fassung und Funde zeigen")
    sp.add_argument("--edit-env", action="store_true",
                    help="redigierte Fassung als environment.shared.json schreiben")
    sp.add_argument("--use-shared", action="store_true",
                    help="vorhandene environment.shared.json verwenden und erneut prüfen")
    sp.add_argument("--without-env", action="store_true",
                    help="Bundle ohne Details (Fingerprint bleibt)")
    sp.add_argument("--yes", action="store_true",
                    help="Warnungen (nicht kritische Funde) bestätigen")
    sp.set_defaults(func=cmd_publish)

    sp = sub.add_parser("verify", help="Bundle-Hashes prüfen")
    sp.add_argument("bundle", help="Pfad zur Zip-Datei")
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("agent", help="Anleitung für fremde Agenten ausgeben")
    sp.add_argument("--json", action="store_true", help="maschinenlesbare Anleitung")
    sp.add_argument("--plan", action="store_true", help="nur Plan (Dry-Run), keine Aktionen")
    sp.set_defaults(func=cmd_agent)

    sp = sub.add_parser("agentic", help="Agentic-Run-Ordner verwalten")
    agsub = sp.add_subparsers(dest="agentic_cmd", required=True)

    sel = agsub.add_parser("new", help="Run-Ordner und run.json anlegen")
    sel.add_argument("--test", dest="test_id", required=True,
                     help="Test-/Item-ID, z. B. voxel-pagoda-agentic")
    sel.add_argument("--model", required=True, help="Modell-ID, z. B. unsloth/Qwen4-35B-A3B-GGUF")
    sel.add_argument("--mode", choices=list(agentic_run.MODES), default="delegated")
    sel.add_argument("--root", default="agentic_runs", help="Wurzelverzeichnis (Default: agentic_runs)")
    sel.add_argument("--agent-file", action="store_true",
                     help="Agent-Datei mit exakter Isolation fuer diesen Run schreiben")
    sel.add_argument("--json", action="store_true", help="maschinenlesbar")
    sel.set_defaults(func=cmd_agentic_new)

    sel = agsub.add_parser("finish", help="run.json um Abschlussfelder ergaenzen")
    sel.add_argument("run_dir", help="Run-Ordner (agentic_runs/<name>)")
    sel.add_argument("--status", choices=["ok", "failed", "timeout"], default="ok")
    sel.add_argument("--elapsed", type=float, help="Dauer in Sekunden")
    sel.add_argument("--tokens", type=int, help="Tokenzahl aus dem Lauf")
    sel.add_argument("--json", action="store_true", help="maschinenlesbar")
    sel.set_defaults(func=cmd_agentic_finish)

    sel = agsub.add_parser("list", help="Runs aus run.json tabellarisch zeigen")
    sel.add_argument("--root", default="agentic_runs", help="Wurzelverzeichnis (Default: agentic_runs)")
    sel.add_argument("--json", action="store_true", help="maschinenlesbar")
    sel.set_defaults(func=cmd_agentic_list)

    sp = sub.add_parser("report", help="Report/Dashboard neu bauen")
    sp.add_argument("--run", default="latest")
    sp.add_argument("--list", action="store_true", help="Alle Runs auflisten")
    sp.add_argument("--compare", nargs="+", help="Runs vergleichen (IDs oder 'latest')")
    sp.set_defaults(func=cmd_report)

    sp = sub.add_parser("leaderboard", help="Statisches Leaderboard (JSON + HTML) bauen")
    sp.add_argument("--results", default=str(config.RESULTS_DIR),
                    help="Verzeichnis mit results/<run>/summary.json")
    sp.add_argument("--out", default="site", help="Zielverzeichnis (Default: site/)")
    sp.add_argument("--json", action="store_true", help="nur JSON auf stdout")
    sp.set_defaults(func=cmd_leaderboard)

    sp = sub.add_parser("parity", help="Zwei Runs vergleichen (Backend-Parität)")
    sp.add_argument("--runs", nargs="+", metavar="RUN",
                    help="Run-IDs (oder 'latest'); genau zwei werden verglichen")
    sp.add_argument("--json", action="store_true", help="Vergleich als JSON")
    sp.set_defaults(func=cmd_parity)

    sp = sub.add_parser("ext", help="Community-Extensions verwalten")
    extsub = sp.add_subparsers(dest="ext_cmd", required=True)

    sel = extsub.add_parser("list", help="Extensions tabellarisch anzeigen")
    sel.add_argument("--root", default=str(config.EXTENSIONS_DIR),
                     help="Wurzelverzeichnis (Default: extensions/)")
    sel.set_defaults(func=cmd_ext_list)

    sel = extsub.add_parser("validate", help="Manifest und Items prüfen")
    sel.add_argument("path", help="Extension-Verzeichnis oder Wurzelverzeichnis")
    sel.set_defaults(func=cmd_ext_validate)

    sel = extsub.add_parser("rate", help="Extension-Item bewerten")
    sel.add_argument("ext", help="Extension-ID, z. B. autor/name")
    sel.add_argument("item", help="Item-ID, z. B. autor.name.item")
    sel.add_argument("--vote", required=True,
                     choices=["useful", "useless", "broken", "unfair"])
    sel.add_argument("--user", default="default", help="Nutzername (Default: default)")
    sel.add_argument("--run", default="latest", help="Run-ID oder 'latest'")
    sel.set_defaults(func=cmd_ext_rate)

    sel = extsub.add_parser("status", help="Stimmen und Kennzahlen einer Extension")
    sel.add_argument("ext", help="Extension-ID, z. B. autor/name")
    sel.add_argument("item", nargs="?", help="optional: einzelne Item-ID")
    sel.set_defaults(func=cmd_ext_status)

    sel = extsub.add_parser("search", help="Registry durchsuchen")
    sel.add_argument("query", nargs="?", default="", help="Filter für id/description")
    sel.add_argument("--index", default="registry/index.json",
                     help="Registry-Index (Pfad oder URL; Default: registry/index.json)")
    sel.set_defaults(func=cmd_ext_search)

    sel = extsub.add_parser("install", help="Extension installieren")
    sel.add_argument("target", help="Registry-ID, HTTP(S)-ZIP-URL oder lokaler Ordner")
    sel.add_argument("--index", default="registry/index.json",
                     help="Registry-Index (Pfad oder URL; Default: registry/index.json)")
    sel.add_argument("--root", default=str(config.EXTENSIONS_DIR),
                     help="Zielverzeichnis (Default: extensions/)")
    sel.add_argument("--allow-untrusted", action="store_true",
                     help="exec-Hinweis bestätigen (Installation selbst ist immer erlaubt)")
    sel.set_defaults(func=cmd_ext_install)

    sel = extsub.add_parser("submit", help="Registry-Eintrag für einen PR ausgeben")
    sel.add_argument("path", help="Extension-Verzeichnis")
    sel.add_argument("--description", default="", help="Beschreibung für den Eintrag")
    sel.set_defaults(func=cmd_ext_submit)

    sel = extsub.add_parser("verify-index", help="Registry gegen installierte Ordner prüfen")
    sel.add_argument("--index", default="registry/index.json",
                     help="Registry-Index (Pfad oder URL; Default: registry/index.json)")
    sel.add_argument("--root", default=str(config.EXTENSIONS_DIR),
                     help="Installationsverzeichnis (Default: extensions/)")
    sel.set_defaults(func=cmd_ext_verify_index)

    args = p.parse_args(argv)
    i18n.set_language(args.lang)
    if args.base_url:
        config.STUDIO_URL = args.base_url.rstrip("/")
    if getattr(args, "categories", None) and isinstance(args.categories, str):
        args.categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    if getattr(args, "test", None) and isinstance(args.test, str):
        args.test = [t.strip() for t in args.test.split(",") if t.strip()]
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
