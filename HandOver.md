# HandOver – SANEBench

Stand: **2026-12-05** · Autor: OpenCode (Agent) · Auftraggeber: JAC

## 1. Zweck

Test-Suite für lokale KI-Modelle, die über die **Unsloth-Studio-API** (Port 8888) laufen.
Ziel ist eine **reproduzierbare, deterministische Bewertung** statt Bauchgefühl: Ausgabeformat,
Tool-Calling, Code-Qualität (Schwerpunkt PureBasic), Long-Context, Deutsch, Faktenwissen/
Halluzination und Performance.

Erster Nutznießer ist das Modell **`unsloth/Qwen4-35B-A3B-GGUF` (UD-Q4_K_M)**, das auf diesem
Rechner optimiert läuft. Die Suite ist aber modellagnostisch.

**Zielbild (beschlossen 2026-12-05):** öffentliche Benchmark-Plattform – jeder läuft die Suite lokal,
Ergebnisse sind filter-/sortierbar und ohne Redaktion vergleichbar (GitHub Pages + Reproduktion statt
Moderation). Details und Umsetzungsreihenfolge: [`docs/plan/roadmap.md`](docs/plan/roadmap.md),
Hintergründe in [`docs/kb/10-benchmark-plattform.md`](docs/kb/10-benchmark-plattform.md).

## 2. Aktueller Stand

Stand 2026-12-05: **173 Unit-Tests grün**, CLI-Smoke über alle Befehle, UI-API getestet.

| Paket | Status |
|---|---|
| 1 Fundament (Store, Hashes, pass^k, CI, replay) | fertig |
| 2 Executor (compile/run/stdout, Artefakte, Loop, guided) | fertig |
| 3 Autotune + Dauerprognose | fertig |
| 4 Visuell 2D (`image_spec`, Pillow, spec.json) | fertig; 3D-Silhouette (4b) umgesetzt, headless `skipped` |
| 5 GUI Stufe 1 (Läufe, Filter, Drilldown) | fertig |
| 6 Publish/Verify (Bundles, Checksums) | fertig (Leaderboard statisch) |
| 8 GUI Stufe 2 (Setup, Autotune, Publish, API) | fertig |
| 9 Agenten-Modus (AGENTS.md, Skill, agent, Review-Schema) | fertig; Agentic-Item (Orchestrator/Worker) umgesetzt |
| 10 Soft-Judge (Rubric, Stichprobe, soft_score) | fertig |
| 11 Extensions (Manifest, Loader, Registry, Install/Submit) | fertig (Registry statisch, Install/Submit) |
| 12 Extension-Feedback (Votes, 2-von-2) | fertig |
| 13 Energie/Kosten (GPU+System, Wh, EUR) | fertig |
| 14 Determinismus-Canary | fertig |
| 15 Backend-Adapter (OpenAI-kompatibel, probe, parity) | fertig (Adapter, Probe, Run-Vergleich) |
| 16 Lokalisierung (locales, --lang) | fertig (UI + Item-Varianten + Fortschritt + GUI-Umschalter) |
| 7 Bild-Track (Diffusion) | umgesetzt; echter Lauf offen (kein Diffusionsmodell installiert) |
| 4b 3D-Silhouettentest | umgesetzt; echter Lauf offen (headless, braucht Grafikkontext) |
| 4c 2D/3D-Programmieritems (Voxel-Pagode PB+HTML) | umgesetzt; headless prüfbar (`image_spec` mit `coverage`/`regions`, `html_page`, `html_js_syntax`, `voxel_structure`) |
| 17 Lauf-Metriken (Dauer, Tokens) | fertig (`meta.elapsed_s`, `aggregate.usage`, Spalten in `runs`, Report/Leaderboard) |

### Verifikation (letzter Durchgang)

- `unittest discover`: 173 Tests OK
- `models`, `estimate`, `agent --json`, `backends --probe`, `ext list` laufen
- gefunden und behoben: `backends.probe` wertete HTTP 401 als „nicht erreichbar" (Commit `f0f0700`)

## 3. Schnellstart

