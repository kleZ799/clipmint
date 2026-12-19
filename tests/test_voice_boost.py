import unittest

from shorts_generator import sound
from shorts_generator.layout_spec import LayoutSpec, parse_layout_prompt


class VoiceBoostTests(unittest.TestCase):
    def test_normalises_what_people_type(self):
        self.assertEqual(sound.normalise_voice_boost("A little"), "some")
        self.assertEqual(sound.normalise_voice_boost("a lot"), "lots")
        self.assertEqual(sound.normalise_voice_boost("whatever"), "off")
        self.assertEqual(sound.normalise_voice_boost(None), "off")

    def test_words_become_merged_spans(self):
        words = [{"start": 1.0, "end": 1.4}, {"start": 1.5, "end": 2.0},
                 {"start": 5.0, "end": 5.5}]
        spans = sound.speech_spans(words)
        self.assertEqual(len(spans), 2)
        self.assertAlmostEqual(spans[0][0], 0.88)
        self.assertAlmostEqual(spans[0][1], 2.12)

    def test_off_adds_nothing(self):
        self.assertEqual(sound.voice_filter("off", [(1, 2)]), "")

    def test_filter_rides_the_speech(self):
        chain = sound.voice_filter("lots", [(1.0, 2.0)])
        self.assertIn("pan=stereo", chain)
        self.assertIn("eval=frame", chain)
        self.assertTrue(chain.endswith("alimiter=limit=0.95"))

    def test_mix_lifts_the_voice_with_nothing_else_to_add(self):
        chains, inputs = [], []
        out, idx = sound.mix(chains, inputs, 1, "0:a", 5.0, None, 0.3, [],
                             "some", [(1.0, 2.0)])
        self.assertEqual(out, "snd_lift")
        self.assertEqual(idx, 1)
        self.assertEqual(inputs, [])

    def test_mix_without_a_boost_is_unchanged(self):
        out, _ = sound.mix([], [], 1, "0:a", 5.0, None, 0.3, [])
        self.assertIsNone(out)

    def test_prompt_words(self):
        for prompt, want in (("make my voice louder", "some"),
                             ("way louder voices please", "lots"),
                             ("hear me over the game", "some"),
                             ("5 funny clips", "off")):
            with self.subTest(prompt=prompt):
                self.assertEqual(parse_layout_prompt(prompt, use_llm=False).voice_boost, want)

    def test_captions_only_turns_it_off(self):
        spec = LayoutSpec(captions_only=True, voice_boost="lots").validate()
        self.assertEqual(spec.voice_boost, "off")


if __name__ == "__main__":
    unittest.main()
