# 13 – Community-Extensions und Feedback

Stand: 2026-12-05 · Status: **Kern umgesetzt (Paket 11): Format, Loader, `ext`-Befehle,
Registry/Install/Submit umgesetzt (Paket 11); Feedback umgesetzt (Paket 12): Stimmen,
`ext rate/status`, 2-von-2-Regel**

Nutzer reichen eigene Tests ein, andere laden und bewerten sie. Daraus können populäre
Community-Tests entstehen – **ohne** die Vergleichbarkeit der Core-Suite zu zerstören.

## 1. Drei Ebenen, strikt getrennt

| Ebene | Pflege | Zählt in Core-Score | Anzeige |
|---|---|---|---|
| `core` | Maintainer | ja | Leaderboard „offiziell" |
| `curated` | Auditor geprüft | nein | eigene Spalte, empfohlen |
| `community` | Nutzer | nein | Warnhinweis „untrusted" |

Der Report zeigt drei Blöcke (Core / Curated / Community). Ein Upload protokolliert die verwendeten
Extensions mit Version und Item-Hashes – sonst ist der Lauf nicht nachvollziehbar.

## 2. Lebenszyklus

```
eingereicht
  → lauffähig        ≥3 Nutzer, ≥2 Modelle haben ihn ausgeführt
  → empfohlen        ★ ≥ 4,0 und breit getestet
  → curated          Auditor prüft Inhalt, Eindeutigkeit, Lizenz
  → core             optional, nur mit Kalibrierung über mehrere Modelle
```

Rückstufung automatisch bei `defekt`-Quote > 20 % oder wenn nur **ein** Modell besteht
(Verdacht auf Maßschneidern).

## 3. Struktur

```
extensions/<autor>/<name>/
  manifest.yaml
  items/*.yaml
  fixtures/          # optional (Goldbilder, Testdateien)
  README.md
  LICENSE
```

```yaml
id: com.example.somechannel/purebasic-io
version: 1.2.0
suite_range: ">=1.4,<2.0"      # harte Kompatibilität, keine stillen Brüche
requires: [pbcompiler]
safety: {exec: true, network: false, writes: ["tmp"]}
license: MIT
author: {name: "Some Channel", url: "https://…"}
items: [items/file-read.yaml]
```

## 4. Sicherheit

Extensions dürfen Code kompilieren und ausführen – das ist ein Supply-Chain-Risiko.

| Risiko | Maßnahme |
|---|---|
| Schadcode im Exec-Item | Temp-Jail, Timeout, kein Netzwerk, nur Interpreter aus `tools.yaml` |
| Prompt-Injection | Prompts sind Daten; Reports zitieren sie, führen sie nie aus |
| Zip-Bomb / Größe | 20 MB entpackt, max. 200 Dateien, keine Symlinks/absoluten Pfade |
| Fremde Binaries | nicht erlaubt (nur Quelltext/Prompts/Fixtures) |
| Unbekannter Autor | `--allow-untrusted` notwendig, Warnung im Report |
| Lizenzverstoß | `license` ist Manifestpflicht, Prüfung bei der Kuratierung |

Prompts-only-Extensions (ohne `exec`) laufen ohne Sonderfreigabe, weil sie nur Text senden.

## 5. Befehle

```bash
sanebench ext search purebasic
sanebench ext install <id|url|ordner> --allow-untrusted
sanebench run --extensions curated|all|none
sanebench ext rate <ext-id> <item-id> --vote useful|useless|broken|unfair
sanebench ext status <ext-id> [item-id]
sanebench ext submit <pfad>          # PR gegen die Registry
sanebench ext verify-index           # installierte Ordner gegen Registry prüfen
```

## 6. Feedback: „useless test" als Sensor, nicht als Richter

**Status: umgesetzt (Paket 12).** Persistenz in `sanebench/store.py` (Tabelle
`feedback`, `add_feedback`, `feedback_rows`), Auswertung in `sanebench/feedback.py`
(`vote_summary`, `objective_stats`, `evaluate`). Die Stimme ist an `run_id` +
Extension-Item gebunden; derselbe Nutzer zählt je Run und Item genau einmal
(`INSERT OR REPLACE`). Feedback verändert **keinen** Score.

| Feedback | Bedeutung | Auswirkung |
|---|---|---|
| `useful` | deckt eine echte Schwäche auf | Ranking ↑ |
| `useless` | prüft nichts / redundant | Ranking ↓ |
| `broken` | Musterlösung besteht nicht | `under_review` ab Quote > 20 % |
| `unfair` | mehrdeutig / verlangt verstecktes Wissen | Audit-Vorschlag |

Regeln gegen Missbrauch:
- Stimme nur nach **eigenem Lauf**, gebunden an `run_id` + Extension-Version.
- Eine Stimme pro Nutzer und Version; Gewicht nach Trust-Tier (community 0,3 / trusted 1,0).
- Mindestalter des Accounts, Burst-Erkennung (viele Stimmen in kurzer Zeit → Aussetzung).
- Anzeige als Verhältnis, nicht als Einzelzahl: `★ 4,1 · 12 nützlich · 3 nutzlos · 1 defekt`.
- **Kein Einfluss auf Scores** – nur Sichtbarkeit und Kuratierung.

## 7. Die Entscheidungsregel „2 von 2"

Ein Test ist nicht deshalb wertlos, weil ihn viele „nutzlos" finden – und nicht deshalb wertvoll,
weil er schwer ist. Deshalb zwei unabhängige Signale:

