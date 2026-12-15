"""What the Windows build promises on any computer: the paths it picks, how it starts a program, and the two things it can't do.

Run: python tests/test_windows.py. The scenes that need an app beside the brain are in test_turns.py, and the Mac's own rules are in
test_guards.py; this file holds the part neither of them can: the preview build's own promises, and the few that must hold on both.
"""
import atexit
import importlib
import json
import os
import pathlib
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRAIN = ROOT / "Sources/brain"

WINDOWS = os.name == "nt"
_home = tempfile.mkdtemp(prefix="tako-test-")
atexit.register(shutil.rmtree, _home, True)
pathlib.Path(_home, "config.json").write_text(json.dumps({"name": "Alex"}))
os.environ.setdefault("TAKO_HOME", _home)
sys.path[:0] = [str(BRAIN)]
import guards  # noqa: E402
import ladder  # noqa: E402
import settings  # noqa: E402


class WhereItsOwnThingsLive(unittest.TestCase):
    def test_the_runtime_is_the_owners_local_app_data_on_windows(self):
        if not WINDOWS:
            self.skipTest("the Mac's own folder is Application Support")
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            self.skipTest("no LOCALAPPDATA in this session")
        self.assertEqual(settings.default_runtime(), pathlib.Path(local) / "Tako")

    def test_a_home_of_its_own_is_never_the_owners_folder(self):
        # Another suite in the same run may have imported settings with its own TAKO_HOME first; this
        # file's folder is the one that has to win when the whole tests/ folder runs together.
        os.environ["TAKO_HOME"] = _home
        importlib.reload(settings)
        self.assertEqual(settings.RUNTIME, pathlib.Path(_home))


class StartingAProgram(unittest.TestCase):
    def test_a_cmd_shim_goes_through_the_shell(self):
        shim = pathlib.Path(_home, "codex.cmd")
        shim.write_text("@echo off\n")
        started = settings.command(shim)
        if WINDOWS:
            self.assertEqual(started[1:], ["/c", str(shim)], "npm's shim only runs through the shell")
            self.assertTrue(started[0].lower().endswith(("cmd.exe", "cmd")))
        else:
            self.assertEqual(started, [str(shim)])

    def test_a_program_runs_itself(self):
        program = r"C:\Windows\System32\cmd.exe" if WINDOWS else "/usr/bin/true"
        self.assertEqual(settings.command(program), [program])


class NoHands(unittest.TestCase):
    def test_a_computer_with_no_app_says_so_at_once(self):
        import hands

        class Bare:
            pass

        barely = Bare()
        barely.waiting, barely.outbox = {}, None
        barely.loop = None
        saved = os.environ.get("TAKO_NO_HANDS")
        os.environ["TAKO_NO_HANDS"] = "1"
        try:
            # Asked outside an event loop on purpose: a refusal must not need one.
            import asyncio
            answer = asyncio.run(hands.Hands.native(barely, "look"))
        finally:
            if saved is None:
                os.environ.pop("TAKO_NO_HANDS", None)
            else:
                os.environ["TAKO_NO_HANDS"] = saved
        self.assertFalse(answer["ok"])
        self.assertTrue(answer["noHands"])
        self.assertIn("没有手", answer["error"])

    def test_the_shell_command_has_nowhere_to_go_on_windows(self):
        if not WINDOWS:
            self.skipTest("the Mac leaves `tako` in ~/.local/bin")
        self.assertFalse(ladder.place_command(home=_home))


class TheOwnersWordsAboutPaths(unittest.TestCase):
    def test_a_folder_deeper_than_a_disk_can_be_pointed_at(self):
        folder = pathlib.Path(_home, "十月 发票")
        folder.mkdir()
        self.assertEqual(guards.pointable(folder), os.path.realpath(folder))

    def test_a_whole_home_or_disk_never_is(self):
        self.assertIsNone(guards.pointable(pathlib.Path.home()))
        if not WINDOWS:
            self.assertIsNone(guards.pointable("/"))
            self.assertIsNone(guards.pointable(str(pathlib.Path.home().parent)))

    def test_a_drive_path_in_a_sentence_is_read_as_a_path(self):
        if not WINDOWS:
            self.skipTest("the Mac knows paths by a leading slash")
        folder = pathlib.Path(_home, "合同", "九月")
        folder.mkdir(parents=True)
        named = guards.named_paths(f"把这个月的发票放到 {folder}里。")
        self.assertIn(os.path.realpath(folder), named)


class ProviderCheckWithoutCurl(unittest.TestCase):
    def test_missing_curl_says_so_not_a_network_error(self):
        # No curl at all on this computer (PATH has none, and the Mac's /usr/bin/curl does not exist either): the panel
        # must say curl is missing, not that the address can't be reached. Kept here so this error can never be swallowed back into a network message.
        import provider

        with mock.patch.object(provider.shutil, "which", return_value=None), mock.patch("pathlib.Path.exists", return_value=False):
            message, models = provider.check("deepseek", "any-key", "https://api.deepseek.com/v1")

        self.assertEqual(models, [])
        self.assertIn("找不到 curl", message)
        self.assertNotIn("连不上", message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
