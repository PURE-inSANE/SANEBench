# 08 – Runbook

Stand 2026-12-05

## 1. Voraussetzungen prüfen

```powershell
# Backend erreichbar?
Test-NetConnection 127.0.0.1 -Port 8888 -InformationLevel Quiet

# Aktives Modell + Offload
cd C:\OpenCode\SANEBench
.\.venv\Scripts\python.exe -m sanebench models
```

## 2. Backend starten

```powershell
# Desktop-App (empfohlen, startet Backend mit)
& "$env:LOCALAPPDATA\Unsloth Studio (Desktop)\unsloth-studio.exe"

# oder Startskript (lädt anschließend das Modell)
C:\Users\<user>\Scripts\start-qwen4.cmd
```

Nach dem Start dauert es 10–60 s, bis Port 8888 lauscht.

## 3. Modell laden

```powershell
.\.venv\Scripts\python.exe -m sanebench load --profile qwen4-35b-a3b-ud-q4_k_m
```

Prüfen: `mode=manual n_cpu_moe=41 ctx=131072` und **kein** `spec_fallback_reason`.
Ladezeit: 2–4 Minuten (33 GB, mmap).

## 4. Tests laufen lassen

```powershell
.\.venv\Scripts\python.exe -m sanebench run --profile quick      # 2 Kategorien, 2 Tests
.\.venv\Scripts\python.exe -m sanebench run --profile full       # alles
.\.venv\Scripts\python.exe -m sanebench run --repeat 2 --profile quick   # pass^k (doppelt so lang)
.\.venv\Scripts\python.exe -m sanebench run --categories coding --test pb-console-hello
```

Laufzeit: `full` ca. 15–30 min; `--repeat 3` etwa dreifach (Long-Context-Prefill ist der Engpass).

**Hinweis:** Wird das Modell zwischendurch entladen (manuell im Studio, App-Neustart, Crash), prüft der Runner vor
jedem Test und lädt mit den beim Start erfassten Parametern nach; bei „No model loaded" wird ein
Versuch wiederholt.

## 5. Ergebnisse ansehen

```
results\<run-id>\report.md        # Markdown
results\<run-id>\dashboard.html   # im Browser öffnen
results\<run-id>\raw\...          # Prompt + Antwort + Checks je Test
```

```powershell
.\.venv\Scripts\python.exe -m sanebench report --list
.\.venv\Scripts\python.exe -m sanebench report --compare latest
.\.venv\Scripts\python.exe -m sanebench replay --run latest   # Checks offline neu bewerten
Start-Process "results\<run-id>\dashboard.html"
```

## Fehlerbilder

| Symptom | Ursache | Lösung |
|---|---|---|
| `HTTP 401` mitten im Lauf | JWT abgelaufen (~75 min) | Client erneuert automatisch; bei Skripten 401-Handling einbauen |
| `HTTP 422` bei Progress-Abfrage | falscher Query-Name | progress: `repo_id`+`variant`; status: `repo_id`+`gguf_variant` |
| `HTTP 400 reasoning_effort` | Wert nicht erlaubt | nur `none, minimal, low, medium, high, max, xhigh` |
| `HTTP 500 Missing tool type` | flaches Tool-Objekt | wird vom Client normalisiert (seit 2026-12-05) |
| Download bleibt bei 0 Bytes | Xet hängt | `transport_mode: "http"` |
| Antwort leer, `finish_reason: length` | Reasoning verbraucht Budget | `reasoning_effort: none` + mehr `max_tokens` |
| Ladevorgang ewig „running" | Modell zu groß für RAM | kleinerer Quant oder Kontext reduzieren |
| `spec_fallback_reason: mtp_partial_offload` | Teil-Offload | `n_cpu_moe` auf Anzahl MoE-Layer setzen |
| Studio-Port belegt/anders | UI-Konfiguration | `UNSLOTH_STUDIO_URL` setzen |

## Autostart / Starts

| Datei | Zweck |
|---|---|
| `C:\Users\<user>\Scripts\start-qwen4.cmd` | manuell starten + Modell laden |
| `C:\Users\<user>\Scripts\start-qwen4-logon.cmd` | stiller Lauf mit Log |
| `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Unsloth Qwen4 laden.lnk` | Autostart bei Anmeldung |
| Desktop `Qwen4 starten.lnk` | manueller Start |

Ein **geplanter Task** ist nicht möglich (kein Adminrecht). Startup-Verknüpfung löschen =
Autostart aus.

## Wartung

```powershell
# Studio aktualisieren
winget upgrade --id UnslothAI.Unsloth -e

# Tests der Check-Engine
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .

# Dependency-Update
.\.venv\Scripts\python.exe -m pip install -U -r requirements.txt
```

## Git

```powershell
cd C:\OpenCode\SANEBench
git add -A; git -c user.name=OpenCode -c user.email=opencode@local commit -m "…"
```

Remote (noch nicht angelegt): Forgejo `https://jacs-nas.synology.me:8443`, Owner `OpenCode`,
Repo öffentlich.
