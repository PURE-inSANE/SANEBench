# Methodik

## Grundsätze

1. **Deterministisch vor Geschmack.** Jeder Test hat maschinell prüfbare Checks (Regex, JSON-Schema,
   Zählungen, Compilerlauf). Freitext-Bewertung durch ein Richtermodell ist bewusst nicht Teil von v1 –
   sie ist teuer, selbst fehleranfällig und nicht reproduzierbar.
2. **`temperature: 0` als Default.** Abweichungen davon sind pro Test explizit erlaubt (Kreativitätstests),
   damit Ergebnisse zwischen Läufen vergleichbar bleiben.
3. **Kontext ist Teil des Tests.** Long-Context-Tests generieren ihren Prompt zur Laufzeit
   (`generate: {type: needle, tokens, position}`), damit dieselbe Suite bei 16k-, 64k- und 128k-Kontext läuft.
4. **Übersprungene Checks zählen nicht.** Fehlt z. B. `pbcompiler`, wird der Compile-Check als `skipped`
   markiert und aus der Wertung genommen – ein fehlendes Werkzeug darf kein Modell schlechter machen.
5. **Rohdaten bleiben erhalten.** `results/<run>/raw/<kategorie>/<test>.json` enthält Prompt, Antwort,
   Reasoning, Tool-Calls, Usage und jede Check-Begründung. Reports werden daraus neu gebaut.

## Score

- Pro Test: `bestandene Checks / gewertete Checks` (0…1). Tests ohne gewertete Checks haben `score: null`.
- Pro Kategorie: Mittel der Test-Scores.
- Gesamt: Mittel über alle Tests mit Score.

## Was die Kategorien aufdecken

| Kategorie | Typischer Modellfehler |
|---|---|
| instruction-format | Zusatzprosa, Codeblöcke um JSON, „höfliche" Einleitungen, falsche Anzahl Elemente |
| tool-calling | Tool-Call statt Antwort, erfundene Tools, fehlende Pflichtargumente, falsche Enums |
| coding | nicht kompilierbarer Code, falsche API-Namen (typisch bei Nischensprachen wie PureBasic) |
| long-context | Needle in der Mitte vergessen, erfundene Codes, Positions-Bias |
| german | Anglizismen, fehlende Umlaute, „du" statt „Sie" |
| knowledge | erfundene Quellen, falsche Zahlen, fehlende Selbstzweifel |
| performance | TTFT-Ausreißer, Prefill-Einbrüche durch CPU-Offload |

## Ergänzungen (geplant)

- **PureBasic mit/ohne PB-MCP:** gleicher Test, einmal ohne Werkzeuge, einmal mit `purebasic-pb`-MCP
  (Suche, Syntaxprüfung, Compile). Messgröße: Anteil kompilierender Programme und Anzahl API-Fehler.
- **Richtermodell** nur für Aufgaben ohne prüfbares Ziel (z. B. Qualität einer Erklärung),
  mit festem Rubric und doppelter Bewertung.
- **Prefill-Benchmark** mit definierten Tokenzahlen über `cache_type_kv`-Varianten.
