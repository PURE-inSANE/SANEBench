"""Tests für den Bild-Track (Pillow, kein Netz, kein Modell)."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from sanebench.checks import run_check
from sanebench.images import compare_images, image_backend_available, run_image_item
from sanebench.studio import ChatResult


def make_png(path: Path, color="#ffffff", circle=False) -> Path:
    img = Image.new("RGB", (32, 32), color)
    if circle:
        draw = ImageDraw.Draw(img)
        draw.ellipse([8, 8, 24, 24], fill="#ff0000")
    img.save(path, format="PNG")
    return path


class TestCompareImages(unittest.TestCase):
    def test_identical_images(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_png(Path(td) / "a.png", circle=True)
            b = make_png(Path(td) / "b.png", circle=True)
            result = compare_images(a, b)
            self.assertNotIn("error", result)
            if result["ssim"] is not None:
                self.assertAlmostEqual(result["ssim"], 1.0, places=4)
            else:
                self.assertEqual(result["mad"], 0.0)
            self.assertIn(result["method"], {"skimage", "ssim_py", "pillow"})
            if result["method"] == "ssim_py":
                self.assertIsNotNone(result["ssim"])

    def test_different_images(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_png(Path(td) / "a.png", color="#ffffff")
            b = make_png(Path(td) / "b.png", color="#000000")
            result = compare_images(a, b)
            self.assertNotIn("error", result)
            if result["ssim"] is not None:
                self.assertLess(result["ssim"], 0.99)
            else:
                self.assertGreater(result["mad"], 0.5)

    def test_missing_file_is_clean(self):
        with tempfile.TemporaryDirectory() as td:
            a = make_png(Path(td) / "a.png")
            result = compare_images(a, Path(td) / "fehlt.png")
            self.assertIsNone(result["ssim"])
            self.assertTrue(result.get("error"))
            self.assertEqual(result["method"], "none")


class TestImageExistsCheck(unittest.TestCase):
    def test_valid_png_passes(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_png(Path(td) / "ok.png", circle=True)
            out = run_check({"image_exists": True}, ChatResult(), {},
                            {"image_path": str(path)})
            self.assertTrue(out["passed"], out)

    def test_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            out = run_check({"image_exists": True}, ChatResult(), {},
                            {"image_path": str(Path(td) / "fehlt.png")})
            self.assertFalse(out["passed"])
            self.assertFalse(out["skipped"])

    def test_too_small_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "klein.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 10)
            out = run_check({"image_exists": True}, ChatResult(), {},
                            {"image_path": str(path)})
            self.assertFalse(out["passed"])

    def test_similarity_without_reference_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_png(Path(td) / "ok.png")
            out = run_check({"image_similarity": {"min_ssim": 0.85}},
                            ChatResult(), {}, {"image_path": str(path)})
            self.assertTrue(out["skipped"])


class TestBackend(unittest.TestCase):
    def test_unreachable_port_is_unavailable(self):
        result = image_backend_available("http://127.0.0.1:1")
        self.assertFalse(result["available"])
        self.assertTrue(result.get("reason"))

    def test_run_item_without_backend_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            result = run_image_item("http://127.0.0.1:1",
                                    {"id": "x", "prompt": "roter Kreis"},
                                    Path(td))
            self.assertTrue(result.get("skipped"))
            self.assertEqual(result.get("reason"), "kein Bild-Backend")


if __name__ == "__main__":
    unittest.main()
