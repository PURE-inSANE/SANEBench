# 07 – Entscheidungen (ADR)

Format: Entscheidung · Datum · Begründung · verworfene Alternativen

## ADR-001: Deterministische Checks statt Richtermodell
**2026-12-05** · Jeder Test hat maschinell prüfbare Bedingungen (Regex, JSON-Schema, Zählungen,
Compiler). Begründung: reproduzierbar, kostenlos, in CI nutzbar, keine Zirkularität
(„Modell bewertet Modell"). Verworfen: LLM-as-Judge als Standard. Ausnahme bleibt möglich für
Aufgaben ohne prüfbares Ziel, dann mit festem Rubric und doppelter Bewertung.

## ADR-002: `temperature: 0` als Default
**2026-12-05** · Vergleichbarkeit zwischen Läufen. Tests, die Kreativität brauchen, setzen sie
explizit. Verworfen: mehrere Samples pro Test (3× Kosten bei 35B-Modell auf 12 GB).

## ADR-003: Q4_K_M statt Q4_K_XL
**2026-12-05** · K_XL kostet 1 GB mehr Datei/Page-Cache für ~1–3 % Qualität. Bei 31 GB RAM und
128k-Kontext ist Cache-Reserve mehr wert. Verworfen: K_XL (nur bei kurzen Sessions sinnvoll),
K_S (spart 1 GB, kostet messbar Qualität).

## ADR-004: Vollständiger MoE-Offload (`n_cpu_moe=41`) statt Auto
**2026-12-05** · Mit streaming-basierter Messung sind beide Varianten gleich schnell
(43,3 vs. 43,9 tok/s bei 128k), aber `n_cpu_moe=41` belegt nur 7,0 statt 9,8 GB VRAM.
Entscheidend ist der VRAM-Kopfraum (KV-Cache, Vision-Encoder), nicht der Durchsatz.
Die frühere Begründung „+58 %" beruhte auf Non-Streaming-Messungen und ist zurückgezogen.
Verworfen: `n_cpu_moe=30` (Teil-Offload, kein Vorteil gegenüber beiden Extremen).

## ADR-005: Ladeparameter in `profiles.yaml` + Skript, nicht „im Modell"
**2026-12-05** · Studio persistiert Offload-Einstellungen nicht (nur `last_local_model_load`).
Deshalb: Profile im Repo (`profiles.yaml`), `sanebench load --profile …` und
`C:\Users\<user>\Scripts\unsloth-qwen4.ps1` (allgemeines Startskript, bewusst außerhalb des Repos)
mit denselben Werten. Verworfen: auf UI-Einstellungen verlassen
(fällt bei jedem Reload auf `auto` zurück).

## ADR-006: Streaming als Standardmessart
**2026-12-05** · Nur Streaming liefert TTFT und realistische Inter-Token-Zeiten. Der Non-Streaming-
Pfad unterschätzt den Durchsatz deutlich (10,5 vs. 35–57 tok/s bei gleichem Modell).
Verworfen: non-streaming als Default (einfacher, aber nicht vergleichbar).

## ADR-007: Tools im YAML flach, Normalisierung im Client
**2026-12-05** · Lesbarkeit der Suites. llama-server verlangt jedoch
`{"type": "function", "function": {...}}` und antwortet sonst mit HTTP 500
(„Missing tool type"). `Studio._normalize_tool` wandelt beim Senden um.

## ADR-008: Budget statt Denkverbot
**2026-12-05** · Reasoning-Modelle verbrauchen bei kleinen `max_tokens` das Budget fürs Nachdenken
und liefern leeren Text (`finish_reason: length`). **Erkenntnis nach Messung:** `reasoning_effort: none`
wird von der API akzeptiert (`none|minimal|low|medium|high|max|xhigh`), **verhindert das Nachdenken
bei Qwen4 aber nicht** – es verkürzt es nur. Bei Code-Aufgaben denkt das Modell 1800 Tokens am Stück
und bricht ohne Antwort ab.
Konsequenz: Budget pro Aufgabentyp reichlich bemessen (Kurzformat 300–640, Code 1200), und
`reasoning_effort: none` nur als Dämpfer einsetzen. Verworfen: „Denken abschalten" als Strategie
(funktioniert bei diesem Modell nicht zuverlässig).

## ADR-009: Downloads über HTTP, nicht Xet
**2026-12-05** · Xet blieb reproduzierbar bei 0 Bytes hängen, Status weiter „running";
`transport_mode: http` lieferte stabil 4–5 MB/s. Verworfen: auf Xet-Fix warten.

## ADR-010: Kontext-Tests generieren Prompts zur Laufzeit
**2026-12-05** · `generate: {type: needle, tokens, position}` erzeugt Prompts definierter Länge
(ca. 0,65 Wörter/Token bei deutschen Texten) mit Nadel an steuerbarer Position. Damit ist derselbe
Test bei 8k/16k/32k und in jeder Modellkonfiguration lauffähig, ohne 100-kB-Testdateien zu versionieren.

## ADR-011: Trust über drei getrennte Achsen
**2026-12-05** · `publisher_tier` (community/trusted/editorial), `featured` (redaktionell) und
`data_status` (self_reported/reproduced/audited) sind unabhängig. Begründung: Ein empfohlener
Publisher (YouTuber) ist nicht automatisch auditiert; ein auditierter Lauf ist keine Empfehlung.
Verworfen: ein einzelnes „verified"-Flag (vermischt Reputation, Beweis und Kuratierung).
`trusted` schaltet nur das Plausibilitäts-Gate ab – nie Schema, Hashes oder Manifestpflichten.

## ADR-012: Plausibilität aus der gemeldeten Config, nie aus der Modellgröße
**2026-12-05** · Modelle dürfen größer als VRAM+RAM sein (mmap + Offload von SSD). Ein Flag entsteht
nur bei mindestens 2 von 3 Signalen (Band-Ausreißer, unplausibles TTFT/Decode-Verhältnis,
Prefill > Decode), und die erwartete Obergrenze wird aus `gpu_weights_mib`, `host_weights_mib`,
`load_mode`, `n_cpu_moe` und Kontext abgeleitet. Verworfen: Größen-Check als Ausschlusskriterium.

## ADR-013: Kein Holdout – Offenheit vor Kontaminationsschutz
**2026-12-05** · Die Suite soll von jedem lokal ladbar und reproduzierbar sein; ein privater
Item-Vorrat würde Reproduktion durch Dritte unmöglich machen. Schutz stattdessen über
**Item-Familien** (gleiche Fähigkeit, andere Oberfläche) und strikte Suite-Versionierung.
Verworfen: 20 % private Items. Konsequenz: `generalization_gap` als Kennzahl entfällt.

## ADR-014: Reproduktion statt Moderation
**2026-12-05** · Vertrauen entsteht durch `sanebench verify` (Integritätsprüfung offline,
Ausführungsprüfung mit Toleranzen) und zwei unabhängige Bestätigungen. Menschen greifen nur bei
Beschwerde oder Audit ein. Verworfen: Redaktions-Warteschlange für jede Einreichung (skaliert nicht).

## ADR-015: Automatik markiert, löscht nicht
**2026-12-05** · Meldungen und Plausibilitätsregeln setzen Badges (`under_review`, `flagged`) und
quarantänisieren Links – Inhalte bleiben abrufbar. Einzige Sofortmaßnahme mit Außenwirkung ist die
Link-Quarantäne (`dangerous_link`). Verworfen: automatisches Löschen oder Ausblenden ganzer Accounts.

## ADR-016: Visuelle Wahrheit ist die Spezifikation
**2026-12-05** · 2D/3D-Tests prüfen gegen `spec.json` (Probes, Bounding-Box, Flächenanteil) und
nutzen das Goldbild nur als zweite Meinung (SSIM). Begründung: DPI, Fonts, AA, Ogre-Version und OS
machen Pixelgleichheit unhaltbar. Text in visuellen Tests wird vermieden.

## ADR-017: Goldbild zusätzlich als Eingabe (Referenz-Rekonstruktion)
**2026-12-05** · Vision-fähige Modelle bekommen das Goldbild als *Ziel* vorgegeben und müssen Code
schreiben, dessen Render ihm entspricht. Getrennt bewertet: `first_pass_score` (Ein-Schuss) und
`iterated_score` (mit 1–2 Feedbackrunden inkl. eigener Render + Diff), dazu `improvement_per_round`
als Agentik-Signal. Anti-Cheat: statischer Code-Check gegen `LoadImage`/`ReadFile`/Blobs/Netzwerk,
damit das Bild nicht „abgemalt" wird. Zwei Varianten (`guided` mit API-Liste, `raw` ohne), um
Bildverständnis von API-Raten zu trennen. Verworfen: nur Freitext-Beschreibung als Aufgabe
(verschenkt die Vision-Fähigkeit) und reine SSIM-Notengebung ohne Kalibrierung
(leere Canvas = 0, Referenzlösung = 1 als Anker).

## ADR-018: Hinweisblock (Brief) nur mit verifizierten Fakten
**2026-12-05** · Guided-Tests enthalten einen festen, versionierten `brief` (Umgebung, keine Lösung).
Jede Aussage darin wird gegen `pbcompiler` geprüft, bevor sie in die Suite geht – ein falscher Hinweis
(`Global a.i(4)`, `*array\l[i]`) hat Modelle für unseren Fehler bestraft. Briefs sind Teil des
`suite_hash`, damit Läufe vergleichbar bleiben.
Verworfen: Hinweise frei formulieren (nicht reproduzierbar) und Hinweise weglassen (dann misst man
nur noch Sprachwissen, nicht Umsetzung).
