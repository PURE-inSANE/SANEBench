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

| Bereich | Status |
|---|---|
| Studio-Client (Auth, Token-Refresh, Streaming, Tools) | fertig, im Einsatz |
| 7 Kategorien, 38 Tests als YAML | fertig |
| Check-Engine (19 Typen, JSON-Schema-Teilmenge) | fertig, 11 Unit-Tests grün |
| Runner + Persistenz (`results/<run>/raw`, `summary.json`) | fertig |
| Markdown-Report + HTML-Dashboard | fertig |
| Ladeprofile + Startskript + Autostart | fertig |
| PureBasic-Compile-Checks | **inaktiv** (kein `pbcompiler` installiert) |
| PB-MCP-A/B-Vergleich | konzipiert, nicht implementiert |
| Store/SQLite, `pass^k`, Wilson-CI, Manifest, `replay` | **fertig** (Paket 1) |
| Executor (compile/run/assert, Loop, guided/unguided) | **fertig** (Paket 2, visuelle Tests offen) |
| Autotune (Kandidaten, Cache, Dry-Run) | **fertig** (Paket 3; Dauerprognose folgt) |
| GUI Stufe 1 (Run + Ergebnisse) | geplant (Paket 5) |
| Agenten-Modus (`AGENTS.md`, Skill, `agent`) | geplant (Paket 9, siehe `docs/kb/12-agenten-modus.md`) |
| Soft-Judge (`--judge local/cloud`) | geplant (Paket 10) |
| Community-Extensions (`ext`-Befehle) | geplant (Paket 11, siehe `docs/kb/13-community-extensions.md`) |
| Extension-Feedback („useless test") | geplant (Paket 12) |
| Energie/Kosten (Wh, €/1M Tokens) | geplant (Paket 13, siehe `docs/kb/14-betriebsmessungen.md`) |
| Determinismus-Canary | geplant (Paket 14) |
| Backend-/Harness-Parität | geplant (Paket 15) |
| Lokalisierung (EN) | geplant (Paket 16, siehe `docs/kb/15-lokalisierung.md`) |
| Publish + Leaderboard | geplant (Paket 6, siehe `docs/kb/10-benchmark-plattform.md`) |
| Bild-Track (Diffusion) | geplant (Paket 7) |

### Letzter Volllauf: `20261205-024931` – **38/38, Score 1,0**

| Kategorie | Tests | Score | übersprungene Checks |
|---|---:|---:|---:|
| instruction-format | 6 | 1,0 | 0 |
| tool-calling | 6 | 1,0 | 0 |
| coding | 6 | 1,0 | **4** (kein pbcompiler) |
| long-context | 5 | 1,0 | 0 |
| german | 5 | 1,0 | 0 |
| knowledge | 6 | 1,0 | 0 |
| performance | 4 | 1,0 | 0 |

> **Wichtig: 1,0 heißt nicht „perfektes Modell", sondern „Suite ist für dieses Modell zu leicht".**
> Die Stufe 1 ist damit erschöpft. Nächste Stufe muss härter prüfen (siehe
> `docs/kb/09-offene-punkte.md`, Abschnitt „Suite-Sättigung").

### Performance des Modells (gleicher Lauf)

| Test | Prompt-Tokens | Completion | TTFT | tok/s |
|---|---:|---:|---:|---:|
| perf-short | 58 | 64 | 0,84 s | 45,8 |
| perf-medium-prefill | 2 035 | 10 | 0,58 s (Cache-Treffer) | 45,1 |
| perf-long-prefill | 7 764 | 10 | 20,6 s → **~377 tok/s Prefill** | 42,2 |
| perf-generation-200 | 80 | 274 | 0,99 s | 35,9 |

### Entwicklung über die Läufe

| Lauf | Umfang | Score | Anlass |
|---|---|---:|---|
| 1 | 29 Tests | 0,569 | Tool-Format-Fehler, Reasoning-Budget |
| 2 | 38 Tests | 0,757 | Format/Tools grün, Long-Context rot |
| 3 | 26 Tests | 0,760* | Deutsch/Wissen grün |
| 4 | 15 Tests | 0,956 | Long-Context, Performance grün |
| 5 | 38 Tests | **1,0** | Coding-Checks gelockert, Prompts präzisiert |

\* Nachlaufscore, nicht mit Vollläufen vergleichbar.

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
