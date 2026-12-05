# 15 – Lokalisierung

Stand: 2026-12-05 · Status: **Paket 16 abgeschlossen inkl. GUI-Umschalter**

Ziel: SANEBench ist auf GitHub für ein internationales Publikum nutzbar. Deutsch bleibt die
Entwicklungssprache, Englisch wird die Standardsprache der Veröffentlichung.

## 1. Zwei getrennte Dinge

| Ebene | Was wird übersetzt | Wie |
|---|---|---|
| **Produkt** | CLI-Ausgaben, GUI, Reports, Fehlermeldungen, Docs | Sprachkataloge |
| **Testinhalte** | Prompts, Systemanweisungen, Check-Beschreibungen | **Item-Varianten**, keine Übersetzung |

Ein Test, der ins Englische übersetzt wird, ist ein **anderer Test** – Tokenisierung, Idiome und
Schwierigkeit ändern sich. Deshalb: gleiche Capability, gleicher Tier, `lang: de|en`, getrennte Items.

## 2. Sprachkataloge

```
locales/
  de.json     # Referenz (Entwicklung)
  en.json
```

```json
{
  "cli.run.start": "Lade {model} mit {ctx} Kontext …",
  "report.score": "Gesamtwertung",
  "check.json_schema.fail": "Pflichtfeld '{field}' fehlt"
}
```

- Auflösung: `--lang en` > `SANEBENCH_LANG` > `config.yaml` > Systemsprache > `en`
- Fehlender Schlüssel: Fallback auf `en`, Warnung im `--verbose`-Modus (kein Absturz)
- Check-Details bleiben sprachneutral im JSON (`code: json_schema`, `params: {field: alter}`) und
  werden erst bei der Ausgabe übersetzt – so bleiben Rohdaten und Vergleiche unabhängig von der UI-Sprache

## 3. Dokumentation

| Dokument | Deutsch | Englisch |
|---|---|---|
| README | ja | **primär** (GitHub) |
| USER_GUIDE | ja (PDF) | ja (PDF) |
| KB | ja (intern) | nein (bewusst) |
| Roadmap | ja | Kurzfassung |

PDF-Erzeugung bleibt `tools/build_docs.py`; pro Sprache ein Aufruf.

## 4. GUI

Sprachumschalter in der Navigation jeder Seite (`DE` / `EN`), sofort wirksam (kein Neustart).
Auflösung pro Request: `?lang=de|en` > Cookie `sanebench_lang` > `SANEBENCH_LANG` > `en`.
`?lang=…` setzt das Cookie (`Path=/; SameSite=Lax`); ein ungültiger Wert wird ignoriert.
Die JSON-API unter `/api/...` bleibt sprachneutral, `?lang` ändert dort nichts.
Zahlen- und Datumsformate folgen der Sprache (`de-DE` vs. `en-US`), Währungen bleiben explizit
(`€` vs. `$` mit Quelle).

## 5. Reihenfolge der Einführung

1. Katalog-Gerüst + `--lang` (1 Tag)
2. Alle CLI-/Report-Strings extrahieren, EN übersetzen (0,5–1 Tag)
3. EN-README + EN-USER_GUIDE + PDF (0,5 Tag)

## 6. Fallstricke

- **Keine Übersetzung von Test-Prompts** „mal eben" – das verändert Ergebnisse.
- Zahlen in Checks (z. B. `sechzehn` vs. `16`) sind sprachabhängig: Checks müssen beide Formen
  akzeptieren oder sprachspezifisch sein.
- Emojis/Symbole in Reports können in PDF-Fonts fehlen – im PDF-Export prüfen.
- Übersetzte Fehlermeldungen dürfen keine maschinenlesbaren Codes ersetzen (`error.code` bleibt stabil).
