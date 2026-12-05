# 06 – PureBasic

Stand 2026-12-05

## Warum PureBasic in einer Modell-Test-Suite?

PureBasic (6.41, Fantaisie Software) ist eine **Nischensprache** mit kleiner Trainingsdatenmenge.
Modelle raten API-Namen, erfinden Befehle oder liefern C nachempfundenen Code. Genau das macht
sie zum harten Testfall für Code-Qualität: Was hier stimmt, stimmt meistens auch in Mainstream-
Sprachen – umgekehrt gilt das nicht.

## Compiler-Check

`ai_testsuite/checks.py::find_pbcompiler` sucht in dieser Reihenfolge:

1. `%PBCOMPILER%`
2. `C:\Program Files\PureBasic\Compilers\pbcompiler.exe`
3. `C:\Program Files (x86)\PureBasic\Compilers\pbcompiler.exe`
4. `C:\PureBasic\Compilers\pbcompiler.exe`
5. `pbcompiler` im `PATH`

**Status:** auf diesem System aktuell **nicht installiert** → alle Compile-Checks werden
`skipped`. Der Testaufruf:

```
pbcompiler /CONSOLE /OUTPUT=<temp>\check.exe <temp>\check.pb
```

Bestanden = Exitcode 0 und kein `error` in der Ausgabe. Timeout 120 s.

### Was der Check *nicht* prüft

- Laufzeitverhalten (nur Kompilierung).
- GUI-Programme: mit `/CONSOLE` kompilieren `OpenWindow`-Programme zwar, aber ein Test der
  Threads/Eventloop ist damit nicht möglich.
- Ob der Code das *Richtige* tut – dafür bräuchte es Testfälle pro Aufgabe (später:
  generierte Programme gegen erwartete Ausgabe laufen lassen).

## Schreibweisen, die Modelle oft falsch machen

| Falsch (typisch) | Richtig |
|---|---|
| `PrintLn` / `printf` | `PrintN(...)` oder `Print(...)` |
| `for (i=0; i<n; i++)` | `For i = 0 To n - 1 … Next` |
| `int *ptr` / `malloc` | `*ptr.Integer = AllocateMemory(SizeOf(Integer))` |
| `FreeMemory` und danach weiter nutzen | nach `FreeMemory` ist der Zeiger ungültig (Use-after-free) |
| `#PB_Window_SizeGadget` fehlt | `OpenWindow(0, x, y, w, h, "Titel", #PB_Window_SystemMenu \| #PB_Window_ScreenCentered)` |
| typisierte Variablen vergessen | Suffixe: `.i`, `.s`, `.f`, `.d`, `*ptr.Integer` |

## Geplante A/B-Messung: mit und ohne PB-MCP

Die Suite soll identische Coding-Tests zweimal fahren:

| Variante | Aufbau |
|---|---|
| **ohne MCP** | nur Prompt + Modellwissen |
| **mit MCP** | Modell darf `purebasic-pb`-Werkzeuge nutzen: `pb_search` (Befehlssuche), `pb_get` (exakte Syntax), `pb_check_names` (Namen/ Konstanten prüfen), `pb_check` (Code validieren), `pb_run` (begrenzter Konsolentest) |

Messgrößen: Anteil kompilierender Programme, Anzahl falscher API-Namen, Tokens/Zeit bis zur
Lösung, Anzahl Tool-Aufrufe. Erwartung: MCP senkt API-Fehler deutlich, kostet aber Latenz und
Kontext – die Suite soll das beziffern, nicht behaupten.

Technisch offen: Die MCP-Anbindung muss über Studio laufen (`/api/mcp/servers`, Chat mit
Server-IDs), nicht über die Suite. Siehe `09-offene-punkte.md`.

## Praxis-Hinweis

Der PureBasic-6.41-Bestand ist im MCP-Server dieses Rechners dokumentiert (Befehle, Syntax,
Konstanten). Für Testfälle gilt: **jede erwartete API muss gegen die Doku geprüft sein**, sonst
bestraft der Test korrektes Modellverhalten.
