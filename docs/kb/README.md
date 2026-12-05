# Wissensdatenbank – SANEBench

Kuratierte, überprüfte Notizen zum Projekt. Jede Datei hat ein Thema, einen Stand und eine
Quelle (gemessen / aus Dokumentation / Annahme). **Nur Fakten aufnehmen, die im Projekt
verifiziert wurden** – Vermutungen gehören nach `09-offene-punkte.md`.

| Datei | Inhalt | Stand |
|---|---|---|
| [01-umgebung.md](01-umgebung.md) | Hardware, Pfade, Python, Git, Rechte | 2026-12-05 |
| [02-unsloth-studio-api.md](02-unsloth-studio-api.md) | Endpunkte, Auth, Offload-Felder, Fallstricke | 2026-12-05 |
| [03-modelle-und-performance.md](03-modelle-und-performance.md) | Modelle, Quants, Messwerte | 2026-12-05 |
| [04-testsuite-architektur.md](04-testsuite-architektur.md) | Aufbau, Datenfluss, Erweiterung | 2026-12-05 |
| [05-checks-referenz.md](05-checks-referenz.md) | Alle Check-Typen + YAML-Syntax | 2026-12-05 |
| [06-purebasic.md](06-purebasic.md) | PureBasic 6.41, Compiler-Check, MCP | 2026-12-05 |
| [07-entscheidungen.md](07-entscheidungen.md) | Architektur-Entscheidungen (ADR) | 2026-12-05 |
| [08-runbook.md](08-runbook.md) | Betrieb: starten, laden, testen, Fehler | 2026-12-05 |
| [09-offene-punkte.md](09-offene-punkte.md) | Bekannte Lücken, Roadmap | 2026-12-05 |
| [10-benchmark-plattform.md](10-benchmark-plattform.md) | Trust, Reproduktion, Meldungen, Rollen, Veröffentlichung | 2026-12-05 (Publish-Bundle umgesetzt, Leaderboard offen) |
| [11-visuelle-tests.md](11-visuelle-tests.md) | 2D/3D-Prüfung, `spec.json`, Goldbild-Grenzen | 2026-12-05 (2D umgesetzt, 3D offen) |
| [12-agenten-modus.md](12-agenten-modus.md) | Agent als Operator/Deuter, Judge-Flags, Grenzen | 2026-12-05 (Paket 9/10 umgesetzt) |
| [13-community-extensions.md](13-community-extensions.md) | Community-Tests, Feedback, 2-von-2-Regel, Sicherheit | 2026-12-05 (Paket 11/12 umgesetzt) |
| [14-betriebsmessungen.md](14-betriebsmessungen.md) | Energie/Kosten, Determinismus-Canary, Backend-/Harness-Parität | 2026-12-05 (13/14 umgesetzt, 15 teilweise) |
| [15-lokalisierung.md](15-lokalisierung.md) | Sprachkataloge, Item-Varianten, EN-Dokumentation | 2026-12-05 (Grundgeruest umgesetzt) |

Umsetzungsplan: [../plan/roadmap.md](../plan/roadmap.md)

## Konventionen

- **Code-Referenzen** als `datei:zeile` oder Funktionsname, nicht als Zeilennummer allein.
- **Messwerte** immer mit Umgebung (GPU, Quant, Kontext, Offload).
- **Änderung am System** (Installation, Registry, Aufgabe) im Runbook dokumentieren.
- Bei Widerspruch zur offiziellen Doku gilt die eigene Messung – mit Datum.

## Schnelleinstieg

Siehe [HandOver.md](../../HandOver.md) im Projektwurzelverzeichnis.
