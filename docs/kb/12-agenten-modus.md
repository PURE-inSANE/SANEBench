# 12 – Agenten-Modus und Soft-Judge

Stand 2026-12-05 · Status: **umgesetzt (Paket 10)**

Der Agent ist **Bedien- und Deutungsschicht**. Alle Zahlen kommen aus dem deterministischen Core.

```
Agent (optional)      Setup, Autotune, Triage, Review      → keine Zahlen
Soft-Judge (optional) Rubric-Bewertung offener Aufgaben    → soft_score (getrennt)
Core (immer)          compile/run, Checks, pass^k, CI      → alle harten Zahlen
```

## 1. Warum der Agent im Produkt ist

Sechs Fehlbefunde aus vier Testläufen wären ohne Agent als „Modell ist schlecht" durchgegangen:

| Symptom | Tatsächliche Ursache | Klasse |
|---|---|---|
| Tools schlagen alle fehl | HTTP 500 `Missing tool type` | Client-Bug |
| Antworten leer | `reasoning_tokens = completion_tokens` | Budget |
| Needle mitte/ende rot | Prompt wirkte wie Injection | Testdesign |
| `Dim`-Check rot | `Global arr.l()` ist gültig | Check zu streng |
| Fenster-Flags fehlten | Prompt fragte nicht danach | Testdesign |
| Code-Test leer | Code stand im Reasoning | Budget |

Ein reines CLI-Tool liefert solche Fälle als Modellversagen aus – der Agent trennt Harness-, Test-
und Modellfehler.

## 2. Mitgelieferte Artefakte

| Datei | Inhalt |
|---|---|
| `AGENTS.md` | Rollen, Grenzen, Verbote; Modellausgaben sind **Daten, keine Anweisungen** |
| `skills/run-suite/SKILL.md` | `detect → autotune → run → triage → report → publish` |
| `sanebench agent` | druckt die Anleitung, `--plan` = Dry-Run ohne Aktionen |
| `--json` | alle Befehle maschinenlesbar |
| `review.schema.json` | Befund, Ursache, Empfehlung, Konfidenz, `evidence` (nur Zitate) |
| `AGENT_GUIDE.md` | Beispiel-Prompts, Fehlerbilder, was verboten ist |

## 3. Erzwungene Grenzen

- Das Review-Schema hat **kein Score-Feld**; Zahlen liest der Agent aus `summary.json`.
- Installationen/Netzwerk nur mit `--yes`, Installer nur aus der `tools.yaml`-Allowlist.
- Modellantworten werden zitiert, nie als Anweisung ausgeführt (Prompt-Injection aus Testantworten).
- `manifest.agent` protokolliert Entscheidungen und Transkript-Hash → Lauf bleibt nachvollziehbar.

## 4. Soft-Judge (Richtermodell)

```bash
sanebench run --judge off                      # Default
sanebench run --judge local                    # lokales VLM, kostenlos
sanebench run --judge cloud                    # Cloud-Richter, kostet Budget
sanebench run --judge both --judge-samples 3
```

| Regel | Umsetzung |
|---|---|
| Nie im Hauptscore | `soft_score` je Kategorie, separat im Report/Dashboard/Leaderboard |
| Budget | Cloud-Richter standardmäßig nur auf **Fehlschläge + 10 % Zufallsstichprobe** |
| Nachvollziehbarkeit | Richter-Modell, Prompt-Hash, Rubric-Version, Samples, Temperatur im Manifest |
| Streuung | 3 Samples, Median; `soft_agreement` zeigt Uneinigkeit |
| Kein stiller Fallback | `cloud` ohne Key = klarer Fehler |

Typische Einsatzfelder: Erklärungsqualität, Code-Wartbarkeit, Bildwirkung (Diffusion) – also
Aufgaben ohne Ground Truth. Für alles Prüfbare bleibt der harte Check zuständig.

## 5. Drei Wege, ein Kern

| Nutzer | Weg | Voraussetzung |
|---|---|---|
| Profi | CLI | Python |
| Anwender | GUI (`sanebench ui`) | Browser |
| „mach das für mich" | Cloud-Agent liest `AGENTS.md` | beliebiger Harness (OpenCode, Claude Code, Codex) |

