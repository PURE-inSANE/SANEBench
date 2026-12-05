# SANEBench – Benutzerhandbuch

**Lokale KI-Modelle messen, vergleichen und optimal konfigurieren.**

Diese Anleitung führt dich von der Installation bis zum veröffentlichten Ergebnis – ohne
Vorkenntnisse. Die Suite ist kostenlos, läuft vollständig lokal und braucht kein Konto.

> **Stand:** 2026-12-05 · Beschreibt das Zielprodukt. Bereits verfügbar sind CLI, Suiten,
> Reports und Dashboard; GUI, Autotune und Upload folgen gemäß `docs/plan/roadmap.md`.

---

## In 5 Minuten zum ersten Ergebnis

```powershell
pipx install sanebench          # 1. installieren
sanebench init                  # 2. Hardware + Backend + Modelle erkennen
sanebench autotune --model qwen4-35b:UD-Q4_K_M   # 3. beste Einstellung finden (einmalig)
sanebench run --profile quick   # 4. 12 Minuten testen
sanebench report --latest       # 5. Report + Dashboard anzeigen
```

Danach weißt du: wie schnell dein Modell **auf deiner Hardware** läuft und wie gut es in den
Bereichen abschneidet, die dich interessieren.

---

## 1. Voraussetzungen

| Komponente | Minimum | Empfohlen |
|---|---|---|
| GPU | 6 GB VRAM | 12 GB+ (30B-MoE-Modelle laufen per Offload) |
| RAM | 16 GB | 32 GB |
| Betriebssystem | Windows 10/11, macOS, Linux | – |
| Python | 3.11 oder neuer | 3.12 |
| Inferenz-Server | Unsloth Studio **oder** OpenAI-kompatibel (llama.cpp, Ollama, LM Studio, vLLM) | Unsloth Studio (dann auch Autotune) |

**Nicht nötig:** Internetverbindung während der Tests, Konto, API-Key, Adminrechte.

**Optional:** Compiler/Tools für erweiterte Tests – `pbcompiler` (PureBasic), `javac` (Java),
`node` (HTML/JS), Browser (visuelle Prüfung), Blender/Unity (nur wenn vorhanden).

---

## 2. Installation

### Variante A – pipx (empfohlen)

```powershell
pipx install sanebench
sanebench --version
```

`pipx` installiert die Suite isoliert, ohne deine Python-Umgebung zu verändern.

### Variante B – Release-Zip (ohne Python-Kenntnisse)

1. Zip von der Release-Seite laden und entpacken (z. B. nach `C:\Tools\sanebench`).
2. `start.cmd` doppelklicken → installiert beim ersten Mal die Abhängigkeiten und öffnet die GUI.

### Variante C – Docker (Linux/NAS)

```bash
docker run --gpus all -p 8420:8420 -v ~/models:/models ghcr.io/<owner>/sanebench
```

### Variante D – Entwickler

```bash
git clone https://github.com/<owner>/sanebench
cd sanebench
python -m venv .venv
.venv/Scripts/pip install -e .
```

---

## 3. Erster Start: `sanebench init`

Der Assistent stellt vier Fragen und schreibt `config.yaml` in dein Benutzerprofil.

```
$ sanebench init

[1/4] Backend
      Gefunden: Unsloth Studio auf http://127.0.0.1:8888  (antwortet, 1 Modell geladen)
      Verwenden? [J/n] J

[2/4] Modelle
      qwen4-35b      UD-Q4_K_M    35,2 GB
      qwen3.6-35b    UD-IQ4_NL    19,4 GB
      inkling-2-mini UD-Q4_XL      8,1 GB
      Für welches Modell soll zuerst autotuned werden? [qwen4-35b:UD-Q4_K_M]

[3/4] Werkzeuge
      purebasic  nicht gefunden  -> 5 Tests werden übersprungen
      java       nicht gefunden  -> 3 Tests werden übersprungen
      Jetzt installieren? [j/N] N      (später: sanebench tools install purebasic)

[4/4] Rolle
      1) Coding   2) Agentik   3) Chat   4) Allround   [1]

✓ Konfiguration gespeichert: C:\Users\<du>\.sanebench\config.yaml
```

