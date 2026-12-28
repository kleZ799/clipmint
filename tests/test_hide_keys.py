"""An API key never travels in an error, the log or the feedback form."""
import asyncio
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote_plus

from fastapi import HTTPException
from yt_dlp.utils import write_string

from shorts_generator.config import hide_keys, is_a_key
from webapp import opener, server

# Made up, in the shape each provider hands out.
KEYS = {
    "gsk_": "gsk_" + "aB3dE6gH9j" * 5,
    "sk-or-": "sk-or-v1-" + "0a1b2c3d" * 8,
    "sk-ant-": "sk-ant-api03-" + "aB3-dE6_gH" * 9,
    "sk-proj-": "sk-proj-" + "aB3-dE6_gH" * 9,
    "sk-": "sk-" + "0a1b2c3d" * 4,
    "AIza": "AIza" + "SyB3-dE6_g" * 3 + "abcde",
    "AQ.": "AQ." + "Ab8RN6-x_Y" * 5,
}


class HideKeysTest(unittest.TestCase):
    def test_every_kind_is_cut_to_how_it_starts(self):
        for start, key in KEYS.items():
            said = hide_keys(f"ERROR: [generic] '{key}' is not a valid URL")
            self.assertEqual(said, f"ERROR: [generic] '{start}…' is not a valid URL")

    def test_ordinary_text_is_left_alone(self):
        for text in ("ERROR: [youtube] 3QFAEqE9-Kk: Sign in to confirm your age.",
                     "https://example.com/risk-management-in-2026-explained",
                     "https://youtu.be/sk-3QFAEqE9", "Error code: 429 - too many tokens",
                     r"C:\Videos\ask-me-anything-2026-part-12.mp4", ""):
            self.assertEqual(hide_keys(text), text)

    def test_the_form_never_gets_one(self):
        for key in KEYS.values():
            for kind in server.FEEDBACK_TEXT_FIELDS:
                self.assertNotIn(key, unquote_plus(server.feedback_url(0, kind, f"it said {key}")))

    def test_hiding_one_is_not_reported_as_too_long(self):
        with mock.patch.object(opener, "open_url", return_value=True):
            d = asyncio.run(server.open_feedback(
                server.FeedbackNote(kind="wrong", text=f"'{KEYS['gsk_']}' is not a valid URL")))
        self.assertFalse(d["shortened"])
        self.assertNotIn(KEYS["gsk_"], d["text"])


class KeyInTheLinkBoxTest(unittest.TestCase):
    def test_it_is_refused_and_not_repeated(self):
        for key in KEYS.values():
            self.assertTrue(is_a_key(f" {key} "))
            for call in (server.resolve(server.ResolveRequest(url=key)),
                         server.create_job(server.JobRequest(source=key))):
                with self.assertRaises(HTTPException) as got:
                    asyncio.run(call)
                self.assertEqual(got.exception.status_code, 400)
                self.assertIn("API key, not a video link", got.exception.detail)
                self.assertNotIn(key, got.exception.detail)

    def test_links_and_files_are_not_keys(self):
        for source in ("https://youtu.be/3QFAEqE9-Kk", "https://x.com/sk-a1b2c3d4e5f6g7h8i9",
                       r"C:\Videos\stream 2026.mp4", ""):
            self.assertFalse(is_a_key(source))


class AppLogTest(unittest.TestCase):
    def test_what_a_library_prints_reaches_app_log_without_the_key(self):
        import desktop
        with tempfile.TemporaryDirectory() as folder:
            before = os.getcwd()
            os.chdir(folder)
            try:
                with mock.patch.object(sys, "stdout", None), \
                        mock.patch.object(sys, "stderr", None):
                    desktop._attach_streams()
                    log = sys.stderr
                    for key in KEYS.values():
                        print(f"ERROR: [generic] {key}: no such page", file=log)
                        # The way yt-dlp prints: to the bytes under the stream.
                        write_string(f"yt-dlp: {key}: refused\n", log)
                    print("naïve → fine", file=log)
                    self.assertFalse(log.isatty())
                    log.close()
            finally:
                os.chdir(before)
            with open(os.path.join(folder, desktop.LOG_FILENAME), encoding="utf-8") as f:
                said = f.read()
        for start, key in KEYS.items():
            self.assertNotIn(key, said)
            self.assertIn(f"{start}…: no such page", said)
            self.assertIn(f"yt-dlp: {start}…: refused", said)
        self.assertIn("naïve → fine", said)


if __name__ == "__main__":
    unittest.main()