```
Community:  useless_ratio ≥ 0,5   (≥5 Stimmen, ≥3 verschiedene Nutzer)
Objektiv:   difficulty   > 0,95    (alle Modelle bestehen)
            ODER discrimination < 0,05   (trennt keine Modelle)
            ODER broken_ratio   > 0,2    (Musterlösung besteht nicht)
→ Status low_value: aus „empfohlen" und Standardfilter entfernt, Daten bleiben sichtbar
```

| Lage | Ergebnis |
|---|---|
| nur Community negativ | schlechteres Ranking, Status bleibt |
| nur objektiv gesättigt | Hinweis `saturated` |
| beides | `low_value`, nach 90 Tagen `deprecated` (ausführbar, nicht mehr im Bundle) |

## 8. Aufwand

| Teil | Tage |
|---|---|
| Format, Loader, `ext`-Befehle, Temp-Jail, Warnhinweise | 2 |
| Feedback/Rating, 2-von-2-Regel, Ranking, Anzeige | 1 |
| Registry (Index-JSON), Kuratierungs-Workflow | 1–2 |

Reihenfolge: nach Paket 6 (Publish/Leaderboard), weil Einreichung und Ratings dieselbe
Infrastruktur nutzen.

## 9. Umgesetzt (Paket 11)

Datei `sanebench/extensions.py`; Core-Suite bleibt unverändert. Eine Extension ist ein
Verzeichnis unter `extensions/<autor>/<name>/` mit `manifest.yaml`, `items/*.yaml`,
`README.md` und `LICENSE`.

Pflichtfelder (in Python validiert, kein `jsonschema`):

| Feld | Regel |
|---|---|
| `id` | `autor/name`, nur `[a-z0-9._-]` |
| `version` | SemVer grob `x.y.z` |
| `suite_range` | String, nur Syntaxprüfung (`>=1.4,<2.0`) |
| `license` | nicht leer |
| `author` | Mapping mit `name` |
| `items` | 1–20 relative `.yaml`/`.yml`-Pfade |
| `safety` | optional `{exec: bool, network: bool}`, Default `false` |

Regeln:

- Item-IDs werden zu `<autor>.<name>.<item-id>`, Kategorie zu `<autor>/<name>` –
  im Report getrennt sichtbar, **kein** Einfluss auf den Core-Score.
- `exec`-Items laufen nur mit `safety.exec: true` **und** `--allow-untrusted`;
  sonst erscheinen sie als `skipped` mit Grund.
- Kein Netzwerk, keine dynamischen Importe; Item-Pfade werden auf Path-Traversal
  geprüft. Fehlerhafte Extensions brechen den Lauf nicht ab (`skipped`).

```powershell
sanebench ext list --root extensions
sanebench ext validate extensions/example/purebasic-hello
sanebench run --extensions example/purebasic-hello --allow-untrusted
```

Beispiel: `extensions/example/purebasic-hello/` (Hallo-Konsole, `exec_compile` +
`exec_stdout`).

## 10. Registry, Installation und Einreichen (umgesetzt, Paket 11)

Die Registry ist eine **statische** Datei `registry/index.json` (später über GitHub Pages/raw
ausgeliefert). Es gibt keinen Serverbetrieb und keinen dynamischen Import.

```json
{
  "schema_version": 1,
  "extensions": [{
    "id": "example/purebasic-hello",
    "version": "0.1.0",
    "license": "MIT",
    "author": "SANEBench",
    "description": "Minimales Beispiel …",
    "url": "extensions/example/purebasic-hello",
    "sha256": "…",
    "safety": {"exec": true, "network": false}
  }]
}
```

| Befehl | Wirkung |
|---|---|
| `ext search [query] [--index …]` | Tabelle `id`, `version`, `license`, `exec` |
| `ext install <id\|url\|ordner>` | installiert nach `extensions/<autor>/<name>`, druckt Pfad + Hash |
| `ext submit <pfad>` | gibt JSON-Eintrag inkl. Hash/safety auf stdout aus (für PR) |
| `ext verify-index` | prüft installierte Ordner gegen alle Einträge, Exit 1 bei Abweichung |

**Hash:** `extension_digest()` (in `sanebench/extensions.py`) schreibt alle Dateien sortiert
als deterministisches ZIP (fester Zeitstempel, ohne Kompression) und bildet SHA-256 darüber.
Zeitstempel und Dateisystem-Reihenfolge ändern den Hash nicht; jede Inhaltsänderung schon.

**Installation aus ZIP** (`sanebench/registry.py`) prüft vor dem Entpacken: keine absoluten
Pfade, kein `..`, keine Laufwerksbuchstaben/`:`-Pfade, keine Symlinks, keine Verschlüsselung,
max. 20 MB entpackt und max. 200 Dateien. Ein gemeinsamer Top-Level-Ordner (GitHub-ZIP) wird
entfernt. Erst nach erfolgreicher `extensions.load_extension`-Validierung wandert der Ordner
an seinen Zielpfad; sonst bleibt nichts zurück. Bei Registry-IDs werden zusätzlich Version und
SHA-256 gegen den Eintrag geprüft. `--allow-untrusted` bestätigt nur den exec-Hinweis – die
Installation selbst ist immer erlaubt, ausgeführt wird ohne Freigabe nichts.

**Workflow für einen PR**

1. Extension unter `extensions/<autor>/<name>/` anlegen und `ext validate` ausführen.
2. `sanebench ext submit extensions/<autor>/<name> --description "…"` → JSON.
3. Eintrag in `extensions` von `registry/index.json` einsortiert einfügen.
4. `sanebench ext install <id>` in einem frischen `--root` testen und
   `sanebench ext verify-index` laufen lassen.
5. PR mit Manifest, Items, Lizenz und dem neuen Index-Eintrag stellen; Review prüft Inhalt,
   Eindeutigkeit und Lizenz. Kein Server, keine automatische Veröffentlichung.
