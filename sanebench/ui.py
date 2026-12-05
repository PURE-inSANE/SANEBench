"""Lokale Web-UI (Stufe 2): Läufe, Setup, Autotune, Publish.

Bewusst ohne Zusatzabhängigkeiten: http.server aus der Standardbibliothek.
Start:  sanebench ui --port 8420

Sprache pro Request: ``?lang=`` > Cookie ``sanebench_lang`` > ``SANEBENCH_LANG`` > ``en``.
Die JSON-API bleibt sprachneutral, ``?lang`` beeinflusst sie nicht.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlparse

from . import autotune, bundle, checks, config, environment, i18n, store
from .studio import Studio

RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
LANG_COOKIE = "sanebench_lang"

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
.langs{margin-left:auto;display:flex;gap:6px}
.langs a{min-width:46px;text-align:center;font-weight:400}
.langs a.on b{font-weight:700}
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
.envbox{width:100%;min-height:55vh;background:var(--card);border:1px solid var(--line);
color:var(--txt);border-radius:10px;padding:12px;font:13px/1.45 Consolas,monospace;
white-space:pre;overflow:auto}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}
"""

_LAYOUT = """<!doctype html>
<html lang="__LANG__"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>__CSS__</style></head><body>
<nav>__NAV__</nav>
__BODY__
<script>__SCRIPT__</script>
</body></html>"""

_INDEX_SCRIPT = """
let RUNS=[];
const pct=v=>v===null||v===undefined?'–':(v*100).toFixed(0)+' %';
const cls=v=>v===null||v===undefined?'p-mid':v>=0.999?'p-ok':v>=0.5?'p-mid':'p-bad';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function render(){
  const m=document.getElementById('fm').value.trim().toLowerCase();
  const c=document.getElementById('fc').value.trim().toLowerCase();
  const list=RUNS.filter(r=>{
    const hit=(r.run_id+' '+r.model).toLowerCase().includes(m);
    const cat=(r.categories||[]).some(x=>String(x).toLowerCase().includes(c));
    return hit && (!c || cat);
  });
  document.getElementById('count').textContent=list.length;
  document.getElementById('empty').style.display=list.length?'none':'';
  document.getElementById('rows').innerHTML=list.map((r,i)=>
    `<tr onclick="location.href='/run/${encodeURIComponent(r.run_id)}'">
      <td class="muted">${i+1}</td>
      <td>${esc(r.model)}<br><span class="muted"><code>${esc(r.run_id)}</code></span></td>
      <td><span class="pill ${cls(r.overall)}">${pct(r.overall)}</span></td>
      <td>${pct(r.pass_k)}</td><td>${r.tests??'–'}</td>
      <td class="muted">${esc(r.started||'')}</td></tr>`).join('');
}
fetch('/api/runs').then(r=>r.json()).then(d=>{RUNS=d.runs||[];render();});
['fm','fc'].forEach(id=>document.getElementById(id).addEventListener('input',render));
document.getElementById('apply').onclick=render;
"""

_AUTOTUNE_SCRIPT = """
const I18N=__I18N__;
const btn=document.getElementById('btn');
const state=document.getElementById('state');
const log=document.getElementById('log');
let timer=null, clicked=false;
function show(d){
  if(d && d.error){ state.textContent=I18N.error.replace('{message}', d.error); return; }
  state.textContent = d.running ? I18N.running.replace('{started}', d.started||'') : I18N.ready;
  log.textContent = (d.log||[]).join('\\n');
  btn.disabled = !!d.running;
  if(clicked && !d.running){ clicked=false; clearInterval(timer); timer=null; location.reload(); }
}
async function poll(){
  try { show(await (await fetch('/api/autotune/status')).json()); }
  catch(e){ state.textContent=I18N.status_unreadable; }
}
btn.onclick=async()=>{
  clicked=true; btn.disabled=true;
  try{
    const r=await fetch('/api/autotune/run',{method:'POST'});
    const d=await r.json();
    if(!r.ok){ show(d); clicked=false; return; }
  }catch(e){ state.textContent=I18N.start_failed; clicked=false; return; }
  if(!timer) timer=setInterval(poll,1500);
  poll();
};
poll();
"""

