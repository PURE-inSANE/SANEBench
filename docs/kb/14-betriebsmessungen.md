# 14 – Betriebsmessungen: Energie, Determinismus, Parität

Stand: 2026-12-05 · Status: **Energie umgesetzt (Paket 13)**, Canary umgesetzt (Paket 14), Parität umgesetzt (Paket 15: Adapter, Probe, Run-Vergleich)

## 1. Energie und Kosten

`nvidia-smi` liefert nur die GPU-Leistung. Der Gesamtverbrauch entsteht aus GPU + Rest des Systems –
und der ist für „lohnt sich lokal?" entscheidend.

```yaml
energy:
  gpu_power: auto          # nvidia-smi / rocm-smi / powermetrics (macOS)
  system_watt: 280         # optional: Wandmessgerät, Rest des Systems
  price_per_kwh: 0.32
  idle_baseline_s: 30      # Pflicht, wenn aussagekräftig gerechnet werden soll
```

**Messablauf:** 30 s Idle messen → Lauf starten → Leistung im Sekundentakt loggen → Mittel über die
Generierungsphasen bilden (Prefill getrennt, weil kurz und stromhungrig).

```
GPU 245 W + System 280 W = 525 W
Idle 95 W  →  Mehrverbrauch 430 W
Effizienz 8,2 Wh / 1k Tokens  →  0,26 € / 1M Tokens
```

Regeln:
- **Idle-Baseline abziehen**, sonst zahlt das Modell den Leerlauf des Rechners.
- Cloud-Vergleich nur mit eingetragenem Preis (`cloud_eur_per_1m`) und als Größenordnung.
- Hardware-Abschreibung nicht einrechnen, aber im Report erwähnen (`note: exkl. Hardware`).
- Laptop-Akkubetrieb: Messung unbrauchbar → `energy: skipped` mit Grund.

## 2. Determinismus-Canary (optional)

Ziel: erkennen, ob der Stack überhaupt reproduzierbar ist, bevor man Scores vergleicht.

| Stufe | Umfang | Dauer |
|---|---|---|
| `smoke`, `quick` | aus | – |
| `standard` | 2 Items × 2 Läufe | ~30 s |
| `intense` | 5 Items × 3 Läufe | ~2 min |
| `custom` | `--canary` erzwingt | – |

Gleicher Prompt, `temperature 0`, fester `seed`. Abweichung → `nondeterministic: true` im Manifest
plus Beispiel-Diff (erste 200 Zeichen).

Wichtig: Das ist ein **Harness-Befund**, kein Modell-Score. Ursachen sind meist Backend-Batching,
KV-Cache-Reuse oder unterschiedliche Chat-Templates – nicht „das Modell ist unzuverlässig".

## 3. Estimate-basierte Agentic-Deadline

Agentic-Items sollen auf langsamen Systemen nicht an einer festen Wanduhr scheitern. Hauptschutz
ist das Tokenlimit (`max_total_tokens`, Default 60000); die Deadline ist eine Notbremse und wird
im Runner aus `estimate` abgeleitet:

```
deadline_s = max(1800, 3 * erwartete_item_dauer + 300)
```

`estimate.auto_deadline_s` nutzt die gemessenen Token-Mittelwerte der Kategorie und die
Prefill-/Decode-Raten (Historie, Autotune-Cache, dokumentierte Defaults). Gibt es keine
Messwerte für die Kategorie, gilt 1800 s. Die Quelle steht als `deadline_source`
(`estimate` oder `fallback`) im Ergebnis; ein Item-Feld `deadline_s` überschreibt sie
(`deadline_source: item`, `null`/`0` = keine Deadline).

## 4. Backend-Parität

Dasselbe Modell, dieselben Items, mehrere Backends:

```bash
sanebench --base-url http://127.0.0.1:8080 run --profile standard
sanebench backends --probe studio=http://127.0.0.1:8888 --probe ollama=http://127.0.0.1:11434
sanebench parity --runs <id_studio> <id_llamacpp>
```

