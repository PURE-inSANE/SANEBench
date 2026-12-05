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
| `checks.py` | Check-Engine (Text, JSON, Exec, Bild, HTML/Struktur), Mini-JSON-Schema-Validator, PureBasic-Compile | `run_checks(specs, result, test)` |
| `runner.py` | Testauswahl, Prompt-Generatoren (Needle), Ausführung, Aggregation, Persistenz | `run`, `save`, `collect_tests`, `build_needle` |
| `report.py` | Markdown-Report, HTML-Dashboard (inline, ohne CDN), Run-Vergleich | `write_reports`, `compare`, `list_runs` |
| `hashes.py` | Suite-, Config- und Hardware-Fingerprints | `suite_hashes`, `config_fingerprint`, `hardware_fingerprint` |
| `store.py` | Event-Log (`events.jsonl`), Manifest, SQLite-Index | `RunStore`, `connect`, `record_items`, `recent_runs` |
| `stats.py` | Wilson-Intervall, pass@1/pass^k, gewichtete Mittel | `wilson_interval`, `pass_flags`, `weighted_mean` |
| `bundle.py` | Ergebnis-Bundle packen und Hashes prüfen | `build_bundle`, `verify_bundle` |
| `autotune.py` | Kandidaten, Messung, Cache | `tune`, `build_candidates` |
| `cli.py` | `models`, `load`, `run`, `replay`, `autotune`, `estimate`, `publish`, `verify`, `ui`, `agent`, `backends`, `parity`, `ext`, `report` | `main(argv)` |
| `visual.py` | Bildprüfung gegen `spec.json` (Pillow) | `check_spec` |
| `agent.py` | Agenten-Anleitung als Text/JSON | `guide`, `as_json` |
| `backends.py` | Backend-URLs prüfen (OpenAI-kompatibel) | `parse_backend`, `probe` |
| `bundle.py` | Ergebnis-Bundles und Hashes | `build_bundle`, `verify_bundle` |
| `energy.py` | Leistungsmessung (GPU/System) | `PowerSampler`, `summarize` |
| `estimate.py` | Dauerprognose | `estimate` |
| `extensions.py` | Community-Extensions laden/validieren | `load_extension`, `load_all` |
| `feedback.py` | Extension-Votes, 2-von-2-Regel | `vote_summary`, `evaluate` |
| `i18n.py` | Sprachkataloge mit Fallback | `t`, `set_language` |
| `judge.py` | Soft-Judge (Rubric, Stichprobe) | `judge_local`, `select_items` |
| `ui.py` | Lokale Web-UI (Setup, Autotune, Publish) | `serve` |
| `ui.py` | Lokale Web-UI: Läufe, Setup, Autotune, Publish; JSON-API, nur Standardbibliothek | `serve`, `Handler` |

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

## Lauf-Verzeichnis (Paket 1, umgesetzt)

```
runs/<run_id>/
  manifest.json     # suite_hash, item_hashes, config_fp, hardware_fp, repeats, inference
  events.jsonl      # run_start, attempt, run_end (append-only)
  summary.json      # Aggregate inkl. pass@1, pass^k, Wilson-CI
  report.md
  dashboard.html
  raw/<kat>/<id>.json
results/index.db    # SQLite: runs, attempts, checks, items
```

`run_id = <zeit>_<modell>_<config_fp[:8]>` – gleiche Zahlen nur bei gleicher Config vergleichen.

`pass@1` = Mittel der Versuchsscores (Qualität), `pass^k` = 1.0 nur wenn **alle** k Versuche
voll bestanden (Zuverlässigkeit). Das 95 %-CI ist ein Wilson-Intervall über die Items.

`replay` bewertet gespeicherte Antworten mit der aktuellen Check-Engine neu – ohne Modell, damit
Check-Änderungen nachvollziehbar bleiben.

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

## Web-UI (`sanebench ui`, Paket 8)

Reine Standardbibliothek (`http.server`, kein FastAPI/Flask). Standardbindung ist `127.0.0.1`.
Aus der URL werden nur Run-IDs übernommen und gegen `^[A-Za-z0-9._-]+$` geprüft; alles andere
liefert einen JSON-Fehler. Es gibt keine Shell-Aufrufe.

Seiten: `/` (Läufe mit Filter), `/run/<id>` (Drilldown), `/setup` (Hardware, aktives Modell +
Offload, Werkzeuge, Pfade), `/autotune` (Kandidaten aus `results/autotune.json`, Sieger markiert)
und `/publish` (Bundle-Export je Lauf).

| Endpunkt | Zweck |
|---|---|
| `GET /api/runs` | Läufe aus dem SQLite-Index |
| `GET /api/setup` | Setup-Daten; `studio.ok=false`, wenn Studio nicht erreichbar ist |
| `GET /api/autotune` | Cache-Einträge + Thread-Status |
| `GET /api/autotune/status` | `{running, started, log}` |
| `POST /api/autotune/run` | startet `autotune.tune(quick=True, force=True)` im Thread |
| `POST /api/publish/<run_id>` | `bundle.build_bundle` + `verify_bundle`, Pfad und Prüfergebnis |

Fehler kommen immer als `{"error": "..."}` mit Status 4xx/5xx, nie als Traceback. Der laufende
Autotune teilt einen globalen, per `threading.Lock` geschützten Zustand. `tests/test_ui.py`
startet den Server auf Port 0 und prüft Seiten, API, Studio-Ausfall und Pfad-Validierung.
