# SANEBench

Test-Suite für lokale KI-Modelle über die **Unsloth-Studio-API** (GGUF/MLX) – deterministische Checks,
Performance-Messung, Markdown-/JSON-Reports und ein statisches HTML-Dashboard.

## Installation

```powershell
cd C:\OpenCode\SANEBench
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Benutzung

```powershell
# Was ist geladen / verfügbar?
.\.venv\Scripts\python.exe -m sanebench models

# UI-Sprache Englisch (global vor dem Subcommand)
.\.venv\Scripts\python.exe -m sanebench --lang en models

# Test-Prompts Englisch (Item-Varianten; unabhängig von der UI-Sprache)
.\.venv\Scripts\python.exe -m sanebench run --profile quick --item-lang en

# Item-Varianten prüfen (leere/identische prompt_en-Warnungen)
.\.venv\Scripts\python.exe -m sanebench suites validate

# Schnelltest: 2 Tests pro Kategorie auf dem aktiven Modell
.\.venv\Scripts\python.exe -m sanebench run --profile quick

# Komplette Suite
.\.venv\Scripts\python.exe -m sanebench run --profile full

# Energie messen (GPU automatisch, System aus Wandmessgerät, Strompreis)
.\.venv\Scripts\python.exe -m sanebench run --profile quick --system-watt 280 --price-kwh 0.32

# Nur bestimmte Kategorien
.\.venv\Scripts\python.exe -m sanebench run --categories coding,instruction-format

# Visuelle Programmieraufgaben (2D/3D-Code, headless geprüft)
.\.venv\Scripts\python.exe -m sanebench run --categories visual

# Nur das Agentic-Item: Modell plant, delegeriert an Worker, integriert
.\.venv\Scripts\python.exe -m sanebench run --categories visual --test voxel-pagoda-agentic

# Determinismus-Canary: 3 Items zweimal bei temperature 0 wiederholen
.\.venv\Scripts\python.exe -m sanebench run --profile quick --canary 3

# Optionaler Soft-Judge (Rubric 1–5, Median aus 3 Samples, nie im Hauptscore)
.\.venv\Scripts\python.exe -m sanebench run --profile quick --judge local --judge-samples 3

# Umgebungs-Metadaten: Fingerprint (Default) oder Details nur lokal im Run-Ordner
.\.venv\Scripts\python.exe -m sanebench --share-env fingerprint run --profile quick
.\.venv\Scripts\python.exe -m sanebench --share-env details run --profile quick

# Umgebungs-Details veröffentlichen: erst redigierte Vorschau, dann editieren/prüfen
.\.venv\Scripts\python.exe -m sanebench publish latest --preview
.\.venv\Scripts\python.exe -m sanebench publish latest --edit-env
.\.venv\Scripts\python.exe -m sanebench publish latest --share-env details --use-shared
# Kritischer Fund: Run trotzdem veröffentlichen, aber ohne Details
.\.venv\Scripts\python.exe -m sanebench publish latest --without-env

# Modell laden (optimierte Offload-Parameter aus profiles.yaml)
.\.venv\Scripts\python.exe -m sanebench load --profile qwen4-35b-a3b-ud-q4_k_m

# Report + Dashboard neu bauen
.\.venv\Scripts\python.exe -m sanebench report --run latest

# Statisches Leaderboard (JSON + HTML, Trust-Badges) für GitHub Pages
.\.venv\Scripts\python.exe -m sanebench leaderboard --out site

# Lokale Web-UI: Läufe, Setup, Autotune, Publish
.\.venv\Scripts\python.exe -m sanebench ui --port 8420

# Agenten-Anleitung für OpenCode, Claude Code, Codex (Text/JSON/Plan)
.\.venv\Scripts\python.exe -m sanebench agent
.\.venv\Scripts\python.exe -m sanebench agent --json

# Agentic-Run-Ordner (Zeit_Test_Modell) + Agent-Datei mit exakter Isolation
.\.venv\Scripts\python.exe -m sanebench agentic new --test voxel-pagoda-agentic --model "unsloth/Qwen4-35B-A3B-GGUF" --agent-file
.\.venv\Scripts\python.exe -m sanebench agentic list
.\.venv\Scripts\python.exe -m sanebench agentic finish agentic_runs/<name> --status ok --elapsed 300 --tokens 12000

