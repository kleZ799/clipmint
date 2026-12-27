"""Deleting a clip: gone from the disk and the list, or neither."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException

from webapp import server


class DeleteClipTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="clipmint-test-"))
        self.file = self.dir / "a.mp4"
        self.file.write_bytes(b"x")
        self.store = mock.Mock()
        job = SimpleNamespace(out_dir=str(self.dir), clips=[])
        for patch in (mock.patch.object(server, "STORE", self.store),
                      mock.patch.object(server, "_job_or_404", return_value=job),
                      mock.patch.object(server.asyncio, "sleep", mock.AsyncMock())):
            patch.start()
            self.addCleanup(patch.stop)

    def delete(self):
        return asyncio.run(server.delete_clip("j", "a.mp4"))

    def test_the_file_and_the_record_both_go(self):
        self.delete()
        self.assertFalse(self.file.exists())
        self.store.remove_clip.assert_called_once()

    def test_a_file_already_gone_still_leaves_the_list(self):
        self.file.unlink()
        self.delete()
        self.store.remove_clip.assert_called_once()

    def test_a_file_let_go_of_a_moment_later_is_deleted(self):
        real, tries = Path.unlink, []

        def unlink(path, missing_ok=False):
            tries.append(path)
            if len(tries) < 3:
                raise PermissionError("in use")
            real(path, missing_ok=missing_ok)

        with mock.patch.object(Path, "unlink", unlink):
            self.delete()
        self.assertFalse(self.file.exists())

    def test_a_locked_file_keeps_its_place_in_the_list(self):
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("in use")):
            with self.assertRaises(HTTPException) as got:
                self.delete()
        self.assertEqual(got.exception.status_code, 409)
        self.store.remove_clip.assert_not_called()


if __name__ == "__main__":
    unittest.main()
