"""The Claude adapter in `office.py`: its package spec, install folder and entry are configurable, with the plain product as the default.

The resolution is a pure function of a config dict and an env mapping, so these scenes check it without writing config.json.
Run: python3 tests/test_office_acp.py
"""
import atexit
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent
# A made-up home, the same as tests/test_first_run.py and tests/test_hub.py: the real one is never touched.
if "TAKO_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="tako-acp-")
    atexit.register(shutil.rmtree, _home, True)
    pathlib.Path(_home, "config.json").write_text(json.dumps({"name": "Alex"}))
    os.environ["TAKO_HOME"] = _home
sys.path.insert(0, str(ROOT / "Sources/brain"))

import office  # noqa: E402

DEFAULT_PACKAGE = "@agentclientprotocol/claude-agent-acp@0.115.0"
DEFAULT_ENTRY = "dist/index.js"


def resolve(config=None, env=None):
    return office._claude_acp_settings(config or {}, env or {}, office.RUNTIME)


def default_settings():
    return resolve({}, {})


class Defaults(unittest.TestCase):
    """With nothing configured, the adapter is exactly what the plain product used to ship."""

    def test_the_package_spec_and_entry_are_the_old_literals(self):
        settings = default_settings()
        self.assertEqual(settings["package"], DEFAULT_PACKAGE)
        self.assertEqual(settings["module"], "@agentclientprotocol/claude-agent-acp")
        self.assertEqual(settings["entry"], pathlib.Path(DEFAULT_ENTRY))
        self.assertEqual(settings["folder"], office.RUNTIME / "claude-agent")
        self.assertTrue(str(settings["path"]).endswith("claude-agent-acp/dist/index.js"))

    def test_the_kept_names_are_derived_from_the_same_settings(self):
        settings = default_settings()
        self.assertEqual(office.CLAUDE_ACP_PACKAGE, DEFAULT_PACKAGE)
        self.assertEqual(office.CLAUDE_ACP_FOLDER, settings["folder"])
        self.assertEqual(office.CLAUDE_ACP, settings["path"])

    def test_command_argv_is_the_old_one_and_env_is_untouched(self):
        settings = default_settings()
        argv, env, _ = office.command({"id": "claude", "model": "sonnet"}, tools=True)
        self.assertEqual(argv[0], _node_or_fallback())
        self.assertEqual(argv[1], str(settings["path"]))
        self.assertEqual(argv[2], "--acp")
        self.assertEqual(env["CLAUDE_AGENT_ACP_PROTOCOL"], "v1")
        # No key, relay or variable a Claude Code above set passes down to the adapter.
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"):
            self.assertIsNone(env[name])

    def test_problem_reads_the_default_entry(self):
        settings = default_settings()
        entry = settings["path"]
        with patch.object(office, "_claude_cli", lambda: "/tmp/claude"), patch.object(office, "_node", lambda: "node"):
            self.assertTrue(office.problem({"id": "claude"}))  # the entry does not exist in this made-up home
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text("")
        with patch.object(office, "_claude_cli", lambda: "/tmp/claude"), patch.object(office, "_node", lambda: "node"), \
                patch.object(office.subprocess, "run") as run:
            run.return_value = SimpleNamespace(stdout='{"loggedIn": true}')
            self.assertEqual(office.problem({"id": "claude"}), "")


def _node_or_fallback():
    return office._node() or "node"


class ConfigOverrides(unittest.TestCase):
    """A config.json choice moves the install folder, the entry, and the argv together."""

    CONFIG = {"claude_acp": "@scope/other-acp@2.3.4", "claude_acp_folder": "my-acp", "claude_acp_entry": "lib/main.mjs"}

    def test_resolution_follows_the_config(self):
        settings = resolve(self.CONFIG, {})
        self.assertEqual(settings["package"], "@scope/other-acp@2.3.4")
        self.assertEqual(settings["module"], "@scope/other-acp")
        self.assertEqual(settings["folder"], office.RUNTIME / "my-acp")
        self.assertEqual(settings["entry"], pathlib.Path("lib/main.mjs"))
        self.assertEqual(settings["path"], settings["folder"] / "node_modules/@scope/other-acp/lib/main.mjs")

    def test_command_argv_uses_the_configured_entry(self):
        settings = resolve(self.CONFIG, {})
        with patch.object(office, "CONFIG", self.CONFIG):
            argv, _, _ = office.command({"id": "claude", "model": "sonnet"}, tools=True)
        self.assertEqual(argv[1], str(settings["path"]))
        self.assertEqual(argv[2], "--acp")

    def test_install_claude_installs_the_configured_package_in_the_configured_folder(self):
        settings = resolve(self.CONFIG, {})
        calls = []
        with patch.object(office, "CONFIG", self.CONFIG), patch.object(office.shutil, "which", lambda name: "/usr/bin/npm"), \
                patch.object(office.subprocess, "run", lambda argv, check: calls.append(argv)):
            office.install_claude()
        self.assertEqual(len(calls), 1)
        argv = calls[0]
        self.assertEqual(argv[argv.index("--prefix") + 1], str(settings["folder"]))
        self.assertEqual(argv[-1], settings["package"])
        self.assertIn("--omit=optional", argv)
        self.assertTrue(settings["folder"].exists())

    def test_end_agents_recognizes_the_configured_folder(self):
        settings = resolve(self.CONFIG, {})
        running = office.RUNTIME / "running.json"
        running.write_text(json.dumps([12345]))
        killed = []
        with patch.object(office, "CONFIG", self.CONFIG), patch.object(office, "RUNNING", running), \
                patch.object(office.subprocess, "run") as run, \
                patch.object(office.os, "killpg", lambda pid, sig: killed.append((pid, sig))):
            run.return_value = SimpleNamespace(stdout=f"node {settings['folder']}/node_modules/@scope/other-acp/lib/main.mjs --acp")
            office.end_agents()
        self.assertEqual(killed, [(12345, 9)])

    def test_end_agents_leaves_a_command_without_the_folder_alone(self):
        settings = resolve(self.CONFIG, {})
        running = office.RUNTIME / "running.json"
        running.write_text(json.dumps([12345]))
        killed = []
        with patch.object(office, "CONFIG", self.CONFIG), patch.object(office, "RUNNING", running), \
                patch.object(office.subprocess, "run") as run, \
                patch.object(office.os, "killpg", lambda pid, sig: killed.append((pid, sig))):
            run.return_value = SimpleNamespace(stdout="node /some/other/agent --acp")
            office.end_agents()
        self.assertEqual(killed, [])


