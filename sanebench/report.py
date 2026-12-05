"""Markdown-Report und statisches HTML-Dashboard aus summary.json."""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import config
from .i18n import t


def find_run(run_id: str) -> Path:
    if run_id == "latest":
        pointer = config.RESULTS_DIR / "latest.txt"
        if pointer.exists():
            run_id = pointer.read_text(encoding="utf-8").strip()
    path = config.RESULTS_DIR / run_id
    if not path.exists():
        raise SystemExit(t("report.missing", path=path))
    return path


def _load(run_dir: Path) -> dict:
    return json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))


def _fmt_pct(value) -> str:
    if value is None:
        return "–"
    return f"{value * 100:.0f} %"


def soft_cell(entry) -> str:
    """Kompakte Darstellung eines Soft-Judge-Eintrags (auch local/cloud-Paare)."""
    if not isinstance(entry, dict):
        return "–"
    if entry.get("error"):
        return f"Fehler: {str(entry['error'])[:80]}"
    values = [entry.get("aufgabenbezug"), entry.get("korrektheit"),
              entry.get("klarheit")]
    if all(isinstance(v, (int, float)) for v in values):
        total = entry.get("total")
        agreement = entry.get("agreement")
        text = "/".join(str(v) for v in values)
        if total is not None:
            text += f" ({total}/15"
            if agreement is not None:
                text += f", agreement {agreement}"
            text += ")"
        return text
    parts = []
    for key in ("local", "cloud"):
        if isinstance(entry.get(key), dict):
            parts.append(f"{key}: {soft_cell(entry[key])}")
    return " · ".join(parts) if parts else "–"


def stopped_cell(result: dict) -> str | None:
    """Kurzer Stopp-Hinweis zu einem Item (``Stopp: deadline (worker)``)."""
    agentic = result.get("agentic")
    reason = None
    step = None
    if isinstance(agentic, dict):
        reason = agentic.get("stopped_reason")
        step = agentic.get("stopped_at")
        if not reason:
            for run in agentic.get("runs") or []:
                if isinstance(run, dict) and run.get("stopped_reason"):
                    reason = run.get("stopped_reason")
                    step = run.get("stopped_at")
                    break
    if reason:
        return f"Stopp: {reason}" + (f" ({step})" if step else "")
    skip_reason = str(result.get("skip_reason") or "")
    if result.get("skipped") and skip_reason.startswith("agentic:"):
        return f"Stopp: {skip_reason}"
    return None


