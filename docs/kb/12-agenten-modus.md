# 12 – Agenten-Modus und Soft-Judge

Stand 2026-12-05 · Status: **konzipiert** (Roadmap Paket 9/10)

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
| `ai-testsuite agent` | druckt die Anleitung, `--plan` = Dry-Run ohne Aktionen |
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
ai-testsuite run --judge off                      # Default
ai-testsuite run --judge local                    # lokales VLM, kostenlos
ai-testsuite run --judge cloud                    # Cloud-Richter, kostet Budget
ai-testsuite run --judge both --judge-samples 3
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
| Anwender | GUI (`ai-testsuite ui`) | Browser |
| „mach das für mich" | Cloud-Agent liest `AGENTS.md` | beliebiger Harness (OpenCode, Claude Code, Codex) |

Kein Weg kann Zahlen erzeugen, die nicht aus dem Core stammen.
