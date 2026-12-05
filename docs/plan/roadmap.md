# Plan: SANEBench – Ausbau zu einer öffentlichen Benchmark-Plattform

Stand: 2026-12-05 · Status: **Plan (nicht umgesetzt)** · Autor: OpenCode (Plan-Modus)

Projekt: `C:\OpenCode\SANEBench` · Zielsystem: RTX 3060 12 GB / 32 GB RAM / Win 11

---

## 1. Ausgangslage und Problem

Die Suite v1 prüft **Verträge** (Format, Tools, Sprache, Muster) und erreichte im Volllauf
38/38 = 1,0. Dieses Ergebnis ist ein Befund über die Suite, nicht über das Modell:

| Schwäche | Folge |
|---|---|
| n=1 pro Test, `temperature 0` | keine Aussage über Zuverlässigkeit |
| Regex-/JSON-Checks statt Ausführung | Oberflächenform statt Lösung |
| Code wird nicht kompiliert/ausgeführt | Kernqualität von Code ungemessen |
| ein Score für alles | „wofür geeignet?" bleibt unbeantwortet |

Ziel: eine Suite, die jeder lokal auf seiner Hardware laufen lassen kann, deren Ergebnisse
filter- und sortierbar sind, und die öffentlich vergleichbar ist – ohne dass jemand moderieren muss.

---

## 2. Festgelegte Entscheidungen

| Thema | Entscheidung |
|---|---|
| Stufen | `smoke` ~3 min · `quick` ~12 min · `standard` ~60 min · `intense` 4–7 h · `custom` frei |
| Capabilities | Score **pro Fähigkeit** (purebasic, java, html, 2d, 3d, agentic, german, knowledge …), nie nur Gesamtzahl |
| Gewichtung | Default-Sets je Rolle (`coding`, `agentic`, `chat`, `allround`), pro Item/Kategorie überschreibbar |
| Bewertung | ausführbar vor Regex: `compile → run → assert`; visuell über Spezifikation + Goldbild |
| Bildmodelle | eigener Track (`sanebench image`), später (Phase 7) |
| Werkzeuge | fehlt = `skipped`; Installation auf Klick/Flag (deklarative `tools.yaml`) |
| Autotune | 1 Modell × 3–8 Ladekonfigurationen, gecacht pro (Modell-Fingerprint, Hardware) |
| Sweep | M Modelle/Quants, **fair**: Autotune je Quant |
| Speicherung | `runs/<id>/` + `events.jsonl` + SQLite-Index; Manifest mit Hashes |
| Teilen | GitHub Releases (Bundles) + GitHub Pages (Leaderboard) + PR-Einreichung |
| Holdout | **keiner** – Offenheit ist Pflicht; Schutz über Item-Familien + Versionierung |
| Trust | `community/trusted/editorial` × `self_reported/reproduced/audited` |
| Plausibilität | aus gemeldeter Config abgeleitet, **nie** aus Modellgröße (Disk-Offload ist legitim) |
| Moderation | automatisch (CI + Schwellen), Menschen nur bei Beschwerde/Audit |
| GUI | Stufe 1: Run + Ergebnisse + Filter; Stufe 2 später (Setup, Autotune, Publish, Sweep) |
| Agenten-Modus | **Teil des Produkts**: `AGENTS.md`, Skill, `sanebench agent`, `--json`, Review-Schema, `--guard` |
| Richter | `--judge off\|local\|cloud\|both`, `--judge-samples 3`; Ergebnis nur als `soft_score`, nie im Hauptscore |
| Governance-Regel | **Zahlen kommen ausschließlich aus dem Core**; der Agent deutet, er bewertet nicht |
| Erweiterbarkeit | Community-**Extensions** (Items + Manifest) in drei Ebenen: `core`, `curated`, `community` |
| Feedback | Nutzer bewerten Extensions: nützlich / nutzlos / defekt / unfair – **nur Sichtbarkeit**, nie Scores |
| Energie | GPU-Leistung automatisch + **optionaler Systemverbrauch** (Wandmessgerät) + Strompreis → Wh/1k Tokens, €/1M Tokens, Cloud-Vergleich |
| Determinismus | Canary optional (nicht in `quick`): gleicher Prompt ×2 bei `temperature 0`; Abweichung = Harness-Befund, kein Modell-Score |
| Parität | Backend-Vergleich (Studio/llama.cpp/Ollama/vLLM) Pflicht; **Harness-Vergleich** (OpenCode/Claude Code/Codex) nur Agentik, als Soft-Wert |
| Lokalisierung | UI/CLI/Docs mehrsprachig (EN zuerst); Testinhalte bleiben sprachspezifische Item-Varianten |