def build_markdown(summary: dict) -> str:
    meta = summary.get("meta", {})
    inf = meta.get("inference", {}) or {}
    agg = summary.get("aggregate", {})
    lines: list[str] = []
    lines.append(f"# Testlauf {summary['run_id']}")
    lines.append("")
    lines.append(f"- **Modell:** `{summary['model']}`")
    lines.append(f"- **Start:** {meta.get('started', '')}")
    elapsed = meta.get("elapsed_s")
    usage = agg.get("usage") if isinstance(agg.get("usage"), dict) else {}
    total_tokens = usage.get("total_tokens")
    if elapsed is not None or total_tokens is not None:
        parts = []
        if elapsed is not None:
            parts.append(f"**Dauer:** {float(elapsed):.1f} s")
        if total_tokens is not None:
            parts.append(f"**Tokens:** {int(total_tokens)} "
                         f"({int(usage.get('prompt_tokens') or 0)} + "
                         f"{int(usage.get('completion_tokens') or 0)})")
        lines.append("- " + " | ".join(parts))
    canary = meta.get("canary") or {}
    if canary:
        if canary.get("deterministic", True):
            lines.append("- **Determinismus:** ok")
        else:
            n = len(canary.get("diff") or canary.get("items") or [])
            lines.append(f"- **WARNUNG: nicht deterministisch ({n} Items)**")
    lines.append(f"- **Offload:** Modus {inf.get('gpu_memory_mode')}, "
                 f"n_cpu_moe {inf.get('n_cpu_moe')}, Kontext {inf.get('context_length')}, "
                 f"resident {round((inf.get('resident_mib') or 0) / 1024, 1)} GB")
    if inf.get("spec_fallback_reason"):
        lines.append(f"- **MTP-Fallback:** {inf['spec_fallback_reason']}")
    if inf.get("mmproj_fallback_reason"):
        lines.append(f"- **Vision-Fallback:** {inf['mmproj_fallback_reason']}")
    lines.append("")
    ci = agg.get("ci") or [None, None]
    lines.append(f"**Gesamtwertung: {_fmt_pct(agg.get('overall'))}** "
                 f"(pass@1) · **pass^k: {_fmt_pct(agg.get('pass_k'))}** · "
                 f"95 %-CI [{_fmt_pct(ci[0])} – {_fmt_pct(ci[1])}] "
                 f"({agg.get('tests', 0)} Tests, {agg.get('scored', 0)} gewertet, {agg.get('errors', 0)} Fehler)")
    lines.append("")
    lines.append("| Kategorie | Tests | pass@1 | pass^k | 95 %-CI | übersprungene Checks |")
    lines.append("|---|---:|---:|---:|---|---:|")
    for name, cat in sorted(agg.get("categories", {}).items()):
        c = cat.get("ci") or [None, None]
        lines.append(
            f"| {name} | {cat['tests']} | {_fmt_pct(cat.get('pass1'))} | {_fmt_pct(cat.get('pass_k'))} | "
            f"{_fmt_pct(c[0])} – {_fmt_pct(c[1])} | {cat['skipped_checks']} |")
    lines.append("")
    en = meta.get("energy") or {}
    lines.append("## Energie")
    lines.append("")
    if en.get("available"):
        def _num(value, unit=""):
            return "–" if value is None else f"{value} {unit}".strip()

        lines.append("| Kennzahl | Wert |")
        lines.append("|---|---:|")
        lines.append(f"| GPU-Leistung (Ø) | {_num(en.get('mean_gpu_w'), 'W')} |")
        lines.append(f"| System (Rest) | {_num(en.get('system_watt'), 'W')} |")
        lines.append(f"| Idle-Baseline | {_num(en.get('idle_watt'), 'W')} |")
        lines.append(f"| netto | {_num(en.get('net_w'), 'W')} |")
        lines.append(f"| Wh / 1k Tokens | {_num(en.get('wh_per_1k_tokens'))} |")
        if en.get("eur_per_1m_tokens") is not None:
            lines.append(f"| € / 1M Tokens | {_num(en.get('eur_per_1m_tokens'))} |")
        lines.append("")
        lines.append(f"_{en.get('samples_count', 0)} Proben über {_num(en.get('seconds'), 's')}, "
                     f"{en.get('tokens', 0)} Completion-Tokens._")
    else:
        lines.append("nicht gemessen")
    lines.append("")
    lines.append("## Einzelergebnisse")
    lines.append("")
    soft = summary.get("soft") or {}
    soft_items = soft.get("items") or {}
    results = summary.get("results", [])
    has_stop = any(stopped_cell(r) for r in results)
    cols = ["Kategorie", "Test", "pass@1", "pass^k", "tok/s", "TTFT", "Tok", "Dauer"]
    align = ["---", "---", "---:", "---:", "---:", "---:", "---:", "---:"]
    if soft_items:
        cols.append("soft")
        align.append("---")
    if has_stop:
        cols.append("Stopp")
        align.append("---")
    cols.append("Checks")
    align.append("---")
    lines.append("| " + " | ".join(cols) + " |")
    lines.append("|" + "|".join(align) + "|")
    for r in results:
        ttft = r.get("ttft_s")
        item_usage = r.get("usage") if isinstance(r.get("usage"), dict) else {}
        tok = item_usage.get("completion_tokens")
        tok_text = "–" if tok is None else str(int(tok))
        latency = r.get("latency_s")
        dauer_text = "–" if latency is None else f"{float(latency):.1f}"
        checks = ", ".join(
            f"{'✓' if c['passed'] else ('–' if c['skipped'] else '✗')} {c['check']}"
            for c in r.get("checks", [])
        )
        cells = [
            str(r["category"]), str(r["id"]), _fmt_pct(r.get("score")),
            _fmt_pct(r.get("pass_k")), f"{r.get('tok_per_s', 0) or 0:.1f}",
            "–" if ttft is None else f"{ttft*1000:.0f} ms", tok_text, dauer_text,
        ]
        if soft_items:
            cells.append(soft_cell(soft_items.get(r["id"], {})))
        if has_stop:
            cells.append(stopped_cell(r) or "–")
        cells.append(checks)
        lines.append("| " + " | ".join(cells) + " |")
    if soft_items:
        lines.append("")
        lines.append("## Soft-Judge (optional, nicht im Gesamtwert)")
        lines.append("")
        lines.append(f"Modus `{soft.get('mode')}` · Modell `{soft.get('model')}` · "
                     f"Rubric v{soft.get('rubric_version')} · "
                     f"{len(soft_items)} Items")
        if soft.get("error"):
            lines.append("")
            lines.append(f"**Nicht ausgeführt:** {soft['error']}")
        lines.append("")
        lines.append("| Test | Aufgabenbezug | Korrektheit | Klarheit | Gesamt | agreement | Begründung |")
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for item_id, entry in sorted(soft_items.items()):
            nested = isinstance(entry, dict) and (
                isinstance(entry.get("local"), dict)
                or isinstance(entry.get("cloud"), dict))
            variants = ([(key, entry.get(key)) for key in ("local", "cloud")]
                        if nested else [("", entry)])
            for backend, value in variants:
                name = f"{item_id} ({backend})" if backend else item_id
                if not isinstance(value, dict):
                    lines.append(f"| {name} | – | – | – | – | – | – |")
                    continue
                if value.get("error"):
                    reason = str(value["error"]).replace("|", "\\|")
                    lines.append(f"| {name} | – | – | – | – | – | {reason} |")
                    continue
                beg = str(value.get("begruendung") or "").replace("\n", " ")
                beg = beg.replace("|", "\\|")[:160]
                lines.append(
                    f"| {name} | {value.get('aufgabenbezug', '–')} | "
                    f"{value.get('korrektheit', '–')} | {value.get('klarheit', '–')} | "
                    f"{value.get('total', '–')}/15 | {value.get('agreement', '–')} | {beg} |")
    failed = [r for r in summary.get("results", []) if r.get("score") is not None and r["score"] < 1.0]
    if failed:
        lines.append("")
        lines.append("## Fehlgeschlagene Checks")
        lines.append("")
        for r in failed:
            for att in r.get("attempts") or [{"checks": r.get("checks", [])}]:
                for c in att.get("checks", []):
                    if not c["passed"] and not c["skipped"]:
                        lines.append(f"- `{r['category']}/{r['id']}` "
                                     f"(Versuch {att.get('attempt', 1)}) → **{c['check']}**: {c['detail']}")
    lines.append("")
    return "\n".join(lines)


