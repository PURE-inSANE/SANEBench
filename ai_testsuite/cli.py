"""Kommandozeile der AI-TestSuite."""
from __future__ import annotations

import argparse
import json
import sys

from . import config, report, runner
from .studio import Studio, StudioError


def cmd_models(args) -> int:
    studio = Studio()
    try:
        status = studio.status()
        models = studio.loaded_models()
    except StudioError as exc:
        print(f"Studio nicht erreichbar: {exc}")
        return 1
    inf = status or {}
    print(f"Aktiv: {status.get('active_model') or '-'}")
    print(f"Offload: mode={inf.get('gpu_memory_mode')} n_cpu_moe={inf.get('n_cpu_moe')} "
          f"ctx={inf.get('context_length')} resident={round((inf.get('resident_mib') or 0)/1024, 1)} GB")
    print("Geladen:")
    for m in models:
        print(f"  - {m.get('id')}  quant={m.get('quant')}  ctx={m.get('context_length')}")
    if not models:
        print("  (keine)")
    return 0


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


def cmd_run(args) -> int:
    cats = args.categories
    limit = args.limit
    if args.profile:
        prof = config.RUN_PROFILES.get(args.profile)
        if not prof:
            print(f"Unbekanntes Laufprofil '{args.profile}'. Verfügbar: {', '.join(config.RUN_PROFILES)}")
            return 2
        cats = prof["categories"]
        limit = limit or prof["limit_per_suite"]

    run_obj = runner.run(
        model=args.model or "active",
        categories=cats,
        limit=limit,
        max_tokens_override=args.max_tokens,
        test_ids=args.test,
    )
    out = runner.save(run_obj)
    md_path, html_path = report.write_reports(run_obj.run_id)
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    print()
    print(f"Gesamtwertung: {summary['aggregate']['overall']}")
    print(f"Report:    {md_path}")
    print(f"Dashboard: {html_path}")
    return 0 if not summary["aggregate"]["errors"] else 3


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
    print(f"Report:    {md_path}")
    print(f"Dashboard: {html_path}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ai_testsuite", description="KI-Modell-Test-Suite (Unsloth Studio)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("models", help="Aktives Modell und Offload-Status anzeigen")
    sp.set_defaults(func=cmd_models)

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
    sp.add_argument("--max-tokens", type=int, help="max_tokens für alle Tests überschreiben")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("report", help="Report/Dashboard neu bauen")
    sp.add_argument("--run", default="latest")
    sp.add_argument("--list", action="store_true", help="Alle Runs auflisten")
    sp.add_argument("--compare", nargs="+", help="Runs vergleichen (IDs oder 'latest')")
    sp.set_defaults(func=cmd_report)

    args = p.parse_args(argv)
    if getattr(args, "categories", None) and isinstance(args.categories, str):
        args.categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    if getattr(args, "test", None) and isinstance(args.test, str):
        args.test = [t.strip() for t in args.test.split(",") if t.strip()]
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
