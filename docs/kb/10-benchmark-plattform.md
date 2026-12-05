# 10 – Benchmark-Plattform: Trust, Reproduktion, Moderation

Stand 2026-12-05 · Status: **konzipiert** (Umsetzung siehe `docs/plan/roadmap.md`)

Ziel: Jeder kann die Suite lokal laufen lassen und Ergebnisse veröffentlichen, **ohne dass jemand
moderieren muss**. Vertrauen entsteht aus Transparenz, Reproduktion und nachvollziehbaren Regeln –
nicht aus einer Redaktion.

## 1. Drei Achsen statt eines „verified"-Häkchens

| Achse | Werte | Wer setzt es | Bedeutung |
|---|---|---|---|
| `publisher_tier` | `community`, `trusted`, `editorial` | Owner (+1 Auditor) | Track Record, keine Fälschungsabsicht |
| `featured` | `true`/`false` | Owner | redaktionelle Empfehlung („zeig das oben") |
| `data_status` | `self_reported`, `reproduced`, `audited` | CI / Auditor | Beweisgrad der Zahlen |

**`trusted` heißt nicht geprüft.** Es heißt: kein Plausibilitäts-Gate. Schema-, Hash- und
Manifest-Pflichten bleiben immer aktiv. Anzeige: „vertrauenswürdig · nicht auditiert".

Vergabe öffentlich in `accounts.yaml` (`login`, `tier`, `reason`, `since`, `granted_by`), Befristung
12 Monate ohne Reproduktion. Rückstufung nur bei nachgewiesener Fälschung.

## 2. Plausibilität – abgeleitet aus der gemeldeten Config

**Nie** aus der Modellgröße: Disk-/SSD-Offload (`mmap`, `n_cpu_moe`, `disk_backed: true`) ist ein
legitimer Betriebsmodus.

Stattdessen: erwartete Obergrenze aus der gemeldeten Konfiguration ableiten (GPU-Anteil,
Host-Anteil, Disk-Anteil, Quant, Kontext) und mit den Messwerten vergleichen.

Flag nur bei **mindestens 2 von 3 Signalen**:

1. tok/s außerhalb des gelernten Bands (P1/P99 der Hardware-Klasse × Quant × Kontext)
2. TTFT-/Decode-Verhältnis unplausibel (z. B. 7k Prefill in 0,2 s bei gemeldeter CPU-Offload-Config)
3. Prefill schneller als Decode

Bänder (`bands.json`) werden aus dem Korpus gelernt, Start mit konservativen Defaults, Nachziehen ab
~50 Einreichungen. Neue GPUs und Disk-Setups erzeugen so keine Fehlalarme.

Weitere Auslöser (unabhängig von Performance): Hash-/Manifest-Fehler, unbekannte `suite_version`,
identische Ergebnis-Hashes bei verschiedenen Usern, fehlende Rohlogs.

## 3. Reproduktion – der Ersatz für Moderation

Zwei Stufen, bewusst getrennt:

**a) Integrität (Sekunden, keine GPU)**
Bundle laden → `suite_hash` + `item_hashes` prüfen → gespeicherte Antworten **offline** durch die
Check-Engine → Ergebnis muss identisch sein. Fängt nachträglich editierte Scores und fremde Suiten.

**b) Ausführung (Minuten, GPU)**
Gleiches Modell/Quant/Config/Items lokal laufen lassen (`--profile quick` reicht) →
tok/s ±25 %, TTFT ±40 %, gleiches Pass-Muster. Fängt erfundene Zahlen.

Ablauf: `sanebench verify <bundle>` → `verification.json` → PR → CI validiert → nach **zwei
unabhängigen** Reproduktionen `reproduced`. Grenzen: Sampling und Hardware sind nicht beweisbar –
deshalb Toleranzen und mehrere Stimmen.

## 4. Meldungen durch User

