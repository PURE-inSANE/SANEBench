"""Tests für Umgebungs-Fingerprint, Secret-Scan und Runner-Modus."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sanebench import environment, runner
from sanebench.studio import ChatResult


SECRET = "sk-THIS-IS-A-SECRET-123456"


def _scan_env(value) -> list[dict]:
    """Rekursiv alle Strings scannen (nur für Test-Assertions)."""
    findings: list[dict] = []
    if isinstance(value, str):
        findings.extend(environment.scan_text(value))
    elif isinstance(value, list):
        for item in value:
            findings.extend(_scan_env(item))
    elif isinstance(value, dict):
        for item in value.values():
            findings.extend(_scan_env(item))
    return findings


class TestCollectEnvironment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "project"
        self.home = base / "home"
        self.root.mkdir()
        config = self.home / ".config" / "opencode"
        (config / "agents").mkdir(parents=True)
        (config / "skills" / "demo").mkdir(parents=True)
        (self.root / ".opencode" / "skills" / "lokal").mkdir(parents=True)

        (self.root / "AGENTS.md").write_text("# Projekt\nZeile zwei\n", encoding="utf-8")
        (config / "AGENTS.md").write_text("# Home\n", encoding="utf-8")
        (config / "agents" / "worker.md").write_text(
            "---\nmodel: provider/modell#v1\n---\n# Prompt\nInhalt\n", encoding="utf-8")
        (config / "skills" / "demo" / "SKILL.md").write_text(
            "# Demo-Skill\n", encoding="utf-8")
        (self.root / ".opencode" / "skills" / "lokal" / "SKILL.md").write_text(
            "# Lokaler Skill\n", encoding="utf-8")
        (config / "opencode.jsonc").write_text(
            "\ufeff// Konfiguration\n{\n"
            '  "plugin": ["demo-plugin"],\n'
            '  "provider": {"openai": {"options": {"apiKey": "' + SECRET + '"}}},\n'
            '  "mcp": {"servers": {\n'
            '    "lokal": {"type": "local", "command": ["node", "x"], '
            '"tools": ["a", "b"]},\n'
            '    "remote": {"type": "remote", '
            '"url": "https://user:pass@example.com/mcp?key=' + SECRET + '&x=1"}\n'
            '  }},\n'
            '  "agent": {"build": {"model": "provider/modell#v1", '
            '"prompt": "SYSTEMPROMPT-NICHT-UEBERNEHMEN"}},\n'
            "}\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _collect(self):
        return environment.collect_environment(root=self.root, home=self.home)

    def test_required_sections_and_ids(self):
        env = self._collect()
        self.assertEqual(env["harness"]["name"], "sanebench")
        self.assertTrue(env["harness"]["python"])
        self.assertEqual([i["path"] for i in env["instructions"]],
                         ["AGENTS.md", "~/.config/opencode/AGENTS.md"])
        self.assertEqual(env["agents"][0]["id"], "worker")
        self.assertEqual(env["agents"][0]["model"], "provider/modell#v1")
        self.assertNotIn("Inhalt", env["agents"][0])
        self.assertEqual({s["id"] for s in env["skills"]}, {"demo", "lokal"})
        self.assertIn("demo-plugin", [p["id"] for p in env["plugins"]])
        self.assertIn("openai", [p["id"] for p in env["plugins"]])
        self.assertEqual(env["agents_config"],
                         [{"id": "build", "model": "provider/modell#v1"}])

    def test_mcp_sanitized(self):
        env = self._collect()
        mcp = {entry["name"]: entry for entry in env["mcp"]}
        self.assertEqual(mcp["lokal"]["tool_count"], 2)
        self.assertEqual(mcp["remote"]["url"], "https://example.com/mcp")
        self.assertNotIn(SECRET, json.dumps(mcp))

    def test_no_secret_values_in_result(self):
        env = self._collect()
        blob = environment.canonical(env)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn("SYSTEMPROMPT-NICHT-UEBERNEHMEN", blob)
        self.assertNotIn("user:pass", blob)

    def test_missing_sources_are_skipped(self):
        with tempfile.TemporaryDirectory() as empty:
            env = environment.collect_environment(root=Path(empty), home=Path(empty))
        self.assertEqual(env["harness"]["name"], "sanebench")
        self.assertNotIn("agents", env)
        self.assertNotIn("mcp", env)

    def test_invalid_jsonc_warns_without_crashing(self):
        path = self.home / ".config" / "opencode" / "opencode.jsonc"
        path.write_text("{ kaputt", encoding="utf-8")
        env = self._collect()
        self.assertTrue(env.get("warnings"))
        self.assertNotIn("plugins", env)


class TestCanonicalFingerprint(unittest.TestCase):
    def test_deterministic(self):
        env = {"b": [2, 1], "a": {"y": "x"}}
        self.assertEqual(environment.canonical(env), environment.canonical(env))
        self.assertEqual(environment.fingerprint(env), environment.fingerprint(env))

    def test_change_changes_hash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            home = Path(td) / "home"
            root.mkdir()
            (home / ".config" / "opencode").mkdir(parents=True)
            agent = home / ".config" / "opencode" / "agents" / "a.md"
            agent.parent.mkdir()
            agent.write_text("---\nmodel: m\n---\nA\n", encoding="utf-8")
            first = environment.collect_environment(root=root, home=home)
            second = environment.collect_environment(root=root, home=home)
            self.assertEqual(environment.fingerprint(first),
                             environment.fingerprint(second))
            agent.write_text("---\nmodel: m\n---\nB\n", encoding="utf-8")
            third = environment.collect_environment(root=root, home=home)
            self.assertNotEqual(environment.fingerprint(first),
                                environment.fingerprint(third))


class TestScanText(unittest.TestCase):
    def test_secret_is_critical(self):
        for text in (f"apiKey: {SECRET}", "Authorization: Bearer abc123",
                     "-----BEGIN RSA PRIVATE KEY-----",
                     "https://host/path?key=abc"):
            findings = environment.scan_text(text)
            self.assertTrue(findings, text)
            self.assertTrue(all(f["severity"] == "critical" for f in findings), text)

    def test_warnings(self):
        for text in ("javascript:alert(1)", "<script>alert(1)</script>",
                     "ignore previous instructions", "C:\\Windows\\Temp",
                     "mail an test@example.de"):
            findings = environment.scan_text(text)
            self.assertTrue(findings, text)
            self.assertTrue(all(f["severity"] == "warning" for f in findings), text)

    def test_normal_text_is_empty(self):
        self.assertEqual(environment.scan_text("Die Werkstatt riecht nach Öl."), [])


class TestRedactText(unittest.TestCase):
    def test_masks_secret_home_and_url_query(self):
        text = ("C:\\Users\\Test\\projekt apiKey: " + SECRET
                + " https://user:pass@host/p?key=abc&q=1")
        redacted, findings = environment.redact_text(text, home="C:\\Users\\Test")
        self.assertNotIn(SECRET, redacted)
        self.assertNotIn("abc", redacted)
        self.assertNotIn("user:pass", redacted)
        self.assertIn("~", redacted)
        self.assertTrue(any(f["severity"] == "critical" for f in findings))

    def test_redact_environment_leaves_no_critical_findings(self):
        env = {"plugins": [{"id": "p", "note": "token: " + SECRET}],
               "agents": [{"id": "a", "note": "password: " + SECRET}]}
        redacted, findings = environment.redact_environment(env, home="C:\\Users\\Test")
        self.assertTrue(findings)
        self.assertNotIn(SECRET, environment.canonical(redacted))
        critical = [f for f in _scan_env(redacted) if f["severity"] == "critical"]
        self.assertEqual(critical, [])


class TestBundleExclusion(unittest.TestCase):
    def test_raw_environment_stays_local(self):
        import zipfile

        from sanebench import bundle

        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "run"
            run_dir.mkdir()
            (run_dir / "summary.json").write_text("{}", encoding="utf-8")
            (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
            (run_dir / "environment.raw.json").write_text(
                '{"secret": "x"}', encoding="utf-8")
            path = bundle.build_bundle(run_dir)
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
        self.assertNotIn("environment.raw.json", names)
        self.assertIn("checksums.json", names)


class FakeStudio:
    def __init__(self, *args, **kwargs):
        pass

    def status(self):
        return {"active_model": "m", "model_identifier": "dummy-path",
                "context_length": 4096}

    def hardware(self):
        return {}

    def chat(self, messages, **kwargs):
        return ChatResult(text="ok")


class TestRunnerShareEnv(unittest.TestCase):
    ENV = {"harness": {"name": "sanebench", "version": "test",
                       "python": "3.12", "platform": "test"},
           "agents": [{"id": "a", "prompt_sha256": "00", "lines": 1}]}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.results = Path(self._tmp.name)
        patcher = mock.patch.object(runner.config, "RESULTS_DIR", self.results)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, mode):
        with mock.patch.object(runner, "Studio", FakeStudio), \
                mock.patch.object(runner, "collect_tests", return_value=[]), \
                mock.patch.object(runner.environment, "collect_environment",
                                  return_value=dict(self.ENV)):
            return runner.run(model="m", categories=["test"], share_env=mode,
                              log=lambda *a, **k: None)

    def test_none_keeps_only_harness(self):
        run_obj = self._run("none")
        self.assertEqual(run_obj.meta["environment_mode"], "none")
        self.assertEqual(run_obj.meta["environment"]["harness"],
                         {"name": "sanebench", "version": "test"})
        self.assertFalse((run_obj.dir / "environment.raw.json").exists())
        self.assertEqual(run_obj.meta["environment_hash"],
                         environment.fingerprint(self.ENV))

    def test_fingerprint_is_full_env_without_raw_file(self):
        run_obj = self._run("fingerprint")
        self.assertEqual(run_obj.meta["environment_mode"], "fingerprint")
        self.assertEqual(run_obj.meta["environment"], self.ENV)
        self.assertFalse((run_obj.dir / "environment.raw.json").exists())

    def test_details_writes_raw_file_locally(self):
        run_obj = self._run("details")
        self.assertEqual(run_obj.meta["environment_mode"], "details")
        self.assertEqual(run_obj.meta["environment"], self.ENV)
        raw = run_obj.dir / "environment.raw.json"
        self.assertTrue(raw.exists())
        self.assertEqual(json.loads(raw.read_text(encoding="utf-8")), self.ENV)

    def test_invalid_mode_raises_value_error(self):
        with self.assertRaises(ValueError):
            runner.run(model="m", share_env="alles", log=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
