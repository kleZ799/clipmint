"""Hindi clips are heard by the Hinglish model, and by a lesser one without it."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shorts_generator import limits, words  # noqa: E402
from shorts_generator.hinglish import casual  # noqa: E402


def heard(said, broken=()):
    """What _listen makes of `said`, and the calls the model got."""
    calls = []

    class Model:
        def __init__(self, name, revision=None, **_):
            calls.append((name, revision))
            if name in broken:
                raise OSError("offline")

        def transcribe(self, _audio, language=None, **_):
            calls.append(language)
            ws = [types.SimpleNamespace(word=" " + w, start=i, end=i + 1, probability=1.0)
                  for i, w in enumerate(said.split())]
            return [types.SimpleNamespace(words=ws)], None

    words.release()
    try:
        with mock.patch("shorts_generator.local.transcriber.whisper_model_class",
                        return_value=Model), \
             mock.patch("shorts_generator.local.transcriber._register_cuda_dlls"), \
             mock.patch.object(limits, "big_caption_model_fits", return_value=True), \
             mock.patch("shorts_generator.user_config.get", side_effect=lambda k, d="": d):
            got = words._listen([], "hi", "cpu")
    finally:
        words.release()
    return " ".join(w["word"] for w in got), calls


class HinglishModelTests(unittest.TestCase):
    def test_hindi_is_heard_by_the_pinned_hinglish_model(self):
        text, calls = heard("Finally unlock ho gaya nan nan")
        self.assertEqual(text, "Finally unlock ho gaya")
        self.assertEqual(calls, [(words.HINGLISH_MODEL,
                                  words._REVISIONS[words.HINGLISH_MODEL]), "en"])

    def test_without_it_an_ordinary_model_is_told_hindi_not_english(self):
        text, calls = heard("भाई nan", broken=(words.HINGLISH_MODEL,))
        self.assertEqual(text, "भाई nan")
        self.assertEqual(calls[-1], "hi")
        self.assertIsNone(calls[-2][1])

    def test_spelling(self):
        for given, want in (("Achchha,", "Accha,"), ("kahaani", "kahani"), ("yaar", "yaar"), ("Aapko", "Aapko"),
                            ("Baaba", "Baba"), ("nahin.", "nahi."), ("Vaale", "Wale"),
                            ("performance", "performance"), ("unlock", "unlock"),
                            ("naan", "naan"), ("nan", ""), ("...", "...")):
            self.assertEqual(casual(given), want)
        self.assertEqual(casual("lie", "aapke"), "liye")
        self.assertEqual(casual("lie", "a"), "lie")


if __name__ == "__main__":
    unittest.main()