_PUBLISH_SCRIPT = """
const I18N=__I18N__;
const out=document.getElementById('out');
document.addEventListener('click', async e=>{
  const b=e.target.closest('button.bundle'); if(!b) return;
  const id=b.dataset.run; b.disabled=true; out.textContent=I18N.build.replace('{id}', id);
  try{
    const r=await fetch('/api/publish/'+encodeURIComponent(id),{method:'POST'});
    const d=await r.json();
    if(!r.ok){
      let msg=d.error||r.status;
      if(d.options) msg+='\\nOptionen: '+d.options.join(', ');
      out.textContent=I18N.error.replace('{message}', msg);
      if(d.options && d.options.indexOf('edit')>=0){
        out.textContent += '\\n'+I18N.edit_hint;
      }
    }
    else{
      let txt=I18N.check.replace('{state}', d.ok?I18N.ok:I18N.failed)+'\\n'+I18N.bundle.replace('{path}', d.bundle);
      if(d.environment_mode) txt=I18N.mode.replace('{mode}', d.environment_mode)+'\\n'+txt;
      if(d.problems && d.problems.length) txt+='\\n- '+d.problems.join('\\n- ');
      out.textContent=txt;
    }
  }catch(err){ out.textContent=I18N.error.replace('{message}', err); }
  b.disabled=false;
});
"""

_ENV_SCRIPT = """
const I18N=__I18N__;
const id=__RUN_ID__;
const area=document.getElementById('env');
const findings=document.getElementById('findings');
const status=document.getElementById('state');
function show(d){
  if(d.error){ status.textContent=I18N.error.replace('{message}', d.error); return; }
  area.value=JSON.stringify(d.environment,null,2);
  const list=d.findings||[];
  findings.textContent=list.length
    ? list.map(f=>'- '+f.severity+'/'+f.kind+' (Zeile '+f.line+'): '+f.match).join('\\n')
    : I18N.none;
  status.textContent=I18N.scan
    .replace('{count}', list.length)
    .replace('{critical}', d.critical?I18N.critical:I18N.clear);
}
async function load(){
  try{ show(await (await fetch('/api/environment/'+encodeURIComponent(id))).json()); }
  catch(e){ status.textContent=I18N.error.replace('{message}', e); }
}
async function save(){
  let data;
  try{ data=JSON.parse(area.value); }
  catch(e){ status.textContent=I18N.invalid_json; return; }
  status.textContent=I18N.checking;
  try{
    const r=await fetch('/api/environment/'+encodeURIComponent(id),{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(data)});
    const d=await r.json();
    if(!r.ok){ status.textContent=I18N.error.replace('{message}', d.error||r.status); return; }
    show(d);
  }catch(e){ status.textContent=I18N.error.replace('{message}', e); }
}
document.getElementById('save').onclick=save;
load();
"""



def _e(value) -> str:
    return html.escape("" if value is None else str(value))


def _valid_run_id(run_id: str) -> bool:
    return bool(RUN_ID_RE.fullmatch(run_id or "")) and run_id not in {".", ".."}