DASHBOARD_TEMPLATE = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SANEBench – __RUN__</title>
<style>
  :root { color-scheme: dark; --bg:#0f1115; --card:#171a21; --line:#262b36; --txt:#e6e8ee;
          --dim:#9aa3b2; --ok:#3ddc97; --bad:#ff6b6b; --mid:#ffd166; --acc:#6aa9ff; }
  * { box-sizing: border-box; }
  body { margin:0; padding:28px; background:var(--bg); color:var(--txt);
         font:15px/1.5 "Segoe UI", system-ui, sans-serif; }
  h1 { font-size:22px; margin:0 0 4px; }
  h2 { font-size:17px; margin:28px 0 10px; }
  .sub { color:var(--dim); margin-bottom:20px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
  .card .label { color:var(--dim); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
  .card .value { font-size:26px; font-weight:600; margin-top:4px; }
  table { width:100%; border-collapse:collapse; background:var(--card); border-radius:12px; overflow:hidden; }
  th, td { text-align:left; padding:9px 12px; border-bottom:1px solid var(--line); font-size:14px; }
  th { color:var(--dim); font-weight:600; font-size:12px; text-transform:uppercase; }
  tr:last-child td { border-bottom:none; }
  .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; }
  .p-ok { background:rgba(61,220,151,.15); color:var(--ok); }
  .p-bad { background:rgba(255,107,107,.15); color:var(--bad); }
  .p-mid { background:rgba(255,209,102,.15); color:var(--mid); }
  .p-skip { background:rgba(154,163,178,.15); color:var(--dim); }
  .bar { height:8px; background:#0b0d11; border-radius:6px; overflow:hidden; min-width:80px; }
  .bar > i { display:block; height:100%; background:var(--acc); }
  input { background:var(--card); border:1px solid var(--line); color:var(--txt);
          padding:8px 12px; border-radius:8px; min-width:240px; }
  code { color:#b9c7e6; }
  .muted { color:var(--dim); }
</style>
</head>
<body>
<h1>SANEBench</h1>
<div class="sub">Run <code>__RUN__</code> · Modell <code>__MODEL__</code> · __START__</div>
<div class="grid" id="cards"></div>
<h2>Kategorien</h2>
<table><thead><tr><th>Kategorie</th><th>Score</th><th>Tests</th><th>Skipped</th></tr></thead>
<tbody id="cats"></tbody></table>
<h2>Tests</h2>
<p><input id="q" placeholder="Filter (Test, Kategorie, Check) …"></p>
<table><thead><tr><th>Kategorie</th><th>Test</th><th>Score</th><th>tok/s</th><th>TTFT</th>
<th>Stopp</th><th>Checks</th><th>Soft</th></tr></thead><tbody id="rows"></tbody></table>
<script>
const DATA = __DATA__;
const pct = v => v === null || v === undefined ? '–' : (v * 100).toFixed(0) + ' %';
const cls = v => v === null || v === undefined ? 'p-skip' : v >= 0.999 ? 'p-ok' : v >= 0.5 ? 'p-mid' : 'p-bad';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

const inf = (DATA.meta.inference || {});
const en = (DATA.meta.energy || {});
const cards = [
  ['Gesamtwertung', pct(DATA.aggregate.overall)],
  ['pass^k', pct(DATA.aggregate.pass_k)],
  ['95 %-CI', (DATA.aggregate.ci || [0,0]).map(pct).join(' – ')],
  ['Tests', DATA.aggregate.tests],
  ['Fehler', DATA.aggregate.errors ?? 0],
  ['Kontext', (inf.context_length || 0).toLocaleString('de-DE')],
  ['tok/s (Ø)', (DATA.results.reduce((a,r)=>a+(r.tok_per_s||0),0) / Math.max(1, DATA.results.length)).toFixed(1)],
  ['Offload', `${inf.gpu_memory_mode || '?'} · MoE ${inf.n_cpu_moe ?? '?'}`],
];
const elapsed = (DATA.meta.elapsed_s !== null && DATA.meta.elapsed_s !== undefined)
  ? DATA.meta.elapsed_s
  : ((DATA.aggregate || {}).latency_s ?? null);
if (elapsed !== null && elapsed !== undefined)
  cards.push(['Dauer (s)', Number(elapsed).toFixed(1)]);
const totalTokens = (((DATA.aggregate || {}).usage) || {}).total_tokens;
if (totalTokens !== null && totalTokens !== undefined)
  cards.push(['Tokens', Number(totalTokens).toLocaleString('de-DE')]);
if (en.available) {
  cards.push(['Energie netto', `${en.net_w ?? '–'} W`]);
  if (en.wh_per_1k_tokens !== null && en.wh_per_1k_tokens !== undefined)
    cards.push(['Wh / 1k Tokens', Number(en.wh_per_1k_tokens).toFixed(2)]);
  if (en.eur_per_1m_tokens !== null && en.eur_per_1m_tokens !== undefined)
    cards.push(['€ / 1M Tokens', Number(en.eur_per_1m_tokens).toFixed(2)]);
}
document.getElementById('cards').innerHTML = cards
  .map(([l, v]) => `<div class="card"><div class="label">${esc(l)}</div><div class="value">${esc(v)}</div></div>`).join('');

document.getElementById('cats').innerHTML = Object.entries(DATA.aggregate.categories || {})
  .sort(([a],[b]) => a.localeCompare(b))
  .map(([name, c]) => `<tr><td>${esc(name)}</td>
     <td><div style="display:flex;gap:8px;align-items:center">
       <span class="pill ${cls(c.score)}">${pct(c.score)}</span>
       <div class="bar"><i style="width:${(c.score||0)*100}%"></i></div></div></td>
     <td>${c.tests}</td><td>${c.skipped_checks}</td></tr>`).join('');

function renderRows(filter) {
  const soft = (DATA.soft && DATA.soft.items) || {};
  function softText(e) {
    if (!e) return '–';
    if (e.error) return 'Err';
    if (e.aufgabenbezug !== undefined && e.aufgabenbezug !== null)
      return `${e.aufgabenbezug}/${e.korrektheit}/${e.klarheit}`;
    const parts = [];
    for (const key of ['local', 'cloud']) if (e[key]) parts.push(`${key}: ${softText(e[key])}`);
    return parts.length ? parts.join(' · ') : '–';
  }
  function stopText(r) {
    const a = r.agentic || {};
    let reason = a.stopped_reason, step = a.stopped_at;
    if (!reason && Array.isArray(a.runs)) {
      for (const run of a.runs) {
        if (run && run.stopped_reason) {
          reason = run.stopped_reason; step = run.stopped_at; break;
        }
      }
    }
    if (reason) return `Stopp: ${reason}` + (step ? ` (${step})` : '');
    if (r.skipped && r.skip_reason && String(r.skip_reason).startsWith('agentic:'))
      return `Stopp: ${r.skip_reason}`;
    return '–';
  }
  const f = (filter || '').toLowerCase();
  document.getElementById('rows').innerHTML = DATA.results.filter(r => {
    const hay = (r.category + ' ' + r.id + ' ' + r.checks.map(c => c.check).join(' ')
      + ' ' + softText(soft[r.id]) + ' ' + stopText(r)
      + (r.skip_reason || '')).toLowerCase();
    return !f || hay.includes(f);
  }).map(r => {
    const checks = r.checks.map(c =>
      `<span class="pill ${c.skipped ? 'p-skip' : c.passed ? 'p-ok' : 'p-bad'}" title="${esc(c.detail)}">${esc(c.check)}</span>`
    ).join(' ');
    const t = r.ttft_s === null || r.ttft_s === undefined ? '–' : (r.ttft_s*1000).toFixed(0) + ' ms';
    const stop = stopText(r);
    return `<tr><td>${esc(r.category)}</td><td>${esc(r.id)}</td>
      <td><span class="pill ${cls(r.score)}">${pct(r.score)}</span></td>
      <td>${(r.tok_per_s||0).toFixed(1)}</td><td>${t}</td>
      <td>${stop === '–' ? '–' : `<span class="pill p-mid">${esc(stop)}</span>`}</td><td>${checks}</td>
      <td>${esc(softText(soft[r.id]))}</td></tr>`;
  }).join('');
}
renderRows('');
document.getElementById('q').addEventListener('input', e => renderRows(e.target.value));
</script>
</body>
</html>
"""


def write_reports(run_id: str = "latest") -> tuple[Path, Path]:
    run_dir = find_run(run_id)
    summary = _load(run_dir)
    md = build_markdown(summary)
    (run_dir / "report.md").write_text(md, encoding="utf-8")
    html_out = (DASHBOARD_TEMPLATE
                .replace("__RUN__", summary["run_id"])
                .replace("__MODEL__", summary["model"])
                .replace("__START__", summary.get("meta", {}).get("started", ""))
                .replace("__DATA__", json.dumps(summary, ensure_ascii=False)))
    (run_dir / "dashboard.html").write_text(html_out, encoding="utf-8")
    return run_dir / "report.md", run_dir / "dashboard.html"


def compare(run_ids: list[str]) -> str:
    rows = []
    for rid in run_ids:
        summary = _load(find_run(rid))
        row = {"run": summary["run_id"], "model": summary["model"],
               "overall": summary["aggregate"]["overall"]}
        for cat, data in summary["aggregate"]["categories"].items():
            row[cat] = data["score"]
        rows.append(row)
    cols = ["run", "model", "overall"] + sorted({k for r in rows for k in r} - {"run", "model", "overall"})
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        cells = []
        for c in cols:
            v = r.get(c)
            cells.append(_fmt_pct(v) if isinstance(v, float) else str(v if v is not None else "–"))
        lines.append("| " + " | ".join(cells) + " |")

    # Delta letzter vs. erster Lauf (für Quant-/Modellvergleiche)
    if len(rows) >= 2:
        first, last = rows[0], rows[-1]
        deltas = []
        for c in cols[2:]:
            a, b = first.get(c), last.get(c)
            if isinstance(a, float) and isinstance(b, float):
                d = b - a
                deltas.append((c, d))
        if deltas:
            lines.append("")
            lines.append(f"**Delta {last['model']} − {first['model']}:**")
            lines.append("")
            lines.append("| Kennzahl | Delta |")
            lines.append("|---|---:|")
            for c, d in sorted(deltas, key=lambda x: x[1]):
                arrow = "▲" if d > 0 else ("▼" if d < 0 else "=")
                lines.append(f"| {c} | {arrow} {d*100:+.1f} pp |")
    return "\n".join(lines)


def list_runs() -> list[dict]:
    out = []
    if not config.RESULTS_DIR.exists():
        return out
    for d in sorted(config.RESULTS_DIR.iterdir(), reverse=True):
        if not d.is_dir() or not (d / "summary.json").exists():
            continue
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        out.append({"run_id": s["run_id"], "model": s["model"],
                    "overall": s.get("aggregate", {}).get("overall"),
                    "started": s.get("meta", {}).get("started")})
    return out
