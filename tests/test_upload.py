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


HEAD = (b'--edge\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n'
        b"Content-Type: video/mp4\r\n\r\n")
TAIL = b"\r\n--edge--\r\n"


class FakeRequest:
    """A form with one file in it, arriving in the chunks given."""

    def __init__(self, chunks, length=None, fail=None, kind="multipart/form-data; boundary=edge",
                 tail=TAIL):
        self.chunks, self.fail = [HEAD, *chunks, tail], fail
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

    def test_only_the_file_is_written_however_the_form_is_cut(self):
        video = b"\r\n--edg\r\n--\r\n" + bytes(range(256)) + b"\r\n--edge"[:-1] + b"\r\n"
        body = HEAD + video + TAIL
        for size in (1, 7, 64, len(body)):
            request = FakeRequest([])
            request.chunks = [body[i:i + size] for i in range(0, len(body), size)]
            saved = asyncio.run(server.upload(request, "talk.mp4"))
            self.assertEqual(Path(saved["source"]).read_bytes(), video)

    def test_half_a_form_or_none_leaves_nothing(self):
        for broken in ({"tail": b""}, {"kind": "video/mp4"}, {"kind": "multipart/form-data"},
                       {"kind": "multipart/form-data; boundary=other"}):
            with self.subTest(broken), self.assertRaises(HTTPException) as no:
                self.send(**broken)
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
