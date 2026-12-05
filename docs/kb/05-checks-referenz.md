# 05 – Check-Referenz

Stand 2026-12-05 · Quelle: `sanebench/checks.py` (`run_check`)

## YAML-Syntax

```yaml
tests:
  - id: eindeutige-id            # Pflicht, wird Dateiname (raw/<kat>/<id>.json)
    weight: 1.0                   # optional, aktuell nur dokumentarisch
    prompt: |                     # oder generate: {type: needle, ...}
      …
    system: |                     # optional
      …
    params:                       # wird 1:1 in den Chat-Request gegeben
      temperature: 0
      max_tokens: 300
      reasoning_effort: none      # none|minimal|low|medium|high|max|xhigh
    tools: [...]                  # optional (Suite-Ebene: gilt für alle Tests)
    checks:
      - json_schema: {...}
      - not_contains: '```'
```

`max_tokens` und `temperature` haben Defaults (400 / 0.0).

> **`agentic` ist kein Check.** Das Item-Feld `agentic: {max_subtasks, max_rounds}` erzeugt die
> Modellantwort erst (Plan → Worker → Integration) und übergibt den integrierten Text an die
> normalen Checks (`exec_compile`, `exec_run`, `image_spec`, …). Die Metriken (`calls`, `tokens`,
> `rounds`, `degraded`, Plan) stehen in `summary.json` unter `results[].agentic`, zählen aber nicht
> in Score/`overall`. Details: `docs/kb/12-agenten-modus.md`, Abschnitt 6.

## Check-Typen

| Check | Argument | Bestanden wenn |
|---|---|---|
| `contains` | Regex | Muster (case-insensitive, DOTALL) trifft |
| `not_contains` | Regex | Muster trifft **nicht** |
| `regex` | Regex | Muster trifft (case-sensitive, DOTALL) |
| `not_regex` | Regex | Muster trifft nicht |
| `starts_with` / `ends_with` | String | Antwort beginnt/endet damit |
| `max_words` / `min_words` | int | Wortzahl (Unicode-Wörter) |
| `max_sentences` | int | Satzanzahl (Split an `.`, `!`, `?`) |
| `exact_count` | `{value, count}` | Vorkommen exakt |
| `json_parse` | `true` | Irgendwo in der Antwort steht valides JSON |
| `json_schema` | Schema | valides JSON **und** Schema erfüllt |
| `json_field` | `{path, equals\|min\|contains}` | Feldwert-Bedingung |
| `lang` | 0…1 | deutscher Stopword-Anteil ≥ Schwelle |
| `umlauts_ok` | `true` | keine „ae/oe/ue"-Ersatzschreibung (heuristisch) |
| `tool_call` | `{name, required_args, args}` | Tool-Call mit Name/Argumenten |
| `no_tool_call` | `true` | kein Tool-Call |
| `purebasic_compile` | `true` | Code kompiliert mit `pbcompiler` (sonst `skipped`) |
| `exec_compile` | `true` | Exec-Kontext: Code kompiliert (sonst `skipped`) |
| `exec_run` | `{exit_code: 0}` | Exec-Kontext: Prozess endet mit erwartetem Code |
| `exec_stdout` | Regex | Muster in der Konsolenausgabe |
| `exec_stderr_empty` | `true` | stderr ist leer |
| `exec_artifact` | `{name}` | Artefakt wurde erzeugt (Hash vorhanden) |
| `image_spec` | Spec-Dict inkl. `file` | PNG-Artefakt erfüllt Canvas/Hintergrund/Proben/Formen/`coverage`/`regions`; Pillow fehlt → `skipped` |
| `html_page` | `{require?: [...]}` | vollständige Seite (`<html`/`<!doctype`), `<canvas` mit `id` oder `width`/`height`, Inline-`<script>`; keine externen Ressourcen (`<script src=`, `<link href=`, `http(s)://`, `fetch(`, `import(`-URL) |
| `html_js_syntax` | `true` | Inline-`<script>`-Blöcke sind syntaktisch valides JavaScript (`node --check`, führt nichts aus); ohne `node` `skipped` |
| `voxel_structure` | `{min_loops: 2, required_tokens: ["voxel"]}` | Schleifen/`forEach` ≥ `min_loops` **oder** `layers`/`ebenen`-Variable; alle `required_tokens` kommen vor (case-insensitiv, bewusst weich) |
| `image_exists` | `true` (Pfad aus Kontext) | Datei existiert, > 100 Bytes, gültige PNG-Signatur |
| `image_similarity` | `{min_ssim: 0.85}` | Ähnlichkeit zur `reference` ≥ Schwelle; ohne Referenz `skipped` |
| `silhouette_iou` | `{min_iou: 0.8}` | IoU der 3D-Silhouetten zur `reference` ≥ Schwelle; ohne Referenz `skipped` |
| `metrics` | `true` | immer „bestanden", liefert nur Messwerte ins Detail |

