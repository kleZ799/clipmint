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
    """What _listen makes of `said`, and the calls the model got.

    A word written "~so" is one Whisper gave no space in front of.
    """
    calls = []

    class Model:
        def __init__(self, name, revision=None, **_):
            calls.append((name, revision))
            if name in broken:
                raise OSError("offline")

        def transcribe(self, _audio, language=None, **_):
            calls.append(language)
            ws = [types.SimpleNamespace(word=w[1:] if w[0] == "~" else " " + w, start=i, end=i + 1, probability=1.0)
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
                                  words.REVISIONS[words.HINGLISH_MODEL]), "en"])

    def test_without_it_an_ordinary_model_is_told_hindi_not_english(self):
        text, calls = heard("भाई nan", broken=(words.HINGLISH_MODEL,))
        self.assertEqual(text, "भाई nan")
        self.assertEqual(calls[-1], "hi")
        self.assertIsNone(calls[-2][1])

    def test_the_whole_video_is_heard_by_a_model_that_can(self):
        from shorts_generator.local import transcriber
        with mock.patch.object(transcriber, "LOCAL_WHISPER_MODEL", "small"), \
             mock.patch.object(limits, "big_caption_model_fits", return_value=True), \
             mock.patch("faster_whisper.utils.download_model") as fetch:
            self.assertEqual(transcriber.source_model("hi"), words.HINGLISH_MODEL)
            self.assertEqual(transcriber.source_model("te"), words.BIG_MODEL)
            for lang in ("en", "fr", None):
                self.assertEqual(transcriber.source_model(lang), transcriber.LOCAL_WHISPER_MODEL)
            with mock.patch.object(transcriber, "LOCAL_WHISPER_MODEL", "medium"):
                self.assertEqual(transcriber.source_model("hi"), "medium")
            fetch.side_effect = OSError("offline")
            self.assertEqual(transcriber.source_model("hi"), transcriber.LOCAL_WHISPER_MODEL)

    def test_half_a_minute_in_one_piece_becomes_lines(self):
        from shorts_generator.local import transcriber
        said = [(" Haan", 0, 1), (" bhai.", 1, 2), (" Nan", 2, 3), (" ab", 3, 4),
                (" chalo", 5, 6), (" jaldi", 6, 7)]
        seg = types.SimpleNamespace(
            text="", start=0, end=28,
            words=[types.SimpleNamespace(word=w, start=a, end=b) for w, a, b in said])
        self.assertEqual(
            [(x["start"], x["end"], x["text"])
             for x in transcriber._lines(seg, words.HINGLISH_MODEL)],
            [(0, 2, "Haan bhai."), (2, 4, "ab"), (5, 7, "chalo jaldi")])
        whole = types.SimpleNamespace(text=" Bonjour ", start=0, end=28, words=None)
        self.assertEqual(transcriber._lines(whole, "small"),
                         [{"start": 0.0, "end": 28.0, "text": "Bonjour"}])

    def test_an_elision_is_one_word(self):
        text, _ = heard("que l ~'utilisation jaise ~-jaise 'quoted'",
                        broken=(words.HINGLISH_MODEL,))
        self.assertEqual(text, "que l'utilisation jaise-jaise 'quoted'")

    def test_only_the_hinglish_model_is_asked_differently(self):
        self.assertEqual(words.model_options("small"), {})
        asked = words.model_options(words.HINGLISH_MODEL)
        self.assertEqual((asked["language"], asked["temperature"]), ("en", [0.0, 0.4]))
        self.assertIn(14067, asked["suppress_tokens"])

    def test_spelling(self):
        for given, want in (("Achchha,", "Accha,"), ("kahaani", "kahani"), ("yaar", "yaar"), ("Aapko", "Aapko"),
                            ("Baaba", "Baba"), ("nahin.", "nahi."), ("Vaale", "Wale"),
                            ("performance", "performance"), ("unlock", "unlock"),
                            ("naan", "naan"), ("vrddhi", "vriddhi"),
                            ("krpya", "kripya"), ("Mrs", "Mrs"), ("street", "street"),
                            ("hundred", "hundred"), ("control", "control"), ("world", "world"), ("nan", ""), ("Bhagvadavadavadavadavadav", ""), ("hahaha", "hahaha"), ("...", "...")):
            self.assertEqual(casual(given), want)
        self.assertEqual(casual("lie", "aapke"), "liye")
        self.assertEqual(casual("lie", "a"), "lie")


if __name__ == "__main__":
    unittest.main()
