"""3D-Silhouettentest (Paket 4b).

Echter Ogre-/OpenGL-Kontext ist nur auf einer interaktiven Desktop-Session
verfügbar. Fehlt er (headless, Dienste-Session, kein Renderer-Modul), liefern
alle Funktionen saubere ``skipped``-Ergebnisse mit Grund ``headless`` – nie
einen Crash und nie ein Modellversagen.

Die Silhouetten selbst werden ohne Grafik-Backend aus OBJ-Meshes orthografisch
in Pillow gerendert (front/side/top). Der Grafik-Check bleibt trotzdem das
Gate: ohne echten Kontext wird nicht gerendert, sondern übersprungen.
"""
from __future__ import annotations

import importlib
import os
import platform
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

from . import config, images

VIEWS = ("front", "side", "top")
DEFAULT_SIZE = 256
MARGIN = 16
SILHOUETTE_BG = (0, 0, 0)
SILHOUETTE_FG = (255, 255, 255)


def _importable(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _opengl32_loadable() -> bool:
    """Prüft nur, ob die Windows-OpenGL-DLL ladbar ist (keine Initialisierung)."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes

        ctypes.WinDLL("opengl32")
        return True
    except Exception:
        return False


def graphics_available() -> dict:
    """Prüft grob, ob ein nutzbarer Grafik-Kontext vorhanden wäre.

    Rückgabe enthält immer ``available`` (bool) und ``reason``. Jede Exception
    wird zu ``{"available": False, "reason": "headless"}``.
    """
    try:
        system = platform.system()
        display = os.environ.get("DISPLAY", "")
        session = os.environ.get("SESSIONNAME", "")
        renderers = [name for name in ("moderngl", "pyglet", "glfw") if _importable(name)]

        if system == "Windows":
            dll_ok = _opengl32_loadable()
            session_ok = bool(session.strip()) and session.strip().lower() != "services"
            if not dll_ok:
                return {"available": False, "reason": "headless",
                        "detail": "opengl32.dll nicht ladbar", "platform": system,
                        "session": session, "display": display, "renderers": renderers}
            if not session_ok:
                return {"available": False, "reason": "headless",
                        "detail": "keine interaktive Session", "platform": system,
                        "session": session, "display": display, "renderers": renderers}
        else:
            if not display.strip():
                return {"available": False, "reason": "headless",
                        "detail": "DISPLAY nicht gesetzt", "platform": system,
                        "session": session, "display": display, "renderers": renderers}

        if not renderers:
            return {"available": False, "reason": "headless",
                    "detail": "kein Renderer-Modul (moderngl/pyglet/glfw)",
                    "platform": system, "session": session, "display": display,
                    "renderers": renderers}

        return {"available": True, "reason": "OK", "detail": "Grafik-Kontext möglich",
                "platform": system, "session": session, "display": display,
                "renderers": renderers}
    except Exception:
        return {"available": False, "reason": "headless"}


def _load_obj(path: Path) -> tuple[list[tuple[float, float, float]], list[list[int]]]:
    """Liest ein einfaches OBJ (v/f, Polygonzüge werden als Fächer trianguliert)."""
    vertices: list[tuple[float, float, float]] = []
    faces: list[list[int]] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0] == "v" and len(parts) >= 4:
            try:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError:
                continue
        elif parts[0] == "f" and len(parts) >= 3:
            indices: list[int] = []
            for token in parts[1:]:
                try:
                    idx = int(token.split("/")[0])
                except ValueError:
                    indices = []
                    break
                indices.append(idx - 1 if idx > 0 else len(vertices) + idx)
            if len(indices) >= 3 and all(0 <= i < len(vertices) for i in indices):
                faces.append(indices)
    if not vertices:
        raise ValueError("keine Vertices im OBJ")
    return vertices, faces


def _axes(view: str) -> tuple[int, int]:
    if view == "side":
        return 2, 1
    if view == "top":
        return 0, 2
    return 0, 1


def _render_view(vertices, faces, view: str, size: int = DEFAULT_SIZE) -> Image.Image:
    ax, ay = _axes(view)
    img = Image.new("RGB", (size, size), SILHOUETTE_BG)
    draw = ImageDraw.Draw(img)
    xs = [v[ax] for v in vertices]
    ys = [v[ay] for v in vertices]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = max(max_x - min_x, max_y - min_y, 1e-9)
    scale = (size - 2 * MARGIN) / span
    cx = (min_x + max_x) / 2
    cy = (min_y + max_y) / 2
    half = size / 2

    def project(vertex) -> tuple[float, float]:
        px = half + (vertex[ax] - cx) * scale
        py = half - (vertex[ay] - cy) * scale
        return px, py

    if faces:
        for face in faces:
            draw.polygon([project(vertices[i]) for i in face], fill=SILHOUETTE_FG)
    else:
        radius = max(1, int(round(scale * 0.5)))
        for vertex in vertices:
            px, py = project(vertex)
            draw.ellipse([px - radius, py - radius, px + radius, py + radius],
                         fill=SILHOUETTE_FG)
    return img


def render_silhouette(mesh_path: Path, out_path: Path,
                      views: list[str] | None = None) -> dict:
    """Rendert orthografische Silhouetten eines OBJ-Meshes als PNG.

    Ohne Grafik-Kontext: ``{"ok": False, "skipped": True, "reason": "headless"}``.
    """
    out_path = Path(out_path)
    status = graphics_available()
    if not status.get("available"):
        return {"ok": False, "skipped": True, "reason": "headless", "graphics": status}

    wanted = list(views or VIEWS)
    unknown = [v for v in wanted if v not in VIEWS]
    if unknown:
        return {"ok": False, "skipped": False,
                "error": f"unbekannte Ansicht(en): {unknown} (erlaubt: {list(VIEWS)})"}

    mesh_path = Path(mesh_path)
    if not mesh_path.exists():
        return {"ok": False, "skipped": False, "error": f"Mesh fehlt: {mesh_path}"}
    try:
        vertices, faces = _load_obj(mesh_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        produced: dict[str, str] = {}
        for view in wanted:
            if len(wanted) == 1:
                target = out_path
            else:
                target = out_path.with_name(f"{out_path.stem}_{view}{out_path.suffix or '.png'}")
            _render_view(vertices, faces, view).save(target, format="PNG")
            produced[view] = str(target)
        return {"ok": True, "skipped": False, "mesh": str(mesh_path),
                "views": wanted, "paths": produced, "method": "orthographic"}
    except Exception as exc:
        return {"ok": False, "skipped": False,
                "error": f"{type(exc).__name__}: {exc}"}


def _mask(path: Path, size: tuple[int, int] | None = None) -> list[bool]:
    with Image.open(path) as source:
        img = source.copy()
    if size is not None and img.size != size:
        img = img.resize(size, Image.Resampling.NEAREST)
    if "A" in img.getbands():
        alpha = img.getchannel("A")
        return [value > 0 for value in alpha.getdata()]
    img = img.convert("RGB")
    width, height = img.size
    corners = [img.getpixel((0, 0)), img.getpixel((width - 1, 0)),
               img.getpixel((0, height - 1)), img.getpixel((width - 1, height - 1))]
    background = Counter(corners).most_common(1)[0][0]
    pixels = img.load()
    return [pixels[x, y] != background for y in range(height) for x in range(width)]


def silhouette_similarity(a_path, b_path) -> dict:
    """IoU zweier Silhouetten (Maske = Pixel != Hintergrund).

    Nutzt ``images.compare_images`` als Vorprüfung/Fallback-Metadaten und
    berechnet die eigentliche IoU über Pillow-Masken. Fehlende oder defekte
    Dateien liefern ``method="none"`` und ``error`` statt einer Exception.
    """
    a_path, b_path = Path(a_path), Path(b_path)
    if not a_path.exists():
        return {"iou": None, "method": "none", "error": f"Datei fehlt: {a_path}"}
    if not b_path.exists():
        return {"iou": None, "method": "none", "error": f"Datei fehlt: {b_path}"}

    base = images.compare_images(a_path, b_path)
    if base.get("method") == "none":
        return {"iou": None, "method": "none",
                "error": base.get("error") or "Bildvergleich nicht möglich"}

    try:
        with Image.open(a_path) as source:
            size = source.size
        mask_a = _mask(a_path)
        mask_b = _mask(b_path, size)
        intersection = sum(1 for left, right in zip(mask_a, mask_b) if left and right)
        union = sum(1 for left, right in zip(mask_a, mask_b) if left or right)
        iou = 1.0 if union == 0 else intersection / union
        return {
            "iou": round(float(iou), 6),
            "method": "iou",
            "pixels_a": sum(1 for value in mask_a if value),
            "pixels_b": sum(1 for value in mask_b if value),
            "intersection": intersection,
            "union": union,
            "compare_method": base.get("method"),
        }
    except Exception as exc:
        return {"iou": None, "method": "none", "error": f"{type(exc).__name__}: {exc}"}


def _slug(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "-"
                   for ch in str(value or "mesh"))[:60] or "mesh"


def _resolve_path(value, workdir: Path) -> Path | None:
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


def _find_mesh(item: dict, workdir: Path) -> Path | None:
    for key in ("mesh", "mesh_path", "obj"):
        candidate = _resolve_path(item.get(key), workdir)
        if candidate is not None and candidate.exists():
            return candidate
    for candidate in sorted(Path(workdir).glob("*.obj")):
        return candidate
    return None


def _generate_mesh(studio, item: dict, workdir: Path) -> Path | None:
    """Bittet das aktive Modell um ein OBJ, falls kein Mesh vorliegt."""
    if studio is None or not hasattr(studio, "chat"):
        return None
    prompt = str(item.get("prompt") or "").strip()
    if not prompt:
        return None
    try:
        status = studio.status() if hasattr(studio, "status") else {}
        model = str(status.get("active_model") or "active")
        result = studio.chat(
            [{"role": "user", "content": prompt + "\n\nAntworte nur mit OBJ-Code."}],
            model=model, stream=False, temperature=0.0,
            max_tokens=int((item.get("params") or {}).get("max_tokens", 1200)))
        text = str(getattr(result, "text", "") or "")
        start = text.find("v ")
        if start < 0:
            start = text.find("\nv ")
        if start < 0:
            return None
        obj_text = text[start:]
        path = Path(workdir) / f"{_slug(item.get('id', 'mesh'))}.obj"
        path.write_text(obj_text, encoding="utf-8")
        return path if path.stat().st_size > 0 else None
    except Exception:
        return None


def is_3d_item(item: dict) -> bool:
    """Erkennt 3D-Items an Typ/Render-Feld oder am Silhouetten-Check."""
    if not isinstance(item, dict):
        return False
    kind = str(item.get("type") or item.get("render") or "").strip().lower()
    if kind in {"3d", "mesh", "silhouette"}:
        return True
    for check in item.get("checks") or []:
        if isinstance(check, dict) and "silhouette_iou" in check:
            return True
    return False


def run_3d_item(studio, item, workdir) -> dict:
    """Führt ein 3D-Item aus: Mesh finden/erzeugen, rendern, Checks auswerten.

    Ohne Grafik-Kontext: ``{"skipped": True, "reason": "headless"}``.
    """
    item = item or {}
    workdir = Path(workdir)
    status = graphics_available()
    if not status.get("available"):
        return {"skipped": True, "reason": "headless", "graphics": status}

    try:
        workdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"skipped": True, "reason": f"Arbeitsverzeichnis nicht nutzbar: {exc}"}

    mesh_path = _find_mesh(item, workdir)
    if mesh_path is None:
        mesh_path = _generate_mesh(studio, item, workdir)
    if mesh_path is None:
        return {"skipped": False, "ok": False, "score": 0.0, "checks": [],
                "error": "kein Mesh erzeugt"}

    views = list(item.get("views") or VIEWS)
    out_path = workdir / f"{_slug(item.get('id', 'mesh'))}_front.png"
    rendered = render_silhouette(mesh_path, out_path, views)
    if not rendered.get("ok"):
        return {"skipped": False, "ok": False, "score": 0.0, "checks": [],
                "render": rendered, "error": rendered.get("error") or "Render fehlgeschlagen"}

    paths = rendered.get("paths") or {}
    first_view = views[0] if views else "front"
    image_path = paths.get(first_view)
    reference = _resolve_path(item.get("reference"), workdir)
    has_reference = reference is not None and reference.exists()
    similarity = (silhouette_similarity(image_path, reference)
                  if has_reference and image_path else None)

    from .checks import run_checks
    from .studio import ChatResult

    ctx = {
        "image_path": image_path,
        "reference": str(reference) if has_reference else None,
        "silhouette_similarity": similarity,
        "mesh_path": str(mesh_path),
        "views": views,
    }
    checks = run_checks(item.get("checks") or [], ChatResult(), item, ctx)
    scored = [check for check in checks if not check["skipped"]]
    passed = [check for check in scored if check["passed"]]
    score = (len(passed) / len(scored)) if scored else None

    return {
        "skipped": False,
        "ok": None if score is None else score >= 0.999,
        "score": score,
        "checks": checks,
        "mesh": str(mesh_path),
        "render": rendered,
        "silhouette": {
            "paths": paths,
            "similarity": similarity,
        },
        "reference": str(reference) if has_reference else None,
        "error": None,
    }
