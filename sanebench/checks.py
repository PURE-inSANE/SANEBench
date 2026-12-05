"""Deklarative Checks für Modellantworten.

Jeder Check ist ein Dict mit genau einem Schlüssel, z. B.:

    - not_contains: "```"
    - json_schema: {type: object, required: [name]}
    - max_words: 60
    - lang: de
    - purebasic_compile: true

Ergebnis je Check: {check, passed, skipped, detail}
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .studio import ChatResult

# --------------------------------------------------------------------------
# Hilfen
# --------------------------------------------------------------------------
GERMAN_STOPWORDS = {
    "der", "die", "das", "und", "ist", "nicht", "ein", "eine", "mit", "für", "auf",
    "sich", "wird", "werden", "auch", "aber", "als", "dass", "es", "im", "zu", "von",
}
ENGLISH_MARKERS = {"the", "and", "is", "of", "to", "that", "with", "this", "for", "are"}


def _strip_code_fences(text: str) -> str:
    m = re.search(r"```(?:[a-zA-Z0-9_+-]+)?\s*\n(.*?)```", text, re.S)
    return m.group(1) if m else text


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÄÖÜäöüß0-9']+", text)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"[.!?]+\s", text.strip()) if s.strip()]


def _json_candidates(text: str):
    yield text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        yield fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        yield text[start:end + 1]
    start, end = text.find("["), text.rfind("]")
    if 0 <= start < end:
        yield text[start:end + 1]


def parse_json(text: str):
    for cand in _json_candidates(text):
        try:
            return json.loads(cand), cand
        except ValueError:
            continue
    return None, None


def _schema_errors(value, schema, path="$") -> list[str]:
    """Minimaler JSON-Schema-Validator (type, required, properties, items, enum,
    minimum, maximum, minLength, maxLength, minItems, maxItems, pattern, const)."""
    errs: list[str] = []
    if not isinstance(schema, dict):
        return errs

    expected = schema.get("type")
    if expected:
        types = expected if isinstance(expected, list) else [expected]
        ok = False
        for t in types:
            if t == "object" and isinstance(value, dict):
                ok = True
            elif t == "array" and isinstance(value, list):
                ok = True
            elif t == "string" and isinstance(value, str):
                ok = True
            elif t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
                ok = True
            elif t == "integer" and isinstance(value, int) and not isinstance(value, bool):
                ok = True
            elif t == "boolean" and isinstance(value, bool):
                ok = True
            elif t == "null" and value is None:
                ok = True
        if not ok:
            return [f"{path}: erwartet {expected}, bekam {type(value).__name__}"]

    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: const {schema['const']!r} verletzt ({value!r})")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: nicht in enum {schema['enum']} ({value!r})")

    if isinstance(value, dict):
        for key in schema.get("required", []) or []:
            if key not in value:
                errs.append(f"{path}: Pflichtfeld '{key}' fehlt")
        props = schema.get("properties") or {}
        for key, sub in props.items():
            if key in value:
                errs.extend(_schema_errors(value[key], sub, f"{path}.{key}"))
        addl = schema.get("additionalProperties")
        if addl is False:
            for key in value:
                if key not in props:
                    errs.append(f"{path}: unerlaubtes Feld '{key}'")

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for i, item in enumerate(value):
                errs.extend(_schema_errors(item, items, f"{path}[{i}]"))
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: nur {len(value)} Elemente, min {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: {len(value)} Elemente, max {schema['maxItems']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: {value} > maximum {schema['maximum']}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: Länge {len(value)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: Länge {len(value)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: Pattern {schema['pattern']!r} nicht erfüllt")
    return errs


PURECOMPILER_CANDIDATES = [
    r"C:\Program Files\PureBasic\Compilers\pbcompiler.exe",
    r"C:\Program Files (x86)\PureBasic\Compilers\pbcompiler.exe",
    r"C:\PureBasic\Compilers\pbcompiler.exe",
]
PURECOMPILER_GLOBS = [
    r"C:\Program Files\PureBasic*\Compilers\pbcompiler.exe",
    r"C:\Program Files (x86)\PureBasic*\Compilers\pbcompiler.exe",
    r"C:\ProgramData\PureBasic*\Compilers\pbcompiler.exe",
]


def find_pbcompiler() -> str | None:
    env = os.environ.get("PBCOMPILER")
    if env and Path(env).exists():
        return env
    for cand in PURECOMPILER_CANDIDATES:
        if Path(cand).exists():
            return cand
    import glob as _glob
    for pattern in PURECOMPILER_GLOBS:
        for match in sorted(_glob.glob(pattern), reverse=True):
            if Path(match).exists():
                return match
    return shutil.which("pbcompiler")


def _image_path_from_ctx(arg, ctx: dict | None) -> Path | None:
    """Bildpfad aus dem Kontext (oder optionalem ``file``-Argument)."""
    ctx = ctx or {}
    if isinstance(arg, str) and arg:
        return Path(arg)
    if isinstance(arg, dict) and arg.get("file"):
        name = Path(str(arg["file"]))
        base = ctx.get("image_path")
        if name.is_absolute() or not base:
            return name
        return Path(base).parent / name
    base = ctx.get("image_path")
    return Path(base) if base else None


# --------------------------------------------------------------------------
# HTML-/Struktur-Checks (nur Antworttext, kein Ausführen von Modellcode)
# --------------------------------------------------------------------------
INLINE_SCRIPT_RE = re.compile(
    r"<script\b(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script\s*>", re.I | re.S)


def _check_html_page(text: str, arg) -> dict:
    """Prüft eine vollständige, eigenständige HTML-Seite: Struktur, Canvas,
    Inline-Script, keine externen Ressourcen. ``require`` listet zusätzliche
    Pflichtbestandteile (canvas, script, requestAnimationFrame, …)."""
    opts = arg if isinstance(arg, dict) else {}
    lower = text.lower()
    errors: list[str] = []

    if "<!doctype" not in lower and "<html" not in lower:
        errors.append("keine vollständige Seite (<!doctype oder <html fehlt)")

    external = [
        (r"<script\b[^>]*\bsrc\s*=", "externes <script src=…>"),
        (r"<link\b[^>]*\bhref\s*=", "externes <link href=…>"),
        (r"https?://", "externe URL"),
        (r"\bfetch\s*\(", "Netzwerkaufruf fetch(…)"),
        (r"\bimport\s*\(\s*['\"]https?://", "dynamischer Import einer URL"),
    ]
    for pattern, label in external:
        found = re.search(pattern, text, re.I | re.S)
        if found:
            errors.append(f"{label}: {found.group(0)[:60]!r} (keine externen Ressourcen erlaubt)")

    canvas = re.search(r"<canvas\b([^>]*)>", text, re.I | re.S)
    if not canvas:
        errors.append("<canvas fehlt")
    else:
        attrs = canvas.group(1)
        has_id = re.search(r"\bid\s*=", attrs, re.I) is not None
        has_size = bool(re.search(r"\bwidth\s*=", attrs, re.I)
                        and re.search(r"\bheight\s*=", attrs, re.I))
        if not has_id and not has_size:
            errors.append("<canvas ohne id oder width/height")

    inline = [block for block in INLINE_SCRIPT_RE.findall(text) if block.strip()]
    if not re.search(r"<script\b", text, re.I):
        errors.append("<script fehlt")
    elif not inline:
        errors.append("kein Inline-<script> (nur externe src-Verweise)")

    token_map = {
        "canvas": r"<canvas\b",
        "script": r"<script\b",
        "inline_script": None,
        "doctype": r"<!doctype",
        "html": r"<html\b",
        "requestAnimationFrame": r"requestAnimationFrame\s*\(",
    }
    for want in (opts.get("require") or []):
        key = str(want).strip().lower()
        if key == "inline_script":
            if not inline:
                errors.append("Pflicht 'inline_script' fehlt")
            continue
        pattern = token_map.get(key) or re.escape(str(want))
        if not re.search(pattern, text, re.I | re.S):
            errors.append(f"Pflichtbestandteil '{want}' fehlt")

    if errors:
        # Duplikate (z. B. <script fehlt + require script) zusammenfassen.
        unique = list(dict.fromkeys(errors))
        return {"check": "html_page", "passed": False, "skipped": False,
                "detail": "; ".join(unique[:6])}
    return {"check": "html_page", "passed": True, "skipped": False,
            "detail": f"{len(inline)} Inline-Script(e), keine externen Ressourcen"}


def _check_html_js_syntax(text: str, ok, bad, skip) -> dict:
    """Extrahiert Inline-<script>-Blöcke und prüft sie mit ``node --check``.
    Ohne Node: ``skipped``. Es wird nichts ausgeführt, nur die Syntax geprüft."""
    blocks = [block for block in INLINE_SCRIPT_RE.findall(text) if block.strip()]
    if not blocks:
        return bad("kein Inline-<script> gefunden")
    node = shutil.which("node")
    if not node:
        return skip("node nicht gefunden")
    with tempfile.TemporaryDirectory() as td:
        for index, block in enumerate(blocks, 1):
            src = Path(td) / f"inline{index}.js"
            src.write_text(block, encoding="utf-8")
            try:
                proc = subprocess.run([node, "--check", str(src)],
                                      capture_output=True, text=True, timeout=30,
                                      errors="replace")
            except subprocess.TimeoutExpired:
                return bad("node --check Timeout")
            except OSError as exc:
                return skip(f"node nicht ausführbar: {exc}")
            if proc.returncode != 0:
                out = (proc.stderr or "") + (proc.stdout or "")
                lines = [line.strip() for line in out.splitlines() if line.strip()]
                line = next((ln for ln in lines if "error" in ln.lower()),
                            lines[0] if lines else "unbekannter Syntaxfehler")
                return bad(f"JavaScript-Syntaxfehler: {line[:200]}")
    return ok(f"{len(blocks)} Inline-Script(e) syntaktisch ok")


def _check_voxel_structure(text: str, arg, ok, bad) -> dict:
    """Prüft Pagoden-/Voxel-Strukturmerkmale im Antworttext – bewusst weich,
    damit Programmierfähigkeit zählt, nicht Stil: Schleifen ODER eine
    Ebenen-Variable plus geforderte Schlüsselwörter (case-insensitiv)."""
    opts = arg if isinstance(arg, dict) else {}
    try:
        min_loops = int(opts.get("min_loops", 2))
    except (TypeError, ValueError):
        min_loops = 2
    tokens = list(opts.get("required_tokens") or ["voxel"])

    loops = len(re.findall(r"\bfor\b|\.forEach\s*\(", text, re.I))
    has_layers = bool(re.search(r"\b(layers?|ebenen?|etagen?)\b", text, re.I))
    lower = text.lower()
    missing = [str(tok) for tok in tokens if str(tok).lower() not in lower]

    problems: list[str] = []
    if loops < min_loops and not has_layers:
        problems.append(f"nur {loops} Schleife(n) (< {min_loops}) und keine layers/ebenen-Variable")
    if missing:
        problems.append(f"fehlende Merkmale: {', '.join(missing)}")
    if problems:
        return bad("; ".join(problems))
    return ok(f"{loops} Schleife(n), Merkmale {', '.join(map(str, tokens))}")


# --------------------------------------------------------------------------
# Check-Dispatch
# --------------------------------------------------------------------------
def run_check(spec: dict, result: ChatResult, test: dict, ctx: dict | None = None) -> dict:
    """Führt genau einen Check aus."""
    (name, arg), = spec.items()
    text = result.text or ""
    name = name.strip()

    def ok(detail="") -> dict:
        return {"check": name, "passed": True, "skipped": False, "detail": detail}

    def bad(detail="") -> dict:
        return {"check": name, "passed": False, "skipped": False, "detail": detail}

    def skip(detail="") -> dict:
        return {"check": name, "passed": False, "skipped": True, "detail": detail}

    if name == "contains":
        return ok() if re.search(arg, text, re.I | re.S) else bad(f"Muster {arg!r} fehlt")
    if name == "not_contains":
        m = re.search(arg, text, re.I | re.S)
        return bad(f"Verbotenes Muster {arg!r} gefunden: {m.group(0)[:80] if m else ''}") if m else ok()
    if name == "regex":
        m = re.search(arg, text, re.S)
        return ok(m.group(0)[:80]) if m else bad(f"Regex {arg!r} nicht erfüllt")
    if name == "not_regex":
        m = re.search(arg, text, re.S)
        return bad(f"Regex {arg!r} traf: {m.group(0)[:80]}") if m else ok()
    if name == "starts_with":
        return ok() if text.lstrip().startswith(arg) else bad(f"beginnt nicht mit {arg!r}")
    if name == "ends_with":
        return ok() if text.rstrip().endswith(arg) else bad(f"endet nicht mit {arg!r}")
    if name == "max_words":
        n = len(_words(text))
        return ok(f"{n} Wörter") if n <= int(arg) else bad(f"{n} Wörter > {arg}")
    if name == "min_words":
        n = len(_words(text))
        return ok(f"{n} Wörter") if n >= int(arg) else bad(f"{n} Wörter < {arg}")
    if name == "max_sentences":
        n = len(_sentences(text))
        return ok(f"{n} Sätze") if n <= int(arg) else bad(f"{n} Sätze > {arg}")
    if name == "exact_count":
        # {"value": "X", "count": 3}
        n = len(re.findall(re.escape(str(arg["value"])), text))
        return ok(f"{n}x") if n == int(arg["count"]) else bad(f"{n}x statt {arg['count']}x")
    if name == "json_parse":
        data, _ = parse_json(text)
        return ok() if data is not None else bad("kein valides JSON gefunden")
    if name == "json_schema":
        data, _ = parse_json(text)
        if data is None:
            return bad("kein valides JSON gefunden")
        errs = _schema_errors(data, arg)
        return bad("; ".join(errs[:5])) if errs else ok()
    if name == "json_field":
        # {"path": "a.b", "equals": 3} oder {"path": "a", "min": 2}
        data, _ = parse_json(text)
        if data is None:
            return bad("kein valides JSON gefunden")
        cur = data
        for part in str(arg["path"]).split("."):
            if isinstance(cur, list):
                cur = cur[int(part)]
            else:
                cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None:
                return bad(f"Pfad {arg['path']} fehlt")
        if "equals" in arg and cur != arg["equals"]:
            return bad(f"{arg['path']}={cur!r} != {arg['equals']!r}")
        if "min" in arg and not (isinstance(cur, (int, float)) and cur >= arg["min"]):
            return bad(f"{arg['path']}={cur!r} < {arg['min']}")
        if "contains" in arg and str(arg["contains"]).lower() not in str(cur).lower():
            return bad(f"{arg['path']} enthält nicht {arg['contains']!r}")
        return ok(f"{arg['path']}={cur!r}")
    if name == "lang":
        words = [w.lower() for w in _words(text)]
        if len(words) < 8:
            return skip("zu kurz für Spracherkennung")
        de = sum(1 for w in words if w in GERMAN_STOPWORDS)
        en = sum(1 for w in words if w in ENGLISH_MARKERS)
        ratio = de / max(de + en, 1)
        return ok(f"de-Anteil {ratio:.0%}") if ratio >= float(arg) else bad(f"de-Anteil nur {ratio:.0%}")
    if name == "umlauts_ok":
        bad_forms = re.findall(r"\b\w*(?:ae|oe|ue)\w*\b", text)
        ignore = {"quelle", "neue", "neuen", "neuer", "neues", "queue", "duell", "aktuell",
                  "manuell", "loyal", "blue", "value", "true", "false", "request", "queue"}
        hits = [w for w in bad_forms if w.lower() not in ignore]
        return bad(f"verdächtige Umschrift: {', '.join(hits[:5])}") if hits else ok()
    if name == "tool_call":
        calls = result.tool_calls or []
        if not calls:
            return bad("kein Tool-Call")
        names = [c.get("function", {}).get("name") for c in calls]
        if arg.get("name") and arg["name"] not in names:
            return bad(f"erwartet {arg['name']}, bekam {names}")
        target = next((c for c in calls if c.get("function", {}).get("name") == arg.get("name")), calls[0])
        args = target.get("function", {}).get("arguments") or {}
        missing = [k for k in (arg.get("required_args") or []) if k not in args]
        if missing:
            return bad(f"fehlende Argumente: {missing}")
        for key, want in (arg.get("args") or {}).items():
            if str(args.get(key)).lower() != str(want).lower():
                return bad(f"{key}={args.get(key)!r} != {want!r}")
        return ok(f"{names}")
    if name == "no_tool_call":
        return bad("unerwarteter Tool-Call") if result.tool_calls else ok()
    if name == "purebasic_compile":
        compiler = find_pbcompiler()
        if not compiler:
            return skip("pbcompiler nicht gefunden")
        code = _strip_code_fences(text).strip()
        if not code:
            return bad("kein Code in der Antwort")
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "check.pb"
            src.write_text(code, encoding="utf-8")
            exe = Path(td) / "check.exe"
            cmd = [compiler, "/CONSOLE", "/EXE", str(exe), str(src)]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except subprocess.TimeoutExpired:
                return bad("Compiler-Timeout")
            out = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode == 0 and not re.search(r"\berror\b", out, re.I):
                return ok("kompiliert")
            first = next((ln for ln in out.splitlines() if ln.strip()), "")
            return bad(f"Compiler-Fehler: {first[:160]}")
    if name == "exec_compile":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext (kein exec-Block oder leerer Code)")
        if not ex.available:
            return skip(ex.error or "Runtime fehlt")
        return ok("kompiliert") if ex.compiled else bad((ex.compile_output or ex.error or "Compiler-Fehler")[:300])
    if name == "exec_run":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext")
        if not ex.available:
            return skip(ex.error or "Runtime fehlt")
        if ex.error and ex.exit_code is None:
            return bad(ex.error)
        want = (arg or {}).get("exit_code", 0) if isinstance(arg, dict) else 0
        return ok(f"exit={ex.exit_code}") if ex.exit_code == want else bad(
            f"exit={ex.exit_code}, erwartet {want}; stderr={ex.stderr[:120]}")
    if name == "exec_stdout":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext")
        if not ex.available:
            return skip(ex.error or "Runtime fehlt")
        pattern = arg if isinstance(arg, str) else (arg or {}).get("regex", "")
        m = re.search(pattern, ex.stdout or "", re.I | re.S)
        return ok(m.group(0)[:80]) if m else bad(f"Muster {pattern!r} nicht in stdout: {(ex.stdout or '')[:120]!r}")
    if name == "exec_stderr_empty":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext")
        return ok() if not (ex.stderr or "").strip() else bad(f"stderr: {ex.stderr[:200]}")
    if name == "exec_artifact":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext")
        if not ex.available:
            return skip(ex.error or "Runtime fehlt")
        want = arg.get("name") if isinstance(arg, dict) else str(arg)
        found = (ex.artifacts or {}).get(want)
        if not found:
            return bad(f"Artefakt '{want}' fehlt (erzeugt: {sorted((ex.artifacts or {})) or 'nichts'})")
        return ok(f"{want} {found[:12]}")
    if name == "image_spec":
        ex = (ctx or {}).get("exec")
        if not ex:
            return skip("kein Exec-Kontext")
        if not ex.available:
            return skip(ex.error or "Runtime fehlt")
        try:
            import io

            from PIL import Image

            from .visual import check_spec
        except ImportError:
            return skip("Pillow fehlt")
        arg = arg or {}
        filename = arg.get("file", "out.png") if isinstance(arg, dict) else str(arg)
        files = getattr(ex, "artifact_files", None) or {}
        data = files.get(filename)
        if data is None:
            return bad(f"Artefakt '{filename}' fehlt (erzeugt: "
                       f"{sorted(files) or sorted(ex.artifacts or {}) or 'nichts'})")
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.load()
                width, height = img.size
                errors = check_spec(img, arg)
        except Exception as exc:  # defekte/keine Bilddatei
            return bad(f"Bild '{filename}' nicht lesbar: {exc}")
        if errors:
            return bad("; ".join(errors[:6]))
        return ok(f"{filename} {width}x{height}, {len(data)} B")
    if name == "image_exists":
        path = _image_path_from_ctx(arg, ctx)
        # Fallback: Bild wurde als Exec-Artefakt erzeugt (Bytes im Speicher).
        ex = (ctx or {}).get("exec")
        files = getattr(ex, "artifact_files", None) or {}
        if files and (path is None or not path.exists()):
            wanted = arg.get("file") if isinstance(arg, dict) else arg
            filename = str(wanted) if wanted else "out.png"
            data = files.get(filename)
            if data is None:
                return bad(f"Artefakt '{filename}' fehlt (erzeugt: {sorted(files)})")
            if len(data) <= 100:
                return bad(f"{filename} zu klein: {len(data)} B (min >100)")
            if data[:8] != b"\x89PNG\r\n\x1a\n":
                return bad(f"{filename}: keine PNG-Signatur: {data[:8]!r}")
            return ok(f"{filename}, {len(data)} B, PNG")
        if path is None:
            return skip("kein Bildpfad im Kontext")
        try:
            if not path.exists():
                return bad(f"Datei fehlt: {path}")
            size = path.stat().st_size
            if size <= 100:
                return bad(f"zu klein: {size} B (min >100)")
            with path.open("rb") as fh:
                signature = fh.read(8)
            if signature != b"\x89PNG\r\n\x1a\n":
                return bad(f"keine PNG-Signatur: {signature!r}")
            try:
                from PIL import Image
                with Image.open(path) as img:
                    img.verify()
            except ImportError:
                pass
            except Exception as exc:
                return bad(f"PNG nicht lesbar: {exc}")
        except OSError as exc:
            return bad(f"Datei nicht lesbar: {exc}")
        return ok(f"{path.name}, {size} B, PNG")
    if name == "image_similarity":
        opts = arg if isinstance(arg, dict) else {}
        try:
            threshold = float(opts.get("min_ssim",
                                       arg if isinstance(arg, (int, float)) else 0.85))
        except (TypeError, ValueError):
            threshold = 0.85
        path = _image_path_from_ctx(opts, ctx)
        reference = (ctx or {}).get("reference")
        if not reference:
            return skip("keine Referenz")
        reference = Path(reference)
        if not reference.exists():
            return skip(f"Referenz fehlt: {reference}")
        if path is None or not path.exists():
            return bad("erzeugtes Bild fehlt")
        similarity = (ctx or {}).get("image_similarity")
        if not similarity:
            from . import images as imagemod
            similarity = imagemod.compare_images(path, reference)
        if similarity.get("error"):
            return skip(f"Vergleich nicht möglich: {similarity['error']}")
        ssim = similarity.get("ssim")
        mad = similarity.get("mad")
        if ssim is not None:
            value = float(ssim)
            label = f"SSIM {value:.3f}"
        elif mad is not None:
            value = 1.0 - float(mad)
            label = f"1-MAD {value:.3f} (MAD {float(mad):.3f})"
        else:
            return skip("keine Vergleichskennzahl")
        detail = f"{label} ≥ {threshold:.2f} ({similarity.get('method')})"
        return ok(detail) if value >= threshold else bad(detail)
    if name == "silhouette_iou":
        opts = arg if isinstance(arg, dict) else {}
        try:
            threshold = float(opts.get("min_iou",
                                       arg if isinstance(arg, (int, float)) else 0.8))
        except (TypeError, ValueError):
            threshold = 0.8
        path = _image_path_from_ctx(opts, ctx)
        reference = ((ctx or {}).get("reference")
                     or (ctx or {}).get("silhouette_reference"))
        if not reference:
            return skip("keine Referenz")
        reference = Path(reference)
        if not reference.exists():
            return skip(f"Referenz fehlt: {reference}")
        if path is None or not path.exists():
            return bad("erzeugtes Bild fehlt")
        similarity = (ctx or {}).get("silhouette_similarity")
        if not similarity or similarity.get("iou") is None:
            from . import threed
            similarity = threed.silhouette_similarity(path, reference)
        if similarity.get("error"):
            return skip(f"Vergleich nicht möglich: {similarity['error']}")
        iou = similarity.get("iou")
        if iou is None:
            return skip("keine IoU berechnet")
        value = float(iou)
        detail = f"IoU {value:.3f} ≥ {threshold:.2f}"
        return ok(detail) if value >= threshold else bad(detail)
    # --- HTML-/Struktur-Checks (arbeiten nur auf dem Antworttext, kein Exec) ---
    # Bewusst weich: `voxel_structure` prüft Programmier-Merkmale, nicht Stil.
    if name == "html_page":
        return _check_html_page(text, arg)
    if name == "html_js_syntax":
        return _check_html_js_syntax(text, ok, bad, skip)
    if name == "voxel_structure":
        return _check_voxel_structure(text, arg, ok, bad)
    if name == "metrics":
        return {"check": "metrics", "passed": True, "skipped": False,
                "detail": f"{result.tok_per_s:.1f} tok/s, "
                          f"TTFT {result.ttft_s*1000:.0f} ms" if result.ttft_s else
                          f"{result.tok_per_s:.1f} tok/s"}
    return {"check": name, "passed": False, "skipped": True, "detail": f"unbekannter Check '{name}'"}


def run_checks(specs, result: ChatResult, test: dict, ctx: dict | None = None) -> list[dict]:
    return [run_check(spec, result, test, ctx) for spec in (specs or [])]
