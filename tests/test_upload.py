"""A dropped video is written once, and a full disk says so."""
import errno
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP

from fastapi import HTTPException  # noqa: E402

import asyncio  # noqa: E402

from webapp import server  # noqa: E402


PART = (b'--cut\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n'
        b"Content-Type: video/mp4\r\n\r\n")
END = b"\r\n--cut--\r\n"


class FakeRequest:
    """An upload form whose one file arrives in the given chunks."""

    def __init__(self, chunks, length=None, fail=None, end=END,
                 kind="multipart/form-data; boundary=cut"):
        self.chunks, self.fail = [PART, *chunks, end], fail
        size = sum(map(len, self.chunks)) if length is None else length
        self.headers = {"content-length": str(size), "content-type": kind}

    async def stream(self):
        for chunk in self.chunks:
            yield chunk
        if self.fail:
            raise self.fail


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="clipmint-test-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        patch = mock.patch.object(server, "UPLOAD_DIR", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def send(self, name="talk.mp4", **kw):
        return asyncio.run(server.upload(FakeRequest(kw.pop("chunks", [b"ab", b"cd"]), **kw), name))

    def test_saves_the_bytes_and_keeps_both_of_the_same_name(self):
        first, second = self.send(), self.send(chunks=[b"xyz"])
        self.assertEqual(Path(first["source"]).read_bytes(), b"abcd")
        self.assertEqual((second["name"], second["size"]), ("talk_1.mp4", 3))

    def test_the_video_is_exact_wherever_the_network_splits_it(self):
        # Bytes that look like the form's own edge, inside the video.
        video = b"\r\n--cu\r\n--\r\n" + bytes(range(256)) * 4 + b"\r\n--cu\r\n"
        body = PART + video + END
        for size in (1, 2, 13, 100, len(body)):
            request = FakeRequest([])
            request.chunks = [body[i:i + size] for i in range(0, len(body), size)]
            with self.subTest(size=size):
                saved = asyncio.run(server.upload(request, "talk.mp4"))
                self.assertEqual(Path(saved["source"]).read_bytes(), video)

    def test_a_form_that_is_cut_short_or_wrong_leaves_nothing(self):
        for bad in ({"end": b""}, {"kind": "video/mp4"}, {"kind": "multipart/form-data"},
                    {"kind": "multipart/form-data; boundary=other"},
                    {"chunks": [b"one", b"\r\n" + PART + b"two"]}):
            with self.subTest(bad), self.assertRaises(HTTPException) as no:
                self.send(**bad)
            self.assertEqual(no.exception.status_code, 400)
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_name_cannot_leave_the_folder(self):
        for name in ("../../evil.mp4", "..\\..\\evil.mp4"):
            self.assertEqual(Path(self.send(name)["source"]).parent, self.folder.resolve())

    def test_not_a_video(self):
        with self.assertRaises(HTTPException) as no:
            self.send("notes.txt")
        self.assertEqual(no.exception.status_code, 400)

    def test_too_big_for_the_disk_is_refused_before_writing(self):
        with self.assertRaises(HTTPException) as no:
            self.send(length=10 ** 18)
        self.assertIn("enough free space", no.exception.detail)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_disk_filling_up_or_a_dropped_connection_leaves_nothing(self):
        with self.assertRaises(HTTPException) as no:
            self.send(fail=OSError(errno.ENOSPC, "No space left on device"))
        self.assertIn("enough free space", no.exception.detail)
        with self.assertRaises(RuntimeError):
            self.send(fail=RuntimeError("gone"))
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