| Grund | Sofortwirkung | Entscheidet |
|---|---|---|
| `dangerous_link` | Link quarantänisiert (`link_quarantined`), Account sichtbar | Auditor |
| `fake_data` | ab 3 unabhängigen Meldungen `under_review` | Auditor/CI |
| `wrong_config` | keine | – (nur Hinweis) |
| `spam`, `impersonation` | ab 3 Meldungen `under_review` | Auditor |
| `unsafe_content` | `under_review`, aus `featured` entfernt | Auditor |

Leitlinien:
- **Nie automatisch löschen.** Automatik setzt Badges/Quarantäne, Daten bleiben abrufbar.
- Eine Stimme pro Reporter und Ziel, Reputation (trusted 1,0 / community 0,3), Mindestalter, Rate-Limit.
- Meldungen öffentlich (`reports/<target>.yaml`), Entscheidung als Commit → Audit-Trail.
- Schwellen initial **3** (`under_review`) / **5** (Account-Badge), anpassbar in `GOVERNANCE.md`.

**Account-Badge:** sobald **ein** Entry geflaggt ist, wird der Account an allen Zeilen als
`auffällig` markiert – unabhängig davon, auf welcher Hardware-Klasse der Entry lief.

## 5. „About me / Setup"

```yaml
login: somechannel
display_name: "Some Channel"
about: Klartext, kein HTML/Markdown
links:                    # max. 6, exakte Host-Matches
  - {label: YouTube, url: "https://youtube.com/@…", class: evidence}
hardware:
  - {class: "12GB", gpu: "RTX 3060", ram_gb: 32, os: "Windows 11"}
```

| Klasse | Domains | Darstellung |
|---|---|---|
| **evidence** | github.com, huggingface.co, youtube.com/youtu.be, gitlab.com, codeberg.org, eigene Domain (DNS-TXT verifiziert) | Link, optional Metadaten |
| **social** | instagram.com, tiktok.com, x.com/twitter.com, facebook.com, discord.gg, twitch.tv | Handle + Link ohne Preview, Interstitial „extern, ungeprüft" |

Regeln: `https` only, keine Shortener/Redirector, keine IPs, keine Punycode-Homoglyphen,
`rel="nofollow ugc noopener"`, **kein serverseitiger Abruf** (kein SSRF, kein Tracking).
Ein Login darf mehrere Hardware-Klassen führen; Leaderboard filtert nach Klasse.

## 6. Rollen und Übergabe

| Rolle | Rechte |
|---|---|
| `owner` | alles; **immer zwei Owner** (Bus-Faktor) |
| `admin` | mergen, Rollen vergeben (Top-Moderator; 1–2 Personen, sobald Fremdeinreichungen kommen) |
| `auditor` | `audited`/`reproduced` setzen, Appeals, Link-Quarantäne freigeben |
| `moderator` | Schreibrecht nur `/submissions/`, `/profiles/` |
| contributor | einreichen |

Technik: GitHub-Teams + `CODEOWNERS` auf `/submissions/`, Branch-Protection (1 Review + CI).
Moderatoren committen Begründungen in der Commit-Message. Vollständige Übergabe = Owner-Transfer
plus `GOVERNANCE.md`.

## 7. Veröffentlichung

```
Run → publish bundle (manifest + summary + events, zstd)
    → submission.json → PR → CI (Schema, Hashes, Plausibilität) → Merge
    → GitHub Pages baut Tabelle (Filter: Capability, Quant, VRAM-Klasse, Tier)
```

- **Repo** enthält Code, Suiten, Schema, Governance – keine Binärdaten.
- **Bundles** liegen als GitHub-Releases, Rohdaten optional als HF-Dataset.
- **Pages** rendert statisch: Tabelle, Pareto (Score vs. tok/s), Account-Seiten.
- **Privacy:** `--public-bundle` entfernt Pfade, Hostnamen, Usernamen.

## 8. Leaderboard – Status