def _js_json(data) -> str:
    """JSON für die Einbettung in ``<script>`` absichern."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def _lang_links(path: str, query: str) -> str:
    """DE/EN-Umschalter; vorhandene Query-Parameter bleiben erhalten."""
    pairs = [(k, v) for k, v in parse_qsl(query or "", keep_blank_values=True) if k != "lang"]
    active = i18n.active_language()
    links = []
    for code, label in (("de", "DE"), ("en", "EN")):
        href = _e(f"{path}?{urlencode(pairs + [('lang', code)])}")
        if code == active:
            links.append(f'<a class="lang on" href="{href}"><b>{label}</b></a>')
        else:
            links.append(f'<a class="lang" href="{href}">{label}</a>')
    return '<span class="langs">' + "".join(links) + "</span>"


def _nav(active: str, path: str, query: str) -> str:
    items = (("runs", "/", "ui.nav.runs"), ("setup", "/setup", "ui.nav.setup"),
             ("autotune", "/autotune", "ui.nav.autotune"), ("publish", "/publish", "ui.nav.publish"))
    links = []
    for key, href, label in items:
        css = ' class="on"' if key == active else ""
        links.append(f'<a href="{href}"{css}>{_e(i18n.t(label))}</a>')
    return "".join(links) + _lang_links(path, query)


def _page(title: str, body: str, active: str = "", script: str = "",
          path: str = "/", query: str = "") -> str:
    return (_LAYOUT.replace("__CSS__", _CSS)
            .replace("__LANG__", _e(i18n.active_language()))
            .replace("__TITLE__", _e(i18n.t("ui.title", page=title)))
            .replace("__NAV__", _nav(active, path, query)).replace("__BODY__", body)
            .replace("__SCRIPT__", script))


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
                   for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _kv_table(data: dict) -> str:
    if not data:
        return f'<p class="muted">{_e(i18n.t("ui.no_data"))}</p>'
    rows = [[f"<code>{_e(k)}</code>", _e(json.dumps(v, ensure_ascii=False)
                                         if isinstance(v, (dict, list)) else v)]
            for k, v in sorted(data.items())]
    return _table([i18n.t("ui.col.field"), i18n.t("ui.col.value")], rows)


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


def _run_categories(run_id) -> list[str]:
    """Kategorien eines Laufs aus ``summary.json`` (nur für den UI-Filter)."""
    try:
        path = config.RESULTS_DIR / str(run_id) / "summary.json"
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        cats = (data.get("aggregate") or {}).get("categories") or {}
        return sorted(str(k) for k in cats) if isinstance(cats, dict) else []
    except Exception:
        return []


# --------------------------------------------------------------------------
# Seiten
# --------------------------------------------------------------------------
def _index_page(path: str = "/", query: str = "") -> str:
    body = (
        "<h1>SANEBench</h1>"
        f'<div class="sub">{i18n.t("ui.runs.subtitle", count="<span id=\'count\'>0</span>")}</div>'
        f'<input id="fm" placeholder="{_e(i18n.t("ui.runs.filter_model"))}">\n'
        f'<input id="fc" placeholder="{_e(i18n.t("ui.runs.filter_category"))}">\n'
        f'<button id="apply">{_e(i18n.t("ui.runs.apply"))}</button>\n'
        f'<p id="empty" class="muted" style="display:none">{_e(i18n.t("ui.runs.empty"))}</p>'
        "<table><thead><tr>"
        f'<th>{_e(i18n.t("ui.col.rank"))}</th>'
        f'<th>{_e(i18n.t("ui.col.model"))}</th>'
        f'<th>{_e(i18n.t("ui.col.score"))}</th>'
        f'<th>{_e(i18n.t("ui.col.passk"))}</th>'
        f'<th>{_e(i18n.t("ui.col.tests"))}</th>'
        f'<th>{_e(i18n.t("ui.col.time"))}</th>'
        '</tr></thead><tbody id="rows"></tbody></table>'
    )
    return _page(i18n.t("ui.nav.runs"), body, "runs", _INDEX_SCRIPT, path, query)


def _setup_page(path: str = "/setup", query: str = "") -> str:
    data = setup_data()
    studio = data["studio"]
    parts = [f"<h1>{_e(i18n.t('ui.nav.setup'))}</h1>",
             f'<div class="sub">{i18n.t("ui.setup.subtitle")}</div>']
    if studio.get("ok"):
        parts.append(f'<p><span class="pill p-ok">{_e(i18n.t("ui.setup.reachable"))}</span></p>')
        parts.append(f"<h2>{_e(i18n.t('ui.setup.hardware'))}</h2>"
                     + _kv_table(studio.get("hardware") or {}))
        status = studio.get("status") or {}
        keys = ("gguf_variant", "context_length", "gpu_memory_mode", "gpu_layers",
                "n_cpu_moe", "resident_mib", "requested_load_mode")
        model = status.get("active_model") or "–"
        parts.append(f"<h2>{_e(i18n.t('ui.setup.model'))}</h2>")
        parts.append(f'<p><code>{_e(model)}</code></p>')
        parts.append(_kv_table({k: status[k] for k in keys if k in status}))
    else:
        parts.append(f'<p><span class="pill p-bad">{_e(i18n.t("ui.setup.studio_down"))}</span> '
                     f'<span class="muted">{_e(studio.get("error") or i18n.t("ui.setup.unknown"))}'
                     '</span></p>')

    parts.append(f"<h2>{_e(i18n.t('ui.setup.tools'))}</h2>")
    rows = []
    for name in ("pbcompiler", "node", "python"):
        value = data["tools"].get(name)
        cell = (f"<code>{_e(value)}</code>" if value
                else f'<span class="pill p-mid">{_e(i18n.t("ui.setup.not_found"))}</span>')
        rows.append([_e(name), cell])
    parts.append(_table([i18n.t("ui.col.tool"), i18n.t("ui.col.status")], rows))

    parts.append(f"<h2>{_e(i18n.t('ui.setup.paths'))}</h2>")
    parts.append(_table([i18n.t("ui.col.purpose"), i18n.t("ui.col.path")],
                        [[_e(k), f"<code>{_e(v)}</code>"] for k, v in data["paths"].items()]))
    return _page(i18n.t("ui.nav.setup"), "".join(parts), "setup", path=path, query=query)


def _autotune_page(path: str = "/autotune", query: str = "") -> str:
    data = autotune_data()
    parts = [f"<h1>{_e(i18n.t('ui.nav.autotune'))}</h1>",
             f'<div class="sub">{i18n.t("ui.autotune.subtitle")} '
             '<code>results/autotune.json</code></div>',
             f'<p><button id="btn">{_e(i18n.t("ui.autotune.run"))}</button> '
             '<span id="state" class="muted"></span></p><pre id="log"></pre>']
    entries = data.get("entries") or []
    if not entries:
        parts.append(f'<p class="muted">{_e(i18n.t("ui.autotune.empty"))}</p>')
    best_label = i18n.t("ui.autotune.best")
    for entry in entries:
        best = entry.get("best") or {}
        best_name = best.get("name")
        parts.append(f'<h2>{_e(entry.get("model") or "–")} '
                     f'<span class="muted">{_e(entry.get("measured_at") or "")}</span></h2>')
        rows = []
        for cand in entry.get("candidates") or []:
            name = str(cand.get("name") or "–")
            name_html = (f'{_e(name)} <span class="pill p-ok">{_e(best_label)}</span>'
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
                    (f'<span class="pill p-ok">{_e(i18n.t("ui.yes"))}</span>' if fits
                     else f'<span class="pill p-bad">{_e(i18n.t("ui.no"))}</span>'),
                    "–",
                ])
        parts.append(_table([i18n.t("ui.col.candidate"), "tok/s", "TTFT", "resident",
                             "fits_ram", i18n.t("ui.col.error")], rows))
    script = _AUTOTUNE_SCRIPT.replace("__I18N__", _js_json({
        "running": i18n.t("ui.autotune.running"),
        "ready": i18n.t("ui.autotune.ready"),
        "error": i18n.t("ui.error"),
        "status_unreadable": i18n.t("ui.autotune.status_unreadable"),
        "start_failed": i18n.t("ui.autotune.start_failed"),
    }))
    return _page(i18n.t("ui.nav.autotune"), "".join(parts), "autotune", script, path, query)


def _publish_page(path: str = "/publish", query: str = "") -> str:
    runs = store.recent_runs(100)
    parts = [f"<h1>{_e(i18n.t('ui.nav.publish'))}</h1>",
             f'<div class="sub">{i18n.t("ui.publish.subtitle")}</div>']
    if not runs:
        parts.append(f'<p class="muted">{_e(i18n.t("ui.publish.empty"))}</p>')
    else:
        rows = []
        for run in runs:
            run_id = str(run.get("run_id") or "")
            actions = (f'<button class="bundle" data-run="{_e(run_id)}">'
                       f'{_e(i18n.t("ui.publish.bundle"))}</button>')
            if _valid_run_id(run_id):
                run_dir = config.RESULTS_DIR / run_id
                if (run_dir / environment.RAW_NAME).is_file() or (
                        run_dir / environment.SHARED_NAME).is_file():
                    actions += (f' <a href="{_e("/publish/env/" + run_id)}">'
                                f'{_e(i18n.t("ui.publish.edit_env"))}</a>')
            rows.append([
                f"<code>{_e(run_id)}</code>",
                _e(run.get("model")),
                _e(run.get("tests") if run.get("tests") is not None else "–"),
                _e(run.get("started")),
                actions,
            ])
        parts.append(_table([i18n.t("ui.col.run"), i18n.t("ui.col.model"),
                             i18n.t("ui.col.tests"), i18n.t("ui.col.time"), ""], rows))
    parts.append(f'<pre id="out">{_e(i18n.t("ui.publish.ready"))}</pre>')
    script = _PUBLISH_SCRIPT.replace("__I18N__", _js_json({
        "build": i18n.t("ui.publish.build"),
        "check": i18n.t("ui.publish.check"),
        "ok": i18n.t("ui.publish.ok"),
        "failed": i18n.t("ui.publish.failed"),
        "bundle": i18n.t("ui.publish.bundle_line"),
        "mode": i18n.t("ui.publish.mode"),
        "edit_hint": i18n.t("ui.publish.critical_hint"),
        "error": i18n.t("ui.error"),
    }))
    return _page(i18n.t("ui.nav.publish"), "".join(parts), "publish", script, path, query)


def _env_page(run_id: str, path: str = "/publish", query: str = "") -> str:
    """Große editierbare Textarea für die redigierte Detail-Fassung."""
    parts = [
        f"<h1>{_e(i18n.t('ui.publish.env_title', run=run_id))}</h1>",
        f'<div class="sub">{_e(i18n.t("ui.publish.env_subtitle"))}</div>',
        '<textarea id="env" class="envbox" spellcheck="false"></textarea>',
        '<div class="actions">'
        f'<button id="save">{_e(i18n.t("ui.publish.recheck"))}</button>'
        f'<a href="/publish">{_e(i18n.t("ui.publish.back"))}</a></div>',
        '<pre id="findings"></pre>',
        '<pre id="state"></pre>',
    ]
    script = (_ENV_SCRIPT
              .replace("__I18N__", _js_json({
                  "scan": i18n.t("ui.publish.scan"),
                  "critical": i18n.t("ui.publish.critical"),
                  "clear": i18n.t("ui.publish.clear"),
                  "none": i18n.t("ui.publish.no_findings"),
                  "checking": i18n.t("ui.publish.checking"),
                  "invalid_json": i18n.t("ui.publish.invalid_json"),
                  "error": i18n.t("ui.error"),
              }))
              .replace("__RUN_ID__", _js_json(run_id)))
    return _page(run_id, "".join(parts), "publish", script, path, query)



# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _query_lang(path: str) -> str | None:
    for raw in parse_qs(urlparse(path).query).get("lang") or []:
        lang = i18n.normalize_language(raw)
        if lang:
            return lang
    return None


def _cookie_lang(header: str | None) -> str | None:
    for part in (header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == LANG_COOKIE:
            lang = i18n.normalize_language(unquote(value))
            if lang:
                return lang
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "SANEBenchUI/2.0"

    def log_message(self, fmt, *args):  # leise
        return

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        cookie = getattr(self, "_lang_cookie", None)
        if cookie:
            self.send_header("Set-Cookie", f"{LANG_COOKIE}={cookie}; Path=/; SameSite=Lax")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _send_html(self, code: int, page: str) -> None:
        self._send(code, page.encode("utf-8"), "text/html")

    @staticmethod
    def _error_payload(exc: BaseException) -> dict:
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}

    def _resolve_lang(self) -> tuple[str, str | None]:
        """Sprache pro Request: Query > Cookie > ENV > en. Cookie nur bei ?lang."""
        lang = _query_lang(self.path)
        if lang:
            return lang, lang
        lang = (_cookie_lang(self.headers.get("Cookie"))
                or i18n.normalize_language(os.environ.get("SANEBENCH_LANG"))
                or "en")
        return lang, None

    def do_GET(self) -> None:
        lang, cookie = self._resolve_lang()
        self._lang_cookie = cookie
        try:
            with i18n.language(lang):
                self._route_get()
        except Exception as exc:
            self._send_json(500, self._error_payload(exc))

    def do_POST(self) -> None:
        lang, cookie = self._resolve_lang()
        self._lang_cookie = cookie
        try:
            with i18n.language(lang):
                self._route_post()
        except Exception as exc:
            self._send_json(500, self._error_payload(exc))

    def _route_get(self) -> None:
        parsed = urlparse(self.path)
        path, query = parsed.path, parsed.query
        if path == "/":
            return self._send_html(200, _index_page(path, query))
        if path == "/api/runs":
            try:
                limit = int(self.headers.get("X-Limit", "50") or 50)
            except ValueError:
                limit = 50
            runs = store.recent_runs(max(0, limit))
            for run in runs:
                run["categories"] = _run_categories(run.get("run_id"))
            return self._send_json(200, {"runs": runs})
        if path == "/setup":
            return self._send_html(200, _setup_page(path, query))
        if path == "/api/setup":
            return self._send_json(200, setup_data())
        if path == "/autotune":
            return self._send_html(200, _autotune_page(path, query))
        if path == "/api/autotune":
            return self._send_json(200, autotune_data())
        if path == "/api/autotune/status":
            return self._send_json(200, _autotune_status())
        if path == "/publish":
            return self._send_html(200, _publish_page(path, query))
        if path.startswith("/publish/env/"):
            run_id = unquote(path[len("/publish/env/"):])
            if not _valid_run_id(run_id):
                return self._send_json(400, {"error": "ungültige Run-ID"})
            if not (config.RESULTS_DIR / run_id / "summary.json").is_file():
                return self._send_json(404, {"error": "run not found"})
            return self._send_html(200, _env_page(run_id, path, query))
        if path.startswith("/api/environment/"):
            return self._environment_get(unquote(path[len("/api/environment/"):]))
        if path.startswith("/run/"):
            return self._run_page(unquote(path[len("/run/"):]), path, query)
        return self._send_json(404, {"error": "not found"})

    def _route_post(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/autotune/run":
            if _start_autotune():
                return self._send_json(200, _autotune_status())
            return self._send_json(409, {"error": "Autotune läuft bereits",
                                         "status": _autotune_status()})
        if path.startswith("/api/environment/"):
            return self._environment_post(unquote(path[len("/api/environment/"):]))
        if path.startswith("/api/publish/"):
            return self._publish(unquote(path[len("/api/publish/"):]))
        return self._send_json(404, {"error": "not found"})

    def _read_body(self, limit: int = 1 << 20) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("Content-Length ungültig") from None
        if length < 0:
            raise ValueError("Content-Length ungültig")
        if length > limit:
            raise OverflowError(f"Anfrage zu groß (max. {limit} Bytes)")
        return self.rfile.read(length) if length else b""

    def _json_body(self) -> dict:
        raw = self._read_body()
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON-Objekt erwartet")
        return data

    @staticmethod
    def _meta(run_dir) -> dict:
        try:
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        meta = summary.get("meta")
        return meta if isinstance(meta, dict) else {}

    def _environment_payload(self, run_dir, prepared: dict, meta: dict) -> dict:
        return {
            "run_id": run_dir.name,
            "environment": prepared["data"],
            "findings": prepared["findings"],
            "critical": bool(prepared["critical"]),
            "environment_mode": meta.get("environment_mode"),
            "environment_hash": meta.get("environment_hash"),
            "environment_shared_hash": environment.fingerprint(prepared["data"]),
        }

    def _environment_get(self, run_id: str) -> None:
        if not _valid_run_id(run_id):
            return self._send_json(400, {"error": "ungültige Run-ID"})
        run_dir = config.RESULTS_DIR / run_id
        if not (run_dir / "summary.json").is_file():
            return self._send_json(404, {"error": "run not found"})
        source = environment.load_shared(run_dir)
        if source is None:
            source = environment.load_raw(run_dir)
        if source is None:
            return self._send_json(404, {"error": "keine Umgebungs-Details vorhanden"})
        prepared = environment.prepare_shared(source)
        return self._send_json(200, self._environment_payload(
            run_dir, prepared, self._meta(run_dir)))

    def _environment_post(self, run_id: str) -> None:
        if not _valid_run_id(run_id):
            return self._send_json(400, {"error": "ungültige Run-ID"})
        run_dir = config.RESULTS_DIR / run_id
        if not (run_dir / "summary.json").is_file():
            return self._send_json(404, {"error": "run not found"})
        try:
            data = self._json_body()
        except OverflowError as exc:
            return self._send_json(413, {"error": str(exc)})
        except (ValueError, UnicodeDecodeError) as exc:
            return self._send_json(400, {"error": f"JSON ungültig: {exc}"})
        try:
            environment.save_shared(run_dir, data)
        except (OSError, TypeError) as exc:
            return self._send_json(400, {"error": f"Speichern fehlgeschlagen: {exc}"})
        prepared = environment.prepare_shared(data)
        return self._send_json(200, self._environment_payload(
            run_dir, prepared, self._meta(run_dir)))

    def _publish(self, run_id: str) -> None:
        if not _valid_run_id(run_id):
            return self._send_json(400, {"error": "ungültige Run-ID"})
        run_dir = config.RESULTS_DIR / run_id
        if not (run_dir / "summary.json").is_file():
            return self._send_json(404, {"error": "run not found"})
        query = parse_qs(urlparse(self.path).query)
        try:
            body = self._json_body()
        except OverflowError as exc:
            return self._send_json(413, {"error": str(exc)})
        except (ValueError, UnicodeDecodeError) as exc:
            return self._send_json(400, {"error": f"JSON ungültig: {exc}"})

        def _flag(name: str) -> bool:
            value = body.get(name, (query.get(name) or [""])[0])
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in ("1", "true", "yes", "on")

        requested = body.get("share_env") or (query.get("share_env") or [None])[0]
        details = requested == "details"
        without = _flag("without")
        meta = self._meta(run_dir)

        payload = None
        if details and not without:
            source = environment.load_shared(run_dir)
            if source is None:
                source = environment.load_raw(run_dir)
            if source is None:
                return self._send_json(400, {"error": "keine Umgebungs-Details vorhanden"})
            prepared = environment.prepare_shared(source)
            if prepared["critical"]:
                return self._send_json(409, {
                    "error": "kritischer Fund in den Umgebungs-Details",
                    "options": ["edit", "without"],
                })
            payload = prepared["data"]

        mode = "details" if payload is not None else "fingerprint"
        try:
            out = bundle.build_bundle(
                run_dir, environment_payload=payload, environment_mode=mode,
                environment_hash=meta.get("environment_hash"),
                environment_shared_hash=(environment.fingerprint(payload)
                                         if payload is not None else None))
            ok, problems = bundle.verify_bundle(out)
        except (Exception, SystemExit) as exc:
            return self._send_json(500, {"error": str(exc)[:300]})
        return self._send_json(200, {
            "ok": ok, "bundle": str(out), "problems": problems,
            "environment_mode": mode,
            "environment_hash": meta.get("environment_hash"),
            "environment_shared_hash": (environment.fingerprint(payload)
                                        if payload is not None else None),
        })


    def _run_page(self, run_id: str, path: str = "/", query: str = "") -> None:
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
        raw = (manifest.read_text(encoding="utf-8")[:4000] if manifest.exists()
               else i18n.t("ui.run.no_manifest"))
        body = (f'<h1>{_e(run_id)}</h1>'
                f'<div class="muted">{_e(summary.get("model"))} · '
                f'{_e((summary.get("meta") or {}).get("started"))}</div>'
                f"<h2>{_e(i18n.t('ui.run.categories'))}</h2>"
                + _table([i18n.t("ui.col.category"), "pass@1", "pass^k", "95%-CI",
                          i18n.t("ui.col.tests")], cats)
                + f"<h2>{_e(i18n.t('ui.run.tests'))}</h2>"
                + _table([i18n.t("ui.col.test"), i18n.t("ui.col.category"), "pass@1",
                          "pass^k", i18n.t("ui.col.tok_s")], tests)
                + f"<h2>{_e(i18n.t('ui.run.raw'))}</h2><pre>{_e(raw)}</pre>")
        return self._send_html(200, _page(run_id, body, "runs", path=path, query=query))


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