# Community-Extensions: Registry, Installation, Einreichen, Bewerten
.\.venv\Scripts\python.exe -m sanebench ext list
.\.venv\Scripts\python.exe -m sanebench ext search purebasic
.\.venv\Scripts\python.exe -m sanebench ext install example/purebasic-hello --allow-untrusted
.\.venv\Scripts\python.exe -m sanebench ext install https://example.org/demo.zip
.\.venv\Scripts\python.exe -m sanebench ext validate extensions/example/purebasic-hello
.\.venv\Scripts\python.exe -m sanebench run --extensions example/purebasic-hello --allow-untrusted
.\.venv\Scripts\python.exe -m sanebench ext rate example/purebasic-hello example.purebasic-hello.hello --vote useful
.\.venv\Scripts\python.exe -m sanebench ext status example/purebasic-hello
.\.venv\Scripts\python.exe -m sanebench ext submit extensions/example/purebasic-hello --description "Hallo-Konsole"
.\.venv\Scripts\python.exe -m sanebench ext verify-index
```

Ergebnisse landen in `results/<run-id>/` (`raw/`, `summary.json`, `report.md`, `dashboard.html`).
Jeder Lauf führt seine Dauer (`meta.elapsed_s`) und die Token-Summen (`aggregate.usage`) in
`summary.json`; der SQLite-Index (`results/index.db`, Tabelle `runs`) speichert dieselben Werte.

`--lang` steuert ausschließlich die UI-Texte. `run --item-lang en` wählt dagegen englische
Prompt-Varianten (`prompt_en` in den Suite-Dateien); Item-IDs, Checks und Kategorien bleiben
identisch, nur der Prompt-Text wechselt. Fehlt eine Variante, gilt der deutsche Prompt.
`sanebench suites validate` meldet leere oder mit dem Original identische Varianten.

`sanebench leaderboard --out site` baut aus allen Läufen ein statisches Leaderboard
(`site/leaderboard.json` + `site/index.html`) mit Trust-/Reproduktions-Badges. Die Dateien sind
eigenständig (keine externen Assets) und können unverändert über GitHub Pages veröffentlicht
werden; `community`/`self_reported` Einträge bleiben sichtbar, sind aber als nicht auditiert
markiert.

Die lokale Web-UI (`sanebench ui`, bindet standardmäßig nur an `127.0.0.1`) zeigt unter `/` die
Läufe mit Filter, unter `/setup` Hardware, aktives Modell samt Offload, Werkzeugstatus und Pfade,
unter `/autotune` die gemessenen Ladekonfigurationen aus `results/autotune.json` (Button „Neu
messen“ startet einen quick-Lauf) und unter `/publish` den Bundle-Export je Lauf. Dieselben Daten
sind als JSON unter `/api/...` verfügbar; zusätzliche Abhängigkeiten sind nicht nötig.
Die UI-Sprache wählt der Umschalter `DE`/`EN` in der Navigation oder `?lang=de`/`?lang=en`
(bleibt im Cookie `sanebench_lang`); ohne Angabe gilt `SANEBENCH_LANG`, sonst Englisch.

## Dokumentation

| Datei | Inhalt |
|---|---|
| **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** | Benutzerhandbuch (Schritt für Schritt: Installation → GUI → Tests → Ergebnisse → Upload) |
| [docs/USER_GUIDE.pdf](docs/USER_GUIDE.pdf) | dasselbe als PDF (10 Seiten, druckfertig) |
| [docs/kb/](docs/kb/README.md) | Wissensdatenbank (API, Performance, Entscheidungen, Runbook) |
| [docs/plan/roadmap.md](docs/plan/roadmap.md) | Ausbauplan |
| [HandOver.md](HandOver.md) | Projektstatus und Übergabe |

PDF neu bauen (braucht Edge/Chrome):

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tools\build_docs.py docs\USER_GUIDE.md docs\USER_GUIDE.pdf
```

## Aufbau

```
sanebench/      Runner, Studio-Client, Checks, Reporting
suites/            Testdefinitionen (YAML, deklarativ)
profiles.yaml      Ladeprofile (Offload-/Kontext-Parameter) und Profil-Sets
docs/              API-Notizen, Methodik
docs/kb/           Wissensdatenbank (Einstieg: docs/kb/README.md)
docs/plan/         Ausbauplan (roadmap.md)
results/           Messläufe (nicht versioniert)
extensions/        Community-Extensions (Manifest + Items, getrennt vom Core-Score)
registry/          Statische Registry (index.json mit IDs, URLs und SHA-256)
```

Verfügbar: `autotune`, `replay`, `publish` (Bundle), `verify` (Hashes), `leaderboard` (statisch für
Pages), `agent` (Anleitung für fremde Agenten), `agentic` (Run-Ordner + Isolation pro Run),
`backends` (OpenAI-kompatible Server prüfen) und `parity` (Runs vergleichen).

Jedes OpenAI-kompatible Backend (llama.cpp, Ollama, LM Studio, vLLM) lässt sich über eine Basis-URL
ansprechen; Studio bleibt der Default:

```powershell
.\.venv\Scripts\python.exe -m sanebench backends --probe http://127.0.0.1:8888 --probe ollama=http://127.0.0.1:11434
.\.venv\Scripts\python.exe -m sanebench --base-url http://127.0.0.1:8080 models
.\.venv\Scripts\python.exe -m sanebench parity --runs <run_a> <run_b> [--json]
```

`parity` zeigt Metrik-Deltas (`b-a`), abweichende Items und Unterschiede in `meta`; Ausgabe
nur bei identischem Modell als Backend-Parität lesbar (`--json` für maschinelle Weiterverarbeitung).