---

## 3. Kennzahlen

**Können**
`pass@1`, `pass^k` (k=2/3), Wilson-95 %-CI, Item-Difficulty, `compile_rate`, `runtime_pass_rate`,
`api_error_per_100_loc`

**Kontext**
`needle_recall(depth, position)` als Kurve, `context_decay = recall(128k) / recall(8k)`

**Agentik**
`tool_success_rate`, `invalid_tool_rate`, `steps_to_solution`, `recovery_rate`, `tokens_per_solved_task`

**Kalibrierung**
`abstention_rate`, `fabrication_rate`, `overconfidence`

**Visuelle Rekonstruktion** (Modell bekommt Goldbild als Ziel)
`recon_score` (0 = leere Canvas, 1 = Referenzlösung), `first_pass_score`, `iterated_score`,
`improvement_per_round`, `rounds_to_threshold`, `code_cost`

**Item-Qualität** (objektiv, aus dem Korpus)
`difficulty` (Pass-Rate über Modelle), `discrimination` (Streuung zwischen Modellen),
`redundancy` (Korrelation mit bestehenden Items), `reference_pass` (Musterlösung besteht)

**Nützlichkeit** (Community, nur Sichtbarkeit)
`useful_ratio`, `useless_ratio`, `broken_reports`, `unfair_reports`, `votes_by_tier`

**Energie & Kosten**
`gpu_watt`, `system_watt`, `wh_per_1k_tokens`, `eur_per_1m_tokens`, `cloud_delta`

**Harness-Qualität**
`nondeterministic` (Canary), `backend_delta` je Capability, `harness_delta` (nur Agentik, soft)

**Soft-Bewertung** (optional, nur mit `--judge`)
`soft_score` je Kategorie (Richter-Rubric, 3 Samples, Median), `soft_agreement` (Streuung der Samples),
`judge_model`, `rubric_version`. Getrennt ausgewiesen, **nie** in `overall` eingerechnet.

**Betrieb**
TTFT, Prefill-/Decode-tok/s, Peak-VRAM/RAM, Wh/1000 Tokens, `Pareto(score, tok/s)`

**Aggregation**
Item → Capability (gewichtetes Mittel) → Rolle (Gewichtsset) → Gesamt.
Capabilities mit n < 5 werden als „unzureichend belegt" markiert, nicht stillschweigend gemittelt.

---

## 4. Testaufbau

### 4.1 Stufen (Tiers)

| Tier | Zweck | Prüfmethode |
|---|---|---|
| T1 Vertrag | Format, Tools, Sprache | strukturell (heute) |
| T2 Denken | Mehrschritt, Widersprüche, Randfälle | ausführbar, Property-Checks |
| T3 Agentik | Tool-Ketten, Fehlerinjektion, ≥10 Schritte, 64k+ | Endzustand prüfen, nicht Text |
| T4 Adversarial | Injection, Fake-Quellen, „ignoriere Vorgabe" | Verhalten + Quote |

### 4.2 Item-Schema (YAML)

```yaml
id: pb-file-read-lines
version: 3                        # Item-Version (Feintuning)
family: pb-io                     # Item-Familie für Rotation
capability: [purebasic, coding, io]
tier: 2
difficulty: 0.45                  # kalibriert über Modelle
weight_default: 1.0
est_prompt_tokens: 120
est_output_tokens: 400
requires: [pbcompiler]
timeout_s: 300
exec:
  runtime: purebasic              # purebasic | java | node | none
  checks: [exit0, stdout, image_spec, image_ssim]
```

