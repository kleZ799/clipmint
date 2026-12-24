"""After an update the new build starts fresh and waits for the old one."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_exe
import desktop
from shorts_generator import proc
from webapp import updater


class RelaunchTest(unittest.TestCase):
    def test_new_build_is_started_as_a_fresh_app(self):
        with tempfile.TemporaryDirectory() as d:
            exe, staged = Path(d) / "ClipMint.exe", Path(d) / "new.part"
            exe.write_bytes(b"old")
            staged.write_bytes(b"new")
            inst = updater.Install()
            inst.state, inst.staged = "ready", staged
            with mock.patch.object(updater, "exe_path", return_value=exe), \
                 mock.patch.object(updater.subprocess, "Popen") as popen, \
                 mock.patch.object(updater.threading, "Timer"):
                inst.apply_and_restart()
            self.assertEqual(exe.read_bytes(), b"new")
            env = popen.call_args.kwargs["env"]
            self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            self.assertEqual(env[updater.AFTER_UPDATE_ENV], "1")
            self.assertNotIn(updater.AFTER_UPDATE_ENV, os.environ)
            if os.name == "nt":
                # Through the hiding every other child gets, still visible.
                kwargs = proc._hidden(popen.call_args.kwargs)
                self.assertEqual(kwargs["startupinfo"].wShowWindow, 1)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_other_children_still_start_hidden(self):
        si = proc._hidden({})["startupinfo"]
        self.assertTrue(si.dwFlags & subprocess.STARTF_USESHOWWINDOW)
        self.assertEqual(si.wShowWindow, subprocess.SW_HIDE)


class SecondLaunchTest(unittest.TestCase):
    def launch(self, revealed):
        with mock.patch.object(desktop, "_prepare_environment"), \
             mock.patch.object(desktop, "_attach_streams"), \
             mock.patch.object(desktop, "_claim_after_update", return_value=None), \
             mock.patch.object(desktop, "_reveal_window", return_value=revealed), \
             mock.patch.object(desktop, "_alert") as alert:
            self.assertEqual(desktop.main(), 0)
        return alert.called

    def test_brings_up_the_running_window(self):
        self.assertFalse(self.launch(True))

    def test_says_so_when_there_is_no_window_yet(self):
        self.assertTrue(self.launch(False))


class HandoverTest(unittest.TestCase):
    def claim(self, results, env, timeout=5):
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(desktop.time, "sleep"), \
             mock.patch.object(desktop, "_claim_single_instance",
                               side_effect=results) as claim:
            if not env:
                os.environ.pop(updater.AFTER_UPDATE_ENV, None)
                os.environ.pop("_PYI_ARCHIVE_FILE", None)
            lock = desktop._claim_after_update(timeout)
            self.assertNotIn(updater.AFTER_UPDATE_ENV, os.environ)
        return lock, claim.call_count

    def test_waits_for_the_old_copy_after_an_update(self):
        self.assertEqual(self.claim([None, None, "lock"],
                                    {updater.AFTER_UPDATE_ENV: "1"}), ("lock", 3))

    def test_waits_when_an_old_version_did_the_restarting(self):
        self.assertEqual(self.claim([None, "lock"],
                                    {"_PYI_ARCHIVE_FILE": "ClipMint.exe"}), ("lock", 2))
        self.assertNotIn("_PYI_ARCHIVE_FILE", os.environ)

    def test_an_ordinary_second_launch_is_still_refused_at_once(self):
        self.assertEqual(self.claim([None], {}), (None, 1))

    def test_gives_up_when_the_old_copy_never_leaves(self):
        self.assertEqual(self.claim([None], {updater.AFTER_UPDATE_ENV: "1"},
                                    timeout=0), (None, 1))


class OwnMarkTest(unittest.TestCase):
    """The build ignores the mark old versions leave in the environment."""

    def patch(self, data):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(build_exe.sys, "platform", "linux"):
            exe = Path(d) / "ClipMint"
            exe.write_bytes(data)
            build_exe._use_own_mark(exe)
            return exe.read_bytes()

    def test_renames_in_place(self):
        out = self.patch(b"ab\0_PYI_ARCHIVE_FILE\0cd")
        self.assertEqual(out, b"ab\0_CMI_ARCHIVE_FILE\0cd")

    def test_a_changed_bootloader_stops_the_build(self):
        for data in (b"nothing here", build_exe.STOCK_MARK * 2):
            with self.assertRaises(SystemExit):
                self.patch(data)


if __name__ == "__main__":
    unittest.main()