```powershell
cd C:\OpenCode\SANEBench

# Backend + Modell
C:\Users\<user>\Scripts\start-qwen4.cmd

# Status
.\.venv\Scripts\python.exe -m sanebench models

# Tests
.\.venv\Scripts\python.exe -m sanebench run --profile quick
.\.venv\Scripts\python.exe -m sanebench run --profile full

# Agentic-Run: Ordner + run.json + Agent-Datei mit Isolation nur fuer diesen Run
.\.venv\Scripts\python.exe -m sanebench agentic new --test voxel-pagoda-agentic --model "unsloth/Qwen4-35B-A3B-GGUF" --agent-file

# Ergebnisse
.\.venv\Scripts\python.exe -m sanebench report --list
Start-Process (Get-ChildItem results\*\dashboard.html | Sort-Object LastWriteTime | Select-Object -Last 1)
```

## 4. Projektstruktur

```
sanebench/        Code (studio.py, checks.py, runner.py, report.py, cli.py, config.py)
suites/              7 YAML-Testdateien
profiles.yaml        Ladeprofile für Offload/Kontext
docs/kb/             Wissensdatenbank (01–09, hier anfangen!)
docs/studio-api.md   API-Kurzreferenz
docs/methodology.md  Messmethodik
tests/               Unit-Tests der Check-Engine
results/             Messläufe (gitignored, außer .gitkeep)
```

## 5. Umgebung (Kurzfassung)

- RTX 3060 12 GB, 31 GB RAM, Windows 11, kein Adminrecht.
- Studio-Backend: `http://127.0.0.1:8888`, Auth per `~/.unsloth/studio/auth/.desktop_secret`,
  Token läuft nach ~75 min ab (Client erneuert).
- Modell-Cache: `C:\Strata\Models\hub\...`
- Python 3.12 im Projekt-Venv; `python` auf PATH ist 3.11 → immer `.venv\Scripts\python.exe`.

## 6. Wichtigste Erkenntnisse

1. **`n_cpu_moe=41` schlägt Auto-Offload deutlich** (10,5 vs. 6,7 tok/s) und hält
   MTP-Speculative + Vision-Encoder auf der GPU.
2. **Studio persistiert Offload-Einstellungen nicht** – daher Profile im Repo und Startskripte.
3. **Xet-Downloads können bei 0 Bytes hängen** – HTTP erzwingen.
4. **Reasoning frisst kleine Token-Budgets** – für Format-Tests `reasoning_effort: none`.
5. **llama-server braucht OpenAI-Tool-Format** – der Client normalisiert flache YAML-Tools.

Details: `docs/kb/02-unsloth-studio-api.md`, `docs/kb/07-entscheidungen.md`.

## 7. Nächste Schritte (priorisiert)

Vollständig in [`docs/plan/roadmap.md`](docs/plan/roadmap.md). Kurzfassung:

1. **Fundament** – `store.py` (events.jsonl + SQLite), Manifest/Hashes, `run_id`-Fingerprint,
   `pass^k`, Wilson-CI, Gewichte wirksam.
2. **Executor** – `compile → run → assert`, Artefakte, `pbcompiler`, Replay-Fixtures für CI.
3. **Autotune + Estimator** – Kandidatengitter, Kontext-Kurve, Dauerprognose.
4. **T2/T3-Items** – Fehlerinjektion, 64k/128k, Widerspruchstests, Item-Familien.
5. **GUI Stufe 1**, dann **Publish/Leaderboard**, **Bild-Track**, **GUI Stufe 2**.
6. **Agenten-Modus** (Pakete 9/10): `AGENTS.md`, Skill, `agent`-Befehl, `--json`, Review-Schema,
   `--judge off|local|cloud|both`.
7. **Community-Extensions** (Pakete 11/12): `ext install/search/rate/submit`, Temp-Jail,
   „useless"-Feedback mit 2-von-2-Regel (Community-Signal **und** objektive Item-Qualität).
8. **Betrieb & Reichweite** (Pakete 13–16): Energie/Kosten (Wh/1k, €/1M), Determinismus-Canary,
   Backend-Parität, englische Lokalisierung.

