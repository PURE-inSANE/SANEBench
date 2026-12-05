# HandOver – AI-TestSuite

Stand: **2026-12-05** · Autor: OpenCode (Agent) · Auftraggeber: JAC

## 1. Zweck

Test-Suite für lokale KI-Modelle, die über die **Unsloth-Studio-API** (Port 8888) laufen.
Ziel ist eine **reproduzierbare, deterministische Bewertung** statt Bauchgefühl: Ausgabeformat,
Tool-Calling, Code-Qualität (Schwerpunkt PureBasic), Long-Context, Deutsch, Faktenwissen/
Halluzination und Performance.

Erster Nutznießer ist das Modell **`unsloth/Qwen4-35B-A3B-GGUF` (UD-Q4_K_M)**, das auf diesem
Rechner optimiert läuft. Die Suite ist aber modellagnostisch.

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
cd C:\OpenCode\AI-TestSuite

# Backend + Modell
C:\Users\Cheffe\Scripts\start-qwen4.cmd

# Status
.\.venv\Scripts\python.exe -m ai_testsuite models

# Tests
.\.venv\Scripts\python.exe -m ai_testsuite run --profile quick
.\.venv\Scripts\python.exe -m ai_testsuite run --profile full

# Ergebnisse
.\.venv\Scripts\python.exe -m ai_testsuite report --list
Start-Process (Get-ChildItem results\*\dashboard.html | Sort-Object LastWriteTime | Select-Object -Last 1)
```

## 4. Projektstruktur

```
ai_testsuite/        Code (studio.py, checks.py, runner.py, report.py, cli.py, config.py)
suites/              7 YAML-Testdateien
profiles.yaml        Ladeprofile für Offload/Kontext
docs/kb/             Wissensdatenbank (01–09, hier anfangen!)
docs/studio-api.md   API-Kurzreferenz
docs/methodology.md  Messmethodik
tests/               Unit-Tests der Check-Engine
results/             Messläufe (gitignored, außer .gitkeep)
scripts/             Startskripte für Studio + Qwen4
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

1. **PureBasic 6.41 installieren** (oder `%PBCOMPILER%` setzen), dann
   `run --categories coding --test pb-console-hello` – erwartet neue, harte Daten.
2. **Volllauf abschließen** (`--profile full`) und Report archivieren.
3. **PB-MCP-A/B** implementieren: `mcp: [server-ids]` pro Test, Chat-Parameter in
   `Studio.chat`, Auswertung „mit/ohne Werkzeuge".
4. **`weight` in der Aggregation wirken lassen** und Durchsatzmessung auf Median über 3 Läufe
   mit ≥128 Tokens umstellen.
5. **Weitere Modelle** durch die Suite schicken (`Qwen3.6-35B-A3B`, `Inkling-2-Mini`) –
   Vergleichsreport via `report --compare`.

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
