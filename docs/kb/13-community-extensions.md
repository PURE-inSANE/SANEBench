# 13 – Community-Extensions und Feedback

Stand: 2026-12-05 · Status: **konzipiert** (Roadmap Paket 11/12)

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
| Zip-Bomb / Größe | 10 MB Limit, Datei- und Item-Anzahl begrenzt |
| Fremde Binaries | nicht erlaubt (nur Quelltext/Prompts/Fixtures) |
| Unbekannter Autor | `--allow-untrusted` notwendig, Warnung im Report |
| Lizenzverstoß | `license` ist Manifestpflicht, Prüfung bei der Kuratierung |

Prompts-only-Extensions (ohne `exec`) laufen ohne Sonderfreigabe, weil sie nur Text senden.

## 5. Befehle

```bash
ai-testsuite ext search purebasic
ai-testsuite ext install <id> --allow-untrusted
ai-testsuite run --extensions curated|all|none
ai-testsuite ext rate <id> --useful|--useless|--broken|--unfair
ai-testsuite ext submit <pfad>          # PR gegen die Registry
```

## 6. Feedback: „useless test" als Sensor, nicht als Richter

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
            ODER redundancy    > 0,9     (Duplikat eines bestehenden Items)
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