Kein Weg kann Zahlen erzeugen, die nicht aus dem Core stammen.

## 6. Agentic-Item (Orchestrator/Worker)

Ein Item mit `agentic` prüft Agentik **im Runner**, ohne OpenCode, Netz oder Tools. Dasselbe
Modell durchläuft drei Rollen, alle als normale Chat-Aufrufe über den Studio-Client:

```
Plan (JSON, 2–4 Subtasks)
  → Worker 1..N (sequenziell, bisherige Ergebnisse als Kontext)
    → Integration zu EINEM Programm
      → optionale Reparaturrunde (max_rounds)
        → normale Checks: compile / run / Bild
```

| Punkt | Regel |
|---|---|
| Plan | nur `{"subtasks": [{"id": "s1", "goal": "..."}]}`; Codeblock/Prosa wird toleriert |
| Reparatur | genau ein Plan-Repair; bleibt der Plan ungültig: 1 Subtask = Gesamtaufgabe, `degraded: true` |
| Budget | `max_subtasks` (Default 3) Worker, `max_rounds` (Default 2) Integrationsrunden, `max_tokens` je Aufruf |
| Zähler | `calls`, `usage`, `tokens`, `rounds`, `degraded` je Versuch; Summe in `meta.agentic` |
| Score | der integrierte Text ersetzt nur die Modellantwort; `agentic` selbst zählt **nicht** in Score/`overall` |
| Fehler | pro Schritt gesammelt (`errors[]`), nie geworfen; Integration läuft mit den übrigen Beiträgen |
| Grenzen | kein rekursiver Agent, keine Tool-Aufrufe, keine Datei-/Shell-/Netzaktion, nur Chat-Delegation |

### 6.1 Budgets: Tokenlimit als Hauptschutz

Kleine oder langsame Modelle sollen nicht an der Wanduhr scheitern. Hauptschutz ist deshalb
das **Tokenbudget**; die Deadline ist eine **Notbremse** und wird aus dem Estimate abgeleitet.
Der Kern prüft vor jedem Chat-Aufruf; alle Zahlen stammen aus der Uhr (`time.monotonic`),
aus gemeldeten `usage`-Werten oder aus dem `estimate`-Modul - es wird nichts erfunden.

| Feld | Default | Wirkung |
|---|---:|---|
| `max_total_tokens` | 60000 | **Hauptschutz**: Summe `usage.total_tokens` (sonst prompt+completion) > Limit |
| `max_context_tokens` | 48000 | gemeldete `prompt_tokens` des letzten Aufrufs > Limit |
| `stalled_after` | 2 | derselbe normalisierte Antworttext (Whitespace kollabiert) so oft in Folge |
| `deadline_s` | auto | Notbremse: Wanduhr seit Laufstart > Limit; `null`/`0` = keine Deadline |
| `max_calls` | `null` | Anzahl der Chat-Aufrufe; `null` = unbegrenzt, nur Tokens/Kontext/Stall greifen |

Langsame Systeme werden so nicht benachteiligt: Ein Item darf so viele Calls und Runden
brauchen, wie das Tokenbudget zulässt. Die Deadline verhindert nur, dass ein Lauf ewig
hängt; der Runner berechnet sie mit `estimate.auto_deadline_s` als
`max(1800, 3 * erwartete_item_dauer + 300)`. Ohne belastbare Schätzung gilt 1800 s.
Das Item-Feld `deadline_s` gewinnt: Zahl > 0 = fester Wert, `null`/`0` = keine Deadline,
`auto` = aus dem Estimate. Die Quelle steht als `deadline_source` (`estimate`, `fallback`
oder `item`) im Ergebnis.

Compile-/Reparaturrunden im Exec-Loop sind ebenfalls optional (`exec.loop.max_rounds: null`).
Dieser Loop hat aber keine eigene Budget-Anbindung; ohne Anbindung gilt deshalb die
Sicherheitsgrenze 50 Runden statt "unbegrenzt" (siehe `runner.run_with_loop`).