## Unterstütztes JSON-Schema (Teilmenge)

`type` (auch Liste), `required`, `properties`, `additionalProperties: false`, `items`,
`enum`, `const`, `minimum`, `maximum`, `minLength`, `maxLength`, `minItems`, `maxItems`, `pattern`.

Bewusst **nicht** unterstützt: `oneOf`/`anyOf`/`$ref`/`format`. Für die Testfälle reicht die
Teilmenge; fehlt etwas, ist eine Erweiterung in `_schema_errors` billiger als eine
Schema-Bibliothek als Abhängigkeit.

## Werkzeugabhängige Checks

| Check | Voraussetzung | Fallback |
|---|---|---|
| `purebasic_compile` | `pbcompiler.exe` (ENV `PBCOMPILER` oder Standardpfade) | `skipped`, zählt nicht in den Score |
| `exec_compile` / `exec_run` | `exec`-Block + Runtime (`pbcompiler`, `node`) | `skipped`, zählt nicht in den Score |
| `html_js_syntax` | `node` im `PATH` | `skipped`, zählt nicht in den Score |

## Geplante Executor-Checks (`exec`-Block, siehe `docs/plan/roadmap.md`)

| Check | Bedeutung |
|---|---|
| `exit0` | Prozess endet mit Code 0 innerhalb des Timeouts |
| `stdout` | Regex/Substring in der Konsolenausgabe |
| `image_spec` | Render-Artefakt erfüllt die Spec (Canvas, Hintergrund, Proben, Flächenanteil) |
| `image_ssim` | SSIM ≥ Schwelle gegen das versionierte Goldbild |
| `vlm_rubric` | VLM beantwortet Rubric-Fragen zum Artefakt (nur als Zusatzurteil) |

Grundsatz: **ausführbar vor Regex** – ein Test, der kompiliert und läuft, ist stärker als ein
Mustervergleich. Details: `11-visuelle-tests.md`.

## Fallstricke

1. **`not_contains` ist case-insensitive.** `not_contains: 'Paris'` schlägt auch bei korrektem
   `PARIS` fehl. Wenn Groß-/Kleinschreibung Teil des Tests ist, `not_regex` mit `(?-i)` nutzen.
2. **Reasoning frisst das Token-Budget.** Bei Qwen4 gehen bei kleinen `max_tokens` alle Tokens
   ins Nachdenken → `finish_reason: length`, `text` leer. `reasoning_effort: none` dämpft das
   nur, es schaltet es nicht ab (gemessen: 40 Reasoning-Tokens bei `none`). Deshalb: Budget
   großzügig (Kurzformat 300–640, Code 1200+) und im Report `completion_tokens_details.reasoning_tokens`
   prüfen, bevor ein Fail als Modellschwäche gelesen wird.
3. **Regex-Anker** gelten für die gesamte Antwort inkl. Whitespace – `^\s*OK\s*$` statt `^OK$`.
4. **Check-Namen sind exakt** – ein Tippfehler wird als `skipped` gewertet (sichtbar im Report).
