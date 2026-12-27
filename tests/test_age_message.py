"""A video only some accounts may watch: the message names a way that works."""
import unittest
from unittest import mock

from shorts_generator.local import yt_access

AGE = RuntimeError("ERROR: [youtube] 3QFAEqE9-Kk: Sign in to confirm your age. "
                   "This video may be inappropriate for some users.")


class AgeMessageTest(unittest.TestCase):
    def said(self, mode="auto", rungs=(), platform="win32"):
        with mock.patch.object(yt_access, "settings", return_value={"mode": mode, "browser": ""}), \
                mock.patch.object(yt_access, "_cookie_rungs", return_value=list(rungs)), \
                mock.patch.object(yt_access, "_configured_rung", return_value=None), \
                mock.patch.object(yt_access.sys, "platform", platform):
            return yt_access.explain(AGE)

    def test_on_windows_it_points_past_chrome_and_edge(self):
        text = self.said()
        for part in ("age-restricted", "Chrome and Edge lock theirs", "Firefox",
                     "cookies.txt", yt_access.cookie_file_places()[0], "confirm your age"):
            self.assertIn(part, text)

    def test_cookies_that_were_refused_are_about_the_account(self):
        text = self.said(rungs=[("with cookies from Firefox", {})])
        self.assertIn("were tried", text)
        self.assertNotIn("No browser on this computer", text)

    def test_sign_in_switched_off_says_so(self):
        self.assertIn("switched off in Settings", self.said(mode="off"))


if __name__ == "__main__":
    unittest.main()