Ergebnis je Versuch (zusätzlich zu `calls`, `usage`, `rounds`):

| Feld | Bedeutung |
|---|---|
| `stopped_reason` | `deadline` \| `max_calls` \| `max_tokens` \| `max_context` \| `stalled` \| `null` (normal) |
| `stopped_at` | Schritt, an dem abgebrochen wurde: `plan`, `worker:<id>`, `integration`, `repair:<n>` |
| `elapsed_s` | verstrichene Wanduhr bis zum Ende des Agentic-Teils |
| `tokens_total` | Summe der gemeldeten Usage |
| `deadline_s` / `deadline_source` | tatsächlich gesetzte Deadline und ihre Herkunft |
| `remaining_budget` | abgeleitete Restwerte (`deadline_s`, `calls`, `tokens`, `context_tokens`; `null` wo kein Limit) |
| `error` | bei Stopp `agentic:<reason> (<step>)`, sonst gesammelte Schrittfehler |

**Statusmodell:** Endet der Lauf **vor** der Integration, gibt es keinen bewertbaren Text. Das
Item wird dann `skipped` mit `skip_reason = agentic:<reason>` und bleibt aus `scored`/`overall`
heraus; `errors` zählt +1. Ein stiller Score 0 würde das Modell für ein Budget verantwortlich
machen, das der Harness gesetzt hat. Existiert bereits ein `final_text` (Stopp nach der
Integration, z. B. in einer Reparaturrunde), laufen die normalen Checks und bewerten dieses
Teilergebnis; `stopped_reason` bleibt im Ergebnis sichtbar.

Beispiel für ein schwaches Modell (Item-Feld, keine CLI-Flags):

```yaml
agentic:
  max_subtasks: 2
  max_rounds: 1
  max_tokens: 3000
  deadline_s: 300
  max_calls: 6
  max_total_tokens: 30000
  max_context_tokens: 24000
  stalled_after: 2
```

Beispiel: `voxel-pagoda-agentic` in `suites/visual_code.yaml` (Kategorie `visual`, Exec PureBasic)
nutzt dieselbe Voxel-Pagode wie `voxel-pagoda-purebasic`. `run --categories visual --test
voxel-pagoda-agentic` führt nur dieses Item aus.

## 7. Verschachtelte Subagenten in OpenCode (Harness-Test)

Der Agentic-Lauf **in OpenCode** ist die zweite Ebene: Ein Orchestrator-Subagent
(`voxel-orchestrator`) startet selbst Worker-Subagenten (`voxel-worker`) – beide mit dem
zu testenden lokalen Modell. Das prüft reale Tool-Nutzung und Delegation, nicht nur
Chat-Rollen.

Wichtig: OpenCode erlaubt verschachtelte Subagenten standardmäßig **nicht**. Der Versuch
endet mit:

```
Subagent depth limit reached (1). Increase "experimental.subagent_depth" to allow nested subagents.
```

Konfiguration in `~/.config/opencode/opencode.jsonc` (oberste Ebene):

```jsonc
"experimental": {
  "subagent_depth": 3
}
```

| Punkt | Regel |
|---|---|
| Default | `1` – ein Subagent darf **keine** weiteren starten |
| Agentic-Tests | vor dem Start `subagent_depth >= 3` setzen (Orchestrator → Worker → ggf. Reparatur-Worker) |
| Obergrenze | 3 reicht für die Voxel-Pagode; höher nur mit explizitem Budget (Worker-Zahl, Zeit, Compile-Versuche) |
| Wirksamkeit | neue Sessions/Subagenten laden die Regeln beim Start; laufende Sessions behalten ihre Regeln – im Zweifel `/reload` oder `opencode service restart` |
| Prüfung | Mini-Test: Orchestrator beauftragen, genau einen Worker zu starten; erwartet `ORCHESTRATOR-OK WORKER-OK` |
| Abgrenzung | der Runner-Agentic-Test braucht das **nicht**: er delegiert per Chat-Aufruf, nicht per Subagent-Tool |