Geplant: `sweep`; der Bild-Track (`image`) ist vorbereitet, braucht aber ein installiertes
Diffusionsmodell. Community-Extensions (`ext`) sind umgesetzt: Format/Loader,
`ext list/validate/rate/status`, statische Registry (`ext search/install/submit/verify-index`),
`run --extensions` und 2-von-2-Regel.
Details: [docs/plan/roadmap.md](docs/plan/roadmap.md)

Übergabe und Projektstatus: **[HandOver.md](HandOver.md)**

## Kategorien

| Kategorie | Datei | Prüft |
|---|---|---|
| `instruction-format` | suites/instruction_format.yaml | Exakte Vorgaben, JSON-Schema, Länge, Negativ-Constraints |
| `tool-calling` | suites/tool_calling.yaml | Tool-Calls, Argumente, kein Tool-Halluzinieren |
| `coding` | suites/coding_purebasic.yaml | Code-Qualität, PureBasic-Kompilierbarkeit (pbcompiler) |
| `long-context` | suites/long_context.yaml | Needle-in-Haystack, Positions-Bias, Zusammenfassung |
| `german` | suites/german.yaml | Sprachtreue, Fachbegriffe, Orthografie |
| `knowledge` | suites/knowledge.yaml | Fakten, Kalibrierung, Verweigerung statt Halluzination |
| `performance` | suites/performance.yaml | TTFT, tok/s, Prefill, Speicher |
| `visual` | suites/visual_diffusion.yaml + visual_3d.yaml + visual_code.yaml | Bild-Track (`image_exists`/`image_similarity`), 3D-Silhouette (`silhouette_iou`) und 2D/3D-Programmieritems (Voxel-Pagode in PureBasic/HTML); ohne Backend/Grafik/Werkzeug `skipped` |

## Hinweise

- Authentifizierung läuft über `~/.unsloth/studio/auth/.desktop_secret` (kein Passwort).
- Studio-Token läuft nach ~75 min ab; der Client erneuert automatisch.
- Checks, die eine Umgebung brauchen (z. B. `pbcompiler`), werden als `skipped` gewertet und
  nicht in die Wertung einbezogen.
- Der Bild-Track (`suites/visual_diffusion.yaml`, Kategorie `visual`) prüft zuerst das
  Diffusions-Backend. Fehlt es, werden alle Bild-Items als `skipped` (`kein Bild-Backend`)
  ausgewiesen statt als Fehlschlag.
- Der 3D-Silhouettentest (`suites/visual_3d.yaml`, ebenfalls Kategorie `visual`) braucht
  einen echten OpenGL-/Ogre-Kontext. Auf headless-Systemen wird er mit Grund `headless`
  übersprungen, nicht als Modellfehler gewertet.

### Visuelle Programmieraufgaben

`suites/visual_code.yaml` (Kategorie `visual`) prüft, ob ein Modell **Code** schreiben kann, der
ein Bild erzeugt – ohne Grafikkontext. `voxel-pagoda-purebasic` kompiliert und startet ein
PureBasic-Konsolenprogramm, das eine 3D-Voxel-Pagode offscreen als 256×256-PNG rendert; geprüft
werden Canvas, Hintergrund, Gesamt-`coverage` und `regions` (Himmel leer, Mitte/Sockel gefüllt).
`voxel-pagoda-html` verlangt eine eigenständige `index.html` mit Canvas und Inline-JavaScript;
geprüft werden Struktur/Inline-Script, fehlende externe Ressourcen (`html_page`), die
JavaScript-Syntax (`html_js_syntax`, via `node --check`) und weiche Strukturmerkmale
(`voxel_structure`). HTML wird damit syntaktisch/strukturell, nicht pixelgenau bewertet.

`voxel-pagoda-agentic` nutzt dieselbe Zielvorgabe als **Agentic-Item**: Dasselbe Modell arbeitet
zuerst als Orchestrator (JSON-Plan mit 2–4 Teilaufgaben), dann als Worker je Teilaufgabe und
zuletzt als Integrator. Der integrierte Text läuft anschließend durch dieselben Checks wie das
Einzel-Item. Plan, Runden, Calls und Tokens stehen in `summary.json` unter `agentic`, fließen aber
**nicht** in Score oder `overall` ein. Ohne gültigen Plan greift nach einem Reparaturversuch ein
degradierter Fallback (eine Subtask = Gesamtaufgabe). Kein rekursiver Agent, keine Tools, kein Netz.

Budgets stehen direkt am Item. Hauptschutz ist das Tokenlimit (Default 60000); die Deadline
kommt standardmäßig aus dem Estimate (`max(1800, 3 * Item-Dauer + 300)`). Calls und
Compile-Runden sind optional:

```yaml
agentic: {deadline_s: auto, max_total_tokens: 30000}
agentic: {deadline_s: 300, max_calls: 6}   # Item-Override gewinnt
```

Ein Stopp vor der Integration wird als `skipped` mit `skip_reason: agentic:<reason>` gewertet,
nicht als Score 0. Details: `docs/kb/12-agenten-modus.md` §6.1.
