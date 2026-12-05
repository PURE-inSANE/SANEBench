"""Prüfung von Bild-Artefakten gegen eine deklarative Spezifikation.

Bewusst grob und deterministisch: Canvas-Größe, Hintergrundfarbe an den Ecken,
Farb-Proben an Koordinaten und Flächenabdeckung einfacher Formen. Kein SSIM,
kein Goldbild – die Spec ist die Wahrheit.

Spec-Beispiel::

    {
      "canvas": [128, 128],
      "background": "#ffffff",
      "probes": [[64, 64, "#ff0000"]],
      "shapes": [
        {"type": "circle", "center": [64, 64], "r": 40, "fill": "#ff0000"},
        {"type": "rect", "x": 8, "y": 8, "w": 20, "h": 10, "fill": "#0000ff"}
      ],
      "coverage": {"min_ratio": 0.08},
      "regions": [
        {"box": [0, 0, 128, 32], "max_ratio": 0.02},
        {"box": [16, 48, 96, 48], "min_ratio": 0.05}
      ]
    }

Farben werden pro Kanal mit Toleranz verglichen (Default 25). `check_spec`
liefert eine Liste konkreter Fehlermeldungen; leer bedeutet bestanden.

`coverage`/`regions` arbeiten auf Nicht-Hintergrund-Pixeln: ein Pixel zählt als
„vom Hintergrund abweichend", wenn mindestens ein Kanal um mehr als die
Toleranz (Default 12/255, per `pixel_tolerance` überschreibbar) vom
`background` abweicht. So ist „Bild nicht leer / Motiv vorhanden" prüfbar, ohne
ein Goldbild zu brauchen.
"""
from __future__ import annotations

from typing import Any

from PIL import Image

DEFAULT_TOLERANCE = 25
COVERAGE_MIN = 0.6
NONBG_TOLERANCE = 12

RGB = tuple[int, int, int]


def _parse_color(value: Any) -> RGB | None:
    """#rrggbb (auch #rgb) oder [r,g,b] -> (r,g,b)."""
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) == 3:
            text = "".join(ch * 2 for ch in text)
        if len(text) != 6:
            return None
        try:
            return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
        except ValueError:
            return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return int(value[0]), int(value[1]), int(value[2])
        except (TypeError, ValueError):
            return None
    return None


