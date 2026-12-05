# 02 – Unsloth Studio API

Stand 2026-12-05 · Quelle: `GET /openapi.json` (Studio 2026.12.3) + eigene Aufrufe

## Überblick

Studio ist eine Tauri-App mit Python-Backend. Das Backend ist ein FastAPI-Server auf
`http://127.0.0.1:8888` (konfigurierbar im UI). Die Web-UI ist dieselbe API-Nutzung.
OpenAPI liegt unter `/openapi.json` – bei API-Fragen **immer zuerst dort nachsehen**.

## Authentifizierung

```http
POST /api/auth/desktop-login
{"secret": "<Inhalt von ~/.unsloth/studio/auth/.desktop_secret>"}

200 → {"access_token": "<JWT>", "refresh_token": "...", "must_change_password": false}
```

- Weiter mit `Authorization: Bearer <access_token>`.
- **JWT-Lebensdauer ca. 75 Minuten** → bei `401` neu einloggen. Der Client in
  `ai_testsuite/studio.py` macht das automatisch (ein Retry pro Request).
- Das Passwort der Web-UI (`.bootstrap_password`) ist für die API **nicht** nötig.
- Token-Cache: `%TEMP%\unsloth-token.txt` (nur Komfort, wird bei 401 verworfen).

## Inferenz-Endpunkte

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/api/inference/status` | aktives Modell, Offload, Speicher, Fallbacks, llama.cpp-Tag |
| GET | `/api/inference/load-progress` | `phase`, `fraction`, `warning` |
| POST | `/api/inference/load` | Laden (Body siehe unten) |
| POST | `/api/inference/unload` | Entladen |
| GET | `/v1/models` | geladene Modelle (OpenAI-Format, **inkl. virtueller Einträge**) |
| POST | `/v1/chat/completions` | Chat completions, `stream`, `tools` |
| GET | `/api/inference/llama-flags` | verfügbare llama-server-Flags |

### LoadRequest – die relevanten Felder

| Feld | Werte | Bedeutung |
|---|---|---|
| `model_path` | Pfad | erste GGUF-Shard (bei Splits `…-00001-of-00002.gguf`) |
| `gguf_variant` | `UD-Q4_K_M` … | Quant-Label, wird für Status/Hub gebraucht |
| `load_mode` | `auto`, `mmap`, `mlock`, `mmap+mlock`, `dio`, `none` | Gewichte-Zugriff |
| `gpu_memory_mode` | `auto`, `manual` | `auto` = Studio plant selbst |
| `gpu_layers` | int, `-1`=Auto | nur `manual` |
| `n_cpu_moe` | int | nur `manual` + `gpu_layers >= 0`: N MoE-Layer auf CPU |
| `max_seq_length` | int | Kontextfenster (0 = Backend entscheidet) |
| `cache_type_kv` | z. B. `q4_1`, `fp8` | KV-Cache-Quantisierung |
| `force_reload` | bool | erzwungenes Neuladen |

### Statusfelder, die ausgewertet werden sollten

`offloaded_layers`, `overflow_layers`, `gpu_weights_mib`, `host_weights_mib`, `resident_mib`,
`context_length`, `max_context_length`, `parallel_slots`, `effective_n_batch`,
`spec_fallback_reason` (MTP-Speculative), `mmproj_fallback_reason` (Vision-Encoder),
`memory_warning`, `llama_cpp_installed_tag`.

**Merksatz:** `spec_fallback_reason` gefüllt = Speculative Decoding aus → deutlich langsamer.
Ursache fast immer Teil-Offload (`mtp_partial_offload`).

## Hub / Downloads

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/api/hub/gguf-variants?repo_id=…` | Varianten, `size_bytes`, `download_size_bytes`, `engram_precision` |
| POST | `/api/hub/download` | `{repo_id, gguf_variant, transport_mode}` |
| GET | `/api/hub/download-status?repo_id=…&gguf_variant=…` | `state`, `error`, `generation` |
| GET | `/api/hub/gguf-download-progress?repo_id=…&variant=…` | Bytes, `cache_path`, `target_present` |
| POST | `/api/hub/download/cancel` | `{repo_id, gguf_variant, generation?}` |

**Wichtig:** Query-Parameter heißen hier `repo_id` + `variant` (progress) bzw. `gguf_variant`
(status) – nicht konsistent. Falscher Name → `422`.

## Fallstricke (alle selbst erlebt)

1. **Xet-Transport hängt.** Erster Download von Qwen4-35B (36 GB) lief 25 min bei 0 Bytes,
   Status weiter „running". Mit `transport_mode: "http"` sofort ~4–5 MB/s. → Bei Stillstand
   cancel + `http`.
2. **Offload-Einstellungen werden nicht persistiert.** Nur `last_local_model_load:<hash>`
   (ID, Variante, Zeitstempel) landet in `app_settings`. `use_saved_settings: true` fällt auf
   `auto` zurück (getestet: `mode=auto`, `n_cpu_moe=0`, Kontext auf 70144 gekappt).
3. **`/v1/models` lügt über den Zustand.** Es listet auch alle bekannten/ladbaren Modelle mit
   `loaded: true`; verlässlich ist `active_model` aus `/api/inference/status`.
4. **Download-Pfad** ist nicht `%USERPROFILE%\.cache`, sondern der in Studio konfigurierte
   Models-Ordner (`C:\Strata\Models\hub\models--<org>--<repo>\snapshots\<sha>\`).
5. **`logs\server`** ist für normale Nutzer gesperrt – Logs des Backends nur über
   `/api/settings/debug/logs` einsehen.
6. **Token-Ablauf** mitten in langen Monitor-Läufen → Skripte müssen 401 behandeln, sonst
   brechen sie still ab.
