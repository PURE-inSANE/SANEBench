"""Bild-Track: Diffusions-Backend, Generierung und Bildvergleich.

Der Track ist bewusst optional. Fehlt ein Bild-Endpunkt (kein Diffusionsmodell
installiert), liefern alle Funktionen saubere ``skipped``-Ergebnisse statt
Exceptions – ein fehlendes Backend ist ein Umgebungsbefund, kein Modellversagen.

Vergleich ohne harte Zusatzabhängigkeit: wenn ``scikit-image`` importierbar ist,
wird echte SSIM genutzt, sonst eine normalisierte mittlere absolute Differenz
über Pillow (Graustufen). Pillow ist bereits Abhängigkeit der visuellen Tests.
"""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path

import requests
from PIL import Image

from . import config

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
STATUS_PATH = "/api/inference/images/status"
GENERATE_PATH = "/api/inference/images/generate"


def _base_of(studio=None) -> str:
    """Basis-URL aus Studio-Objekt, String oder Konfiguration."""
    if studio is None:
        return config.STUDIO_URL
    if isinstance(studio, str):
        return studio.rstrip("/")
    return str(getattr(studio, "base", config.STUDIO_URL)).rstrip("/")


def _client(studio):
    """Gibt ein Objekt mit ``request`` zurück, falls verfügbar (Studio-Client)."""
    if studio is not None and not isinstance(studio, str) and hasattr(studio, "request"):
        return studio
    return None


def image_backend_available(studio=None) -> dict:
    """Prüft, ob das Backend einen Bild-Endpunkt anbietet.

    Jede Exception, 404 oder 501 bedeutet ``{"available": False, "reason": ...}``.
    Die Funktion wirft nie nach außen.
    """
    try:
        client = _client(studio)
        if client is not None:
            response = client.request("GET", STATUS_PATH, timeout=5)
            status = int(getattr(response, "status_code", 0) or 0)
        else:
            response = requests.get(f"{_base_of(studio)}{STATUS_PATH}", timeout=5)
            status = int(response.status_code)
        if status in (404, 501):
            return {"available": False, "reason": f"HTTP {status} (kein Bild-Endpunkt)"}
        if status >= 400:
            return {"available": False, "reason": f"HTTP {status}"}
        return {"available": True, "reason": "OK"}
    except Exception as exc:  # Netzwerk, Auth, Timeout, kaputtes Backend
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}


def _write_image(response, out_path: Path) -> None:
    """Schreibt die Antwort als PNG. JSON-Antworten mit Base64 werden dekodiert."""
    content_type = str(response.headers.get("content-type", "")).lower()
    data = response.content
    if "json" in content_type:
        payload = response.json()
        raw = None
        if isinstance(payload, dict):
            for key in ("image", "png", "b64_json", "data"):
                value = payload.get(key)
                if isinstance(value, str) and value:
                    raw = value
                    break
                if isinstance(value, dict):
                    nested = value.get("image") or value.get("b64_json")
                    if isinstance(nested, str) and nested:
                        raw = nested
                        break
        elif isinstance(payload, str):
            raw = payload
        if raw:
            if raw.startswith("data:") and "," in raw:
                raw = raw.split(",", 1)[1]
            data = base64.b64decode(raw)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)


def generate_image(studio, prompt: str, out_path: Path, seed: int = 0,
                   size: str = "512x512") -> dict:
    """Erzeugt ein Bild und schreibt es nach ``out_path``.

    Rückgabe: ``{ok, path, error, elapsed_s}``. Ohne Backend zusätzlich
    ``{"skipped": True}``.
    """
    out_path = Path(out_path)
    started = time.perf_counter()

    def done(ok: bool, error: str | None, skipped: bool = False) -> dict:
        return {
            "ok": ok,
            "path": str(out_path),
            "error": error,
            "elapsed_s": round(time.perf_counter() - started, 3),
            **({"skipped": True} if skipped else {}),
        }

    status = image_backend_available(studio)
    if not status.get("available"):
        return done(False, "kein Bild-Backend", skipped=True)

    body = {"prompt": str(prompt), "seed": int(seed), "size": str(size)}
    try:
        client = _client(studio)
        if client is not None:
            response = client.request("POST", GENERATE_PATH, json=body, timeout=180)
        else:
            response = requests.post(f"{_base_of(studio)}{GENERATE_PATH}",
                                     json=body, timeout=180)
        if response.status_code >= 400:
            return done(False, f"HTTP {response.status_code}: {response.text[:200]}")
        _write_image(response, out_path)
        if not out_path.exists() or out_path.stat().st_size <= 100:
            return done(False, "Antwort enthielt kein gültiges PNG")
        return done(True, None)
    except Exception as exc:
        return done(False, f"{type(exc).__name__}: {exc}")


def _grayscale(path: Path, size: tuple[int, int] | None = None):
    with Image.open(path) as img:
        gray = img.convert("L")
        if size is not None and gray.size != size:
            gray = gray.resize(size)
        return gray.copy()


