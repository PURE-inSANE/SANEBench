"""Tests für 2D/3D-Programmieritems: coverage/regions, HTML-/Struktur-Checks.

Ohne Netz, ohne Modell, ohne GPU. `html_js_syntax` braucht nur `node`.
"""
import shutil
import unittest
from unittest import mock

from PIL import Image, ImageDraw

from sanebench import checks, config
from sanebench.checks import run_check
from sanebench.studio import ChatResult
from sanebench.visual import check_spec


def make_image(size=(64, 64), box=(16, 16, 32, 32), color="#ff0000",
               background="#ffffff") -> Image.Image:
    img = Image.new("RGB", size, background)
    if box:
        x, y, w, h = box
        ImageDraw.Draw(img).rectangle([x, y, x + w - 1, y + h - 1], fill=color)
    return img


def res(text="") -> ChatResult:
    return ChatResult(text=text, tool_calls=[], usage={"completion_tokens": 10})


VALID_HTML = """<!doctype html>
<html><head><title>Pagode</title></head>
<body>
<canvas id="c" width="512" height="512"></canvas>
<script>
const ctx = document.getElementById('c').getContext('2d');
for (let y = 0; y < 8; y++) {
  for (let x = 0; x < 8; x++) {
    ctx.fillRect(x * 4, y * 4, 4, 4);  // voxel
  }
}
// Pagode
</script>
</body></html>"""


class TestCoverageRegions(unittest.TestCase):
    def test_coverage_min_passes(self):
        spec = {"background": "#ffffff", "coverage": {"min_ratio": 0.1}}
        self.assertEqual(check_spec(make_image(), spec), [])

    def test_coverage_min_fails_on_empty(self):
        spec = {"background": "#ffffff", "coverage": {"min_ratio": 0.1}}
        errors = check_spec(make_image(box=None), spec)
        self.assertTrue(any("Abdeckung" in e and "min" in e for e in errors), errors)

    def test_coverage_tolerance_ignores_near_background(self):
        # #f8f8f8 weicht nur 7/255 vom weissen Hintergrund ab (< 12) und
        # zählt damit nicht als Motiv.
        img = Image.new("RGB", (16, 16), "#f8f8f8")
        spec = {"background": "#ffffff", "coverage": {"min_ratio": 0.05}}
        errors = check_spec(img, spec)
        self.assertTrue(any("Abdeckung" in e for e in errors), errors)

    def test_region_min_and_max(self):
        spec = {
            "background": "#ffffff",
            "regions": [
                {"box": [16, 16, 32, 32], "min_ratio": 0.5},
                {"box": [16, 16, 32, 32], "max_ratio": 0.01},
            ],
        }
        errors = check_spec(make_image(), spec)
        self.assertTrue(any("Region [16,16,32,32]" in e and "max" in e for e in errors), errors)
        self.assertFalse(any("min" in e for e in errors), errors)

    def test_region_min_violation_reports_region(self):
        spec = {"background": "#ffffff",
                "regions": [{"box": [0, 0, 8, 8], "min_ratio": 0.5}]}
        errors = check_spec(make_image(), spec)
        self.assertTrue(any("Region [0,0,8,8]" in e and "min" in e for e in errors), errors)

    def test_region_outside_image(self):
        spec = {"background": "#ffffff",
                "regions": [{"box": [500, 500, 10, 10], "min_ratio": 0.1}]}
        errors = check_spec(make_image(), spec)
        self.assertTrue(any("außerhalb" in e for e in errors), errors)


class TestImageExistsArtifact(unittest.TestCase):
    def test_png_from_exec_artifacts(self):
        import io
        from types import SimpleNamespace

        buf = io.BytesIO()
        make_image().save(buf, format="PNG")
        ctx = {"exec": SimpleNamespace(available=True,
                                       artifact_files={"out.png": buf.getvalue()})}
        out = run_check({"image_exists": {"file": "out.png"}}, res(""), {}, ctx)
        self.assertTrue(out["passed"], out)

    def test_missing_artifact_lists_files(self):
        from types import SimpleNamespace

        ctx = {"exec": SimpleNamespace(available=True, artifact_files={"other.png": b"x"})}
        out = run_check({"image_exists": {"file": "out.png"}}, res(""), {}, ctx)
        self.assertFalse(out["passed"], out)
        self.assertIn("other.png", out["detail"])


