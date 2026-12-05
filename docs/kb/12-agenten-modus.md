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

Der Run-Ordner wird **pro Test** angelegt (`agentic_runs/<test>_<modell>/`). Wer es noch
strenger braucht, kopiert die Agent-Datei und setzt den Pfad exakt auf diesen Ordner statt
auf `agentic_runs/**`. Der Test selbst bekommt nur den Ordnerpfad im Prompt – kein
Projektwissen, keine Doku, keine Suite.

Wichtig: Die Einschraenkung gilt fuer **neue** Subagenten-Sessions. Laufende Sessions
behalten ihre geladenen Regeln; im Zweifel `/reload` oder `opencode service restart`.
