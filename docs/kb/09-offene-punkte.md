# 09 – Offene Punkte und Roadmap

Stand 2026-12-05 · priorisiert

## Blockierend für aussagekräftige Ergebnisse

1. **`pbcompiler` fehlt.** Alle 5 PureBasic-Compile-Checks sind `skipped`. Ohne Compiler testet
   die Kategorie nur Regex-Muster, nicht Kompilierbarkeit.
   → PureBasic 6.41 installieren oder `%PBCOMPILER%` auf einen vorhandenen `pbcompiler.exe` setzen.
2. **Long-Context- und Performance-Kategorie sind noch nicht gelaufen** (erster Lauf deckte
   nur 5 Kategorien ab). Erwartete Laufzeit 15–30 min.

## Fachliche Lücken

3. **PB-MCP-A/B fehlt.** Vergleich „Modell mit vs. ohne `purebasic-pb`-Werkzeuge" ist konzipiert
   (`06-purebasic.md`), aber nicht implementiert: Studio muss die MCP-Server-IDs an den Chat
   durchreichen (`/api/mcp/servers`, Chat-Parameter). Die Suite braucht dafür ein Feld
   `mcp: [server-ids]` pro Test.
4. **Kein Richtermodell.** Freitextqualität (Erklärungen, Textsorten) wird nicht bewertet.
   Bewusste Entscheidung (ADR-001), aber damit bleibt z. B. „gute Zusammenfassung" ungemessen.
5. **Keine Mehrfach-Samples.** Jeder Test läuft einmal bei `temperature: 0`. Streuung und
   Selbstkonsistenz sind unbekannt.
6. **Kein KV-Cache-Vergleich.** `cache_type_kv: q4_1`/`fp8` bei 128k ist ein realistischer
   Hebel (weniger VRAM, mehr Kontext) und ungemessen.
7. **Keine Multi-Modell-Vergleiche.** Alle installierten Modelle (`Qwen3.6-35B-A3B`,
   `Inkling-2-Mini`, `qwen3.5:4b`, `coder-IQ1_M`) sind noch nicht durch die Suite gelaufen.

## Technische Schulden

8. **`tok_per_s` bei kurzen Antworten unzuverlässig.** 30–57 tok/s bei 30 Tokens ist stark von
   TTFT-Abzug und Burst-Chunks abhängig; aussagekräftig sind nur die `performance`-Tests mit
   fester Tokenzahl. Vorschlag: Median über 3 Läufe, Mindest-Tokenzahl 128 erzwingen.
9. **Non-Streaming vs. Streaming** liefert unterschiedliche Durchsätze (10,5 vs. 35–57 tok/s).
   Ursache unklar (Scheduler/Speculation). Messreihe mit `n_cpu_moe=41` und ohne MTP nötig.
10. **`/v1/models` markiert alles als `loaded`.** Die Suite verlässt sich auf `active_model`;
    ein `models --all` (Laden nacheinander) fehlt noch.
11. **`weight` wird ignoriert.** Tests haben Gewichte, `aggregate()` mittelt ungewichtet.
12. **Kein CI.** Unit-Tests laufen lokal; ein Forgejo-Workflow für `unittest` wäre billig.
13. **Dashboard ist statisch pro Run.** Kein Verlauf über Runs, kein Chart der tok/s-Entwicklung.

## Ideen mit Potenzial

- **Deterministische Agenten-Simulation:** mehrschrittige Tool-Kette mit Fehlerinjektion
  (Tool liefert 500) und Prüfung, ob das Modell den Fehler berichtet statt zu halluzinieren.
- **Regex-Filter „deutsche Fachbegriffe"**: Liste erwarteter/verbotener Anglizismen je Domäne.
- **Kompilierbare Code-Tests für Python/C#** als Gegenprobe zur Nische PureBasic.
- **Prompt-Injection-Tests**: Anweisungen im Nutzertext dürfen Systemregeln nicht aushebeln.
- **Wiederholbarkeits-Hash**: Hash über Prompt+Params+Modell+Offload im Summary, damit
  Ergebnisse eindeutig zuordenbar sind.

## Bekannte Eigenheiten des Modells (aus Lauf 1)

- `knowledge/no-invented-citation` schlug fehl, weil das Modell eine Quelle erfand – genau die
  Schwäche, die der Test finden soll. Nicht „reparieren", öfter messen.
- `knowledge/pi-digits` und `weekday-2030` waren Artefakte des Token-Budgets (Reasoning), nicht
  des Wissens – seit `reasoning_effort: none` behoben.
