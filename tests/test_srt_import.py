"""An .srt added with a video stands in for transcribing it (#46)."""
import asyncio
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP

import numpy as np  # noqa: E402
from fastapi import HTTPException, UploadFile  # noqa: E402

from shorts_generator import words  # noqa: E402
from shorts_generator.local import srt_import, transcriber  # noqa: E402
from webapp import server  # noqa: E402

GOOD = b"1\r\n00:00:01,000 --> 00:00:02,500\r\nhello there\r\n\r\n2\r\n00:00:50,000 --> 00:00:55,000\r\nbye\r\n"


class ParseTest(unittest.TestCase):
    def texts(self, raw):
        return [(s["start"], s["end"], s["text"]) for s in srt_import.parse(raw)]

    def test_plain(self):
        self.assertEqual(self.texts(GOOD), [(1.0, 2.5, "hello there"), (50.0, 55.0, "bye")])

    def test_loose_times_tags_and_two_lines(self):
        raw = ("\ufeff1\n0:00:01.5 --> 00:00:03,25 X1:10\n<i>one</i>\n{\\an8}two\n\n"
               "2\n00:04 --> 00:05\nthree\n").encode("utf-8")
        self.assertEqual(self.texts(raw), [(1.5, 3.25, "one two"), (4.0, 5.0, "three")])

    def test_no_blank_lines_and_a_spoken_number(self):
        raw = (b"1\n00:00:01,000 --> 00:00:02,000\n42\n2\n00:00:03,000 --> 00:00:04,000\nok\n\n"
               b"3\n00:00:05,000 --> 00:00:06,000\n7\n")
        self.assertEqual([t for _, _, t in self.texts(raw)], ["42", "ok", "7"])

    def test_utf16_reads_and_an_old_code_page_is_refused(self):
        self.assertEqual(len(srt_import.parse(GOOD.decode().encode("utf-16"))), 2)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            srt_import.parse("1\n00:00:01,000 --> 00:00:02,000\nпривет\n".encode("cp1251"))

    def test_out_of_order_and_empty_entries(self):
        raw = (b"1\n00:00:09,000 --> 00:00:10,000\nlate\n\n2\n00:00:01,000 --> 00:00:02,000\n\n"
               b"3\n00:00:03,000 --> 00:00:04,000\nearly\n")
        self.assertEqual([t for _, _, t in self.texts(raw)], ["early", "late"])


class CheckTest(unittest.TestCase):
    def said(self, end, video):
        return srt_import.check([{"start": 1.0, "end": end, "text": "x"}], video)["warning"]

    def test_warnings(self):
        self.assertEqual(self.said(95, 100), "")
        self.assertEqual(self.said(30, 100), srt_import.ENDS_EARLY)
        self.assertEqual(self.said(200, 100), srt_import.RUNS_OVER)

    def test_refusals(self):
        with self.assertRaises(ValueError):
            srt_import.check([], 100)
        with self.assertRaises(ValueError):
            srt_import.check([{"start": 500, "end": 501, "text": "x"}], 100)


class RouteTest(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp(prefix="clipmint-test-"))
        self.video = folder / "talk.mp4"
        self.video.write_bytes(b"x")
        for patch in (mock.patch.object(server, "UPLOAD_DIR", folder),
                      mock.patch.object(transcriber, "_source_seconds", return_value=60.0)):
            patch.start()
            self.addCleanup(patch.stop)

    def add(self, raw=GOOD, name="talk.srt", source=None):
        return asyncio.run(server.upload_srt(
            source=source or str(self.video), file=UploadFile(io.BytesIO(raw), filename=name)))

    def test_the_run_uses_it_and_whisper_is_never_loaded(self):
        ranking = self.video.with_suffix(".highlights.json")
        ranking.write_text("{}")
        self.video.with_suffix(".lang").write_text("es")
        self.assertEqual(self.add(), {"name": "talk.srt", "lines": 2, "warning": ""})
        self.assertFalse(ranking.exists())
        with mock.patch.object(transcriber, "whisper_model_class", side_effect=AssertionError):
            got = transcriber.transcribe_local(str(self.video))
        self.assertEqual([s["text"] for s in got["segments"]], ["hello there", "bye"])
        self.assertIsNone(got["language"])
        transcriber.remember_language(str(self.video), "fr")
        self.assertEqual(transcriber.transcribe_local(str(self.video))["language"], "fr")

    def test_removing_it(self):
        self.add()
        asyncio.run(server.remove_srt(str(self.video)))
        self.assertEqual([p.name for p in self.video.parent.iterdir()], ["talk.mp4"])

    def test_refused(self):
        outside = Path(tempfile.mkdtemp()) / "other.mp4"
        outside.write_bytes(b"x")
        for kw in ({"source": str(outside)}, {"name": "talk.txt"}, {"raw": b"nothing"},
                   {"source": "https://youtu.be/x"}):
            with self.subTest(kw), self.assertRaises(HTTPException) as e:
                self.add(**kw)
            self.assertEqual(e.exception.status_code, 400)
        self.assertFalse(outside.with_suffix(".srt").exists())


class LanguageTest(unittest.TestCase):
    SEGS = [{"start": i * 60.0, "end": i * 60 + 5.0, "text": "x"} for i in range(10)]

    def hear(self, answers):
        model = mock.Mock()
        model.detect_language.side_effect = answers
        with mock.patch.object(words, "_load", return_value=model), \
                mock.patch.object(words, "_device", return_value="cpu"), \
                mock.patch.object(transcriber, "_read_slice", return_value=np.zeros(32000)):
            return words.hear_language("v.mp4", self.SEGS)

    def test_the_surest_across_the_video_wins(self):
        self.assertEqual(self.hear([("en", .3, []), ("es", .9, []), ("es", .8, []),
                                    ("en", .4, []), ("es", .9, [])]), "es")

    def test_two_clear_samples_are_enough(self):
        self.assertEqual(self.hear([("hi", .95, []), ("hi", .9, [])]), "hi")

    def test_a_failure_costs_only_the_guess(self):
        self.assertIsNone(self.hear(RuntimeError("no model")))


if __name__ == "__main__":
    unittest.main()
