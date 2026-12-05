"""Tests für die visuelle Spec-Prüfung (Pillow, kein Netz, kein Modell)."""
import io
import unittest

from PIL import Image, ImageDraw

from sanebench.visual import check_spec


def make_png(size=(128, 128), background="#ffffff", circle=True) -> bytes:
    img = Image.new("RGB", size, background)
    if circle:
        draw = ImageDraw.Draw(img)
        cx, cy = size[0] // 2, size[1] // 2
        draw.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], fill="#ff0000")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


CIRCLE_SPEC = {
    "canvas": [128, 128],
    "background": "#ffffff",
    "probes": [[64, 64, "#ff0000"]],
    "shapes": [{"type": "circle", "center": [64, 64], "r": 40, "fill": "#ff0000"}],
}


class TestCheckSpec(unittest.TestCase):
    def _image(self, data: bytes) -> Image.Image:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img

    def test_correct_circle_passes(self):
        self.assertEqual(check_spec(self._image(make_png()), CIRCLE_SPEC), [])

    def test_wrong_canvas_reports_size(self):
        errors = check_spec(self._image(make_png(size=(64, 64))), CIRCLE_SPEC)
        self.assertTrue(any("Canvas" in e and "64x64" in e for e in errors), errors)

    def test_wrong_probe_color_reports_actual(self):
        spec = dict(CIRCLE_SPEC, probes=[[10, 10, "#ff0000"]])
        errors = check_spec(self._image(make_png()), spec)
        self.assertTrue(any("Probe (10,10)" in e and "#ffffff" in e for e in errors), errors)

    def test_missing_shape_reports_coverage(self):
        spec = dict(CIRCLE_SPEC, shapes=[
            {"type": "rect", "x": 0, "y": 0, "w": 20, "h": 20, "fill": "#0000ff"}])
        errors = check_spec(self._image(make_png()), spec)
        self.assertTrue(any("Rechteck" in e and "erwartet" in e for e in errors), errors)

    def test_tolerance_allows_near_color(self):
        img = Image.new("RGB", (8, 8), "#fafafa")
        spec = {"canvas": [8, 8], "background": "#ffffff",
                "probes": [[1, 1, "#ffffff", 10]]}
        self.assertEqual(check_spec(img, spec), [])


if __name__ == "__main__":
    unittest.main()
