# 03 – Modelle und Performance

Stand 2026-12-05 · Quelle: eigene Messungen auf RTX 3060 12 GB / 31 GB RAM

## Primärmodell: Qwen4-35B-A3B

| Eigenschaft | Wert |
|---|---|
| Architektur | MoE, 35B total, **3B aktiv** (41 MoE-Layer), 57B Parameter im Quell-Checkpoint |
| Kontext | 1 048 576 Tokens nativ |
| Modalitäten | Text → Text, Bild/Video-Eingabe (mmproj), Audio-Platzhalter im Template |
| Lizenz | Apache-2.0, veröffentlicht 2026-12-04 |
| Besonderheit | MTP (Multi-Token Prediction) für Speculative Decoding, Reasoning-Steuerung über `reasoning_effort` |

### Varianten im Repo `unsloth/Qwen4-35B-A3B-GGUF`

| Quant | Datei | ~bpw | Eignung 12 GB |
|---|---:|---:|---|
| UD-IQ1_S / M | 21,3 / 22,3 GB | ~3,0 | nur mit starkem Offload |
| UD-IQ2_XXS / XS / S / M | 23,4 / 24,5 / 25,5 / 26,6 GB | ~3,5 | **XS = gewählt (24,5 GB)** |
| UD-Q2_K_XL | 27,7 GB | 3,7 | knapp im RAM |
| UD-IQ3_XXS / IQ3_S / Q3_K_XL | 28,7 / 29,8 / 30,9 GB | ~4,1 | grenzwertig |
| UD-IQ4_XS / IQ4_NL | 32,0 / 33,1 GB | ~4,6 | –
| UD-Q4_K_S / K_M / K_XL | 34,2 / **35,2** / 36,2 GB | 4,8–5,1 | gewählt: **K_M** |
| UD-Q5_K_* | 41,3–43,2 GB | 5,8–6,1 | –
| UD-Q6_K / XL | 50,9 / 52,2 GB | 7,4 | –
| Q8_0 / UD-Q8_K_XL | 60,0 / 62,3 GB | 8,5 | –
| BF16 | 112,8 GB | 16,0 | –

Zusatzdateien: `mmproj-F16/BF16` 0,9 GB (Bild/Video), `MTP` 2,0 GB, `engram` 89,6 GB.

**Entscheidung:** Q4_K_M statt K_XL – 2 GB mehr Plattenspeicher/Page-Cache für lange
Agent-Kontexte sind mehr wert als ~1–3 % Benchmark. K_S spart nur 1 GB und kostet Qualität.

## Gemessene Performance (Qwen4-35B-A3B, UD-Q4_K_M, llama.cpp b12966)

| Konfiguration | Kontext | tok/s | GPU-Gewichte | Resident |
|---|---:|---:|---:|---:|
| `auto` | 70 144 (automatisch) | 6,7 | 8,9 GB | 10,2 GB |
| `manual`, `n_cpu_moe=30` | 32k | 5,6 | 8,4 GB | 10,2 GB |
| `manual`, `n_cpu_moe=41` | 32k | 10,8 | 2,5 GB | 4,4 GB |
| **`manual`, `n_cpu_moe=41`** | **128k** | **10,5** | 2,4 GB | 7,0 GB |

### Warum „alle Experten auf CPU" schneller ist

1. Nur 2,4 GB Gewichte belegen VRAM → viel Platz für KV-Cache und Compute-Buffer.
2. Kein `overflow_layers` mehr → llama.cpp muss keine Layer teilen.
3. **MTP-Speculative bleibt aktiv.** Im Auto-Modus meldet der Status
   `spec_fallback_reason: mtp_partial_offload`; bei vollständigem Experten-Offload ist das Feld leer.
4. Der Vision-Encoder bleibt auf der GPU (`mmproj_fallback_reason` leer).

### Streaming-Tempo

Mit `stream: true` und aktivem MTP liegen kurze Antworten bei **35–57 tok/s**
(Completion-Tokens inkl. Reasoning). Der frühere Non-Streaming-Messwert von 10,5 tok/s
unterschätzt das Modell deutlich – vermutlich anderer Scheduler-Pfad ohne Speculation.
**Für Vergleiche immer dieselbe Messart verwenden** (die Suite nutzt Streaming).

## Weitere installierte/n bekannte Modelle (Stand 2026-12-05)

`/v1/models` listet u. a.: `ollama/qwen3.5:4b`, `models/inkling-2-mini` (UD-Q4_K_XL, UD-Q4_K_M),
`unsloth/Qwen3.6-35B-A3B-GGUF` (UD-IQ4_NL, UD-Q4_K_S, UD-IQ4_XS, UD-Q3_K_S),
`unsloth/Inkling-2-Mini-GGUF` (UD-Q4_K_XL … UD-IQ1_S), `models/qwen36-UD-Q4_K_XL`,
`models/coder-IQ1_M`.

Achtung: `/v1/models` markiert auch **nicht geladene** Modelle als `loaded: true`.
Verlässlich ist `active_model` aus `/api/inference/status`.

## Erwartungswerte für neue Modelle (12 GB / 31 GB)

| Modellgröße | Empfehlung |
|---|---|
| ≤ 14B dicht, 4-bit | passt vollständig in VRAM (`gpu_memory_mode: auto`) |
| 20–30B dicht, 4-bit | Teil-Offload; 3–6 tok/s, Kontext klein halten |
| 35B MoE (3B aktiv) | `n_cpu_moe` = Anzahl MoE-Layer, Kontext 128k problemlos (~10–45 tok/s) |
| ≥ 70B | nur mit 2-bit und Geduld; für Agenten unbrauchbar |

## Autotune statt Faustregeln

Die Tabelle oben ist eine Heuristik für den ersten Versuch. Für belastbare Werte gibt es
`autotune` (geplant, siehe `docs/plan/roadmap.md`):

1. Kandidaten: `gpu_memory_mode ∈ {auto, manual}` × `n_cpu_moe ∈ {alle, ¾, ½, ¼, 0}` ×
   `context ∈ {8k, 32k, 128k}`
2. Filter: `resident ≤ 0,85 × RAM`, Peak ≤ 0,95 × VRAM, Kontext ≥ Testbedarf
3. Bewertung: Decode-tok/s (Median aus 3×64 Tokens), Tiebreak Prefill-tok/s
4. Ergebnis: beste Config, gecacht in `hardware-profile.json` je (Modell-Fingerprint, Hardware)
5. Zusätzlich die **Kontext-Kurve** (tok/s über Kontextgröße) → Grundlage der Kontextempfehlung:
   kleinste Stufe, bei der tok/s ≥ 80 % des Optimums bleibt

Warum das nötig ist, zeigt die Messtabelle: `auto` (6,7 tok/s) und `n_cpu_moe=41` (10,5 tok/s) sind
dasselbe Modell auf derselben Karte.

## Disk-Offload ist ein legitimer Betriebsmodus

Modelle dürfen größer als VRAM + RAM sein: `mmap` mit Layer-/Experten-Offload liest Gewichte von
SSD. Das ist langsam, aber gültig. **Keine Plausibilitätsregel darf allein aus der Modellgröße
ein Urteil ableiten** – geprüft wird gegen die gemeldete Konfiguration (GPU-Anteil, Host-Anteil,
Disk-Anteil), siehe `10-benchmark-plattform.md`.
