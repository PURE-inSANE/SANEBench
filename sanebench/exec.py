"""Ausführung von generiertem Code: compile -> run -> Ergebnis.

Unterstützte Runtimes:
  purebasic  pbcompiler.exe (/CONSOLE /EXE), dann Programm starten
  python     python -c <code>
  node       node -e <code>

Der Executor ist bewusst konservativ: Timeout, getrenntes Arbeitsverzeichnis, Ausgabe begrenzt.
Er führt fremden Code aus und ist deshalb nur für Tests gedacht, nicht für beliebige Prompts.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path

from .checks import find_pbcompiler

MAX_OUTPUT = 20000


@dataclass
class ExecResult:
    runtime: str
    available: bool = True
    compiled: bool | None = None      # nur bei kompilierten Sprachen
    compile_output: str = ""
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_s: float = 0.0
    error: str | None = None
    artifacts: dict[str, str] = None  # name -> sha256
    artifact_files: dict[str, bytes] = None  # name -> Rohbytes (nur bis 8 MB je Datei)

    def to_dict(self) -> dict:
        # Bewusst ohne Bytes: Hashes und Größen reichen für Manifest/Report.
        return {
            "runtime": self.runtime,
            "available": self.available,
            "compiled": self.compiled,
            "compile_output": self.compile_output[:MAX_OUTPUT],
            "exit_code": self.exit_code,
            "stdout": self.stdout[:MAX_OUTPUT],
            "stderr": self.stderr[:MAX_OUTPUT],
            "duration_s": round(self.duration_s, 2),
            "error": self.error,
            "artifacts": self.artifacts or {},
            "artifact_sizes": {name: len(data) for name, data in (self.artifact_files or {}).items()},
        }


def strip_code_fences(text: str) -> str:
    # Bevorzugt den purebasic-Block; sonst den ersten beliebigen Codeblock.
    m = re.search(r"```(?:purebasic|pb)\s*\n(.*?)```", text, re.S | re.I)
    if not m:
        m = re.search(r"```(?:[a-zA-Z0-9_+-]+)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip()


def runtime_available(runtime: str) -> bool:
    if runtime == "purebasic":
        return find_pbcompiler() is not None
    if runtime == "python":
        return True
    if runtime == "node":
        return shutil.which("node") is not None
    return False


ARTIFACT_SUFFIXES = {".png", ".bmp", ".jpg", ".json", ".txt", ".csv"}


def _collect_artifacts(td: str) -> tuple[dict[str, str], dict[str, bytes]]:
    """Sammelt erzeugte Dateien (Bilder/Logs) mit Hash und Bytes, bevor das Temp-Verzeichnis
    verschwindet. Bytes bleiben im Speicher (max. 8 MB je Datei) für Prüfungen wie image_spec."""
    hashes: dict[str, str] = {}
    files: dict[str, bytes] = {}
    root = Path(td)
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in ARTIFACT_SUFFIXES:
            if path.name in {"check.pb", "check.py", "check.js"}:
                continue
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if len(data) > 8 * 1024 * 1024:
                continue
            hashes[path.name] = hashlib.sha256(data).hexdigest()
            files[path.name] = data
    return hashes, files


def execute(code: str, runtime: str, timeout_s: int = 120, args: list[str] | None = None) -> ExecResult:
    runtime = (runtime or "none").lower()
    code = strip_code_fences(code)
    if not code:
        return ExecResult(runtime=runtime, available=True, error="kein Code in der Antwort")
    if not runtime_available(runtime):
        return ExecResult(runtime=runtime, available=False, error=f"Runtime '{runtime}' nicht gefunden")

    started = time.perf_counter()
    if runtime == "purebasic":
        res = _run_purebasic(code, timeout_s, args or [])
    elif runtime == "python":
        res = _run_script(code, [sys.executable, "-c"], "py", timeout_s, args or [])
    elif runtime == "node":
        res = _run_script(code, [shutil.which("node") or "node", "-e"], "js", timeout_s, args or [])
    else:
        res = ExecResult(runtime=runtime, available=False, error=f"unbekannte Runtime '{runtime}'")
    res.duration_s = time.perf_counter() - started
    return res


def _clip(text: str) -> str:
    return (text or "")[:MAX_OUTPUT]


def _run_purebasic(code: str, timeout_s: int, args: list[str]) -> ExecResult:
    compiler = find_pbcompiler()
    if not compiler:
        return ExecResult(runtime="purebasic", available=False, error="pbcompiler nicht gefunden")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "check.pb"
        exe = Path(td) / "check.exe"
        src.write_text(code, encoding="utf-8")
        compile_cmd = [compiler, "/CONSOLE", "/EXE", str(exe), str(src)]
        try:
            cp = subprocess.run(compile_cmd, capture_output=True, text=True, timeout=timeout_s,
                                cwd=td, errors="replace")
        except subprocess.TimeoutExpired:
            return ExecResult(runtime="purebasic", compiled=False, error="Compiler-Timeout")
        out = _clip((cp.stdout or "") + (cp.stderr or ""))
        compiled_ok = cp.returncode == 0 and exe.exists() and not re.search(r"\berror\b", out, re.I)
        if not compiled_ok:
            return ExecResult(runtime="purebasic", compiled=False, compile_output=out,
                              exit_code=cp.returncode)
        try:
            rp = subprocess.run([str(exe), *args], capture_output=True, text=True,
                                timeout=timeout_s, cwd=td, errors="replace")
        except subprocess.TimeoutExpired:
            return ExecResult(runtime="purebasic", compiled=True, compile_output=out,
                              error="Programm-Timeout")
        hashes, files = _collect_artifacts(td)
        return ExecResult(runtime="purebasic", compiled=True, compile_output=out,
                          exit_code=rp.returncode, stdout=_clip(rp.stdout), stderr=_clip(rp.stderr),
                          artifacts=hashes, artifact_files=files)


def _run_script(code: str, prefix: list[str], suffix: str, timeout_s: int,
                args: list[str]) -> ExecResult:
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / f"check.{suffix}"
        src.write_text(code, encoding="utf-8")
        cmd = [*prefix, code, *args] if prefix[-1] in ("-c", "-e") else [*prefix, str(src), *args]
        try:
            rp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s,
                                cwd=td, errors="replace")
        except subprocess.TimeoutExpired:
            return ExecResult(runtime=prefix[0], compiled=None, error="Programm-Timeout")
        runtime = "python" if "python" in prefix[0].lower() else "node"
        hashes, files = _collect_artifacts(td)
        return ExecResult(runtime=runtime, compiled=None, exit_code=rp.returncode,
                          stdout=_clip(rp.stdout), stderr=_clip(rp.stderr),
                          artifacts=hashes, artifact_files=files)
