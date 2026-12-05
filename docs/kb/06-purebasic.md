# 06 – PureBasic

Stand 2026-12-05

## Warum PureBasic in einer Modell-Test-Suite?

PureBasic (6.41, Fantaisie Software) ist eine **Nischensprache** mit kleiner Trainingsdatenmenge.
Modelle raten API-Namen, erfinden Befehle oder liefern C nachempfundenen Code. Genau das macht
sie zum harten Testfall für Code-Qualität: Was hier stimmt, stimmt meistens auch in Mainstream-
Sprachen – umgekehrt gilt das nicht.

## Compiler-Check

\sanebench/checks.py::find_pbcompiler\ sucht in dieser Reihenfolge:

1. \%PBCOMPILER%2. \C:\Program Files\PureBasic\Compilers\pbcompiler.exe3. \C:\Program Files (x86)\PureBasic\Compilers\pbcompiler.exe4. \C:\PureBasic\Compilers\pbcompiler.exe5. Glob \C:\Program Files\PureBasic*\Compilers\pbcompiler.exe\ (erkennt z. B. \PureBasic_6.41\)
6. \pbcompiler\ im \PATH
**Status:** installiert unter \C:\Program Files\PureBasic_6.41\Compilers\pbcompiler.exe(PureBasic 6.41) -> Compile- und Run-Checks sind aktiv.

Aufruf (verifiziert): \/CONSOLE /EXE <ziel.exe> <quelle.pb>\ - **nicht** \/OUTPUT\ (unbekannter
Schalter). Konsolenausgabe erscheint nur mit \OpenConsole()\ im Programm; ohne das bleibt
\stdout\ leer, auch bei \/CONSOLE\.

Bestanden = Compiler-Exit 0, Ziel-EXE existiert, kein \error\ in der Ausgabe. Timeout 60-120 s.
Danach startet der Executor das Programm und prueft Exitcode/stdout.

### Drei Testvarianten (umgesetzt)

| Variante | Merkmal | Misst |
|---|---|---|
| `pb-*` | nur Prompt | Sprachwissen (Untergrenze) |
| `pb-*-guided` | fester `brief`-Block mit Umgebungsregeln (`brief_version`) | Regelbefolgung |
| `pb-*-loop` | `exec.loop.max_rounds`, Compilerausgabe als Runde 2+ | Debug-Fähigkeit |

Der Brief wird im Prompt vorangestellt und ist Teil des `suite_hash`. Er enthält **nur Umgebung**,
keine Lösung. Jede Aussage im Brief muss gegen den Compiler verifiziert sein – ein falscher Hinweis
bestraft das Modell für unseren Fehler.

### Verifizierte Syntaxfakten (PB 6.41, mit pbcompiler geprüft)

| Sachverhalt | Ergebnis |
|---|---|
| `EndProcedure` | **ein Wort**; `End Procedure` → "A variable can't be named the same as a keyword" |
| `Global a.i(4)` | **Syntax error** – Arrays brauchen `Global Dim a.i(4)` oder `Dim a.i(4)` |
| `*array\l[i]` auf `*array.Integer` | "Structure field not found" – `Integer` ist kein Struct |
| Array-Elemente über Zeiger | `PeekI(*array + i*SizeOf(Integer))` / `PokeI(...)` |
| Konsolenausgabe | nur mit `OpenConsole()`; `/CONSOLE` allein reicht nicht |
| Compiler-Aufruf | `/CONSOLE /EXE <ziel> <quelle>` |

### Messergebnis (Qwen4-35B-A3B, 2026-12-05)

| Test | Ergebnis |
|---|---|
| `pb-procedure-array-sort` (unguided) | 0,75 – `Structure not found: j.` (Typ `.j` gibt es nicht) |
| `pb-procedure-array-sort-guided` | **1,0** (mit korrigiertem Brief) |
| `pb-sort-loop` | 0,33 – 3 Runden, Modell wiederholt `End Procedure` |

Das ist die gewünschte Aussage: Sprachwissen fehlt, mit präzisem Brief gelingt es, im Loop ohne
Doku scheitert es weiterhin.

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
