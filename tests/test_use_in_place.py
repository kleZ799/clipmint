"""A video on this computer is used where it is, and nothing beside it is touched."""
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP

from fastapi import HTTPException  # noqa: E402

import desktop  # noqa: E402
from shorts_generator import highlights, user_config  # noqa: E402
from shorts_generator.layout_spec import LayoutSpec  # noqa: E402
from shorts_generator.local import srt_import, transcriber  # noqa: E402
from webapp import server  # noqa: E402
from webapp.jobs import Job, JobStore  # noqa: E402

SUBS = b"1\n00:00:00,000 --> 00:00:09,000\nfrom the app\n"


class InPlaceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="clipmint-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.video = self.root / "mine" / "talk.mp4"
        self.video.parent.mkdir()
        self.video.write_bytes(b"video")
        self.own = self.video.with_suffix(".srt")
        self.own.write_text("my own subtitles", encoding="utf-8")
        (self.root / "app").mkdir()
        for p in (mock.patch.object(user_config, "source_dir", return_value=self.root / "app"),
                  mock.patch.object(user_config, "config_dir", return_value=self.root / "settings"),
                  mock.patch.object(user_config, "shorts_dir", return_value=self.root / "shorts"),
                  mock.patch.object(server, "UPLOAD_DIR", self.root / "uploads"),
                  mock.patch.object(transcriber, "_source_seconds", return_value=10.0)):
            p.start()
            self.addCleanup(p.stop)

    def pick(self, seen, name="talk.mp4", size=5):
        state = {"num_listeners": 0, "paths": [(os.path.basename(p), str(p)) for p in seen]}
        with mock.patch.dict(sys.modules, {"webview": types.ModuleType("webview"),
                                           "webview.dom": types.SimpleNamespace(_dnd_state=state)}):
            got = desktop.PageApi().use_in_place(name, size)
        self.assertEqual(state["paths"], [])
        return got

    def test_the_video_is_used_where_it_is(self):
        got = self.pick([self.video])
        self.assertEqual(got["source"], str(self.video.resolve()))
        self.assertFalse((self.root / "uploads").exists())

    def test_anything_doubtful_is_copied_instead(self):
        self.assertIsNone(self.pick([]))
        self.assertIsNone(self.pick([self.video], size=6))
        self.assertIsNone(self.pick([self.own], name="talk.srt", size=16))

    def test_their_own_subtitles_are_not_read_written_or_deleted(self):
        source = self.pick([self.video])["source"]
        self.assertIsNone(transcriber._find_cached_transcript(source))
        srt_import.attach(source, SUBS)
        kept = transcriber._find_cached_transcript(source)
        self.assertIn("from the app", kept.read_text(encoding="utf-8"))
        srt_import.detach(source)
        self.assertFalse(kept.exists())
        self.assertEqual(self.own.read_text(encoding="utf-8"), "my own subtitles")
        self.assertEqual({p.name for p in self.video.parent.iterdir()}, {"talk.mp4", "talk.srt"})

    def test_a_new_save_location_does_not_forget_the_video(self):
        source = self.pick([self.video])["source"]
        with mock.patch.object(user_config, "source_dir", return_value=self.root / "elsewhere"):
            self.assertTrue(user_config.is_picked(source))
            self.assertNotEqual(user_config.side_file(source, ".srt"), self.own)

    def test_deleting_a_run_never_deletes_a_picked_video(self):
        for picked in (True, False):
            video = self.root / "app" / f"stream{picked}.mp4"
            video.write_bytes(b"video")
            if picked:
                self.pick([video], name=video.name)
            job = Job(id=video.stem, source=str(video), spec=LayoutSpec(), status="done",
                      source_path=str(video), folder=str(self.root / "shorts" / video.stem))
            store = JobStore.__new__(JobStore)
            store._lock, store._jobs = threading.RLock(), {job.id: job}
            store.delete(job)
            self.assertEqual(video.exists(), picked)

    def test_a_video_exported_again_starts_over(self):
        source = self.pick([self.video])["source"]
        asked = []

        def model(prompt):
            asked.append(prompt)
            return json.dumps({"highlights": [{
                "title": "A moment", "start_time": 2.0, "end_time": 32.0, "score": 80,
                "hook_sentence": "line 0", "virality_reason": "good"}]})

        def rank():
            asked.clear()
            # Long enough to be ranked in chunks, which are what is saved.
            talk = {"duration": 3600.0, "segments": [
                {"start": i * 5.0, "end": i * 5.0 + 4, "text": f"line {i}"} for i in range(720)]}
            highlights.get_highlights(talk, num_clips=1, llm_fn=model,
                                      checkpoint_path=user_config.side_file(source, ".highlights.json"))
            return len(asked)

        srt_import.attach(source, SUBS)
        first = rank()
        again = rank()
        self.assertLess(again, first)       # the same file: what was ranked is kept
        self.assertIsNotNone(transcriber._find_cached_transcript(source))

        before = self.video.stat()
        self.video.write_bytes(b"VIDEO")    # as long as it was, under the same name
        os.utime(self.video, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        self.assertIsNone(transcriber._find_cached_transcript(source))
        self.assertFalse(transcriber._partial_path(source).exists())
        self.assertEqual(rank(), first)
        # Still a picked video: nothing goes beside it, and it is never deleted.
        self.assertTrue(user_config.is_picked(source))
        self.assertEqual({p.name for p in self.video.parent.iterdir()}, {"talk.mp4", "talk.srt"})

    def test_a_video_that_is_gone_keeps_its_transcript(self):
        source = self.pick([self.video])["source"]
        srt_import.attach(source, SUBS)
        self.video.unlink()
        self.assertTrue(user_config.side_file(source, ".srt").exists())

    def test_two_videos_of_one_name_keep_their_own_transcripts(self):
        other = self.root / "other" / "talk.mp4"
        other.parent.mkdir()
        other.write_bytes(b"video")
        self.pick([self.video])
        self.pick([other])
        self.assertNotEqual(user_config.side_file(self.video, ".srt"),
                            user_config.side_file(other, ".srt"))

    def test_only_a_video_someone_chose_can_be_given_subtitles(self):
        with self.assertRaises(HTTPException):
            server._uploaded_video(str(self.video))
        self.pick([self.video])
        self.assertEqual(server._uploaded_video(str(self.video)), self.video.resolve())


if __name__ == "__main__":
    unittest.main()