Grundregel dabei: **Zahlen nur aus dem Core** – der Agent darf deuten, nicht bewerten.

Sofortmaßnahmen unabhängig davon:
- **PureBasic 6.41 installieren** (oder `%PBCOMPILER%` setzen) → Compile-Checks werden aktiv.
- Weitere Modelle/Quants durch die Suite schicken (`Qwen3.6-35B-A3B`, `Inkling-2-Mini`).

## 8. Fallstricke beim Übernehmen

- Nie `python` aus dem PATH verwenden (3.11 ≠ 3.12).
- PowerShell-Skripte nur mit `-ExecutionPolicy Bypass` starten.
- `not_contains` ist case-insensitive – siehe `docs/kb/05-checks-referenz.md`.
- `/v1/models` behauptet `loaded: true` für alles; `active_model` aus `/api/inference/status` nutzen.
- Nach Studio-Updates: `/openapi.json` gegen `docs/kb/02-unsloth-studio-api.md` prüfen.

## 9. Kontakt / Verantwortung

- Auftraggeber und Betrieb: **JAC** (Windows-Client `JACsWin11`).
- Git-Remote (geplant): Forgejo `https://jacs-nas.synology.me:8443`, Owner `OpenCode`, public.
- Übergabe an einen neuen Agenten: zuerst `docs/kb/README.md`, dann diese Datei, dann
  `docs/kb/08-runbook.md`.

## 10. Änderungsverlauf

| Datum | Änderung |
|---|---|
| 2026-12-05 | Projekt angelegt: Client, 7 Kategorien, Runner, Reports, Dashboard, Unit-Tests |
| 2026-12-05 | Fixes nach Lauf 1: Tool-Format-Normalisierung, Reasoning-Akkumulation, `reasoning_effort`-Werte |
| 2026-12-05 | Wissensdatenbank (01–09) und dieses Handover erstellt |
| 2026-12-05 | Volllauf 38/38 dokumentiert, Sättigung als Befund |
| 2026-12-05 | Plattform-Plan beschlossen: Trust/Reproduktion, Executor, Autotune, GUI, Leaderboard (`docs/plan/roadmap.md`, KB 10–11) |
| 2026-12-05 | Benutzerhandbuch (Markdown + PDF) und `tools/build_docs.py` |
| 2026-12-05 | Agenten-Modus + Soft-Judge (KB 12, Pakete 9/10) und Community-Extensions + „useless"-Feedback (KB 13, Pakete 11/12) |
| 2026-12-05 | Umbenennung in **SANEBench** (Paket `sanebench`, CLI `sanebench`), Pakete 13–16 (Energie, Canary, Parität, i18n) |
| 2026-12-05 | Agentic-Run-Ordner: `agentic new/finish/list`, `run.json` (Zeit_Test_Modell, UTC, Artefakte) und Agent-Datei mit exakter Isolation pro Run |
| 2026-12-05 | Harte Agentic-Budgets (`deadline_s`, `max_calls`, `max_total_tokens`, `max_context_tokens`, `stalled_after`): Stopp vor der Integration wird `skipped` (`agentic:<reason>`) statt Score 0; Stopp sichtbar in Report/Dashboard (KB 12 §6.1) |
| 2026-12-05 | Agentic-Budgets umgestellt: Tokenlimit als Hauptschutz, Deadline auto aus `estimate` (`deadline_source`), `max_calls`/Compile-Runden optional |
| 2026-12-05 | Umgebungs-Fingerprint (`sanebench/environment.py`): AGENTS/Agents/Skills/Plugins/MCP als IDs + SHA-256, `--share-env none\|fingerprint\|details`, Secrets werden nie übernommen; `details` schreibt `environment.raw.json` nur lokal (nicht im Bundle) |
| 2026-12-05 | Detail-Veroeffentlichung: `publish --preview/--edit-env/--use-shared/--without-env`, Redaktion + Re-Scan, kritischer Fund blockiert nur die Details (Run bleibt ohne Details veroeffentlichbar), zwei Hashes (`environment_hash`/`environment_shared_hash`), UI-Editor und Leaderboard-Badge |
