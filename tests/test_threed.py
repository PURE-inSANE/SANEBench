"""Tests für den 3D-Silhouettentrack (Pillow, kein Grafik-Kontext, kein Netz)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

from sanebench import threed
from sanebench.checks import run_check
from sanebench.studio import ChatResult


def make_mask(path: Path, box=(8, 8, 16, 16), size=(32, 32)) -> Path:
    """Schwarzer Hintergrund, weißes Rechteck (binäre Silhouette)."""
    img = Image.new("RGB", size, "#000000")
    draw = ImageDraw.Draw(img)
    draw.rectangle(box, fill="#ffffff")
    img.save(path, format="PNG")
    return path


class TestGraphicsAvailable(unittest.TestCase):
    def test_returns_dict_without_exception(self):
        result = threed.graphics_available()
        self.assertIsInstance(result, dict)
        self.assertIn("available", result)
        self.assertIsInstance(result["available"], bool)

    def test_exception_is_headless(self):
        with mock.patch("sanebench.threed.platform.system",
                        side_effect=RuntimeError("kaputt")):
            result = threed.graphics_available()
        self.assertFalse(result["available"])
        self.assertEqual(result["reason"], "headless")


class TestRenderSilhouette(unittest.TestCase):
    def test_without_graphics_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("sanebench.threed.graphics_available",
                            return_value={"available": False, "reason": "headless"}):
                result = threed.render_silhouette(
                    Path(td) / "mesh.obj", Path(td) / "out.png")
            self.assertFalse(result["ok"])
            self.assertTrue(result["skipped"])
            self.assertEqual(result["reason"], "headless")
            self.assertFalse((Path(td) / "out.png").exists())


class TestRun3dItem(unittest.TestCase):
    def test_headless_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("sanebench.threed.graphics_available",
                            return_value={"available": False, "reason": "headless"}):
                result = threed.run_3d_item(None, {"id": "x", "prompt": "Würfel"},
                                            Path(td))
            self.assertTrue(result["skipped"])
            self.assertEqual(result["reason"], "headless")

    def test_detects_3d_item(self):
        self.assertTrue(threed.is_3d_item({"type": "3d"}))
        self.assertTrue(threed.is_3d_item(
            {"checks": [{"silhouette_iou": {"min_iou": 0.8}}]}))
        self.assertFalse(threed.is_3d_item({"checks": [{"image_exists": True}]}))


class TestSilhouetteSimilarity(unittest.TestCase):
    def test_identical_masks_iou_one(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png")
            b = make_mask(Path(td) / "b.png")
            result = threed.silhouette_similarity(a, b)
            self.assertEqual(result["method"], "iou")
            self.assertAlmostEqual(result["iou"], 1.0, places=4)

    def test_shifted_mask_iou_below_one(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png", box=(8, 8, 16, 16))
            b = make_mask(Path(td) / "b.png", box=(12, 8, 20, 16))
            result = threed.silhouette_similarity(a, b)
            self.assertEqual(result["method"], "iou")
            self.assertLess(result["iou"], 1.0)
            self.assertGreater(result["iou"], 0.0)

    def test_missing_file_is_clean(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png")
            result = threed.silhouette_similarity(a, Path(td) / "fehlt.png")
            self.assertIsNone(result["iou"])
            self.assertEqual(result["method"], "none")
            self.assertTrue(result.get("error"))


class TestSilhouetteIouCheck(unittest.TestCase):
    def test_identical_images_pass(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png")
            b = make_mask(Path(td) / "b.png")
            out = run_check({"silhouette_iou": {"min_iou": 0.8}}, ChatResult(), {},
                            {"image_path": str(a), "reference": str(b)})
            self.assertTrue(out["passed"], out)
            self.assertFalse(out["skipped"])

    def test_disjoint_images_fail(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png", box=(2, 2, 8, 8))
            b = make_mask(Path(td) / "b.png", box=(20, 20, 28, 28))
            out = run_check({"silhouette_iou": {"min_iou": 0.8}}, ChatResult(), {},
                            {"image_path": str(a), "reference": str(b)})
            self.assertFalse(out["passed"], out)
            self.assertFalse(out["skipped"])

    def test_without_reference_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_mask(Path(td) / "a.png")
            out = run_check({"silhouette_iou": {"min_iou": 0.8}}, ChatResult(), {},
                            {"image_path": str(a)})
            self.assertTrue(out["skipped"])


if __name__ == "__main__":
    unittest.main()
