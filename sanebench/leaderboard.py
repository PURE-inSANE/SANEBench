"""Statisches Leaderboard aus veröffentlichten Läufen.

Erzeugt ``leaderboard.json`` und eine eigenständige ``index.html`` ohne
externe Assets – geeignet für GitHub Pages. Alle Zahlen stammen unverändert
aus ``summary.json`` bzw. dem Manifest; fehlende Felder bleiben ``None``.

Trust-Regel: ``community`` und ``self_reported`` Einträge werden nicht
entfernt, sondern in der HTML-Ansicht mit Warnbadge gekennzeichnet.
"""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

TRUST_VALUES = ("community", "trusted", "editorial")
REPRO_VALUES = ("self_reported", "reproduced", "audited")
SCHEMA_VERSION = 1

_CSS = """
:root{color-scheme:dark;--bg:#0f1115;--card:#171a21;--line:#262b36;--txt:#e6e8ee;--dim:#9aa3b2;
--ok:#3ddc97;--mid:#ffd166;--bad:#ff6b6b;--acc:#6aa9ff}
*{box-sizing:border-box}body{margin:0;padding:26px;background:var(--bg);color:var(--txt);
font:15px/1.5 "Segoe UI",system-ui,sans-serif}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
a{color:var(--acc);text-decoration:none}
.sub{color:var(--dim);margin-bottom:14px}
.warn{background:rgba(255,209,102,.12);border:1px solid rgba(255,209,102,.45);
color:var(--mid);border-radius:10px;padding:10px 14px;margin:0 0 16px;font-size:13px}
.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
input,select{background:var(--card);border:1px solid var(--line);color:var(--txt);padding:7px 11px;
border-radius:8px;font-size:14px}
input{min-width:240px}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:8px 11px;border-bottom:1px solid var(--line);font-size:14px}
th{color:var(--dim);font-size:12px;text-transform:uppercase;white-space:nowrap}
tr:last-child td{border-bottom:none}tr:hover td{background:#1c2029}
td.num,th.num{text-align:right}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600}
.p-ok{background:rgba(61,220,151,.15);color:var(--ok)}
.p-mid{background:rgba(255,209,102,.15);color:var(--mid)}
.p-bad{background:rgba(255,107,107,.15);color:var(--bad)}
.badge-warn{display:inline-block;margin-left:4px;padding:0 6px;border-radius:6px;font-size:11px;
font-weight:700;background:rgba(255,107,107,.18);color:var(--bad)}
.env{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;
border:1px solid var(--line)}
.env-open{background:rgba(106,169,255,.14);color:var(--acc)}
.env-hold{background:rgba(154,163,178,.12);color:var(--dim)}
code{color:#b9c7e6}.muted{color:var(--dim);font-size:12px}
.empty{padding:22px;color:var(--dim)}
footer{margin-top:18px;color:var(--dim);font-size:12px}
"""

_HINT = ("Hinweis: Einträge mit <strong>community</strong> oder <strong>self_reported</strong> "
         "sind nicht auditiert. Sie bleiben sichtbar; Trust und Reproduktion stehen in der Tabelle.")

