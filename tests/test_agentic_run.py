"""Tests fuer agentic_run: Slugs, Ordnernamen, run.json, Isolation (ohne Netz/Modell)."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import yaml

from sanebench.agentic_run import (
    create_run,
    finish_run,
    run_dir_name,
    slugify_model,
    slugify_test,
    write_agent_file,
)

BASE_AGENT = """---
description: Test-Orchestrator (lokales Modell)
mode: subagent
model: unsloth-studio/unsloth/Qwen4-35B-A3B-GGUF
steps: 20
permissions:
  - { action: "*", resource: "*", effect: deny }
  - { action: read, resource: "agentic_runs/**", effect: allow }
  - { action: edit, resource: "agentic_runs/**", effect: allow }
  - { action: glob, resource: "agentic_runs/**", effect: allow }
  - { action: shell, resource: "cd agentic_runs*", effect: allow }
  - { action: shell, resource: "*pbcompiler*", effect: allow }
  - { action: subagent, resource: "voxel-worker", effect: allow }
---

Du bist der Orchestrator.
Arbeitsverzeichnis: `C:\\OpenCode\\SANEBench\\agentic_runs\\alt`.
Lege es an, falls es fehlt.
"""


class TempRootMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "agentic_runs"

    def tearDown(self):
        self._tmp.cleanup()


class TestSlugs(unittest.TestCase):
    def test_test_slug_removes_suffix(self):
        self.assertEqual(slugify_test("voxel-pagoda-agentic"), "voxel-pagoda")
        self.assertEqual(slugify_test("voxel-pagoda-purebasic"), "voxel-pagoda")
        self.assertEqual(slugify_test("voxel-pagoda-html"), "voxel-pagoda")

    def test_test_slug_last_path_segment(self):
        self.assertEqual(slugify_test("visual/voxel-pagoda-agentic"),
                         "voxel-pagoda")

    def test_model_slug(self):
        self.assertEqual(slugify_model("unsloth/Qwen4-35B-A3B-GGUF"),
                         "qwen4-35b-a3b")
        self.assertEqual(slugify_model("Qwen4-35B-A3B"), "qwen4-35b-a3b")

    def test_special_chars_and_umlauts(self):
        slug = slugify_test("Voxel Pagode / Größe!!")
        self.assertRegex(slug, r"^[a-z0-9][a-z0-9_-]*$")
        self.assertNotIn(" ", slug)
        self.assertEqual(slug, slugify_test("Voxel Pagode / Größe!!"))

    def test_length_is_capped(self):
        self.assertLessEqual(len(slugify_test("x" * 80)), 24)
        self.assertLessEqual(len(slugify_model("m" * 80)), 24)

    def test_empty_input_raises(self):
        for value in ("", "   ", None):
            with self.assertRaises(ValueError):
                slugify_test(value)
            with self.assertRaises(ValueError):
                slugify_model(value)


class TestRunDirName(TempRootMixin, unittest.TestCase):
    def test_names_are_chronologically_sortable(self):
        early = run_dir_name("voxel-pagoda-agentic",
                             "unsloth/Qwen4-35B-A3B-GGUF",
                             when=datetime(2026, 12, 5, 9, 0, 1), root=self.root)
        late = run_dir_name("voxel-pagoda-agentic",
                            "unsloth/Qwen4-35B-A3B-GGUF",
                            when=datetime(2026, 12, 5, 12, 30, 0), root=self.root)
        self.assertLess(early, late)
        self.assertTrue(early.startswith("20261205-090001_voxel-pagoda_qwen4-35b-a3b"))
        self.assertTrue(late.startswith("20261205-123000_voxel-pagoda_qwen4-35b-a3b"))

    def test_collision_gets_hash_then_counter(self):
        when = datetime(2026, 12, 5, 10, 0, 0)
        first = create_run("voxel-pagoda-agentic", "unsloth/Qwen4-35B-A3B-GGUF",
                           root=self.root, now=when)
        second = create_run("voxel-pagoda-agentic", "unsloth/Qwen4-35B-A3B-GGUF",
                            root=self.root, now=when)
        third = create_run("voxel-pagoda-agentic", "unsloth/Qwen4-35B-A3B-GGUF",
                           root=self.root, now=when)
        self.assertNotEqual(first["name"], second["name"])
        self.assertNotEqual(second["name"], third["name"])
        self.assertTrue(second["name"].startswith(first["name"] + "-"))
        self.assertEqual(len(second["name"]), len(first["name"]) + 5)
        self.assertTrue(third["name"].endswith("-2"))
        for run in (first, second, third):
            self.assertTrue(Path(run["dir"]).is_dir())
            self.assertTrue(Path(run["run_json"]).is_file())


class TestRunJson(TempRootMixin, unittest.TestCase):
    def _run(self):
        return create_run("voxel-pagoda-agentic",
                          "unsloth/Qwen4-35B-A3B-GGUF",
                          mode="delegated", root=self.root,
                          now=datetime(2026, 12, 5, 11, 45, 0))

    def test_required_fields(self):
        run = self._run()
        data = json.loads(Path(run["run_json"]).read_text(encoding="utf-8"))
        for key in ("schema_version", "run_dir", "test", "test_slug", "model",
                    "model_slug", "mode", "started_local", "started_utc",
                    "status", "permissions", "artifacts"):
            self.assertIn(key, data)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["test"], "voxel-pagoda-agentic")
        self.assertEqual(data["test_slug"], "voxel-pagoda")
        self.assertEqual(data["model"], "unsloth/Qwen4-35B-A3B-GGUF")
        self.assertEqual(data["model_slug"], "qwen4-35b-a3b")
        self.assertEqual(data["mode"], "delegated")
        self.assertEqual(data["status"], "created")
        self.assertEqual(data["artifacts"], [])

    def test_time_fields(self):
        data = json.loads(Path(self._run()["run_json"]).read_text(encoding="utf-8"))
        self.assertTrue(data["started_utc"].endswith("Z"))
        self.assertNotIn("+", data["started_local"][10:])
        self.assertEqual(data["started_local"], "2026-12-05T11:45:00")

    def test_permission_matches_run_folder(self):
        run = self._run()
        data = json.loads(Path(run["run_json"]).read_text(encoding="utf-8"))
        folder = f"agentic_runs/{run['name']}/**"
        self.assertEqual(data["permissions"][0],
                         {"action": "*", "resource": "*", "effect": "deny"})
        for action in ("read", "edit", "glob"):
            self.assertIn({"action": action, "resource": folder, "effect": "allow"},
                          data["permissions"])
        self.assertEqual(len(data["permissions"]), 4)
        self.assertEqual(data["run_dir"], f"agentic_runs/{run['name']}")

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            create_run("voxel-pagoda-agentic", "modell", mode="parallel",
                       root=self.root)


class TestFinishRun(TempRootMixin, unittest.TestCase):
    def test_adds_fields_and_lists_only_existing_artifacts(self):
        run = create_run("voxel-pagoda-agentic", "modell", root=self.root)
        run_dir = Path(run["dir"])
        (run_dir / "pagode.pb").write_text("x", encoding="utf-8")
        (run_dir / "out").mkdir()
        (run_dir / "out" / "out.png").write_text("x", encoding="utf-8")

        payload = finish_run(run_dir, status="ok", elapsed_s=12.5, tokens=1234)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["elapsed_s"], 12.5)
        self.assertEqual(payload["tokens"], 1234)
        self.assertTrue(payload["finished_utc"].endswith("Z"))
        self.assertIn("pagode.pb", payload["artifacts"])
        self.assertIn("out/out.png", payload["artifacts"])
        self.assertNotIn("run.json", payload["artifacts"])
        self.assertEqual(payload["artifacts"], sorted(payload["artifacts"]))

        # geloeschte Datei darf nicht mehr auftauchen
        (run_dir / "out" / "out.png").unlink()
        payload = finish_run(run_dir)
        self.assertNotIn("out/out.png", payload["artifacts"])
        self.assertEqual(list(run_dir.rglob("*.tmp")), [])

    def test_explicit_artifacts_filter_missing(self):
        run = create_run("voxel-pagoda-agentic", "modell", root=self.root)
        run_dir = Path(run["dir"])
        (run_dir / "da.pb").write_text("x", encoding="utf-8")
        payload = finish_run(run_dir, artifacts=["da.pb", "fehlt.pb"])
        self.assertEqual(payload["artifacts"], ["da.pb"])

    def test_unknown_folder_raises(self):
        with self.assertRaises(ValueError):
            finish_run(self.tmp / "gibt-es-nicht")


class TestWriteAgentFile(TempRootMixin, unittest.TestCase):
    def _setup(self):
        agents = self.tmp / "agents"
        agents.mkdir()
        (agents / "voxel-orchestrator.md").write_text(
            BASE_AGENT, encoding="utf-8")
        run = create_run("voxel-pagoda-agentic", "modell", root=self.root)
        return agents, Path(run["dir"]), Path(run["dir"]).name

    def test_writes_valid_frontmatter_with_isolation(self):
        agents, run_dir, name = self._setup()
        target = write_agent_file(run_dir, base_agent="voxel-orchestrator",
                                  agents_dir=agents)
        self.assertEqual(target.name, f"voxel-orchestrator-{name}.md")
        self.assertTrue(target.is_file())

        text = target.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---"))
        _, front_text, body = text.split("---", 2)
        front = yaml.safe_load(front_text)
        self.assertIsInstance(front, dict)
        self.assertEqual(front["mode"], "subagent")

        perms = front["permissions"]
        self.assertEqual(perms[0]["effect"], "deny")
        edit = [p for p in perms if p["action"] == "edit"]
        self.assertEqual(len(edit), 1)
        self.assertEqual(edit[0]["resource"], f"agentic_runs/{name}/**")
        self.assertEqual(edit[0]["effect"], "allow")
        self.assertTrue(all(p["resource"] == f"agentic_runs/{name}/**"
                            for p in perms
                            if p["action"] in ("read", "edit", "glob")))
        shells = [p["resource"] for p in perms if p["action"] == "shell"]
        self.assertIn("cd agentic_runs*", shells)
        self.assertIn("*pbcompiler*", shells)
        subagents = [p["resource"] for p in perms if p["action"] == "subagent"]
        self.assertEqual(subagents, ["voxel-worker"])

        self.assertIn(str(run_dir.resolve()), body)
        self.assertNotIn("agentic_runs\\alt", body)

    def test_missing_base_agent_raises(self):
        agents, run_dir, _ = self._setup()
        with self.assertRaises(ValueError):
            write_agent_file(run_dir, base_agent="gibt-es-nicht",
                             agents_dir=agents)


if __name__ == "__main__":
    unittest.main()
