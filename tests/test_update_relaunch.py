"""After an update the new build starts fresh and waits for the old one."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import desktop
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


class HandoverTest(unittest.TestCase):
    def claim(self, results, env, timeout=5):
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(desktop.time, "sleep"), \
             mock.patch.object(desktop, "_claim_single_instance",
                               side_effect=results) as claim:
            if not env:
                os.environ.pop(updater.AFTER_UPDATE_ENV, None)
            lock = desktop._claim_after_update(timeout)
            self.assertNotIn(updater.AFTER_UPDATE_ENV, os.environ)
        return lock, claim.call_count

    def test_waits_for_the_old_copy_after_an_update(self):
        self.assertEqual(self.claim([None, None, "lock"],
                                    {updater.AFTER_UPDATE_ENV: "1"}), ("lock", 3))

    def test_an_ordinary_second_launch_is_still_refused_at_once(self):
        self.assertEqual(self.claim([None], {}), (None, 1))

    def test_gives_up_when_the_old_copy_never_leaves(self):
        self.assertEqual(self.claim([None], {updater.AFTER_UPDATE_ENV: "1"},
                                    timeout=0), (None, 1))


if __name__ == "__main__":
    unittest.main()
