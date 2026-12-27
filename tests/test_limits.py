import os
import subprocess
import tempfile
import unittest
from unittest import mock

from shorts_generator import limits, proc, words


def having(power="balanced", memory="auto", cores=16, total=32.0):
    """A computer and its settings."""
    chosen = {"POWER": power, "MEMORY_LIMIT": memory}
    patches = [
        mock.patch("shorts_generator.user_config.get",
                   side_effect=lambda k, d="": chosen.get(k, d)),
        mock.patch.object(limits, "_cores", return_value=cores),
        mock.patch.object(limits, "total_memory_gb", return_value=total)]

    class Both:
        def __enter__(self):
            [p.start() for p in patches]

        def __exit__(self, *a):
            [p.stop() for p in patches]
    return Both()


class ThreadTests(unittest.TestCase):
    def test_default_leaves_half_the_processor(self):
        with having(cores=8):
            self.assertEqual(limits.ffmpeg_threads(True), 4)
        with having(cores=24):
            self.assertEqual(limits.ffmpeg_threads(True), 8)
            self.assertEqual(limits.ffmpeg_threads(False), 4)

    def test_full_speed_is_uncapped(self):
        cmd = ["ffmpeg", "-i", "a", "-c:v", "libx264", "b"]
        with having("full"):
            self.assertEqual(limits.cap_ffmpeg(cmd), cmd)
            self.assertEqual(limits.whisper_threads(), 0)

    def test_the_memory_limit_holds_even_at_full_speed(self):
        with having("full", "2"):
            self.assertEqual(limits.ffmpeg_threads(True), 2)

    def test_never_less_than_one(self):
        with having("light", "2", cores=1):
            self.assertEqual(limits.ffmpeg_threads(True), 1)
            self.assertEqual(limits.whisper_threads(), 1)

    def test_every_input_and_the_encoder_are_capped(self):
        with having(cores=8):
            got = limits.cap_ffmpeg(["ffmpeg", "-y", "-i", "a", "-loop", "1", "-i", "b",
                                     "-c:v", "libx264", "-crf", "20", "o.mp4"])
        self.assertEqual(got, [
            "ffmpeg", "-filter_threads", "4", "-filter_complex_threads", "4", "-y",
            "-threads", "4", "-i", "a", "-loop", "1", "-threads", "4", "-i", "b",
            "-c:v", "libx264", "-threads", "4", "-crf", "20", "o.mp4"])

    def test_other_programs_are_left_alone(self):
        with having():
            for cmd in (["ffprobe", "-i", "a"], ["ffmpeg", "-encoders"], "ffmpeg -i a"):
                self.assertEqual(limits.cap_ffmpeg(cmd), cmd)


class MemoryTests(unittest.TestCase):
    def test_automatic_follows_the_computer(self):
        for total, want in ((3.9, 2), (7.8, 4), (15.6, None), (0.0, None)):
            with having(total=total):
                self.assertEqual(limits.memory_gb(), want)

    def test_a_nonsense_setting_is_the_default(self):
        with having("turbo", "lots"):
            self.assertEqual((limits.power(), limits.memory_choice()), ("balanced", "auto"))

    def test_a_small_limit_keeps_the_large_caption_model_out(self):
        with having(memory="2"):
            self.assertNotEqual(words.caption_model("es", "cuda"), "large-v3-turbo")
            self.assertEqual(words.caption_model("fr", "cpu"), "small")
            self.assertNotEqual(words.caption_model("hi", "cuda"), words.HINGLISH_MODEL)
            self.assertEqual(limits.whisper_compute("cuda"), "int8_float16")
        with having():
            self.assertEqual(words.caption_model("es", "cuda"), "large-v3-turbo")
            # On a CPU, only where the bigger model earns its time.
            self.assertEqual(words.caption_model("fr", "cpu"), "large-v3-turbo")
            for lang in ("en", "es", "pt", None):
                self.assertEqual(words.caption_model(lang, "cpu"), "small")
            self.assertEqual(limits.whisper_compute("cuda"), "float16")


class RunTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows priorities")
    def test_priority_is_lowered_for_the_run_and_put_back(self):
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = (ctypes.c_void_p,)

        def now():
            return k.GetPriorityClass(k.GetCurrentProcess())
        with having():
            with self.assertRaises(ValueError):
                with limits.during_run():
                    self.assertEqual(now(), 0x4000)
                    raise ValueError
        self.assertEqual(now(), 0x20)

    def test_ffmpeg_still_encodes_under_every_setting(self):
        import shutil
        if not shutil.which("ffmpeg"):
            self.skipTest("needs ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            for power in limits.POWERS:
                out = os.path.join(d, power + ".mp4")
                with having(power, "2"):
                    r = proc.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                  "testsrc2=size=320x240:rate=10", "-f", "lavfi", "-i",
                                  "sine", "-t", "0.5", "-filter_complex", "[0:v]hflip[v]",
                                  "-map", "[v]", "-map", "1:a", "-c:v", "libx264", out],
                                 stderr=subprocess.PIPE)
                self.assertEqual((r.returncode, r.stderr), (0, b""))
                self.assertGreater(os.path.getsize(out), 0)


if __name__ == "__main__":
    unittest.main()
