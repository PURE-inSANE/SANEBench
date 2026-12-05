"""Lokale Web-UI (Stufe 1): Läufe ansehen, filtern, Drilldown.

Bewusst ohne Zusatzabhängigkeiten: http.server aus der Standardbibliothek.
Start:  sanebench ui --port 8420
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import config, report, store

PAGE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SANEBench</title>
<style>
:root{color-scheme:dark;--bg:#0f1115;--card:#171a21;--line:#262b36;--txt:#e6e8ee;--dim:#9aa3b2;
--ok:#3ddc97;--mid:#ffd166;--bad:#ff6b6b;--acc:#6aa9ff}
*{box-sizing:border-box}body{margin:0;padding:26px;background:var(--bg);color:var(--txt);
font:15px/1.5 "Segoe UI",system-ui,sans-serif}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
.sub{color:var(--dim);margin-bottom:18px}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:8px 11px;border-bottom:1px solid var(--line);font-size:14px}
th{color:var(--dim);font-size:12px;text-transform:uppercase}
tr:last-child td{border-bottom:none}tr:hover td{background:#1c2029;cursor:pointer}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600}
.p-ok{background:rgba(61,220,151,.15);color:var(--ok)}
.p-mid{background:rgba(255,209,102,.15);color:var(--mid)}
.p-bad{background:rgba(255,107,107,.15);color:var(--bad)}
input{background:var(--card);border:1px solid var(--line);color:var(--txt);padding:8px 12px;
border-radius:8px;min-width:260px;margin-bottom:12px}
code{color:#b9c7e6}.muted{color:var(--dim)}
</style></head><body>
<h1>SANEBench</h1>
<div class="sub">Lokale Modell-Messungen · <span id="count"></span> Läufe</div>
<input id="q" placeholder="Filtern nach Modell oder Run-ID …">
<table><thead><tr><th>Run</th><th>Modell</th><th>pass@1</th><th>pass^k</th><th>Tests</th>
<th>Start</th></tr></thead><tbody id="rows"></tbody></table>
<script>
let RUNS=[];
const pct=v=>v===null||v===undefined?'–':(v*100).toFixed(0)+' %';
const cls=v=>v===null||v===undefined?'p-mid':v>=0.999?'p-ok':v>=0.5?'p-mid':'p-bad';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function render(f=''){
  const q=f.toLowerCase();
  const list=RUNS.filter(r=>(r.run_id+' '+r.model).toLowerCase().includes(q));
  document.getElementById('count').textContent=list.length;
  document.getElementById('rows').innerHTML=list.map(r=>
    `<tr onclick="location.href='/run/${encodeURIComponent(r.run_id)}'">
      <td><code>${esc(r.run_id)}</code></td><td>${esc(r.model)}</td>
      <td><span class="pill ${cls(r.overall)}">${pct(r.overall)}</span></td>
      <td>${pct(r.pass_k)}</td><td>${r.tests??'–'}</td>
      <td class="muted">${esc(r.started||'')}</td></tr>`).join('');
}
fetch('/api/runs').then(r=>r.json()).then(d=>{RUNS=d.runs||[];render();});
document.getElementById('q').addEventListener('input',e=>render(e.target.value));
</script></body></html>"""

RUN_PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<title>__RUN__</title><style>
body{background:#0f1115;color:#e6e8ee;font:15px/1.5 "Segoe UI",sans-serif;margin:0;padding:26px}
h1{font-size:20px;margin:0 0 6px}a{color:#6aa9ff;text-decoration:none}
table{width:100%;border-collapse:collapse;margin-top:16px;background:#171a21;border-radius:10px;overflow:hidden}
th,td{padding:8px 11px;border-bottom:1px solid #262b36;text-align:left;font-size:14px}
th{color:#9aa3b2;font-size:12px;text-transform:uppercase}
pre{background:#171a21;border:1px solid #262b36;border-radius:10px;padding:12px;overflow:auto}
</style></head><body>
<a href="/">← alle Läufe</a><h1>__RUN__</h1>
<div class="muted">__MODEL__ · __START__</div>
<h2>Kategorien</h2><table><thead><tr><th>Kategorie</th><th>pass@1</th><th>pass^k</th><th>95%-CI</th>
<th>Tests</th></tr></thead><tbody>__CATS__</tbody></table>
<h2>Tests</h2><table><thead><tr><th>Test</th><th>Kategorie</th><th>pass@1</th><th>pass^k</th>
<th>tok/s</th></tr></thead><tbody>__TESTS__</tbody></table>
<h2>Rohdaten</h2><pre>__RAW__</pre>
</body></html>"""


def _pct(v) -> str:
    return "–" if v is None else f"{v*100:.0f} %"


class Handler(BaseHTTPRequestHandler):
    server_version = "SANEBenchUI/1.0"

    def log_message(self, fmt, *args):  # leise
        return

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, PAGE.encode("utf-8"), "text/html")
        if path == "/api/runs":
            cutoff = max(0, int(self.headers.get("X-Limit", "50") or 50))
            return self._send(200, json.dumps({"runs": store.recent_runs(cutoff)}).encode("utf-8"))
        if path.startswith("/run/"):
            run_id = unquote(path[len("/run/"):])
            return self._run_page(run_id)
        return self._send(404, b'{"error":"not found"}')

    def _run_page(self, run_id: str) -> None:
        run_dir = config.RESULTS_DIR / run_id
        summary_path = run_dir / "summary.json"
        if not summary_path.exists():
            return self._send(404, b'{"error":"run not found"}', "text/html")
        s = json.loads(summary_path.read_text(encoding="utf-8"))
        cats = "".join(
            f"<tr><td>{c}</td><td>{_pct(v.get('pass1'))}</td><td>{_pct(v.get('pass_k'))}</td>"
            f"<td>{_pct((v.get('ci') or [None])[0])} – {_pct((v.get('ci') or [None, None])[1])}</td>"
            f"<td>{v.get('tests')}</td></tr>"
            for c, v in sorted(s["aggregate"]["categories"].items())
        )
        tests = "".join(
            f"<tr><td>{r['id']}</td><td>{r['category']}</td><td>{_pct(r.get('score'))}</td>"
            f"<td>{_pct(r.get('pass_k'))}</td><td>{r.get('tok_per_s') or 0:.1f}</td></tr>"
            for r in s.get("results", [])
        )
        manifest = run_dir / "manifest.json"
        raw = manifest.read_text(encoding="utf-8")[:4000] if manifest.exists() else "(kein Manifest)"
        html = (RUN_PAGE.replace("__RUN__", run_id)
                .replace("__MODEL__", s.get("model", ""))
                .replace("__START__", s.get("meta", {}).get("started", ""))
                .replace("__CATS__", cats).replace("__TESTS__", tests)
                .replace("__RAW__", raw.replace("<", "&lt;")))
        self._send(200, html.encode("utf-8"), "text/html")


def serve(port: int = 8420, host: str = "127.0.0.1", open_browser: bool = True) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"SANEBench UI: {url}  (Strg+C beendet)")
    if open_browser:
        threading.Timer(0.8, lambda: __import__("webbrowser").open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbeendet")
    finally:
        httpd.server_close()