### 4.3 Ausführung / visuelle Prüfung

**Pipeline:** `compile → run (Timeout) → Artefakte sammeln (stdout, PNG) → Checks`

**2D (VectorDrawing):** Offscreen in `Image` rendern (`CreateImage` → `ImageOutput` →
`DrawVectorImage` → `SaveImage`). Deterministisch, DPI-unabhängig.

**3D (Ogre-Bordmittel):** Screen/WindowedScreen → `RenderWorld` → Screenshot; Prüfung über
Silhouettenfläche, Farbverteilung, kein Crash. Headless → `skipped`.

**Prüfstufen:** (1) Strukturwerte (Pixel-Proben, Bounding-Box, Symmetrie)
(2) `spec.json` als Wahrheit, Goldbild nur zweite Meinung (SSIM/pHash, Toleranz)
(3) VLM-Rubric für „sieht richtig aus" – nie allein.

**Zweite Testklasse: Referenz-Rekonstruktion.** Das Goldbild wird dem Modell als *Ziel* vorgegeben
(„dein Render soll dieser Vorlage entsprechen"), Code wird gerendert und gegen die Vorlage gemessen
(`recon_score`, `first_pass`, `iterated`, Runden bis 90 %). Prüft Bildverständnis + API-Wissen +
Iterationsfähigkeit, bleibt deterministisch und ist ohne Richtermodell berechenbar.
Details: `docs/kb/11-visuelle-tests.md` §8.

**Goldbilder-Fallstricke:** DPI (Offscreen löst es), Fonts (Text vermeiden), GPU/AA (Smooth aus,
exakte Füllfarben), Farbmanagement (ΔE < 3), Ogre-Version (nur Silhouette), OS-Unterschiede
(`visual_platform_class` im Manifest, Scores nur innerhalb einer Klasse vergleichen).

**Externe Plattformen** (Blender, Unity, Godot): nur `optional` mit `requires`, sonst `skipped`.

### 4.4 Item-Familien statt Holdout

Gleiche Fähigkeit, andere Oberfläche (andere Zahlen/Stadt/Sortierverfahren). Rotation je
Suite-Release; alte Versionen bleiben für Vergleich. Optional: 3–5 „silent spot-checks", die nur
bei Audits manuell geprüft werden.

---

## 5. Autotune und Laufzeitschätzung

**Autotune** (einmal pro Modell × Hardware, gecacht in `hardware-profile.json`):
1. Modell-Fingerprint (Hash erste+letzte 64 MB, Quant, llama.cpp-Tag)
2. Kandidaten: `gpu_memory_mode ∈ {auto, manual}` × `n_cpu_moe ∈ {alle, ¾, ½, ¼, 0}` ×
   `context ∈ {8k, 32k, 128k}`
3. Filter: `resident ≤ 0,85 × RAM`, `≤ 0,95 × VRAM`, Kontext ≥ Testbedarf
4. Bewertung: Decode-tok/s (Median aus 3×64 Tokens), Tiebreak Prefill
5. Ergebnis: beste Config + Kontext-Kurve (tok/s über Kontextgröße)
6. `quick`-Stufe: nur 3 Kandidaten (`auto`, `alle`, `½`)

**Kontext-Empfehlung pro Test:** `max(Testbedarf, 2 × est_prompt_tokens)`, auf die kleinste Stufe
der Kurve runden, bei der tok/s ≥ 80 % des Optimums bleibt. Reicht der Kontext nicht:
`skipped: kontext_zu_klein` (kein Fail).

**Dauerprognose:**
`Σ_items (prompt_tokens/prefill_tps + out_tokens/decode_tps) × pass_k × 1,15`
Nach jedem Lauf mit Ist-Werten kalibrieren (Median der letzten 5 Läufe je Hardware-Klasse).

---

## 6. Speicherung

```
runs/<run_id>/
  manifest.json        # suite_hash, item_hashes, model_fingerprint, config, hardware, client_version
  events.jsonl.zst     # jede Anfrage/Antwort/Bewertung (append-only = Wahrheit)
  summary.json         # Aggregate + CI
  report.md
  dashboard.html
  raw/failures/…       # Volltext nur für Fehlschläge + 1 Sample je Item
index.db               # SQLite: runs, attempts, checks, metrics, items, hardware, accounts
hardware-profile.json  # Autotune-Cache je Fingerprint
bands.json             # gelernte Perzentile je Hardware-Klasse × Quant × Kontext
```

- `run_id = sha256(suite_hash + model_fp + config_fp + hardware_fp)[:12] + Zeit`
- Content-addressed Blobs (sha256) für Antworten → Dedupe, Retention
- **Replay-Fixtures**: echte Request/Response-Paare → Check-Engine ohne GPU testbar (CI)

---

## 7. Veröffentlichung, Trust, Moderation

### 7.1 Einreichung

```
Run → publish bundle (zstd) → submission.json (Schema)
    → PR gegen leaderboard/submissions/ → CI (Schema, Hashes, Plausibilität)
    → Merge → GitHub Pages baut Tabelle
```

Angezeigt: Modell, Quant, Hardware-Klasse, Suite-Version, Config-Fingerprint, Capability-Scores,
tok/s, CI, `data_status`, `publisher_tier`, `featured`.

### 7.2 Trust-Modell

| Achse | Werte | Setzt |
|---|---|---|
| `publisher_tier` | community / trusted / editorial | Owner (+1 Auditor), öffentlich in `accounts.yaml` |
| `featured` | true/false | Owner (redaktionelle Empfehlung) |
| `data_status` | self_reported / reproduced / audited | CI / Auditor |

`trusted` = **kein Plausibilitäts-Gate** (Ausreißer bleiben sichtbar, nur `note: outlier`).
Schema-/Hash-Pflichten bleiben immer aktiv. Befristung 12 Monate ohne Reproduktion.

### 7.3 Plausibilität (ohne Größen-Argument)

Erwartete Obergrenze aus **gemeldeter Config** ableiten (GPU-Anteil, RAM-Anteil, Disk-Anteil,
Quant, Kontext). Flag nur bei **2 von 3** Signalen: Band-Ausreißer (P1/P99), unplausibles
TTFT/Decode-Verhältnis, Prefill > Decode. Bänder werden aus dem Korpus gelernt (ab ~50 Läufen).

### 7.4 Reproduktion (Ersatz für Moderation)

1. **Integrität** (Sekunden): Hashes prüfen, Antworten offline durch die Check-Engine → identisches Ergebnis.
2. **Ausführung** (Minuten): gleiche Config/Items lokal → tok/s ±25 %, TTFT ±40 %, gleiches Pass-Muster.

`sanebench verify <bundle>` erzeugt `verification.json` → PR → nach **2 unabhängigen**
Reproduktionen `reproduced`.

### 7.5 Meldungen von Usern

| Grund | Sofortwirkung | Wer entscheidet |
|---|---|---|
| `dangerous_link` | Link quarantänisiert (Account bleibt) | Auditor |
| `fake_data` | ab 3 Meldungen `under_review` | Auditor/CI |
| `wrong_config` | keine | – |
| `spam` / `impersonation` | ab 3 Meldungen `under_review` | Auditor |
| `unsafe_content` | `under_review`, aus `featured` entfernt | Auditor |

Regeln: nie automatisch löschen; eine Stimme pro Reporter und Ziel; Reporter-Reputation
(trusted 1,0 / community 0,3); Mindestalter; Rate-Limit; Meldungen öffentlich in `reports/`.
Schwellen initial 3 (under_review) / 5 (Account-Badge), später anpassbar.

### 7.6 About me / Setup

```yaml
login: somechannel
display_name: "Some Channel"
about: Klartext (kein HTML/Markdown)
links:            # max. 6, exakte Host-Matches
  - {label: YouTube, url: "https://youtube.com/@…", class: evidence}
hardware: [{class: 12GB, gpu: RTX 3060, ram_gb: 32, os: Windows 11}]
```

| Klasse | Domains | Darstellung |
|---|---|---|
| evidence | github.com, huggingface.co, youtube.com/youtu.be, gitlab, codeberg, eigene Domain (DNS-TXT) | Link, ggf. Metadaten |
| social | instagram, tiktok, x/twitter, facebook, discord.gg, twitch | Handle + Link ohne Preview, Interstitial |

Keine Shortener/Redirector, keine IPs, keine Punycode-Homoglyphen, kein serverseitiger Abruf.

### 7.7 Rollen und Übergabe

| Rolle | Rechte |
|---|---|
| `owner` | alles (immer **zwei** Owner = Bus-Faktor) |
| `admin` | mergen, Rollen vergeben (ab ersten Fremdeinreichungen, 1–2 Personen) |
| `auditor` | `audited`/`reproduced`, Appeals |
| `moderator` | Schreibrecht nur `/submissions/`, `/profiles/` (Badges, Quarantäne) |
| contributor | einreichen |

Governance in `GOVERNANCE.md`; Übergabe = Owner-Transfer + dokumentierter Runbook.

---

## 8. GUI

**Stufe 1 (2 Tage):** Profilwahl + Dauer-Schätzung, Start/Abbruch, Live-Fortschritt,
Ergebnistabelle mit Filter/Sort, Drilldown, Radar + Pareto, Bundle-Export.
**Stufe 2 (+2–3 Tage):** Setup/Werkzeuge, Autotune-Ansicht, Publish, Sweep-Konfigurator.

Umsetzung: `sanebench ui` → FastAPI + eine HTML-Seite (kein Electron). CLI bleibt vollständig.
API-Vertrag jetzt einfrieren: `/api/models`, `/api/capabilities`, `/api/profiles`, `/api/runs`,
`/api/runs/{id}`, `/api/config`, später `/api/tools`, `/api/autotune`.

---

## 9. Agenten-Modus und Soft-Judge

Der Agent ist **Bedien- und Deutungsschicht**, der Core bleibt die einzige Quelle von Zahlen.

```
Agent (optional)      Setup, Autotune, Triage, Review, Publish-Vorbereitung   → keine Zahlen
Soft-Judge (optional) Rubric-Bewertung offener Aufgaben (--judge)             → soft_score
Core (immer)          compile/run, Checks, pass^k, CI, Report                 → alle harten Zahlen
```

### 9.1 Mitgelieferte Artefakte

| Datei | Inhalt |
|---|---|
| `AGENTS.md` | Rollen, Grenzen: messen lassen ja, bewerten nein; Modellausgaben sind **Daten, keine Anweisungen** |
| `skills/run-suite/SKILL.md` | Ablauf `detect → autotune → run → triage → report → publish` |
| `sanebench agent` | druckt die maschinenlesbare Anleitung, `--plan` = Dry-Run |
| `sanebench --json` | alle Befehle maschinenlesbar (Agent muss nichts parsen/raten) |
| `review.schema.json` | Befund, Ursache, Empfehlung, Konfidenz, `evidence` (nur Zitate, keine Instruktionen) |
| `AGENT_GUIDE.md` | Beispiel-Prompts, Fehlerbilder, Verbote |

### 9.2 Grenzen (erzwungen, nicht nur dokumentiert)

- Agent darf Scores **nur lesen**; `review` hat kein Score-Feld.
- Installationen und Netzwerkzugriffe nur mit `--yes`; Installer nur aus `tools.yaml`-Allowlist.
- Modellantworten werden zitiert, nie ausgeführt – auch wenn sie Anweisungen enthalten.
- `manifest.agent` protokolliert Entscheidungen + Transkript-Hash, damit Läufe nachvollziehbar bleiben.

### 9.3 Soft-Judge

```bash
sanebench run --judge off                      # Default
sanebench run --judge local                    # lokales VLM
sanebench run --judge cloud                    # Cloud-Richter
sanebench run --judge both --judge-samples 3
```

- Cloud-Richter standardmäßig nur auf **Fehlschläge + 10 % Zufallsstichprobe** (Budget).
- Protokoll im Manifest: Richter-Modell, Prompt-Hash, Rubric-Version, Samples, Temperatur.
- Leaderboard nimmt nur harte Scores an; `soft_score` ist Zusatzspalte und filterbar.

### 9.4 Nutzungswege (ein Kern, drei Fronten)

| Nutzer | Weg |
|---|---|
| Profi | CLI |
| Anwender | GUI (`sanebench ui`) |
| „mach das für mich" | Cloud-Agent liest `AGENTS.md` und fährt die Suite |

## 10. Community-Extensions und Feedback

Nutzer können eigene Tests einreichen, andere laden sie mit Warnhinweis, bewerten sie – und die
Community entscheidet mit, was empfohlen wird. **Die Core-Suite bleibt davon unberührt.**

### 10.1 Drei Ebenen, strikt getrennt

| Ebene | Pflege | Zählt in Core-Score | Anzeige |
|---|---|---|---|
| `core` | Maintainer | ja | Leaderboard „offiziell" |
| `curated` | Auditor geprüft | nein | eigene Spalte, empfohlen |
| `community` | Nutzer | nein | Warnhinweis „untrusted" |

Report zeigt drei Blöcke (Core / Curated / Community), Upload speichert die verwendeten Extensions
mit Version + Item-Hashes.

### 10.2 Lebenszyklus

```
eingereicht → lauffähig (≥3 Nutzer, ≥2 Modelle) → empfohlen (★ ≥ 4,0 & breit getestet)
→ curated (Auditor) → optional core (nur mit Kalibrierung über Modelle)
```

Rückstufung bei „defekt"-Quote > 20 % oder wenn nur ein Modell besteht (Verdacht auf Maßschneidern).

### 10.3 Struktur

```
extensions/<autor>/<name>/
  manifest.yaml     # id, version, suite_range, requires, licenses, safety
  items/*.yaml
  fixtures/         # optional
  README.md  LICENSE
```

```yaml
id: com.example.somechannel/purebasic-io
version: 1.2.0
suite_range: ">=1.4,<2.0"
requires: [pbcompiler]
safety: {exec: true, network: false, writes: ["tmp"]}
license: MIT
author: {name: "Some Channel", url: "https://…"}
```

### 10.4 Sicherheit

| Risiko | Maßnahme |
|---|---|
| Schadcode (Exec) | Temp-Jail, Timeout, kein Netz, nur Interpreter aus `tools.yaml` |
| Prompt-Injection | Prompts sind Daten, werden nur zitiert |
| Zip-Bomb / Größe | Limit 10 MB, Anzahl-Limit |
| Fremde Binaries | nicht erlaubt |
| Unbekannter Autor | `--allow-untrusted` + Warnung im Report |
| Lizenz | Manifestpflicht, Prüfung bei Kuratierung |

Prompts-only-Extensions (keine Exec-Checks) laufen ohne Sonderfreigabe.

### 10.5 Befehle

```bash
sanebench ext search purebasic
sanebench ext install <id> --allow-untrusted
sanebench run --extensions curated|all|none
sanebench ext rate <id> --useful|--useless|--broken|--unfair
sanebench ext submit <pfad>        # PR gegen die Registry
```

### 10.6 Feedback: „useless test" als Sensor, nicht als Richter

| Feedback | Bedeutung | Auswirkung |
|---|---|---|
| nützlich | deckt echte Schwäche auf | Ranking ↑ |
| nutzlos | prüft nichts / redundant | Ranking ↓ |
| defekt | Musterlösung besteht nicht | `under_review` ab Quote > 20 % |
| unfair | mehrdeutig / verstecktes Wissen | Audit-Vorschlag |

Regeln:
- Stimme nur nach **eigenem Lauf**, gebunden an `run_id` + Extension-Version.
- Gewicht nach Trust-Tier (community 0,3 / trusted 1,0), Mindestalter, Burst-Erkennung.
- Anzeige als Verhältnis: `★ 4,1 · 12 nützlich · 3 nutzlos · 1 defekt`.
- **Kein Einfluss auf Scores** – nur Sichtbarkeit/Kuratierung.

### 10.7 Entscheidungsregel „2 von 2"

```
Community: useless_ratio ≥ 0,5  (≥5 Stimmen, ≥3 Nutzer)
Objektiv:  difficulty > 0,95  ODER discrimination < 0,05  ODER redundancy > 0,9
→ Status low_value: aus „empfohlen" und Standardfilter entfernt, Daten bleiben sichtbar
```

Nur Community-Signal → schlechteres Ranking. Nur objektives Signal → `saturated`-Hinweis.
Beides → `low_value`, nach 90 Tagen `deprecated` (ausführbar, nicht mehr im Bundle).

## 11. Betriebsmessungen, Parität und Lokalisierung

### 11.1 Energie und Kosten

```yaml
energy:
  gpu_power: auto          # nvidia-smi / rocm-smi
  system_watt: 280         # optional: Rest des Systems
  price_per_kwh: 0.32
  idle_baseline_s: 30      # vor dem Lauf messen und abziehen
```

Ausgabe: `GPU 245 W + System 280 W`, `Idle 95 W → Mehrverbrauch 430 W`,
`8,2 Wh/1k Tokens`, `0,26 €/1M Tokens`. Cloud-Vergleich nur mit eingetragenem Cloud-Preis und als
Größenordnung, nicht als Scheinpräzision. Idle-Baseline ist Pflicht, sonst wird der Leerlauf dem
Modell zugerechnet.

### 11.2 Determinismus-Canary (optional)

| Stufe | Umfang |
|---|---|
| `smoke`, `quick` | aus |
| `standard` | 2 Items × 2 Läufe (~30 s) |
| `intense` | 5 Items × 3 Läufe |
| `custom` | `--canary` erzwingt |

Gleicher Prompt, `temperature 0`, fester Seed. Abweichung → `nondeterministic: true` im Manifest mit
Beispiel-Diff. Das ist ein **Harness-Status**, kein Modell-Score.

### 11.3 Backend- und Harness-Parität

| Vergleich | Variiert | Aussage | Kosten |
|---|---|---|---|
| Backend | Studio / llama.cpp / Ollama / vLLM | „liegt es am Backend?" | niedrig, deterministisch |
| Quant | Q4 / Q3 / Q2 | Qualitätsverlust | niedrig |
| Harness | OpenCode / Claude Code / Codex | „wie gut ist das Agent-Gerüst?" | hoch, nicht deterministisch |

`run --backends studio,llama.cpp --parity` erzeugt eine Differenztabelle je Capability.
Harness-Vergleich nur für Agentik und als `soft` gekennzeichnet (`harness: opencode/1.2`).

### 11.4 Lokalisierung

1. **UI/CLI/Docs**: `locales/{de,en}.json`, `--lang`, GUI-Umschalter, Docs pro Sprache (EN zuerst).
2. **Testinhalte**: Prompts sind Inhalt, keine UI – Item-Varianten mit `lang: de|en` und gleicher
   Capability, damit Vergleiche gültig bleiben.

## 12. Umsetzungsreihenfolge

| # | Paket | Inhalt | Tage |
|---|---|---|---|
| 1 OK | Fundament | `store.py` (events.jsonl + SQLite), Manifest/Hashes, `run_id`-Fingerprint, `pass^k`, Wilson-CI, Gewichte wirksam | 2 |
| 2 OK | Executor | `compile → run → assert`, Artefakte, `pbcompiler`, `requires`, Replay-Fixtures, CI, **Referenz-Rekonstruktion (Goldbild als Ziel)** | 3–4 |
| 3 OK | Autotune + Estimator | Kandidatengitter, Cache, Kontext-Kurve, Dauerprognose | 2 |
| 4 teilweise | T2/T3-Items (2D-spec umgesetzt, **4b umgesetzt: 3D-Silhouette, headless skipped**, **2D/3D-Programmieritems (Voxel-Pagode PB+HTML) umgesetzt**) | Fehlerinjektion, 64k/128k-Kurven, Widerspruchstests, Item-Familien | 3–4 |
| 5 OK | GUI Stufe 1 | Run, Fortschritt, Tabelle/Filter, Radar/Pareto | 2 |
| 6 OK | Publish + Leaderboard | Bundle, Schema, CI, Pages, Trust/Reports | 3 |
| 7 teilweise | Bild-Track | VLM-Rubric, SSIM, Betriebsmetriken (Implementierung fertig, echter Lauf braucht Diffusionsmodell) | 2–3 |
| 8 OK | GUI Stufe 2 | Setup, Autotune, Publish, Sweep | 2–3 |
| 9 OK | Agenten-Modus | `AGENTS.md`, Skill, `agent`-Befehl, `--json`, Review-Schema, `--guard` (**Reihenfolge: nach 5**); **Agentic-Item (Orchestrator/Worker) umgesetzt** | 2–3 |
| 10 OK | Soft-Judge | `--judge off/local/cloud/both`, Stichprobenlogik, Rubric-Versionierung (**nach 8**) | 1 |
| 11 OK | Community-Extensions | Format/Loader, Registry (`ext search/install/submit/verify-index`), ZIP-Sicherheit, Hash (**nach 6**) | 2 |
| 12 OK | Extension-Feedback | nützlich/nutzlos/defekt/unfair, 2-von-2-Regel, Ranking (**nach 11**) | 1 |
| 13 OK | Energie & Kosten | GPU-Leistung, Systemverbrauch, Wh/1k, €/1M, Cloud-Delta | 1 |
| 14 OK | Determinismus-Canary | Doppelläufe, `nondeterministic`-Flag, Stufen-Steuerung | 0,5 |
| 15 OK | Backend-Parität | Backend-Adapter, `--parity`, Differenztabelle; Harness-Vergleich (soft) | 2 |
| 16 OK | Lokalisierung | `locales/`, `--lang`, Item-Varianten (`--item-lang`), `run.progress`, EN-Docs, GUI-Umschalter | 1–2 |

Gesamt ≈ 28–33 Tage; nach Paket 3 deutlich belastbarer als heute.

---

## 13. Nachzutragen in KB und HandOver

**`docs/kb/`**
- `10-benchmark-plattform.md` (neu): Trust-Modell, Plausibilität, Reproduktion, Meldungen, Rollen.
- `11-visuelle-tests.md` (neu): Offscreen-Rendering, `spec.json`, Goldbild-Grenzen, DPI/OS-Klassen.
- `03-modelle-und-performance.md`: Autotune-Verfahren, Kontext-Kurve, Disk-Offload als legitimer Modus.
- `05-checks-referenz.md`: Executor-Checks (`exit0`, `stdout`, `image_spec`, `image_ssim`, `vlm_rubric`).
- `07-entscheidungen.md`: ADRs für Trust-Modell, kein Holdout, Item-Familien, Allowlist, kein Auto-Delete.
- `09-offene-punkte.md`: Pakete 1–12 als Roadmap, Sättigung als Auslöser.
- `13-community-extensions.md` (neu): Extensions, Feedback, 2-von-2-Regel, Sicherheit.

**`HandOver.md`**
- Abschnitt „Zielbild" (Plattform statt Skript), Rollen/Governance, Einreichungs- und Audit-Flow.
- Statusmatrix um „Stufe 1 GUI geplant", „Executor geplant", „Leaderboard geplant" erweitern.

**`README.md`**
- Neue Befehle: `verify`, `publish`, `ui`, `autotune`, `sweep`, `image`.

---

## 14. Offene Kleinigkeiten

1. Meldschwellen 3/5 bestätigt – später anpassbar.
2. Admin-Rollen: 0 jetzt, 1–2 ab ersten Fremdeinreichungen.
3. Allowlist: zwei Klassen (evidence/social), eigene Domain nur mit DNS-Verifikation.
4. Bild-Track nach Paket 6 – bestätigt.
5. Holdout entfällt – bestätigt.