_FILTER_SCRIPT = """
(function(){
  var q=document.getElementById('q'),t=document.getElementById('f-trust'),
      r=document.getElementById('f-repro');
  function apply(){
    var qv=(q.value||'').toLowerCase(),tv=t.value,rv=r.value,n=0;
    var rows=document.querySelectorAll('#lb tbody tr');
    for(var i=0;i<rows.length;i++){
      var row=rows[i];
      var ok=(!qv||row.getAttribute('data-text').indexOf(qv)>=0)&&
             (!tv||row.getAttribute('data-trust')===tv)&&
             (!rv||row.getAttribute('data-repro')===rv);
      row.style.display=ok?'':'none';
      if(ok)n++;
    }
    document.getElementById('count').textContent=n;
  }
  [q,t,r].forEach(function(el){
    el.addEventListener('input',apply);
    el.addEventListener('change',apply);
  });
})();
"""


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _pick(*values):
    """Erster nicht-leerer Wert; fehlende Felder bleiben ``None``."""
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _ci(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    low, high = _number(value[0]), _number(value[1])
    if low is None or high is None:
        return None
    return [low, high]


def _trust(value):
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    return value if value in TRUST_VALUES else None


def _reproduction(value):
    if isinstance(value, str):
        value = value.strip().lower()
        if value in REPRO_VALUES:
            return value
    return "self_reported"


def _backend(value):
    """Backend als Text, falls als String oder Dict (name/url) hinterlegt."""
    if isinstance(value, str):
        return value or None
    if isinstance(value, dict):
        return _pick(value.get("name"), value.get("id"), value.get("url"))
    return None


def _extensions(value):
    if isinstance(value, list):
        return value
    return None


def _read_manifest(run_dir: Path) -> dict:
    data = _load_json(run_dir / "manifest.json")
    return data if isinstance(data, dict) else {}


def collect_entries(results_dir: Path) -> list[dict]:
    """Liest alle ``results/**/summary.json`` rekursiv und baut Einträge.

    Fehlende Felder werden ``None`` (nie geschätzt). Kaputte Dateien werden
    übersprungen, damit ein defekter Lauf das Leaderboard nicht blockiert.
    """
    results_dir = Path(results_dir)
    entries: list[dict] = []
    if not results_dir.is_dir():
        return entries

    for summary_path in sorted(results_dir.rglob("summary.json")):
        summary = _load_json(summary_path)
        if not isinstance(summary, dict):
            continue
        run_dir = summary_path.parent
        manifest = _read_manifest(run_dir)
        meta = summary.get("meta") if isinstance(summary.get("meta"), dict) else {}
        agg = summary.get("aggregate") if isinstance(summary.get("aggregate"), dict) else {}

        run_id = _pick(summary.get("run_id"), run_dir.name)
        if run_id is None:
            continue

        trust = _trust(_pick(
            meta.get("trust"), meta.get("publisher_tier"),
            summary.get("trust"), summary.get("publisher_tier"),
            manifest.get("trust"), manifest.get("publisher_tier"),
        ))
        reproduction = _reproduction(_pick(
            meta.get("reproduction"), meta.get("data_status"),
            summary.get("reproduction"), summary.get("data_status"),
            manifest.get("reproduction"), manifest.get("data_status"),
        ))

        attempts = _pick(meta.get("repeats"), summary.get("attempts"))
        if isinstance(attempts, bool) or not isinstance(attempts, int):
            attempts = None

        energy = _pick(
            meta.get("energy") if isinstance(meta.get("energy"), dict) else None,
            summary.get("energy") if isinstance(summary.get("energy"), dict) else None,
        )
        usage = agg.get("usage") if isinstance(agg.get("usage"), dict) else None
        environment_mode = _pick(meta.get("environment_mode"),
                                 summary.get("environment_mode"),
                                 manifest.get("environment_mode"))
        environment_shared = bool(
            environment_mode == "details"
            and _pick(meta.get("environment_shared_hash"),
                      summary.get("environment_shared_hash"),
                      manifest.get("environment_shared_hash")))

        entries.append({
            "run_id": str(run_id),
            "model": _pick(summary.get("model"), manifest.get("model")),
            "profile": _pick(meta.get("profile"), summary.get("profile")),
            "overall": _number(agg.get("overall")),
            "pass_k": _number(agg.get("pass_k")),
            "ci": _ci(agg.get("ci")),
            "attempts": attempts,
            "timestamp": _pick(meta.get("started"), summary.get("timestamp"),
                               manifest.get("created")),
            "trust": trust,
            "reproduction": reproduction,
            "energy": energy,
            "elapsed_s": _number(_pick(meta.get("elapsed_s"), summary.get("elapsed_s"))),
            "tokens": _number(_pick(usage.get("total_tokens") if usage else None,
                                    agg.get("tokens"), summary.get("tokens"))),
            "backend": _backend(_pick(
                meta.get("backend"), summary.get("backend"), manifest.get("backend"),
                (meta.get("inference") or {}).get("backend") if isinstance(
                    meta.get("inference"), dict) else None,
            )),
            "extensions": _extensions(_pick(meta.get("extensions"), summary.get("extensions"))),
            "environment_mode": environment_mode,
            "environment_shared": environment_shared,
        })
    return entries


def _rank_score(entry: dict) -> float:
    value = entry.get("pass_k")
    if value is None:
        value = entry.get("overall")
    return -1.0 if value is None else float(value)


def rank(entries: list[dict]) -> list[dict]:
    """Absteigend nach pass^k (sonst overall), dann overall, dann Modellname.

    Python sortiert stabil: gleiche Schlüssel behalten ihre Reihenfolge.
    """
    def key(entry: dict):
        overall = entry.get("overall")
        overall = -1.0 if overall is None else float(overall)
        model = str(entry.get("model") or "").lower()
        return (-_rank_score(entry), -overall, model)

    return sorted(entries, key=key)


def _generated_at(entries: list[dict]) -> str:
    """Jüngster Lauf-Zeitstempel als deterministischer Stand."""
    stamps = [e.get("timestamp") for e in entries if isinstance(e.get("timestamp"), str)]
    if stamps:
        return max(stamps)
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def to_json(entries: list[dict], generated_at: str | None = None) -> dict:
    """JSON-Payload mit sortierten Schlüsseln; gleiche Eingabe -> gleiche Ausgabe."""
    payload = {
        "generated_at": generated_at or _generated_at(entries),
        "schema_version": SCHEMA_VERSION,
        "entries": list(entries),
    }
    # Roundtrip normalisiert die Schlüsselreihenfolge auch in verschachtelten Dicts.
    return json.loads(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _pct(value) -> str:
    if value is None:
        return "–"
    return f"{float(value) * 100:.0f} %"


def _pill(value) -> str:
    if value is None:
        return "p-mid"
    return "p-ok" if value >= 0.999 else "p-mid" if value >= 0.5 else "p-bad"


def _ci_text(value) -> str:
    if not value:
        return "–"
    return f"{_pct(value[0])} – {_pct(value[1])}"


def _trust_cell(trust) -> str:
    if trust is None:
        return '<span class="pill p-mid">unbekannt</span>'
    cls = "p-mid" if trust == "community" else "p-ok"
    warn = '<span class="badge-warn">ungeprüft</span>' if trust == "community" else ""
    return f'<span class="pill {cls}">{_e(trust)}</span>{warn}'


def _repro_cell(repro) -> str:
    cls = {"audited": "p-ok", "reproduced": "p-mid"}.get(repro or "", "p-bad")
    text = _e(repro or "unbekannt")
    if repro == "self_reported":
        text += ' <span class="badge-warn">nicht auditiert</span>'
    return f'<span class="pill {cls}">{text}</span>'


def _ext_text(extensions) -> str:
    if not extensions:
        return "–"
    parts = []
    for item in extensions:
        if isinstance(item, dict):
            ident = _pick(item.get("id"), item.get("name"))
            version = item.get("version")
            parts.append(f"{ident} v{version}" if ident and version else str(ident or "?"))
        else:
            parts.append(str(item))
    return _e(", ".join(parts))


def _env_cell(entry: dict) -> str:
    """Nur Kennzeichnung, nie Inhalte: Details offengelegt oder zurückgehalten."""
    if entry.get("environment_shared"):
        return '<span class="env env-open">Details offengelegt</span>'
    if entry.get("environment_mode") == "details":
        return '<span class="env env-hold">Details zurückgehalten</span>'
    return "–"


def _energy_text(energy) -> str:
    if not isinstance(energy, dict):
        return "–"
    value = energy.get("wh_per_1k_tokens")
    if value is None:
        return "–"
    return f"{float(value):.2f} Wh/1k"


def _time_tokens_text(entry: dict) -> str:
    """Kompakte Spalte ``Zeit/Tokens``; fehlende Werte bleiben ``–``."""
    parts = []
    elapsed = entry.get("elapsed_s")
    if elapsed is not None:
        parts.append(f"{float(elapsed):.1f} s")
    tokens = entry.get("tokens")
    if tokens is not None:
        parts.append(f"{float(tokens):,.0f} Tok".replace(",", "."))
    return " · ".join(parts) if parts else "–"


def _rows(entries: list[dict]) -> str:
    if not entries:
        return '<tr><td colspan="13" class="empty">Keine Läufe gefunden.</td></tr>'
    rows = []
    for index, entry in enumerate(entries, start=1):
        trust = entry.get("trust")
        repro = entry.get("reproduction")
        searchable = " ".join(str(entry.get(k) or "") for k in (
            "run_id", "model", "profile", "backend", "trust", "reproduction",
            "environment_mode"))
        cells = [
            f'<td class="num">{index}</td>',
            f'<td><strong>{_e(entry.get("model"))}</strong>'
            f'<div class="muted">{_e(entry.get("run_id"))}</div></td>',
            f'<td class="num"><span class="pill {_pill(entry.get("overall"))}">'
            f'{_pct(entry.get("overall"))}</span></td>',
            f'<td class="num">{_pct(entry.get("pass_k"))}</td>',
            f'<td class="num">{_ci_text(entry.get("ci"))}</td>',
            f'<td>{_trust_cell(trust)}</td>',
            f'<td>{_repro_cell(repro)}</td>',
            f'<td>{_env_cell(entry)}</td>',
            f'<td>{_e(entry.get("backend") or "–")}</td>',
            f'<td>{_ext_text(entry.get("extensions"))}</td>',
            f'<td class="num">{_energy_text(entry.get("energy"))}</td>',
            f'<td class="num">{_e(_time_tokens_text(entry))}</td>',
            f'<td class="muted">{_e(entry.get("timestamp") or "–")}</td>',
        ]
        rows.append(
            f'<tr data-text="{_e(searchable.lower())}" data-trust="{_e(trust or "")}" '
            f'data-repro="{_e(repro or "")}">' + "".join(cells) + "</tr>")
    return "\n".join(rows)


def render_html(payload: dict) -> str:
    """Eigenständige HTML-Seite (Inline-CSS/-JS, keine externen Assets)."""
    entries = payload.get("entries") or []
    generated = payload.get("generated_at") or ""
    trust_options = "".join(
        f'<option value="{value}">{value}</option>' for value in TRUST_VALUES)
    repro_options = "".join(
        f'<option value="{value}">{value}</option>' for value in REPRO_VALUES)
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SANEBench – Leaderboard</title>
<style>{_CSS}</style></head><body>
<h1>SANEBench – Leaderboard</h1>
<div class="sub">Öffentliche, lokal gemessene Modell-Ergebnisse ·
<span id="count">{len(entries)}</span> Einträge · Stand {_e(generated)}</div>
<div class="warn">{_HINT}</div>
<div class="filters">
  <input id="q" placeholder="Filtern nach Modell, Run-ID, Backend …">
  <select id="f-trust"><option value="">Trust: alle</option>{trust_options}</select>
  <select id="f-repro"><option value="">Reproduktion: alle</option>{repro_options}</select>
</div>
<table id="lb"><thead><tr>
<th class="num">Rang</th><th>Modell</th><th class="num">Score</th><th class="num">pass^k</th>
<th class="num">95 %-CI</th><th>Trust</th><th>Reproduktion</th><th>Umgebung</th><th>Backend</th>
<th>Extensions</th><th class="num">Energie</th><th class="num">Zeit/Tokens</th><th>Zeit</th>
</tr></thead><tbody>
{_rows(entries)}
</tbody></table>
<noscript><p class="muted">Filter benötigen JavaScript; die Tabelle ist vollständig sichtbar.</p></noscript>
<footer>Schema v{SCHEMA_VERSION} · Zahlen aus summary.json/Manifest, keine Schätzung ·
statisch erzeugt mit <code>sanebench leaderboard</code></footer>
<script>{_FILTER_SCRIPT}</script>
</body></html>"""


def build(results_dir: Path, out_dir: Path) -> tuple[Path, Path]:
    """Schreibt ``leaderboard.json`` und ``index.html``; gibt beide Pfade zurück."""
    entries = rank(collect_entries(Path(results_dir)))
    payload = to_json(entries)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "leaderboard.json"
    html_path = out / "index.html"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8")
    html_path.write_text(render_html(payload), encoding="utf-8")
    return json_path, html_path