def _fmt(color: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def _pixel(img: Image.Image, x: int, y: int) -> RGB:
    value = img.getpixel((x, y))
    if isinstance(value, int):
        return value, value, value
    if len(value) >= 3:
        return int(value[0]), int(value[1]), int(value[2])
    return int(value[0]), int(value[0]), int(value[0])


def _matches(actual: RGB, expected: RGB, tolerance: int) -> bool:
    return all(abs(a - e) <= tolerance for a, e in zip(actual, expected))


def _tolerance(value: Any, default: int = DEFAULT_TOLERANCE) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _check_canvas(img: Image.Image, canvas: Any) -> list[str]:
    try:
        want_w, want_h = int(canvas[0]), int(canvas[1])
    except (TypeError, ValueError, IndexError):
        return [f"canvas ungültig: {canvas!r} (erwartet [w, h])"]
    got_w, got_h = img.size
    if (got_w, got_h) != (want_w, want_h):
        return [f"Canvas {got_w}x{got_h}, erwartet {want_w}x{want_h}"]
    return []


def _check_background(img: Image.Image, spec: dict) -> list[str]:
    expected = _parse_color(spec.get("background"))
    if expected is None:
        return [f"background ungültig: {spec.get('background')!r} (erwartet #rrggbb)"]
    tolerance = _tolerance(spec.get("tolerance"))
    width, height = img.size
    corners = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
    errors: list[str] = []
    for x, y in corners:
        actual = _pixel(img, x, y)
        if not _matches(actual, expected, tolerance):
            errors.append(
                f"Hintergrund ({x},{y}): {_fmt(actual)}, erwartet {_fmt(expected)} "
                f"(Toleranz {tolerance})")
    return errors


def _check_probes(img: Image.Image, probes: Any, spec: dict) -> list[str]:
    if probes is None:
        return []
    if not isinstance(probes, list):
        return [f"probes ungültig: {probes!r} (erwartet Liste)"]
    width, height = img.size
    default_tol = _tolerance(spec.get("tolerance"))
    errors: list[str] = []
    for index, probe in enumerate(probes):
        if not isinstance(probe, (list, tuple)) or len(probe) < 3:
            errors.append(f"Probe #{index + 1} ungültig: {probe!r} (erwartet [x, y, '#rrggbb'])")
            continue
        try:
            x, y = int(probe[0]), int(probe[1])
        except (TypeError, ValueError):
            errors.append(f"Probe #{index + 1}: Koordinate ungültig ({probe[0]!r},{probe[1]!r})")
            continue
        expected = _parse_color(probe[2])
        if expected is None:
            errors.append(f"Probe ({x},{y}): Farbe ungültig {probe[2]!r}")
            continue
        tolerance = _tolerance(probe[3], default_tol) if len(probe) > 3 else default_tol
        if not (0 <= x < width and 0 <= y < height):
            errors.append(f"Probe ({x},{y}) außerhalb des Bildes ({width}x{height})")
            continue
        actual = _pixel(img, x, y)
        if not _matches(actual, expected, tolerance):
            errors.append(
                f"Probe ({x},{y}): {_fmt(actual)}, erwartet {_fmt(expected)} "
                f"(Toleranz {tolerance})")
    return errors


def _shape_region(shape: dict) -> tuple[str, float, float, float, float] | str:
    """Liefert (Art, cx, cy, r, None) oder (Art, x, y, w, h) – oder eine Fehlermeldung."""
    kind = str(shape.get("type", "")).lower()
    if kind == "circle":
        center = shape.get("center")
        if center is None and {"x", "y", "w", "h"} <= set(shape):
            x, y, w, h = float(shape["x"]), float(shape["y"]), float(shape["w"]), float(shape["h"])
            return "circle", x + w / 2, y + h / 2, float(shape.get("r", min(w, h) / 2)), 0.0
        if not isinstance(center, (list, tuple)) or len(center) < 2:
            return "circle: center fehlt oder ist ungültig"
        try:
            cx, cy = float(center[0]), float(center[1])
            radius = float(shape.get("r", 0))
        except (TypeError, ValueError):
            return f"circle: Zahlen ungültig ({center!r}, r={shape.get('r')!r})"
        if radius <= 0:
            return f"circle: Radius muss > 0 sein (r={shape.get('r')!r})"
        return "circle", cx, cy, radius, 0.0
    if kind == "rect":
        if {"x", "y", "w", "h"} <= set(shape):
            try:
                return ("rect", float(shape["x"]), float(shape["y"]),
                        float(shape["w"]), float(shape["h"]))
            except (TypeError, ValueError):
                return f"rect: Zahlen ungültig ({shape!r})"
        center = shape.get("center")
        if isinstance(center, (list, tuple)) and len(center) >= 2:
            try:
                w, h = float(shape.get("w", 0)), float(shape.get("h", 0))
                cx, cy = float(center[0]), float(center[1])
            except (TypeError, ValueError):
                return f"rect: Zahlen ungültig ({shape!r})"
            if w <= 0 or h <= 0:
                return f"rect: w/h muss > 0 sein ({w}x{h})"
            return "rect", cx - w / 2, cy - h / 2, w, h
        return "rect: x,y,w,h oder center+w,h fehlt"
    return f"unbekannter Shape-Typ {shape.get('type')!r} (erwartet circle|rect)"


def _check_shapes(img: Image.Image, shapes: Any, spec: dict) -> list[str]:
    if shapes is None:
        return []
    if not isinstance(shapes, list):
        return [f"shapes ungültig: {shapes!r} (erwartet Liste)"]
    width, height = img.size
    default_tol = _tolerance(spec.get("tolerance"))
    errors: list[str] = []
    for index, shape in enumerate(shapes):
        if not isinstance(shape, dict):
            errors.append(f"Shape #{index + 1} ungültig: {shape!r} (erwartet Objekt)")
            continue
        expected = _parse_color(shape.get("fill"))
        if expected is None:
            errors.append(f"Shape #{index + 1}: fill ungültig {shape.get('fill')!r}")
            continue
        region = _shape_region(shape)
        if isinstance(region, str):
            errors.append(f"Shape #{index + 1}: {region}")
            continue
        tolerance = _tolerance(shape.get("tolerance"), default_tol)
        kind = region[0]
        area = 0
        hits = 0
        if kind == "circle":
            _, cx, cy, radius, _ = region
            x0 = max(0, int(cx - radius))
            x1 = min(width - 1, int(cx + radius) + 1)
            y0 = max(0, int(cy - radius))
            y1 = min(height - 1, int(cy + radius) + 1)
            r2 = radius * radius
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r2:
                        area += 1
                        if _matches(_pixel(img, x, y), expected, tolerance):
                            hits += 1
            label = f"Kreis ({cx:g},{cy:g}) r={radius:g}"
        else:
            _, left, top, rect_w, rect_h = region
            x0 = max(0, int(round(left)))
            x1 = min(width - 1, int(round(left + rect_w)) - 1)
            y0 = max(0, int(round(top)))
            y1 = min(height - 1, int(round(top + rect_h)) - 1)
            area = max(0, x1 - x0 + 1) * max(0, y1 - y0 + 1)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if _matches(_pixel(img, x, y), expected, tolerance):
                        hits += 1
            label = f"Rechteck ({left:g},{top:g}) {rect_w:g}x{rect_h:g}"
        if area <= 0:
            errors.append(f"{label}: liegt außerhalb des Bildes ({width}x{height})")
            continue
        coverage = hits / area
        if coverage < COVERAGE_MIN:
            errors.append(
                f"{label}: {coverage:.0%} in {_fmt(expected)}, erwartet ≥{COVERAGE_MIN:.0%} "
                f"(Toleranz {tolerance})")
    return errors


def _pixel_data(img: Image.Image) -> tuple[list[RGB], int, int]:
    """Alle Pixel als RGB-Liste (Zeilen-Major) plus Breite/Höhe."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    width, height = img.size
    raw = img.tobytes()
    data = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw) - 2, 3)]
    return data, width, height


def _nonbg_ratio(data: list[RGB], width: int, height: int, background: RGB,
                 tolerance: int, box: tuple[int, int, int, int] | None = None) -> tuple[float, int]:
    """Anteil der Pixel, die vom Hintergrund abweichen – optional nur in ``box``."""
    if box is None:
        x0, y0, x1, y1 = 0, 0, width, height
    else:
        x, y, w, h = box
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(width, x + w), min(height, y + h)
    if x1 <= x0 or y1 <= y0:
        return 0.0, 0
    total = 0
    hits = 0
    for row_index in range(y0, y1):
        offset = row_index * width
        for column in range(x0, x1):
            total += 1
            if not _matches(data[offset + column], background, tolerance):
                hits += 1
    return (hits / total if total else 0.0), total


def _coverage_tolerance(spec: dict) -> int:
    return _tolerance(spec.get("pixel_tolerance"), NONBG_TOLERANCE)


def _check_coverage(img: Image.Image, value: Any, spec: dict,
                    pixels: tuple[list[RGB], int, int]) -> list[str]:
    if not isinstance(value, dict):
        return [f"coverage ungültig: {value!r} (erwartet {{min_ratio: …}})"]
    background = _parse_color(spec.get("background")) or (255, 255, 255)
    tolerance = _coverage_tolerance(spec)
    data, width, height = pixels
    ratio, total = _nonbg_ratio(data, width, height, background, tolerance)
    if total == 0:
        return ["Bild hat keine Pixel"]
    try:
        if "min_ratio" in value and ratio < float(value["min_ratio"]):
            return [f"Abdeckung {ratio:.3f} < min {float(value['min_ratio']):g} "
                    f"(Hintergrund {_fmt(background)}, Toleranz {tolerance})"]
        if "max_ratio" in value and ratio > float(value["max_ratio"]):
            return [f"Abdeckung {ratio:.3f} > max {float(value['max_ratio']):g} "
                    f"(Hintergrund {_fmt(background)}, Toleranz {tolerance})"]
    except (TypeError, ValueError):
        return [f"coverage ungültig: {value!r} (min_ratio/max_ratio müssen Zahlen sein)"]
    return []


def _check_regions(img: Image.Image, regions: Any, spec: dict,
                   pixels: tuple[list[RGB], int, int]) -> list[str]:
    if regions is None:
        return []
    if not isinstance(regions, list):
        return [f"regions ungültig: {regions!r} (erwartet Liste)"]
    background = _parse_color(spec.get("background")) or (255, 255, 255)
    tolerance = _coverage_tolerance(spec)
    data, width, height = pixels
    errors: list[str] = []
    for index, region in enumerate(regions):
        if not isinstance(region, dict):
            errors.append(f"Region #{index + 1} ungültig: {region!r} (erwartet Objekt)")
            continue
        box = region.get("box")
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            errors.append(f"Region #{index + 1}: box ungültig {box!r} (erwartet [x,y,w,h])")
            continue
        try:
            x, y, w, h = (int(box[0]), int(box[1]), int(box[2]), int(box[3]))
        except (TypeError, ValueError):
            errors.append(f"Region #{index + 1}: box-Zahlen ungültig {box!r}")
            continue
        if w <= 0 or h <= 0:
            errors.append(f"Region [{x},{y},{w},{h}]: w/h müssen > 0 sein")
            continue
        ratio, total = _nonbg_ratio(data, width, height, background, tolerance, (x, y, w, h))
        if total == 0:
            errors.append(f"Region [{x},{y},{w},{h}]: liegt außerhalb des Bildes ({width}x{height})")
            continue
        try:
            minimum = region.get("min_ratio")
            maximum = region.get("max_ratio")
            if minimum is not None and ratio < float(minimum):
                errors.append(f"Region [{x},{y},{w},{h}]: {ratio:.3f} < min {float(minimum):g}")
            elif maximum is not None and ratio > float(maximum):
                errors.append(f"Region [{x},{y},{w},{h}]: {ratio:.3f} > max {float(maximum):g}")
        except (TypeError, ValueError):
            errors.append(f"Region [{x},{y},{w},{h}]: min_ratio/max_ratio müssen Zahlen sein")
    return errors


def check_spec(img: Image.Image, spec: dict) -> list[str]:
    """Prüft ein Pillow-Bild gegen eine Spec. Leere Liste = bestanden."""
    if not isinstance(spec, dict):
        return [f"Spec ungültig: {type(spec).__name__} (erwartet Objekt)"]
    if img.mode != "RGB":
        img = img.convert("RGB")
    errors: list[str] = []
    if "canvas" in spec:
        errors.extend(_check_canvas(img, spec.get("canvas")))
    if "background" in spec:
        errors.extend(_check_background(img, spec))
    errors.extend(_check_probes(img, spec.get("probes"), spec))
    errors.extend(_check_shapes(img, spec.get("shapes"), spec))
    if "coverage" in spec or spec.get("regions") is not None:
        pixels = _pixel_data(img)
        if "coverage" in spec:
            errors.extend(_check_coverage(img, spec.get("coverage"), spec, pixels))
        errors.extend(_check_regions(img, spec.get("regions"), spec, pixels))
    return errors
