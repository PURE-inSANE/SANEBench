# 04 – Architektur der Test-Suite

Stand 2026-12-05

## Datenfluss

```
suites/*.yaml ──► config.load_suite ──► runner.collect_tests ──► runner.run_test
                                                                    │
                                    studio.Studio.chat (stream, tools, params)
                                                                    │
                                                   checks.run_checks (deterministisch)
                                                                    │
                                    runner.save ──► results/<run>/raw/<kat>/<test>.json
                                                                └──► summary.json
                                                                    │
                                    report.write_reports ──► report.md + dashboard.html
```

## Module

| Modul | Verantwortung | Öffentliche API |
|---|---|---|
| `config.py` | Pfade, Kategorien→Datei, Laufprofile | `load_suite`, `load_profiles`, `all_categories` |
| `studio.py` | HTTP-Client, Auth/Token-Refresh, SSE-Streaming, TTFT, Tool-Call-Akkumulation, Ladeprofile | `Studio.chat`, `.load`, `.status`, `.loaded_models`, `.hardware` |
| `checks.py` | 19 Check-Typen, Mini-JSON-Schema-Validator, PureBasic-Compile | `run_checks(specs, result, test)` |
| `runner.py` | Testauswahl, Prompt-Generatoren (Needle), Ausführung, Aggregation, Persistenz | `run`, `save`, `collect_tests`, `build_needle` |
| `report.py` | Markdown-Report, HTML-Dashboard (inline, ohne CDN), Run-Vergleich | `write_reports`, `compare`, `list_runs` |
| `cli.py` | `models`, `load`, `run`, `report` | `main(argv)` |

## Ergebnisformat

`results/<run-id>/summary.json`

```jsonc
{
  "run_id": "20261205-022405_Qwen4-35B-A3B-GGUF",
  "model": "unsloth/Qwen4-35B-A3B-GGUF",
  "meta": { "studio_url": "...", "inference": { "gpu_memory_mode": "manual", "n_cpu_moe": 41, ... },
            "hardware": { ... } },
  "aggregate": { "overall": 0.94, "tests": 6, "errors": 0,
                 "categories": { "instruction-format": { "score": 0.94, "tests": 6, "skipped_checks": 0 } } },
  "results": [ { "id": "json-schema-strict", "category": "instruction-format", "score": 1.0,
                 "checks": [ { "check": "json_schema", "passed": true, "skipped": false, "detail": "" } ],
                 "usage": {...}, "latency_s": 2.1, "ttft_s": 0.4, "tok_per_s": 43.2 } ]
}
```

Rohdaten pro Test (`raw/…json`) enthalten zusätzlich Prompt, komplette Antwort, Reasoning
und Tool-Calls – damit lässt sich jede Bewertung nachträglich prüfen, ohne neu zu inferieren.

## Erweiterungspunkte

- **Neue Kategorie:** YAML in `suites/` anlegen, Eintrag in `config.SUITE_FILES`. Fertig.
- **Neuer Check:** Zweig in `checks.run_check` ergänzen (`if name == "…"`), Rückgabe
  `{check, passed, skipped, detail}`. Bei fehlender Umgebung `skipped` setzen.
- **Neuer Prompt-Generator:** `runner.build_prompt` um `generate.type` erweitern
  (vorhanden: `needle`).
- **Richtermodell:** bewusst nicht eingebaut (siehe `07-entscheidungen.md`).

## Testbarkeit

Die Check-Engine ist ohne Netz und Modell testbar (`tests/test_checks.py`, 11 Fälle).
Der Runner selbst braucht ein laufendes Studio – dafür gibt es `--profile smoke` (1 Test).
