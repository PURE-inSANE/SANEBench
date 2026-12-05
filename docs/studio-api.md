# Studio-API – verifizierte Notizen

Basis: `http://127.0.0.1:8888`, Unsloth Studio 2026.12.3, Seitenwagen `2026.12.3`,
llama.cpp `b12966`. OpenAPI: `GET /openapi.json`.

## Auth

| Endpunkt | Zweck |
|---|---|
| `POST /api/auth/desktop-login` | Login mit Desktop-Secret → `{access_token, refresh_token}` |
| `POST /api/auth/login` | Login mit Passwort (nur Web-UI) |
| `GET /api/auth/status` | aktueller Status |

- Secret: `%USERPROFILE%\.unsloth\studio\auth\.desktop_secret`
- Bootstrap-Passwort (nur Web-UI): `%USERPROFILE%\.unsloth\studio\auth\.bootstrap_password`
- **Token-Lebensdauer ca. 75 Minuten** (`exp` im JWT). Bei `401` neu einloggen.
- Der Desktop-Login setzt `must_change_password: false` – der Passwort-Dialog der Web-UI ist
  unabhängig davon und für die API irrelevant.

## Inferenz

| Endpunkt | Zweck |
|---|---|
| `GET /api/inference/status` | aktives Modell, Offload-Details, Speicher, Fallbacks |
| `GET /api/inference/load-progress` | `{phase: downloading\|loading\|ready, fraction}` |
| `POST /api/inference/load` | Modell laden (siehe LoadRequest-Felder) |
| `POST /api/inference/unload` | Modell entladen |
| `GET /v1/models` | geladene Modelle (OpenAI-Format) |
| `POST /v1/chat/completions` | Chat, `stream: true` + `stream_options.include_usage` |

Relevante `LoadRequest`-Felder:

| Feld | Werte | Bedeutung |
|---|---|---|
| `model_path` | Pfad zur ersten GGUF-Shard | Pflicht |
| `gguf_variant` | z. B. `UD-Q4_K_M` | Quant-Label |
| `load_mode` | `auto`, `mmap`, `mlock`, `mmap+mlock`, `dio`, `none` | Zugriff auf die Gewichte |
| `gpu_memory_mode` | `auto`, `manual` | `auto` = Studio plant Layer/Kontext selbst |
| `gpu_layers` | int (`-1` = Auto) | nur `manual` |
| `n_cpu_moe` | int | nur `manual` mit `gpu_layers >= 0`: N MoE-Expert-Layer auf CPU |
| `max_seq_length` | int | Kontextfenster |
| `cache_type_kv` | z. B. `q4_1`, `fp8` | KV-Cache-Quantisierung |

Statusfelder für die Bewertung: `offloaded_layers`, `overflow_layers`, `gpu_weights_mib`,
`host_weights_mib`, `resident_mib`, `spec_fallback_reason`, `mmproj_fallback_reason`,
`context_length`, `parallel_slots`, `effective_n_batch`, `effective_n_ubatch`.

## Hub (Modelle laden/herunterladen)

| Endpunkt | Zweck |
|---|---|
| `GET /api/hub/gguf-variants?repo_id=…` | Varianten inkl. Größen, `engram_precision` |
| `POST /api/hub/download` | `{repo_id, gguf_variant, transport_mode}` |
| `GET /api/hub/download-status?repo_id=…&gguf_variant=…` | `running`/`done`/`error` |
| `GET /api/hub/gguf-download-progress?repo_id=…&variant=…` | Bytes, Zielpfad |
| `POST /api/hub/download/cancel` | `{repo_id, gguf_variant}` |

**Fallstrick:** Transport `xet` blieb reproduzierbar bei 0 Bytes hängen; `transport_mode: "http"`
lief stabil (~4–5 MB/s). Vor dem Download freien Speicher prüfen – Varianten reichen bis 113 GB.

## Gemessene Werte (Qwen4-35B-A3B, UD-Q4_K_M)

| Konfiguration | tok/s | GPU-Gewichte | Resident |
|---|---:|---:|---:|
| `auto` (ctx 70144) | 6,7 | 8,9 GB | 10,2 GB |
| `manual`, `n_cpu_moe=30` | 5,6 | 8,4 GB | 10,2 GB |
| `manual`, `n_cpu_moe=41`, ctx 32k | 10,8 | 2,5 GB | 4,4 GB |
| `manual`, `n_cpu_moe=41`, ctx 128k | 10,5 | 2,4 GB | 7,0 GB |

- Alle MoE-Experten auf CPU ist auf einer 12-GB-Karte deutlich schneller als Teil-Offload:
  mehr VRAM frei für KV-Cache, **MTP-Speculative bleibt aktiv** (`mtp_partial_offload` verschwindet)
  und der Vision-Encoder bleibt auf der GPU.
- Offload-Einstellungen werden **nicht pro Modell gespeichert** – nur `last_local_model_load:<hash>`.
  Jeder Reload mit `use_saved_settings` fällt auf `auto` zurück.

## Sonstiges

- `GET /api/system/hardware`, `/api/system/disk` für Umgebungs-Snapshots.
- `GET /api/settings/*` (z. B. `model-memory`, `vram-budget`) – globale, keine modellspezifischen Werte.
- Chat-spezifische Parameter stecken in der Thread-Konfiguration (`chat_settings`-Tabelle), nicht in `app_settings`.
