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
**2026-12-05** · Gemessen: 10,5 tok/s vs. 6,7 tok/s (+58 %), MTP-Speculative bleibt aktiv,
Vision-Encoder bleibt auf GPU, 128k Kontext ohne Zusatzkosten. Auto-Modus lässt 26 Layer
überlaufen (`overflow_layers: 26`) und deaktiviert Speculation.
Verworfen: `n_cpu_moe=30` (5,6 tok/s – schlechter als Auto).

## ADR-005: Ladeparameter in `profiles.yaml` + Skript, nicht „im Modell"
**2026-12-05** · Studio persistiert Offload-Einstellungen nicht (nur `last_local_model_load`).
Deshalb: Profile im Repo (`profiles.yaml`), `ai_testsuite load --profile …` und
`scripts/unsloth-qwen4.ps1` mit denselben Werten. Verworfen: auf UI-Einstellungen verlassen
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
(ca. 1,33 Wörter/Token) mit Nadel an steuerbarer Position. Damit ist derselbe Test bei 8k/16k/32k
und in jeder Modellkonfiguration lauffähig, ohne 100-kB-Testdateien zu versionieren.
