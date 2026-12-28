"""Showing the library never swaps a run in memory for its copy on disk."""
import asyncio
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from shorts_generator.layout_spec import LayoutSpec
from webapp import jobs, server


class LibraryKeepsRunsTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="clipmint-test-"))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root = self.base / "shorts"
        self.root.mkdir()
        for patch in (mock.patch.object(jobs.user_config, "shorts_dir", return_value=self.root),
                      mock.patch.object(jobs.JobStore, "_run_forever", lambda store: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.store = jobs.JobStore()
        patch = mock.patch.object(server, "STORE", self.store)
        patch.start()
        self.addCleanup(patch.stop)

    def run_named(self, title="My stream", status="running"):
        job = self.store.create("C:/video.mp4", LayoutSpec())
        job.video_meta = {"title": title}
        self.store._name_folder(job)
        job.status = status
        self.store._persist(job)
        return job

    def add_clip(self, job, name="a.mp4", age=3600):
        path = Path(job.out_dir) / name
        path.write_bytes(b"x")
        os.utime(path, (time.time() - age,) * 2)
        job.clips.append({"file": name, "title": "Nice title", "score": 90,
                          "url": f"/api/jobs/{job.id}/clips/{name}"})
        return path

    def library(self):
        return asyncio.run(server.library())["runs"]

    def test_a_run_still_going_is_left_alone(self):
        job = self.run_named()
        self.library()
        self.assertIs(self.store.get(job.id), job)
        self.assertEqual(job.status, "running")

    def test_a_finished_run_keeps_its_titles_before_the_manifest_is_written(self):
        job = self.run_named()
        self.add_clip(job, age=0)
        job.status = "done"
        self.assertEqual(self.library()[0]["clips"][0]["title"], "Nice title")

    def test_a_missing_file_is_hidden_and_comes_back_whole(self):
        job = self.run_named(status="done")
        path = self.add_clip(job)
        self.add_clip(job, "b.mp4")
        away = path.rename(self.base / "a.mp4")
        self.assertEqual([c["file"] for c in self.library()[0]["clips"]], ["b.mp4"])
        away.rename(path)
        self.assertEqual([c["title"] for c in self.library()[0]["clips"]], ["Nice title"] * 2)

    def test_a_clip_renamed_by_hand_shows_under_its_new_name(self):
        job = self.run_named(status="done")
        self.add_clip(job).rename(Path(job.out_dir) / "best one.mp4")
        self.assertEqual([c["file"] for c in self.library()[0]["clips"]], ["best one.mp4"])

    def test_an_edit_being_put_in_place_is_not_taken_for_a_new_clip(self):
        job = self.run_named(status="done")
        self.add_clip(job)
        (Path(job.out_dir) / "edit_01_1.mp4").write_bytes(b"x")
        self.assertEqual(len(self.library()[0]["clips"]), 1)

    def test_a_deleted_folder_is_gone_but_a_missing_drive_is_not(self):
        job = self.run_named(status="done")
        self.add_clip(job)
        away = self.root.rename(self.base / "unplugged")
        self.assertEqual(len(self.library()), 1)
        away.rename(self.root)
        shutil.rmtree(job.out_dir)
        self.assertEqual(self.library(), [])

    def test_a_folder_renamed_by_hand_is_followed(self):
        job = self.run_named(status="done")
        self.add_clip(job)
        self.store._persist(job)
        moved = Path(job.out_dir).rename(self.root / "renamed")
        self.assertEqual(self.library()[0]["shorts_dir"], str(moved))

    def test_earlier_runs_still_come_back_at_launch(self):
        job = self.run_named(status="done")
        self.add_clip(job)
        self.store._persist(job)
        again = jobs.JobStore()
        self.assertEqual(again.get(job.id).clips[0]["title"], "Nice title")


if __name__ == "__main__":
    unittest.main()