class EnvironmentFallback(unittest.TestCase):
    """When config.json has no choice, the environment variables are used instead."""

    ENV = {"TAKO_CLAUDE_ACP": "acme/claude-acp@9.9.9", "TAKO_CLAUDE_ACP_FOLDER": "env-acp", "TAKO_CLAUDE_ACP_ENTRY": "entry.js"}

    def test_resolution_follows_the_environment(self):
        settings = resolve({}, self.ENV)
        self.assertEqual(settings["package"], "acme/claude-acp@9.9.9")
        self.assertEqual(settings["module"], "acme/claude-acp")
        self.assertEqual(settings["folder"], office.RUNTIME / "env-acp")
        self.assertEqual(settings["entry"], pathlib.Path("entry.js"))

    def test_config_wins_over_the_environment(self):
        settings = resolve({"claude_acp": "@scope/other-acp@2.3.4"}, self.ENV)
        self.assertEqual(settings["package"], "@scope/other-acp@2.3.4")
        self.assertEqual(settings["folder"], office.RUNTIME / "env-acp")  # env still fills what config left unset


class InvalidConfig(unittest.TestCase):
    """An empty string, a non-string, or anything that climbs out of its folder is treated as unset and falls back to the default."""

    BAD_PACKAGES = ("", "   ", 123, ["@scope/name@1"], "../escape", "a b", "..", "scope/../name")
    BAD_FOLDERS = ("", "   ", 1, ["x"], "../outside", "/etc/agent", "..", "a/../../b")
    BAD_ENTRIES = ("", "   ", 1, ["x"], "../../escape.js", "/abs/index.js", "..", "lib/../../index.js")

    def test_a_bad_package_falls_back_to_the_default(self):
        for bad in self.BAD_PACKAGES:
            with self.subTest(bad=bad):
                settings = resolve({"claude_acp": bad}, {})
                self.assertEqual(settings["package"], DEFAULT_PACKAGE)
                self.assertEqual(settings["module"], "@agentclientprotocol/claude-agent-acp")

    def test_a_bad_folder_falls_back_to_the_default(self):
        for bad in self.BAD_FOLDERS:
            with self.subTest(bad=bad):
                settings = resolve({"claude_acp_folder": bad}, {})
                self.assertEqual(settings["folder"], office.RUNTIME / "claude-agent")

    def test_a_bad_entry_falls_back_to_the_default(self):
        for bad in self.BAD_ENTRIES:
            with self.subTest(bad=bad):
                settings = resolve({"claude_acp_entry": bad}, {})
                self.assertEqual(settings["entry"], pathlib.Path(DEFAULT_ENTRY))

    def test_bad_values_in_the_environment_fall_back_too(self):
        env = {"TAKO_CLAUDE_ACP": "../bad", "TAKO_CLAUDE_ACP_FOLDER": 7, "TAKO_CLAUDE_ACP_ENTRY": ["x"]}
        settings = resolve({}, env)
        self.assertEqual(settings["package"], DEFAULT_PACKAGE)
        self.assertEqual(settings["folder"], office.RUNTIME / "claude-agent")
        self.assertEqual(settings["entry"], pathlib.Path(DEFAULT_ENTRY))

    def test_one_bad_choice_does_not_undo_the_good_ones(self):
        settings = resolve({"claude_acp": "../bad", "claude_acp_folder": "my-acp", "claude_acp_entry": "lib/main.mjs"}, {})
        self.assertEqual(settings["package"], DEFAULT_PACKAGE)
        self.assertEqual(settings["folder"], office.RUNTIME / "my-acp")
        self.assertEqual(settings["entry"], pathlib.Path("lib/main.mjs"))

    def test_resolution_never_raises_on_junk_input(self):
        for junk in (None, [], "x", 42):
            with self.subTest(junk=junk):
                settings = resolve(junk, junk)
                self.assertEqual(settings["package"], DEFAULT_PACKAGE)
                self.assertTrue(str(settings["path"]).endswith("claude-agent-acp/dist/index.js"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