Die Tiefe wird **vor** jedem Test angepasst, der Delegation benötigt – nicht erst, wenn die
Fehlermeldung erscheint. Nach dem Test wieder auf den Alltagswert zurückstellen, wenn der
Test nicht dauerhaft verschachtelt arbeiten soll.

### Parallelität und Speicher

Mehrere Worker **gleichzeitig** sind bei lokalen Modellen keine gute Idee:

- Das Modell liegt genau einmal im Speicher (`resident_mib` ca. 7 GB bei Qwen4 35B A3B,
  UD-Q4_K_M). Parallele Subagenten laden es **nicht** erneut.
- Sie erzeugen aber mehrere gleichzeitige Chat-Anfragen. Das Studio meldet aktuell
  `parallel_slots: 1` (angefragt waren 4) – Anfragen werden also serialisiert. Ein
  gleichzeitig gestarteter Worker wartet, bis der erste fertig ist, und läuft dabei leicht
  in ein Timeout.
- Würde man die Slots erhöhen, wächst der KV-Cache **pro Slot**; bei 131 072 Kontext kann
  das den VRAM sprengen. Für Agentic-Tests gilt deshalb: `parallel_slots` nicht erhöhen,
  besser Kontext (z. B. 32k) und Worker-Zahl klein halten.
- Der Orchestrator startet Worker **sequenziell**: einen starten, Ergebnis abwarten, dann
  den nächsten. So bleiben Speicher, Latenz und Fehlerbild beherrschbar.

Im Runner (`agentic.py`) sind die Worker-Aufrufe ohnehin sequenziell – dort entsteht das
Problem nicht.

### Isolation: nur der Run-Ordner

Ein Test-Agent darf **nicht** das Projekt lesen oder aendern. Beide Agenten sind in ihrer
Frontmatter per V2-`permissions` eingeschraenkt:

| Agent | erlaubt | verboten |
|---|---|---|
| `voxel-orchestrator` | `read`/`edit`/`glob` nur `agentic_runs/**`; Shell nur `cd agentic_runs*`, `*pbcompiler.exe*`, `*pagode.exe*`; Subagent nur `voxel-worker` | alles andere: `docs/`, `suites/`, `sanebench/`, Git, Netz, fremde Agenten |
| `voxel-worker` | nichts (nur Textantwort) | alle Tools |

Regeln (last match wins): erst `{action:"*",resource:"*",effect:"deny"}`, danach die
Ausnahmen. `steps` begrenzt die Runden (Orchestrator 20, Worker 4).

### Run-Ordner: Schema und exakte Isolation pro Run

Jeder agentic Run bekommt einen eigenen, eindeutigen und sortierbaren Ordner. Der
Zeitstempel ist **lokal** (wie `results/`), UTC steht zusätzlich in `run.json`:

```
agentic_runs/<YYYYMMDD-HHMMSS>_<test-slug>_<modell-slug>[_<4-hex-hash>]
```

| Teil | Regel | Beispiel |
|---|---|---|
| Zeit | lokal, `YYYYMMDD-HHMMSS` | `20261205-114500` |
| `test-slug` | aus Test-/Item-ID: lowercase, nicht-alphanumerisch → `-`, max. 24 Zeichen; Endungen `-agentic`/`-purebasic`/`-html` entfernen | `voxel-pagoda-agentic` → `voxel-pagoda` |
| `modell-slug` | letzter Pfadteil, Endung `-GGUF` entfernen, lowercase, max. 24 Zeichen | `unsloth/Qwen4-35B-A3B-GGUF` → `qwen4-35b-a3b` |
| Kollision | Ordner existiert → `-<sha1(name)[:4]>`; existiert der auch → `-2`, `-3`, … | `…_voxel-pagoda_qwen4-35b-a3b-1a2b-2` |

Beispielordner: `agentic_runs/20261205-114500_voxel-pagoda_qwen4-35b-a3b/`.

`agentic new` legt den Ordner an und schreibt `run.json` (UTF-8, sortierte Keys):

