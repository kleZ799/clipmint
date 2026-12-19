"""Links and folders open with the host's environment, not the build's (#42)."""
import unittest
from unittest import mock

from webapp import opener


class HostEnvTest(unittest.TestCase):
    def test_from_source_nothing_changes(self):
        env = {"LD_LIBRARY_PATH": "/tmp/_MEIabc", "PATH": "/usr/bin"}
        self.assertEqual(opener.host_env(env, frozen=False, linux=True), env)

    def test_build_puts_the_old_value_back(self):
        env = {"LD_LIBRARY_PATH": "/tmp/_MEIabc",
               "LD_LIBRARY_PATH_ORIG": "/opt/lib", "PATH": "/usr/bin"}
        out = opener.host_env(env, frozen=True, linux=True)
        self.assertEqual(out["LD_LIBRARY_PATH"], "/opt/lib")
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", out)
        self.assertEqual(out["PATH"], "/usr/bin")

    def test_build_drops_a_value_that_was_never_there(self):
        out = opener.host_env({"LD_LIBRARY_PATH": "/tmp/_MEIabc"}, frozen=True, linux=True)
        self.assertNotIn("LD_LIBRARY_PATH", out)

    def test_windows_build_is_left_alone(self):
        env = {"LD_LIBRARY_PATH": "/opt/lib"}
        self.assertEqual(opener.host_env(env, frozen=True, linux=False), env)

    def test_caller_env_is_not_changed(self):
        env = {"LD_LIBRARY_PATH": "/tmp/_MEIabc"}
        opener.host_env(env, frozen=True, linux=True)
        self.assertEqual(env, {"LD_LIBRARY_PATH": "/tmp/_MEIabc"})


class OpenUrlTest(unittest.TestCase):
    def test_linux_uses_xdg_open_with_the_host_env(self):
        with mock.patch.object(opener.sys, "platform", "linux"), \
             mock.patch.object(opener.sys, "frozen", True, create=True), \
             mock.patch.dict(opener.os.environ,
                             {"LD_LIBRARY_PATH": "/tmp/_MEIabc"}, clear=False), \
             mock.patch.object(opener.shutil, "which", return_value="/usr/bin/xdg-open"), \
             mock.patch.object(opener.subprocess, "Popen") as popen, \
             mock.patch("webbrowser.open") as wb:
            opener.os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            self.assertTrue(opener.open_url("https://example.invalid/"))
        wb.assert_not_called()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["/usr/bin/xdg-open", "https://example.invalid/"])
        self.assertNotIn("LD_LIBRARY_PATH", kwargs["env"])

    def test_linux_without_xdg_open_falls_back(self):
        with mock.patch.object(opener.sys, "platform", "linux"), \
             mock.patch.object(opener.shutil, "which", return_value=None), \
             mock.patch("webbrowser.open", return_value=True) as wb:
            self.assertTrue(opener.open_url("https://example.invalid/"))
        wb.assert_called_once_with("https://example.invalid/")

    def test_windows_uses_webbrowser(self):
        with mock.patch.object(opener.sys, "platform", "win32"), \
             mock.patch.object(opener.subprocess, "Popen") as popen, \
             mock.patch("webbrowser.open", return_value=True) as wb:
            self.assertTrue(opener.open_url("https://example.invalid/"))
        popen.assert_not_called()
        wb.assert_called_once()


if __name__ == "__main__":
    unittest.main()