def compare_images(a_path, b_path) -> dict:
    """Vergleicht zwei Bilder. Nutzt SSIM (scikit-image) oder Pillow-Fallback.

    Rückgabe: ``{"ssim": float|None, "mad": float, "method": "skimage"|"pillow"}``.
    Fehlende oder defekte Dateien liefern ``method="none"`` und ``error`` statt
    einer Exception.
    """
    a_path, b_path = Path(a_path), Path(b_path)
    try:
        if not a_path.exists():
            return {"ssim": None, "mad": None, "method": "none",
                    "error": f"Datei fehlt: {a_path}"}
        if not b_path.exists():
            return {"ssim": None, "mad": None, "method": "none",
                    "error": f"Datei fehlt: {b_path}"}

        gray_a = _grayscale(a_path)
        gray_b = _grayscale(b_path, gray_a.size)

        try:
            import numpy as np
            from skimage.metrics import structural_similarity

            arr_a = np.asarray(gray_a, dtype=float)
            arr_b = np.asarray(gray_b, dtype=float)
            ssim = float(structural_similarity(arr_a, arr_b, data_range=255))
            mad = float(np.abs(arr_a - arr_b).mean() / 255.0)
            return {"ssim": ssim, "mad": mad, "method": "skimage"}
        except Exception:
            pass

        pixels_a = gray_a.tobytes()
        pixels_b = gray_b.tobytes()
        if not pixels_a:
            return {"ssim": None, "mad": 0.0, "method": "pillow"}
        total = sum(abs(x - y) for x, y in zip(pixels_a, pixels_b))
        mad = (total / len(pixels_a)) / 255.0
        ssim = _ssim_python(gray_a, gray_b)
        return {"ssim": ssim, "mad": mad, "method": "pillow" if ssim is None else "ssim_py"}
    except Exception as exc:  # defektes Bild, fehlende Bibliothek, IO
        return {"ssim": None, "mad": None, "method": "none",
                "error": f"{type(exc).__name__}: {exc}"}


def _ssim_python(gray_a, gray_b, window: int = 8, data_range: float = 255.0) -> float | None:
    """SSIM in reinem Python (kein numpy/scikit-image noetig).

    Arbeitet auf Graustufenbildern gleicher Groesse, Fenster ``window x window``.
    Grosse Bilder werden vorher auf max. 512 px Kantenlaenge verkleinert.
    """
    a, b = gray_a.convert("L"), gray_b.convert("L")
    if a.size != b.size:
        b = b.resize(a.size)
    if max(a.size) > 512:
        a.thumbnail((512, 512))
        b.thumbnail((512, 512))
    width, height = a.size
    pa, pb = a.load(), b.load()
    c1 = (0.01 * data_range) ** 2
    c2 = (0.03 * data_range) ** 2
    values = []
    for y0 in range(0, height, window):
        y1 = min(y0 + window, height)
        for x0 in range(0, width, window):
            x1 = min(x0 + window, width)
            n = (x1 - x0) * (y1 - y0)
            if n == 0:
                continue
            sa = sb = saa = sbb = sab = 0.0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    va = pa[x, y]
                    vb = pb[x, y]
                    sa += va
                    sb += vb
                    saa += va * va
                    sbb += vb * vb
                    sab += va * vb
            ma, mb = sa / n, sb / n
            var_a = max(0.0, saa / n - ma * ma)
            var_b = max(0.0, sbb / n - mb * mb)
            cov = sab / n - ma * mb
            num = (2 * ma * mb + c1) * (2 * cov + c2)
            den = (ma * ma + mb * mb + c1) * (var_a + var_b + c2)
            values.append(num / den if den else 0.0)
    if not values:
        return None
    return sum(values) / len(values)


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", str(value or "image"))[:60] or "image"


def _resolve_reference(value, workdir: Path) -> Path | None:
    if not value:
        return None
    path = Path(str(value))
    if path.is_absolute():
        return path
    for base in (Path(workdir), config.ROOT, config.SUITES_DIR):
        candidate = base / path
        if candidate.exists():
            return candidate
    return config.ROOT / path


def run_image_item(studio, item: dict, workdir) -> dict:
    """Führt ein Bild-Item aus: Prompt, Bild ablegen, optional Referenzvergleich.

    Ohne Bild-Backend: ``{"skipped": True, "reason": "kein Bild-Backend"}``.
    """
    item = item or {}
    workdir = Path(workdir)
    status = image_backend_available(studio)
    if not status.get("available"):
        return {"skipped": True, "reason": "kein Bild-Backend", "backend": status}

    try:
        workdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"skipped": True, "reason": f"Arbeitsverzeichnis nicht nutzbar: {exc}"}

    prompt = str(item.get("prompt") or (item.get("generate") or {}).get("prompt") or "")
    out_path = workdir / f"{_slug(item.get('id', 'image'))}.png"
    generated = generate_image(
        studio, prompt, out_path,
        seed=int(item.get("seed", 0) or 0),
        size=str(item.get("size", "512x512") or "512x512"),
    )
    if not generated.get("ok"):
        reason = generated.get("error") or "Bildgenerierung fehlgeschlagen"
        return {
            "skipped": True,
            "reason": f"Bildgenerierung fehlgeschlagen: {reason}",
            "image": generated,
        }

    reference = _resolve_reference(item.get("reference"), workdir)
    has_reference = reference is not None and reference.exists()
    similarity = compare_images(out_path, reference) if has_reference else None

    from .checks import run_checks
    from .studio import ChatResult

    ctx = {
        "image_path": str(out_path),
        "reference": str(reference) if has_reference else None,
        "image_similarity": similarity,
    }
    checks = run_checks(item.get("checks") or [], ChatResult(), item, ctx)
    scored = [c for c in checks if not c["skipped"]]
    passed = [c for c in scored if c["passed"]]
    score = (len(passed) / len(scored)) if scored else None

    return {
        "skipped": False,
        "ok": None if score is None else score >= 0.999,
        "score": score,
        "checks": checks,
        "image": generated,
        "similarity": similarity,
        "reference": str(reference) if has_reference else None,
        "error": None,
    }
