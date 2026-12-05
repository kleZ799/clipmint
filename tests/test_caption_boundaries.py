import unittest

from shorts_generator.captions import chunk_words


class CaptionBoundaryTests(unittest.TestCase):
    def test_phrase_boundary_before_next_word(self):
        for mark in ("؟", "،", "؛", "۔", "?", "…", ""):
            with self.subTest(mark=mark):
                words = [
                    {"word": "نعم" + mark, "start": 0.0, "end": 0.2},
                    {"word": "الآن", "start": 0.2, "end": 0.4},
                ]
                self.assertEqual(len(chunk_words(words, 5, 40)), 2 if mark else 1)
