# 01 – Umgebung

Stand 2026-12-05 · Quelle: gemessen auf dem Zielsystem

## Hardware

| Komponente | Wert |
|---|---|
| GPU | NVIDIA GeForce RTX 3060, 12 GiB VRAM, Treiber 621.47 |
| RAM | 31,3 GB nutzbar (32 GB) |
| Datenträger | C: 2,4 TB frei / 1,4 TB belegt (Stand nach Modell-Download) |
| OS | Windows 11 (`JACsWin11`) |

**Konsequenz für Modelle:** 12 GB VRAM begrenzen dicht gepackte Modelle auf ca. 14B bei 4-bit.
MoE-Modelle mit wenigen aktiven Parametern (z. B. 35B-A3B) laufen besser über CPU-Offload als
dichte 30B-Modelle.

## Python

- Standard: `py -3.12` → `C:\Users\Cheffe\AppData\Local\Programs\Python\Python312\python.exe`
- Zusätzlich 3.11.9 auf `PATH` (Vorsicht: `python` ≠ `py -3.12`).
- Projekt-Venv: `C:\OpenCode\AI-TestSuite\.venv` (Python 3.12, `requests`, `PyYAML`).
- Kein `uv` installiert.

## Pfade und Ressourcen

| Zweck | Pfad |
|---|---|
| Projekt | `C:\OpenCode\AI-TestSuite` |
| Unsloth Studio (App) | `%LOCALAPPDATA%\Unsloth Studio (Desktop)\unsloth-studio.exe` |
| Studio-Backend (Venv) | `%USERPROFILE%\.unsloth\studio\unsloth_studio` (Python 3.13, torch cu130) |
| Studio-Datenbank | `%USERPROFILE%\.unsloth\studio\studio.db` |
| Studio-Logs | `%USERPROFILE%\.unsloth\studio\logs\` (Ordner `logs\server` ist gesperrt) |
| Auth-Secrets | `%USERPROFILE%\.unsloth\studio\auth\` |
| Modell-Cache (HF) | `C:\Strata\Models\hub` (in Studio: `~/.cache`-Ersatz) |
| Startskripte | `C:\Users\Cheffe\Scripts\` – bewusst **außerhalb** des Projekts (allgemein, nicht projektspezifisch) |

## Rechte / Eigenheiten

- Der Agent läuft **ohne Adminrechte**: `Register-ScheduledTask` und `schtasks /create` scheitern
  mit *Zugriff verweigert*. Autostart daher über den Startup-Ordner.
- PowerShell-Skriptausführung ist per Policy gesperrt → Skripte immer über
  `powershell -ExecutionPolicy Bypass -File …` oder `Set-ExecutionPolicy -Scope Process Bypass`.
- `winget` funktioniert ohne Elevation für User-Scope-Pakete (Unsloth Desktop so installiert).

## Git

- Repo lokal initialisiert, Commits mit `-c user.name=OpenCode -c user.email=opencode@local`
  (kein globales Git-Identity-Setup nötig).
- Remote geplant: Forgejo `https://jacs-nas.synology.me:8443`, Owner `OpenCode`, **public**.