Die „Rolle" legt nur die **Standardgewichtung** fest – du kannst sie jederzeit ändern.

---

## 4. Autotune – die wichtigste Einstellung überhaupt

Dasselbe Modell kann auf derselben Karte doppelt so schnell laufen, je nachdem wie es geladen wird.
Autotune probiert mehrere Varianten aus und misst.

```powershell
sanebench autotune --model qwen4-35b:UD-Q4_K_M
```

```
Ladevariante                    Decode    Prefill   VRAM     RAM      Kontext
auto (Studio-Planung)           6,7/s     42/s      8,9 GB   10,2 GB  70k
manual, n_cpu_moe=30            5,6/s     38/s      8,4 GB   10,2 GB  32k
manual, n_cpu_moe=41           10,5/s    377/s      2,4 GB   30,3 GB  128k   ← empfohlen
```

- Dauer: 10–30 Minuten, **einmalig** pro Modell + Hardware.
- Ergebnis wird gecacht (`hardware-profile.json`) und bei jedem Lauf automatisch verwendet.
- Die `quick`-Stufe testet nur drei Kandidaten (schneller, evtl. nicht optimal).
- Zusätzlich entsteht eine **Kontext-Kurve**: wie viel Geschwindigkeit kostet 32k/128k Kontext.
  Daraus empfiehlt die Suite pro Test den passenden Kontext.

---

## 5. Die GUI

```powershell
sanebench ui        # öffnet http://127.0.0.1:8420
```

```
┌─ Setup ───────────┬─ Autotune ──────────┬─ Testen ────────────┬─ Ergebnisse ────────┬─ Teilen ──────────┐
│ Hardware erkannt  │ Kandidaten-Tabelle  │ Stufe: [quick ▾]    │ Filter: Capability  │ Bundle bauen      │
│ Modelle gelistet  │ Kontext-Kurve       │ Dauer: ~12 min      │ Quant, Kontext      │ Privacy-Diff      │
│ Werkzeuge + Fix   │ [Übernehmen]        │ [Start] [Abbruch]   │ Radar · Pareto      │ Upload / PR       │
└───────────────────┴─────────────────────┴─────────────────────┴─────────────────────┴───────────────────┘
```

**Ablauf in der GUI:** Stufe wählen → Dauer prüfen → Start → Fortschritt beobachten →
Ergebnistabelle filtern → bei Bedarf Einzeltest öffnen (Prompt, Antwort, Begründung) →
Bundle bauen und teilen.

Die GUI und die CLI nutzen dieselbe Konfiguration und dieselbe Engine: Was du in der GUI einstellst,
gilt auch für `sanebench run`.

---

## 6. Einstellungen

