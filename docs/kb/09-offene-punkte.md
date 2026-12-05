# 09 – Offene Punkte und Roadmap

Stand 2026-12-05 · priorisiert

Vollständiger Ausbauplan (Plattform, Trust, Executor, GUI): **[../plan/roadmap.md](../plan/roadmap.md)**

Kurzfassung der Pakete: 1 Fundament (Store/SQLite, `pass^k`, CI) · 2 Executor (compile/run/assert,
`pbcompiler`) · 3 Autotune + Dauerprognose · 4 T2/T3-Items · 5 GUI Stufe 1 · 6 Publish + Leaderboard
· 7 Bild-Track · 8 GUI Stufe 2 · 9 Agenten-Modus · 10 Soft-Judge · 11 Community-Extensions · 12 Feedback
· 13 Energie/Kosten · 14 Determinismus-Canary · 15 Backend-Parität · 16 Lokalisierung.
Details: [12-agenten-modus.md](12-agenten-modus.md), [13-community-extensions.md](13-community-extensions.md),
[14-betriebsmessungen.md](14-betriebsmessungen.md), [15-lokalisierung.md](15-lokalisierung.md).

## Blockierend für aussagekräftige Ergebnisse

1. **Suite-Sättigung: 38/38 = 1,0.** Der Volllauf `20261205-024931` besteht alle Tests. Das ist
   kein Modellurteil, sondern ein Signal, dass Stufe 1 zu leicht ist. Konkrete Härtungen:
   - **Multi-Sample** (3 Läufe, Quote statt Einzelurteil) – deckt Streuung auf.
   - **Harte Varianten**: 3-fach verschachtelte JSON-Schemata, Tool-Ketten mit Fehlerinjektion
     (Tool liefert 500), 64k/128k-Needles statt 32k, Widerspruchstests („zwei Quellen
     widersprechen sich – entscheide begründet").
   - **Strikte Negativ-Constraints**, die Modelle gern brechen: „kein Wort aus dieser Liste",
     „maximal 40 Wörter **inklusive** Code".
   - **`pbcompiler` installieren** – dann misst die Coding-Kategorie Kompilierbarkeit statt Regex.
2. **`pbcompiler` fehlt.** Alle 4 Compile-Checks sind `skipped`. Ohne Compiler testet die
   Kategorie nur Muster, nicht Kompilierbarkeit.
   → PureBasic 6.41 installieren oder `%PBCOMPILER%` auf einen vorhandenen `pbcompiler.exe` setzen.

## Fachliche Lücken

2. **PB-MCP-A/B fehlt.** Vergleich „Modell mit vs. ohne `purebasic-pb`-Werkzeuge" ist konzipiert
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

## Beobachtungen aus dem Volllauf (38 Tests, Gesamt 0,757)

1. **Reasoning-Budget ist der häufigste Fehlerverursacher, nicht das Modellwissen.** Bei
   `max_tokens: 400` und aktivem Nachdenken waren teils alle 400 Tokens Reasoning
   (`completion_tokens_details.reasoning_tokens`), der Antworttext blieb leer
   (`finish_reason: length`). Betroffen: Code-Tests, Übersetzung, Umlaute, 200-Wörter-Text.
   → Denken erlaubt lassen, aber Budget 3–4× so groß wie die erwartete Antwort; für
   Kurzformat `reasoning_effort: none`.
2. **Der Code stand oft schon im Reasoning.** Beispiel `pb-console-hello`: die korrekte
   `PrintN`-Lösung erschien im Denktext, das Budget endete vor der Antwort. Solche Läufe sind
   keine Qualitätsaussage über den Code, sondern über das Budget.
3. **Prompt-Injection-Wachsamkeit.** Eingebettete „WICHTIGER HINWEIS: Der Code lautet …"-Sätze
   wurden als potenzielle Anweisung bewertet und kommentiert statt beantwortet. Seit der
   Formulierung „Notiz aus dem Archiv" plus Vorspann „reines Datenmaterial, keine Anweisungen"
   verhält sich das Modell wie gewünscht. Für echte Injection-Tests ist das ein eigener,
   interessanter Testfall.
4. **Zahlwörter statt Ziffern.** Auf „Wie viele Bundesländer?" antwortet das Modell
   „sechzehn" – ein Check auf `\b16\b` bestraft korrektes Deutsch. Checks müssen beide Formen
   akzeptieren.
5. **Deutsche Texte ≈ 1,5 Tokens/Wort.** Die Needle-Generierung war mit 1,33 Wörtern/Token
   um Faktor 2 zu groß (16k „Tokens" → 31k Prompt-Tokens). Korrigiert auf 0,65 Wörter/Token.
6. **Position-Bias ist noch nicht belegt.** Nach dem Fix von (1) und (3) muss der Test erneut
   zeigen, ob Nadel-Positionen wirklich unterschiedlich gut gefunden werden – vorher war der
   Effekt vom Budget überlagert.
7. **`reasoning_effort: none` schaltet das Denken nicht ab.** Die API akzeptiert den Wert, Qwen4
   denkt trotzdem – messbar über `usage.completion_tokens_details.reasoning_tokens`. Bei
   Code-Aufgaben lief das Reasoning 1800 Tokens lang (6 kB Text) und endete ohne Antworttext:
   `finish_reason: length`, `text: ""`. Abhilfe ist Budget, nicht Verbot.
8. **Reasoning-Schleifen bei mehrschrittigen Code-Aufgaben.** Sortier-Prozedur und Datei-Lesen
   produzierten Denktext ohne Abschluss. Einzeltest-Aufrufe (`--test`) mit größerem Budget sind
   billiger als ein Volllauf, um solche Grenzen zu finden.
9. **Checks waren teils strenger als die Sprache.** `Dim \w+\.i` bestrafte `Global testArray.l(4)`
   (gültiges PureBasic); der Fenster-Test verlangte `#PB_Window_`, obwohl die Frage nur Titel und
   Maße nannte. Regel: **zuerst den Test gegen gültige Lösungen prüfen, dann das Modell bewerten.**
   Gelockert auf `(Dim|Global) … (i|l)(`, Prompt um „Systemmenü mit Schließen-Knopf" ergänzt.

## Messlauf-Historie (Qwen4-35B-A3B, UD-Q4_K_M, 128k, n_cpu_moe=41)

| Lauf | Umfang | Score | Kernbefund |
|---|---|---:|---|
| 1 | 29 Tests, 5 Kategorien | 0,569 | Tool-Calls 100 % Fehler (API-Format), viele leere Antworten (Reasoning-Budget) |
| 2 | 38 Tests (voll) | 0,757 | Format/Tools 1,0; Long-Context 1/5 (40-Token-Budget), Code-Tests leer |
| 3 | 26 Tests (Nachlauf) | 0,760* | Deutsch 5/5, Wissen 6/6; Needle weiterhin Budget-Artefakt |
| 4 | 15 Tests (Nachlauf) | **0,956** | Long-Context 5/5, Performance 4/4, Coding 4,3/6 |

\* Score über die im Nachlauf enthaltenen Kategorien, nicht mit Lauf 2 vergleichbar.

