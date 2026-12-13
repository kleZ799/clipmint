import unittest

from shorts_generator import captions as caption_styles
from shorts_generator.layout_spec import LayoutSpec


class CaptionsOnlyTests(unittest.TestCase):
    def test_turns_every_other_edit_off(self):
        spec = LayoutSpec(captions_only=True, cut_pauses=True, punch_ins=True,
                          emoji=True, broll=True, title_on_screen=True, hook_line=True,
                          music=True, sfx=True, reactions=True, hook_replay=True).validate()
        for name in ("cut_pauses", "punch_ins", "emoji", "broll", "title_on_screen",
                     "hook_line", "music", "sfx", "reactions", "hook_replay"):
            with self.subTest(edit=name):
                self.assertFalse(getattr(spec, name))

    def test_keeps_captions_and_cannot_switch_them_off(self):
        spec = LayoutSpec(captions_only=True, captions=caption_styles.OFF).validate()
        self.assertNotEqual(spec.captions, caption_styles.OFF)

    def test_other_runs_keep_their_edits(self):
        spec = LayoutSpec(captions_only=False, cut_pauses=True).validate()
        self.assertTrue(spec.cut_pauses)

    def test_survives_a_round_trip_through_saved_settings(self):
        spec = LayoutSpec(captions_only=True).validate()
        restored = LayoutSpec.from_dict(spec.to_dict())
        self.assertTrue(restored.captions_only)
        self.assertFalse(restored.cut_pauses)


if __name__ == "__main__":
    unittest.main()
