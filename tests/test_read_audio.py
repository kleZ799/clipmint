import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from shorts_generator import proc, words
from shorts_generator.local import transcriber


class NoPyAVTests(unittest.TestCase):
    def test_whisper_loads_without_pyav(self):
        # In its own process: another test may have imported faster-whisper.
        code = ("import sys\n"
                "from shorts_generator.local.transcriber import whisper_model_class\n"
                "whisper_model_class()\n"
                "assert not hasattr(sys.modules['av'], 'open'), 'the real PyAV was loaded'\n")
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            self.skipTest("faster-whisper is not installed")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        r = subprocess.run([sys.executable, "-c", code], cwd=root,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_stop_is_not_a_broken_gpu(self):
        with mock.patch.object(transcriber, "read_audio", side_effect=proc.Cancelled("stopped")), \
                mock.patch("shorts_generator.accel.mark_cuda_failed") as marked:
            with self.assertRaises(proc.Cancelled):
                words.transcribe_words("clip.mp4")
        marked.assert_not_called()

    def test_an_unreadable_clip_has_no_words(self):
        with mock.patch.object(transcriber, "read_audio", side_effect=RuntimeError("no audio")):
            self.assertEqual(words.transcribe_words("clip.mp4"), [])


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class ReadAudioTests(unittest.TestCase):
    def test_gives_whisper_16k_mono(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tone.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=48000:duration=2",
                            "-ac", "2", path], check=True)
            audio = transcriber.read_audio(path)
        self.assertEqual(str(audio.dtype), "float32")
        self.assertEqual(audio.ndim, 1)
        self.assertAlmostEqual(len(audio) / 16000, 2.0, places=2)
        self.assertGreater(float(abs(audio).max()), 0.05)

    def test_a_file_it_cannot_open_raises(self):
        with self.assertRaises(RuntimeError):
            transcriber.read_audio("no such file.mp4")


if __name__ == "__main__":
    unittest.main()