**Umgesetzt (Paket 6), statisch für GitHub Pages.** `sanebench leaderboard` liest alle
`results/**/summary.json` (plus `manifest.json` für Trust/Reproduktion) und schreibt
`leaderboard.json` und `index.html` – ohne Server, ohne externe Assets oder CDNs.

```powershell
.\.venv\Scripts\python.exe -m sanebench leaderboard --results results --out site
.\.venv\Scripts\python.exe -m sanebench leaderboard --json
```

- **Sortierung:** `pass^k` (sonst `overall`) absteigend, dann `overall`, dann Modellname.
- **JSON:** `schema_version: 1`, `generated_at` (jüngster Lauf), `entries[]` mit
  `run_id`, `model`, `profile`, `overall`, `pass_k`, `ci`, `attempts`, `timestamp`,
  `trust`, `reproduction`, `energy`, `backend`, `extensions`. Fehlende Felder bleiben `null`.
- **Trust-Regel:** `community` und `self_reported` werden **nicht entfernt**, sondern mit
  Warnbadge gezeigt („nicht auditiert"). `editorial`/`audited` erscheinen normal.
- **Zahlen:** ausschließlich aus `summary.json`/Manifest; keine Schätzung, keine Ableitung
  aus Modelltexten. Filter (Text, Trust, Reproduktion) laufen als minimales Inline-JS.
- **Deployment:** `site/` als Pages-Artefakt veröffentlichen; `results/` bleibt unversioniert.

## 9. Umgebungs-Fingerprint

Jeder Run hält fest, **unter welchen Randbedingungen** er entstanden ist. Das reicht als
Fingerprint: IDs, Pfade und SHA-256-Hashes – keine Prompt-Texte, keine Schlüssel.

```jsonc
{
  "harness":      {"name": "sanebench", "version": "0.1.0", "python": "3.12", "platform": "..."},
  "instructions": [{"path": "AGENTS.md", "sha256": "...", "lines": 87}],
  "agents":       [{"id": "implementer", "model": "provider/model", "prompt_sha256": "...", "lines": 40}],
  "skills":       [{"id": "run-suite", "sha256": "...", "lines": 60}],
  "plugins":      [{"id": "opencode-plugin-x"}],
  "mcp":          [{"name": "browser", "type": "local", "tool_count": 12}],
  "agents_config":[{"id": "build", "model": "provider/model"}]
}
```

**Was:** `run` erfasst `AGENTS.md` (Projekt + `~/.config/opencode`), Agenten- und
Skill-Dateien, Plugin-/Provider-Namen, MCP-Server und Agent-IDs aus `opencode.jsonc`.

**Warum:** Zwei Runs mit gleichem Modell, gleicher Suite und gleicher Hardware sind nur
vergleichbar, wenn auch Harness-Kontext und Konfiguration übereinstimmen. Der Hash steht als
`meta.environment_hash` in `summary.json` und im Manifest; Änderungen an einer Datei ändern ihn.

**Was nie:** Prompt-Inhalte, Systemprompts, API-Keys, Tokens, Passwörter, URL-Query oder
Userinfo. `collect_environment` übernimmt nur Namen und Hashes. Vor jeder Ausgabe laufen
`scan_text`/`redact_environment`; `meta.environment_warnings` enthält ausschließlich
`severity`/`kind`/`count`, keine Zitate.

Drei Modi (`sanebench --share-env … run`):

| Modus | `meta.environment` | Zusatzdatei |
|---|---|---|
| `none` | nur Harness-Name/-Version | – |
| `fingerprint` (Default) | vollständiger Fingerprint | – |
| `details` | vollständiger Fingerprint | `environment.raw.json` **nur lokal** |

`environment.raw.json` enthält die unredigierte Fassung, wird aber von `bundle.build_bundle`
ausgeschlossen und darf nicht veröffentlicht werden. Die Detail-Veröffentlichung folgt in
Teil 2.