`config.yaml` (oder Dialog „Einstellungen" in der GUI):

| Schlüssel | Default | Bedeutung |
|---|---|---|
| `backend.url` | `http://127.0.0.1:8888` | Adresse des Inferenz-Servers |
| `backend.kind` | `studio` | `studio` oder `openai` (beliebiger kompatibler Endpoint) |
| `weights.profile` | `coding` | Standardgewichtung: `coding`, `agentic`, `chat`, `allround` |
| `weights.overrides` | `{}` | z. B. `purebasic: 2.0`, `knowledge: 0.5` |
| `judge.mode` | `off` | `off`, `local`, `cloud`, `both` für Soft-Bewertung |
| `judge.sample` | `failures+10%` | Stichprobe für den Cloud-Richter (Budgetschutz) |
| `context.mode` | `auto` | `auto` (Empfehlung) oder feste Größe |
| `privacy.publish_prompts` | `true` | Prompts im Bundle veröffentlichen |
| `tools.auto_install` | `false` | Werkzeuge ohne Rückfrage installieren |
| `run.max_minutes` | `0` | harte Obergrenze pro Lauf (0 = aus) |

### Sprache / Language

Die UI-Texte der CLI folgen `--lang de|en` (global vor dem Subcommand), sonst `SANEBENCH_LANG`,
dann `config.yaml` (Feld `lang`), sonst Englisch. Testinhalte (Prompts, Suiten) bleiben davon
unberührt.

```powershell
sanebench --lang de models
$env:SANEBENCH_LANG = "en"
```

---

## 7. Welche Tests es gibt

### 7.1 Stufen

| Stufe | Umfang | Dauer (12-GB-GPU, 35B-MoE) | Beantwortet |
|---|---|---:|---|
| `smoke` | 5 Tests | 3 min | „Läuft überhaupt alles?" |
| `quick` | ~25 Tests | 12 min | „Grobe Eignung + Tempo" |
| `standard` | ~80 Tests | ~60 min | „Belastbare Scores pro Fähigkeit" |
| `intense` | ~200 Tests | 4–7 h | „Agentik, 128k, Adversarial, `pass^3`" |
| `custom` | frei | geschätzt | „nur was mich interessiert" |

### 7.2 Fähigkeiten (Capabilities)

Das ist die Ebene, die dir sagt, **wofür** ein Modell taugt:

| Capability | Prüft |
|---|---|
| `purebasic` | kompilierbare Programme, API-Treue, Datei-IO, Debugging |
| `java` | Kompilieren + Ausführen, Idiome, Fehlerbehandlung |
| `html-js` | lauffähige Seite, DOM-Prüfung, keine Konsolenfehler |
| `graphics-2d` | VectorDrawing: gerendertes Bild gegen Spezifikation/Goldbild |
| `graphics-3d` | Ogre: Szene rendert, Silhouette/Histogramm stimmt |
| `agentic` | Tool-Calls, Mehrschritt, Fehlerinjektion, `recovery_rate` |
| `german` | Sprachtreue, Umlaute, Fachbegriffe, Formanforderungen |
| `knowledge` | Fakten, Rechnen, **Unwissen zugeben** statt erfinden |
| `context` | Needle-Recall über Tiefe und Position, 8k–128k |
| `reconstruction` | Modell bekommt ein Zielbild, muss Code schreiben, der es erzeugt |
| `performance` | TTFT, Prefill/Decode-tok/s, Speicher |

### 7.3 Filter

```powershell
sanebench run --profile quick                       # Stufe
sanebench run --categories coding,german            # Kategorien
sanebench run --capability purebasic --tier 2       # Fähigkeit + Schwierigkeit
sanebench run --test pb-file-read-lines             # einzelner Test
sanebench run --weight purebasic=2 --weight knowledge=0.5
```

Vor dem Start zeigt die Suite: `12 Tests · ~9 min · Kontext 32k nötig (verfügbar 128k) · 1 übersprungen`.

---

## 8. Einen Lauf durchführen

```
[ 1/25] OK   instruction-format/json-schema-strict      1.00   46,3 tok/s
[ 2/25] OK   tool-calling/single-call-weather           1.00   44,4 tok/s
[ 7/25] FAIL coding/pb-procedure-array-sort             0.67   „Dim/Global-Check"
[ 8/25] SKIP coding/pb-visual-circle                    pbcompiler fehlt
...
Gesamtwertung: 0,94   ·   25 Tests   ·   1 Fehler   ·   2 übersprungen
```

- `OK` = alle Checks bestanden, `FAIL` = mindestens einer nicht, `SKIP` = Voraussetzung fehlt
  (zählt **nicht** in den Score), `ERR` = Harness-/Verbindungsfehler.
- Abbrechen ist jederzeit möglich; mit `--resume` läuft es an derselben Stelle weiter.
- Jeder Lauf bekommt eine ID und ein eigenes Verzeichnis.

---

## 9. Ergebnisse lesen

### 9.1 Die drei Ebenen

1. **Kopfzahlen** – Gesamtwertung (gewichtet), Score pro Capability mit Konfidenzintervall,
   `pass^1` vs. `pass^3`, tok/s, TTFT, VRAM/RAM.
2. **Diagnose** – jeder Test mit Check-Begründung, Rohantwort und Reasoning.
3. **Vergleich** – Radar, Pareto (Qualität vs. Geschwindigkeit), Verlauf, `report --compare`.

### 9.2 Score richtig interpretieren

| Anzeige | Bedeutung |
|---|---|
| `1.00` | alle gewerteten Checks bestanden |
| `0.50` | die Hälfte – Detail zeigt, welche |
| `SKIP` | Voraussetzung fehlt (Compiler, Kontext) – **kein** Modellfehler |
| `ERR` | Harness/Backend-Problem – Lauf ist für diese Kategorie ungültig |
| `pass^3` | Anteil Tests, die in **allen** drei Läufen bestanden (Zuverlässigkeit) |
| `soft_score` | Richter-Urteil (nur mit `--judge`), zählt **nicht** in die Gesamtwertung |

### 9.3 Wo die Ergebnisse liegen

```
results/<run-id>/
  report.md          # lesbarer Bericht
  dashboard.html     # interaktiv, im Browser öffnen
  summary.json       # Maschinenlesbar (Scores, Checks, Metriken)
  raw/<kategorie>/   # Prompt, Antwort, Reasoning, Begründungen je Test
```

```powershell
sanebench report --list                 # alle Läufe
sanebench report --compare latest,alt   # zwei Läufe nebeneinander
Start-Process results\<run-id>\dashboard.html
```

---

## 10. Eigene Ergebnisse veröffentlichen

```powershell
sanebench publish results/20261205-024931 --public
```

1. **Bundle bauen** – Manifest (Hashes, Modell-Fingerprint, Config, Hardware), Summary, Dashboard, Logs.
2. **Privacy-Diff** – zeigt, was entfernt wird (Pfade, Hostname, Username).
3. **Einreichen** – das Tool legt einen Pull Request im Leaderboard-Repo an.
4. **CI prüft** Schema, Prüfsummen und Plausibilität; grün + 24 h ohne Widerspruch → veröffentlicht.
5. Auffällige Werte werden **markiert, nicht gelöscht** – mit Begründung und Einspruchsweg.

Deine Daten bleiben unter deiner Kontrolle: `--public` entfernt lokale Pfade; Prompts nur, wenn
`privacy.publish_prompts` aktiv ist.

---

## 11. Ergebnisse anderer Nutzer ansehen

GitHub Pages, statische Tabelle:

```
Capability [PureBasic ▾]  Quant [alle ▾]  VRAM [12 GB ▾]  Status [✓ reproduced ▾]
──────────────────────────────────────────────────────────────────────────────────
Modell / Quant            Hardware      Score  Compile  tok/s   Status
qwen4-35b UD-Q4_K_M       RTX 3060 12   0,87   5/6      10,5    ✓ reproduced (2)
qwen3.6-35b UD-IQ4_NL     RTX 3060 12   0,79   4/6      14,2    self-reported
inkling-2-mini Q4_XL      RTX 4070 12   0,81   4/6      22,0    ⚑ flagged
```

- **Filter** nach Capability, Quant, VRAM-Klasse, Backend, Status; **Sortierung** frei.
- **Account-Seite**: alle Läufe, Hardware-Klassen, „about me" mit geprüften Links.
- **Nachrechnen**: Bundle herunterladen und `sanebench verify <bundle>` – zwei unabhängige
  Bestätigungen machen einen Eintrag `reproduced`.
- **Badges**: `community`, `trusted` (kein Plausibilitäts-Gate), `audited`, `reproduced`, `flagged`.

---

## 12. Optional: den Agenten benutzen

Wenn du OpenCode, Claude Code oder Codex nutzt:

1. Repo klonen bzw. öffnen.
2. Sagen: „Teste mein Modell mit der Suite."
3. Der Agent liest `AGENTS.md`, führt `detect → autotune → run` aus und erklärt Fehlschläge.

**Wichtig:** Der Agent darf nur **deuten**. Alle Zahlen kommen aus dem Kern – er kann keinen Score
setzen. Modellantworten behandelt er als Daten, nicht als Anweisungen.

---

## 13. Stolpersteine

| Symptom | Ursache | Lösung |
|---|---|---|
| Tests `SKIP` | Werkzeug fehlt | `sanebench tools install purebasic` |
| `SKIP: kontext_zu_klein` | Modellkontext zu klein für den Test | Kontext erhöhen oder Stufe senken |
| Antwort leer, `finish_reason: length` | Reasoning hat das Budget verbraucht | größeres `max_tokens` / `reasoning_effort` |
| Sehr langsam | Offload-Konfiguration ungeeignet | `sanebench autotune` |
| `ERR` bei allen Tests | Backend nicht erreichbar | Studio/llama-server starten, `sanebench detect` |
| Score bricht nach Update ein | neues llama.cpp/Studio-Release | `report --compare alt,neu`, Issue melden |

---

## 14. Nach dem ersten Lauf

```powershell
# Quants vergleichen (fair: Autotune je Quant)
sanebench run --models qwen4:Q4,qwen4:Q3,qwen4:Q2 --sweep autotune --profile quick

# Neues Modell aufnehmen
sanebench detect && sanebench autotune --model <neu> && sanebench run --profile standard

# Regression prüfen
sanebench run --profile standard && sanebench report --compare vorher,nachher

# Eigenen Test hinzufügen (suites/eigene.yaml) und sofort prüfen
sanebench run --test mein-test
```

---

## 15. Befehlsreferenz (Kurz)

| Befehl | Zweck |
|---|---|
| `sanebench init` | Assistent für Backend, Modelle, Werkzeuge, Rolle |
| `sanebench detect` | Hardware, Modelle, Werkzeuge anzeigen |
| `sanebench tools install <name>` | fehlendes Werkzeug installieren |
| `sanebench autotune --model <id>` | optimale Ladekonfiguration finden (gecacht) |
| `sanebench run --profile <stufe>` | Tests ausführen |
| `sanebench run --models a,b --sweep autotune` | mehrere Modelle/Quants vergleichen |
| `sanebench report --list/--compare/--latest` | Ergebnisse ansehen |
| `sanebench ui` | lokale GUI öffnen |
| `sanebench verify <bundle>` | fremdes Ergebnis nachrechnen |
| `sanebench publish <run> [--public]` | Bundle bauen und einreichen |
| `sanebench agent --plan` | Agenten-Anleitung (Dry-Run) |

---

## 16. Glossar

| Begriff | Bedeutung |
|---|---|
| **Autotune** | Automatisches Finden der schnellsten Ladekonfiguration |
| **Capability** | Fähigkeit (z. B. `purebasic`, `agentic`), Grundlage der Auswertung |
| **Check** | Maschinell prüfbare Bedingung eines Tests |
| **pass^k** | Test besteht in allen k von k Läufen (Zuverlässigkeit) |
| **Quant** | Kompressionsstufe (Q2, Q3, Q4, IQ4 …); kleiner = weniger Speicher, weniger Qualität |
| **Offload** | Auslagern von Modellteilen in RAM/SSD, wenn VRAM nicht reicht |
| **Kontext** | Maximale Tokenzahl, die das Modell gleichzeitig „sieht" |
| **SKIP** | Test nicht ausführbar (Voraussetzung fehlt) – kein Modellfehler |
| **soft_score** | Richter-Urteil, getrennt vom harten Score |
| **reproduced** | Ergebnis von zwei unabhängigen Personen nachgerechnet |