`backends --probe` zeigt Name, Erreichbarkeit, Modellanzahl und erstes Modell je URL.
`parity --runs <a> <b>` vergleicht zwei Läufe aus `results/<id>/summary.json`: Metriken
(`overall`, `pass_k`, `elapsed_s`, `tokens`, `tokens_per_s`, `ttft_ms`) mit Delta `b-a`,
Item-Scores gemeinsamer IDs und erkannte Harness-Unterschiede in `meta` (`streaming`,
`reasoning_effort`, `temperature`, `max_tokens`, `check_engine_version`). Exit 0 bei
kompatiblen Läufen, 1 bei unterschiedlicher Item-Menge oder Profil, 2 bei Fehlern.
Backend-Parität gilt nur bei **identischem Modell** (gleiche Modell-ID/Quantisierung);
sonst erscheint eine Warnung.

Status (Paket 15): **umgesetzt** – Adapter, Probe, Run-Vergleich; der Live-Vergleich zweier
Backends bleibt Aufgabe des Nutzers (Run je Backend starten und mit `parity` gegenüberstellen).

| Ursache für Abweichung | Erkennungsmerkmal |
|---|---|
| Chat-Template falsch | Tool-Calls brechen weg, Reasoning fehlt |
| Quantisierung anders | kleine Qualitätsunterschiede, identische Geschwindigkeit |
| Sampler-Defaults | Streuung bei gleichem `temperature 0` (Canary!) |
| Kontext-Handling | lange Items scheitern nur bei einem Backend |

Voraussetzung: Backend-Adapter (Paket 15). Für `openai`-kompatible Backends genügt Basis-URL +
Modellname (`--base-url`/`SANEBENCH_BASE_URL`); Laden/Autotune ist Studio-spezifisch.

## 4. Harness-Vergleich (Soft)

Gleiches Modell, verschiedene Agenten-Gerüste (OpenCode, Claude Code, Codex) – misst das **Gerüst**,
nicht das Modell: Prompting, Tool-Loop, Fehlerbehandlung.

- nur Agentik-Kategorie, nur `soft`-Wert, klar gekennzeichnet (`harness: opencode/1.2`)
- nicht deterministisch, teuer (mehrere Tool-Runden), nicht leaderboard-fähig
- Nutzen: erklärt, warum dasselbe Modell „im Agenten besser" wirkt

## 5. Dauer und Tokens

Jeder Lauf protokolliert seine Kosten auf zwei Ebenen:

| Feld | Bedeutung |
|---|---|
| `meta.elapsed_s` | Wall-Clock des gesamten Laufs in Sekunden (Setup, Checks, Canary, Judge) |
| `meta.finished` | lokaler ISO-Zeitstempel am Laufende (gleiches Format wie `meta.started`) |
| `aggregate.usage.prompt_tokens` | Summe der Prompt-Tokens aller Test-Attempts |
| `aggregate.usage.completion_tokens` | Summe der Completion-Tokens aller Test-Attempts |
| `aggregate.usage.total_tokens` | Summe der Gesamt-Tokens aller Test-Attempts |
| `aggregate.usage.reasoning_tokens` | Summe der Reasoning-Tokens aller Test-Attempts |
| `aggregate.latency_s` | Summe der `latency_s` aller Test-Attempts |
| `aggregate.tokens_per_s` | `completion_tokens / latency_s`; `null`, wenn `latency_s == 0` |

Fehlende Usage-Werte zählen als `0`, es wird nichts geschätzt. Die Item-Summen enthalten **nur
Test-Attempts**: Canary- und Judge-Aufrufe tragen keine Tokens bei, ihre Laufzeit steckt aber in
`meta.elapsed_s`. Der SQLite-Index führt dieselben Werte in `runs` (`elapsed_s`, `total_tokens`,
`prompt_tokens`, `completion_tokens`); die Migration ergänzt fehlende Spalten idempotent.

Agentic-Items melden ihre Kosten zusätzlich je Versuch als `agentic.calls`, `agentic.tokens_total`,
`agentic.elapsed_s` und – nach einem harten Budget – `agentic.stopped_reason`/`stopped_at`.
Die Budgets und die `skipped`-Semantik stehen in
[`12-agenten-modus.md`](12-agenten-modus.md) §6.1. Ein Stopp vor der Integration zählt nicht als
Modellfehler, sondern als `skipped` mit `skip_reason` `agentic:<reason>`.

## 6. Einordnung

| Kennzahl | Härte | Leaderboard |
|---|---|---|
| `wh_per_1k_tokens`, `eur_per_1m_tokens` | gemessen | ja (Zusatzspalte) |
| `nondeterministic` | Befund | als Warnung |
| `backend_delta` | gemessen | ja, filterbar |
| `harness_delta` | soft | nein |