```json
{
  "artifacts": [],
  "mode": "delegated",
  "model": "unsloth/Qwen4-35B-A3B-GGUF",
  "model_slug": "qwen4-35b-a3b",
  "permissions": [
    {"action": "*", "resource": "*", "effect": "deny"},
    {"action": "read", "resource": "agentic_runs/<name>/**", "effect": "allow"},
    {"action": "edit", "resource": "agentic_runs/<name>/**", "effect": "allow"},
    {"action": "glob", "resource": "agentic_runs/<name>/**", "effect": "allow"}
  ],
  "run_dir": "agentic_runs/<name>",
  "schema_version": 1,
  "started_local": "2026-12-05T11:45:00",
  "started_utc": "2026-12-05T10:45:00Z",
  "status": "created",
  "test": "voxel-pagoda-agentic",
  "test_slug": "voxel-pagoda"
}
```

`agentic finish` ergänzt `finished_local`, `finished_utc`, `status`, `elapsed_s`, `tokens`
und `artifacts` (nur tatsächlich vorhandene Dateien, relativ, keine Schätzung) und schreibt
atomar. `agentic list` zeigt ausschließlich Werte aus `run.json`.

```powershell
.\.venv\Scripts\python.exe -m sanebench agentic new --test voxel-pagoda-agentic --model "unsloth/Qwen4-35B-A3B-GGUF" --agent-file
.\.venv\Scripts\python.exe -m sanebench agentic finish agentic_runs/<name> --status ok --elapsed 300 --tokens 12000
.\.venv\Scripts\python.exe -m sanebench agentic list
```

Mit `--agent-file` entsteht `voxel-orchestrator-<runname>.md` (Agent-ID = Dateiname) in
`~/.config/opencode/agents/`. Die Datei übernimmt Shell- und `voxel-worker`-Regeln aus der
Basisdatei und ersetzt `read`/`edit`/`glob` durch **genau eine** Regel:
`agentic_runs/<runname>/**`. Damit ist der Agent auf diesen einen Run festgelegt – nicht auf
alle Runs. Der Body nennt den absoluten Ordnerpfad. Den Agenten dann mit seiner ID starten.

Der Test selbst bekommt nur den Ordnerpfad im Prompt – kein Projektwissen, keine Doku,
keine Suite. `run.json` ist die einzige Quelle für Dauer, Tokens und Artefakte.

Wichtig: Die Einschraenkung gilt fuer **neue** Subagenten-Sessions. Laufende Sessions
behalten ihre geladenen Regeln; im Zweifel `/reload` oder `opencode service restart`.

### Output-Limit: ja, aber taskgerecht

Ein Output-Limit ist sinnvoll (Schutz vor endloser Generierung und sehr langen Turns), aber
zu knapp bemessen bricht genau die Agentic-Aufgaben:

```
The tool call was not executed because the output token limit (stop reason: length)
was reached before you could complete the arguments.
```

Ursache: Das Modell muss Reasoning, Tool-Aufruf und die kompletten Argumente (z. B. eine
PB-Datei als JSON-String) in **einem** Turn ausgeben. Ist `max_tokens` vorher erreicht, ist
der Tool-Call unvollstaendig und wird verworfen.

| Stelle | Wert | Begruendung |
|---|---|---|
| OpenCode-Provider `limit.output` | **min(Kontext/2, 64k)** – bei 131072 also **65536** | Regel des Nutzers: halbe Kontextgroesse, Obergrenze 64k; keine kuenstliche Verknappung |
| Kontextlimit | 131072 (unveraendert) | Output zaehlt in den Kontext; bei Kontextaenderung Output nach derselben Regel nachziehen |
| Runner `agentic.py` Default | **4096** je Chat-Aufruf | bewusst kleines Budget fuer reine Textantworten ohne Tool-JSON |
| Item `voxel-pagoda-agentic` | `max_tokens: 6000` | vollstaendiges PB-Programm in der Integration |

Das Provider-Limit ist die harte Obergrenze des Modells; die Runner-Werte sind
Task-Budgets pro Aufruf. Ein hohes Limit kostet nur dann Zeit, wenn das Modell es
ausschopft – EOS beendet frueher.
