"""Lokale Web-UI (Stufe 2): Läufe, Setup, Autotune, Publish.

Bewusst ohne Zusatzabhängigkeiten: http.server aus der Standardbibliothek.
Start:  sanebench ui --port 8420
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import autotune, bundle, checks, config, store
from .studio import Studio

RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")

_STATE_LOCK = threading.Lock()
_AUTOTUNE_STATE: dict = {"running": False, "started": None, "log": []}

_CSS = """
:root{color-scheme:dark;--bg:#0f1115;--card:#171a21;--line:#262b36;--txt:#e6e8ee;--dim:#9aa3b2;
--ok:#3ddc97;--mid:#ffd166;--bad:#ff6b6b;--acc:#6aa9ff}
*{box-sizing:border-box}body{margin:0;padding:26px;background:var(--bg);color:var(--txt);
font:15px/1.5 "Segoe UI",system-ui,sans-serif}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
a{color:var(--acc);text-decoration:none}
.sub{color:var(--dim);margin-bottom:18px}
nav{display:flex;gap:8px;margin-bottom:22px;flex-wrap:wrap}
nav a{padding:6px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card)}
nav a.on{border-color:var(--acc);color:#fff;background:#1c2a44}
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
button{background:#1c2a44;border:1px solid var(--acc);color:var(--txt);padding:8px 14px;
border-radius:8px;font-size:14px;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
code{color:#b9c7e6}.muted{color:var(--dim)}
pre{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;
overflow:auto;white-space:pre-wrap}
"""

_LAYOUT = """<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SANEBench – __TITLE__</title>
<style>__CSS__</style></head><body>
<nav>__NAV__</nav>
__BODY__
<script>__SCRIPT__</script>
</body></html>"""

_INDEX_BODY = """
<h1>SANEBench</h1>
<div class="sub">Lokale Modell-Messungen · <span id="count"></span> Läufe</div>
<input id="q" placeholder="Filtern nach Modell oder Run-ID …">
<table><thead><tr><th>Run</th><th>Modell</th><th>pass@1</th><th>pass^k</th><th>Tests</th>
<th>Start</th></tr></thead><tbody id="rows"></tbody></table>
"""

_INDEX_SCRIPT = """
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
"""

_AUTOTUNE_SCRIPT = """
const btn=document.getElementById('btn');
const state=document.getElementById('state');
const log=document.getElementById('log');
let timer=null, clicked=false;
function show(d){
  if(d && d.error){ state.textContent='Fehler: '+d.error; return; }
  state.textContent = d.running ? 'läuft seit '+(d.started||'') : 'bereit';
  log.textContent = (d.log||[]).join('\\n');
  btn.disabled = !!d.running;
  if(clicked && !d.running){ clicked=false; clearInterval(timer); timer=null; location.reload(); }
}
async function poll(){
  try { show(await (await fetch('/api/autotune/status')).json()); }
  catch(e){ state.textContent='Status nicht lesbar'; }
}
btn.onclick=async()=>{
  clicked=true; btn.disabled=true;
  try{
    const r=await fetch('/api/autotune/run',{method:'POST'});
    const d=await r.json();
    if(!r.ok){ show(d); clicked=false; return; }
  }catch(e){ state.textContent='Start fehlgeschlagen'; clicked=false; return; }
  if(!timer) timer=setInterval(poll,1500);
  poll();
};
poll();
"""

_PUBLISH_SCRIPT = """
const out=document.getElementById('out');
document.addEventListener('click', async e=>{
  const b=e.target.closest('button.bundle'); if(!b) return;
  const id=b.dataset.run; b.disabled=true; out.textContent='Baue Bundle für '+id+' …';
  try{
    const r=await fetch('/api/publish/'+encodeURIComponent(id),{method:'POST'});
    const d=await r.json();
    if(!r.ok){ out.textContent='Fehler: '+(d.error||r.status); }
    else{
      let t='Bundle: '+d.bundle+'\\nPrüfung: '+(d.ok?'OK':'FEHLER');
      if(d.problems && d.problems.length) t+='\\n- '+d.problems.join('\\n- ');
      out.textContent=t;
    }
  }catch(err){ out.textContent='Fehler: '+err; }
  b.disabled=false;
});
"""


def _e(value) -> str:
    return html.escape("" if value is None else str(value))


def _valid_run_id(run_id: str) -> bool:
    return bool(RUN_ID_RE.fullmatch(run_id or "")) and run_id not in {".", ".."}


def _nav(active: str) -> str:
    items = (("runs", "/", "Läufe"), ("setup", "/setup", "Setup"),
             ("autotune", "/autotune", "Autotune"), ("publish", "/publish", "Publish"))
    links = []
    for key, href, label in items:
        css = ' class="on"' if key == active else ""
        links.append(f'<a href="{href}"{css}>{label}</a>')
    return "".join(links)


def _page(title: str, body: str, active: str = "", script: str = "") -> str:
    return (_LAYOUT.replace("__CSS__", _CSS).replace("__TITLE__", _e(title))
            .replace("__NAV__", _nav(active)).replace("__BODY__", body)
            .replace("__SCRIPT__", script))


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
                   for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _kv_table(data: dict) -> str:
    if not data:
        return '<p class="muted">keine Daten</p>'
    rows = [[f"<code>{_e(k)}</code>", _e(json.dumps(v, ensure_ascii=False)
                                         if isinstance(v, (dict, list)) else v)]
            for k, v in sorted(data.items())]
    return _table(["Feld", "Wert"], rows)


def _pct(value) -> str:
    return "–" if value is None else f"{value*100:.0f} %"


# --------------------------------------------------------------------------
# Datenaufbereitung
# --------------------------------------------------------------------------
def _collect_studio() -> dict:
    """Studio-Abfragen tolerant kapseln; nie eine Exception nach außen geben."""
    info = {"ok": False, "error": None, "hardware": {}, "status": {}}
    try:
        studio = Studio(timeout=5)
        info["status"] = studio.status() or {}
        info["hardware"] = studio.hardware() or {}
        info["ok"] = True
    except Exception as exc:  # ConnectionError, StudioError, Timeout, ...
        info["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return info


def setup_data() -> dict:
    return {
        "studio": _collect_studio(),
        "tools": {
            "pbcompiler": checks.find_pbcompiler(),
            "node": shutil.which("node"),
            "python": sys.executable or shutil.which("python"),
        },
        "paths": {
            "projekt": str(config.ROOT),
            "results": str(config.RESULTS_DIR),
            "config": str(config.CONFIG_FILE),
        },
    }


def _autotune_status() -> dict:
    with _STATE_LOCK:
        return {"running": _AUTOTUNE_STATE["running"],
                "started": _AUTOTUNE_STATE["started"],
                "log": list(_AUTOTUNE_STATE["log"])}


def autotune_data() -> dict:
    cache = autotune.load_cache()
    entries = list(cache.values())
    entries.sort(key=lambda e: str(e.get("measured_at") or ""), reverse=True)
    return {"entries": entries, "status": _autotune_status()}


def _autotune_log(message: str) -> None:
    with _STATE_LOCK:
        _AUTOTUNE_STATE["log"].append(str(message))
        if len(_AUTOTUNE_STATE["log"]) > 200:
            _AUTOTUNE_STATE["log"] = _AUTOTUNE_STATE["log"][-200:]


def _autotune_worker() -> None:
    try:
        _autotune_log("Autotune gestartet (quick, force).")
        autotune.tune(quick=True, force=True, progress=_autotune_log)
        _autotune_log("Autotune fertig.")
    except BaseException as exc:  # auch SystemExit (kein Modell geladen)
        _autotune_log(f"Fehler: {type(exc).__name__}: {exc}")
    finally:
        with _STATE_LOCK:
            _AUTOTUNE_STATE["running"] = False


def _start_autotune() -> bool:
    with _STATE_LOCK:
        if _AUTOTUNE_STATE["running"]:
            return False
        _AUTOTUNE_STATE.update(running=True,
                               started=time.strftime("%Y-%m-%d %H:%M:%S"),
                               log=[])
    _autotune_log("Autotune angefordert.")
    threading.Thread(target=_autotune_worker, name="autotune-ui", daemon=True).start()
    return True


# --------------------------------------------------------------------------
# Seiten
# --------------------------------------------------------------------------
def _setup_page() -> str:
    data = setup_data()
    studio = data["studio"]
    parts = ["<h1>Setup</h1>",
             '<div class="sub">Hardware, Modell, Werkzeuge und Pfade – '
             'Studio-Abfragen sind tolerant.</div>']
    if studio.get("ok"):
        parts.append('<p><span class="pill p-ok">Studio erreichbar</span></p>')
        parts.append("<h2>Hardware</h2>" + _kv_table(studio.get("hardware") or {}))
        status = studio.get("status") or {}
        keys = ("gguf_variant", "context_length", "gpu_memory_mode", "gpu_layers",
                "n_cpu_moe", "resident_mib", "requested_load_mode")
        model = status.get("active_model") or "–"
        parts.append("<h2>Aktives Modell</h2>")
        parts.append(f'<p><code>{_e(model)}</code></p>')
        parts.append(_kv_table({k: status[k] for k in keys if k in status}))
    else:
        parts.append('<p><span class="pill p-bad">Studio nicht erreichbar</span> '
                     f'<span class="muted">{_e(studio.get("error") or "unbekannt")}</span></p>')

    parts.append("<h2>Werkzeuge</h2>")
    rows = []
    for name in ("pbcompiler", "node", "python"):
        value = data["tools"].get(name)
        cell = f"<code>{_e(value)}</code>" if value else '<span class="pill p-mid">nicht gefunden</span>'
        rows.append([_e(name), cell])
    parts.append(_table(["Werkzeug", "Pfad / Status"], rows))

    parts.append("<h2>Pfade</h2>")
    parts.append(_table(["Zweck", "Pfad"],
                        [[_e(k), f"<code>{_e(v)}</code>"] for k, v in data["paths"].items()]))
    return _page("Setup", "".join(parts), "setup")


def _autotune_page() -> str:
    data = autotune_data()
    parts = ["<h1>Autotune</h1>",
             '<div class="sub">Gemessene Ladekonfigurationen aus '
             '<code>results/autotune.json</code>.</div>',
             '<p><button id="btn">Neu messen</button> '
             '<span id="state" class="muted"></span></p><pre id="log"></pre>']
    entries = data.get("entries") or []
    if not entries:
        parts.append('<p class="muted">Noch keine Messung vorhanden. „Neu messen“ startet '
                     'einen quick-Lauf (nur mit geladenem Modell).</p>')
    for entry in entries:
        best = entry.get("best") or {}
        best_name = best.get("name")
        parts.append(f'<h2>{_e(entry.get("model") or "–")} '
                     f'<span class="muted">{_e(entry.get("measured_at") or "")}</span></h2>')
        rows = []
        for cand in entry.get("candidates") or []:
            name = str(cand.get("name") or "–")
            name_html = (f'{_e(name)} <span class="pill p-ok">Sieger</span>'
                         if name == best_name else _e(name))
            if cand.get("error"):
                rows.append([name_html, "–", "–", "–", "–",
                             f'<span class="pill p-bad">{_e(str(cand["error"])[:200])}</span>'])
            else:
                resident = cand.get("resident_mib")
                fits = cand.get("fits_ram")
                rows.append([
                    name_html,
                    f'{float(cand.get("decode_tps") or 0):.1f}',
                    f'{float(cand.get("ttft_s") or 0) * 1000:.0f} ms',
                    f'{float(resident) / 1024:.1f} GB' if resident else "–",
                    '<span class="pill p-ok">ja</span>' if fits else '<span class="pill p-bad">nein</span>',
                    "–",
                ])
        parts.append(_table(["Kandidat", "tok/s", "TTFT", "resident", "fits_ram", "Fehler"], rows))
    return _page("Autotune", "".join(parts), "autotune", _AUTOTUNE_SCRIPT)


def _publish_page() -> str:
    runs = store.recent_runs(100)
    parts = ["<h1>Publish</h1>",
             '<div class="sub">Ergebnis-Bundle erzeugen und Hashes prüfen.</div>']
    if not runs:
        parts.append('<p class="muted">Keine Läufe im Index.</p>')
    else:
        rows = []
        for run in runs:
            run_id = str(run.get("run_id") or "")
            rows.append([
                f"<code>{_e(run_id)}</code>",
                _e(run.get("model")),
                _e(run.get("tests") if run.get("tests") is not None else "–"),
                _e(run.get("started")),
                f'<button class="bundle" data-run="{_e(run_id)}">Bundle</button>',
            ])
        parts.append(_table(["Run", "Modell", "Tests", "Start", ""], rows))
    parts.append('<pre id="out">Bereit.</pre>')
    return _page("Publish", "".join(parts), "publish", _PUBLISH_SCRIPT)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "SANEBenchUI/2.0"

    def log_message(self, fmt, *args):  # leise
        return

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _send_html(self, code: int, page: str) -> None:
        self._send(code, page.encode("utf-8"), "text/html")

    @staticmethod
    def _error_payload(exc: BaseException) -> dict:
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}

    def do_GET(self) -> None:
        try:
            self._route_get()
        except Exception as exc:
            self._send_json(500, self._error_payload(exc))

    def do_POST(self) -> None:
        try:
            self._route_post()
        except Exception as exc:
            self._send_json(500, self._error_payload(exc))

    def _route_get(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            return self._send_html(200, _page("Läufe", _INDEX_BODY, "runs", _INDEX_SCRIPT))
        if path == "/api/runs":
            try:
                limit = int(self.headers.get("X-Limit", "50") or 50)
            except ValueError:
                limit = 50
            return self._send_json(200, {"runs": store.recent_runs(max(0, limit))})
        if path == "/setup":
            return self._send_html(200, _setup_page())
        if path == "/api/setup":
            return self._send_json(200, setup_data())
        if path == "/autotune":
            return self._send_html(200, _autotune_page())
        if path == "/api/autotune":
            return self._send_json(200, autotune_data())
        if path == "/api/autotune/status":
            return self._send_json(200, _autotune_status())
        if path == "/publish":
            return self._send_html(200, _publish_page())
        if path.startswith("/run/"):
            return self._run_page(unquote(path[len("/run/"):]))
        return self._send_json(404, {"error": "not found"})

    def _route_post(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/autotune/run":
            if _start_autotune():
                return self._send_json(200, _autotune_status())
            return self._send_json(409, {"error": "Autotune läuft bereits",
                                         "status": _autotune_status()})
        if path.startswith("/api/publish/"):
            return self._publish(unquote(path[len("/api/publish/"):]))
        return self._send_json(404, {"error": "not found"})

    def _publish(self, run_id: str) -> None:
        if not _valid_run_id(run_id):
            return self._send_json(400, {"error": "ungültige Run-ID"})
        run_dir = config.RESULTS_DIR / run_id
        if not (run_dir / "summary.json").is_file():
            return self._send_json(404, {"error": "run not found"})
        try:
            out = bundle.build_bundle(run_dir)
            ok, problems = bundle.verify_bundle(out)
        except (Exception, SystemExit) as exc:
            return self._send_json(500, {"error": str(exc)[:300]})
        return self._send_json(200, {"ok": ok, "bundle": str(out), "problems": problems})

    def _run_page(self, run_id: str) -> None:
        if not _valid_run_id(run_id):
            return self._send_json(400, {"error": "ungültige Run-ID"})
        run_dir = config.RESULTS_DIR / run_id
        summary_path = run_dir / "summary.json"
        if not summary_path.exists():
            return self._send_json(404, {"error": "run not found"})
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        aggregate = summary.get("aggregate") or {}

        cats = []
        for cat, value in sorted((aggregate.get("categories") or {}).items()):
            ci = value.get("ci") or [None, None]
            cats.append([
                _e(cat), _pct(value.get("pass1")), _pct(value.get("pass_k")),
                f"{_pct(ci[0])} – {_pct(ci[1])}", _e(value.get("tests")),
            ])
        tests = []
        for row in summary.get("results", []):
            tests.append([
                _e(row.get("id")), _e(row.get("category")), _pct(row.get("score")),
                _pct(row.get("pass_k")), f'{float(row.get("tok_per_s") or 0):.1f}',
            ])

        manifest = run_dir / "manifest.json"
        raw = manifest.read_text(encoding="utf-8")[:4000] if manifest.exists() else "(kein Manifest)"
        body = (f'<h1>{_e(run_id)}</h1>'
                f'<div class="muted">{_e(summary.get("model"))} · '
                f'{_e((summary.get("meta") or {}).get("started"))}</div>'
                "<h2>Kategorien</h2>"
                + _table(["Kategorie", "pass@1", "pass^k", "95%-CI", "Tests"], cats)
                + "<h2>Tests</h2>"
                + _table(["Test", "Kategorie", "pass@1", "pass^k", "tok/s"], tests)
                + f"<h2>Rohdaten</h2><pre>{_e(raw)}</pre>")
        return self._send_html(200, _page(run_id, body, "runs"))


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