class TestHtmlPage(unittest.TestCase):
    def test_valid_page_passes(self):
        out = run_check({"html_page": {"require": ["canvas", "script"]}},
                        res(VALID_HTML), {})
        self.assertTrue(out["passed"], out)

    def test_external_script_fails(self):
        html = VALID_HTML.replace(
            "<script>\nconst ctx",
            '<script src="https://cdn.example.com/x.js"></script>\n<script>\nconst ctx')
        out = run_check({"html_page": True}, res(html), {})
        self.assertFalse(out["passed"], out)
        self.assertIn("extern", out["detail"])

    def test_missing_canvas_fails(self):
        html = VALID_HTML.replace('<canvas id="c" width="512" height="512"></canvas>', "")
        out = run_check({"html_page": True}, res(html), {})
        self.assertFalse(out["passed"], out)
        self.assertIn("canvas", out["detail"])


class TestHtmlJsSyntax(unittest.TestCase):
    def test_valid_inline_js_passes(self):
        if shutil.which("node") is None:
            self.skipTest("node fehlt")
        out = run_check({"html_js_syntax": True}, res(VALID_HTML), {})
        self.assertTrue(out["passed"], out)

    def test_broken_js_fails(self):
        if shutil.which("node") is None:
            self.skipTest("node fehlt")
        html = VALID_HTML.replace("for (let y", "function (\nfor (let y")
        out = run_check({"html_js_syntax": True}, res(html), {})
        self.assertFalse(out["passed"], out)
        self.assertIn("Syntax", out["detail"])

    def test_missing_node_is_skipped(self):
        with mock.patch.object(checks.shutil, "which", return_value=None):
            out = run_check({"html_js_syntax": True}, res(VALID_HTML), {})
        self.assertTrue(out["skipped"], out)
        self.assertIn("node", out["detail"])


class TestVoxelStructure(unittest.TestCase):
    def test_two_loops_and_tokens_pass(self):
        text = VALID_HTML  # zwei for-Schleifen, voxel + pagode
        out = run_check({"voxel_structure": {"min_loops": 2,
                                             "required_tokens": ["voxel", "pagode"]}},
                        res(text), {})
        self.assertTrue(out["passed"], out)

    def test_missing_features_fail(self):
        out = run_check({"voxel_structure": {"min_loops": 2,
                                             "required_tokens": ["voxel", "pagode"]}},
                        res("Hier ist nur Text ohne Struktur."), {})
        self.assertFalse(out["passed"], out)


class TestSuiteVisualCode(unittest.TestCase):
    IDS = ("voxel-pagoda-purebasic", "voxel-pagoda-html")

    def test_suite_loads_with_both_items(self):
        suite = config.load_suite("visual")
        items = {item["id"]: item for item in suite.get("tests") or []}
        for item_id in self.IDS:
            self.assertIn(item_id, items)
            item = items[item_id]
            self.assertEqual(item.get("category"), "visual")
            self.assertEqual(item.get("type"), "code")
            self.assertEqual(float(item.get("weight", 0)), 1.0)
            self.assertTrue(item.get("checks"))

    def test_all_checks_are_known(self):
        suite = config.load_suite("visual")
        for item in suite.get("tests") or []:
            if item.get("id") not in self.IDS:
                continue
            for spec in item.get("checks") or []:
                (name,) = spec.keys()
                out = run_check(spec, res(""), {})
                self.assertNotIn("unbekannter Check", out.get("detail", ""),
                                 f"{item['id']}: {name}")


if __name__ == "__main__":
    unittest.main()
