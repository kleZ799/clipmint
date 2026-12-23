"""Tester reports, 2026-12-15 to 21: titles that were only the captions, "two
captions", a black box behind the text, framing slightly off."""
import types
import unittest

from shorts_generator import autoedit, captions, seo
from shorts_generator.layout_spec import LayoutSpec, _parse_keywords
from shorts_generator.local import clipper

SAID = "I cannot believe he just did that"
WORDS = [{"start": i * .3, "end": i * .3 + .3, "word": w} for i, w in enumerate(SAID.split())]


class BackupTitleTest(unittest.TestCase):
    def test_uses_the_ranked_title_not_the_opening_line(self):
        got = seo.generate_seo([{"title": "The jump nobody expected", "hook_sentence": SAID}])[0]
        self.assertEqual(got["title"], "The jump nobody expected")
        self.assertEqual(got["hook_text"], "The jump nobody expected")
        self.assertFalse(got["generated"])

    def test_opening_line_is_the_last_resort(self):
        for title in ("Untitled Highlight", "", SAID.upper() + "!"):
            got = seo.generate_seo([{"title": title, "hook_sentence": SAID}])[0]
            self.assertEqual(got["title"], SAID)
            self.assertEqual(got["hook_text"], "")

    def test_a_model_hook_that_copies_the_speech_is_replaced(self):
        h = {"title": "The jump nobody expected", "hook_sentence": SAID}
        self.assertEqual(seo._coerce_entry({"title": "X", "hook_text": SAID}, h, None)["hook_text"],
                         "The jump nobody expected")
        self.assertEqual(seo._coerce_entry({"title": "X", "hook_text": "Watch his hands"}, h,
                                           None)["hook_text"], "Watch his hands")


class HookLineTest(unittest.TestCase):
    def test_spots_the_same_words(self):
        self.assertTrue(captions.repeats_opening("I can't believe he just did that!", WORDS))
        self.assertFalse(captions.repeats_opening("He had one second left", WORDS))
        self.assertFalse(captions.repeats_opening("Believe", WORDS))
        self.assertFalse(captions.repeats_opening(SAID, []))

    def test_the_same_words_much_later_are_fine(self):
        late = [dict(w, start=w["start"] + 20, end=w["end"] + 20) for w in WORDS]
        self.assertFalse(captions.repeats_opening(SAID, late))


class BoxTest(unittest.TestCase):
    def _styles(self, style, box):
        ass = captions.build_ass(WORDS, style, 1080, 1920, .7, hook="Look at this",
                                 hook_windows=[(0, 2)], box=box)
        rows = [r.split(",") for r in ass.splitlines() if r.startswith("Style: ")]
        return {r[0][7:]: r[15] for r in rows}

    def test_box_off_leaves_no_box_on_any_style(self):
        for style in captions.PRESETS:
            got = self._styles(style, False)
            self.assertEqual((got["Cap"], got["Hook"]), ("1", "1"), style)

    def test_default_look_is_unchanged(self):
        self.assertEqual(self._styles("clean", True)["Cap"], "3")
        self.assertEqual(self._styles("bold", True), {"Cap": "1", "Hook": "3", "Txt": "1"})

    def test_said_in_the_prompt(self):
        for p in ("5 clips, no black box", "remove the black bar behind the subtitles",
                  "no caption box", "without the background behind the text"):
            spec = LayoutSpec(); _parse_keywords(p, spec); spec.validate()
            self.assertFalse(spec.caption_box, p)
            self.assertNotEqual(spec.captions, captions.OFF, p)
        for p in ("no black bars", "a clip about the black box in the plane"):
            spec = LayoutSpec(); _parse_keywords(p, spec)
            self.assertTrue(spec.caption_box, p)

    def test_reaches_the_render_and_survives_saving(self):
        spec = LayoutSpec.from_dict(LayoutSpec(caption_box=False).validate().to_dict())
        self.assertFalse(autoedit.options_from_spec(spec).caption_box)
        self.assertTrue(autoedit.options_from_spec(types.SimpleNamespace()).caption_box)


class FramingTest(unittest.TestCase):
    W, H, FPS = 1920, 1080, 30

    def _run(self, where, seconds=20):
        rate = clipper.DETECT_PER_SECOND
        cw, ch = clipper._crop_size(self.W, self.H, 9 / 16)
        t = [i / rate for i in range(seconds * rate)]
        plan = clipper.plan_path(t, [(where(x), 400, 200) for x in t], self.FPS,
                                 seconds * self.FPS, self.W, self.H, cw, ch)
        return plan, cw

    def test_a_face_that_settles_to_one_side_ends_up_centred(self):
        cw = clipper._crop_size(self.W, self.H, 9 / 16)[0]
        for lean in (-0.9, -0.5, 0.5, 0.9):
            at = 960 + lean * clipper.DEAD_ZONE * cw
            plan, _ = self._run(lambda t: 960 if t < 1 else at)
            self.assertLess(abs(plan[-1][0] + cw / 2 - at), 0.03 * cw)

    def test_a_still_face_and_small_sway_do_not_move_the_window(self):
        for where in (lambda t: 960, lambda t: 960 + (30 if int(t) % 2 else -30)):
            plan, _ = self._run(where)
            self.assertEqual(len(set(plan)), 1)

    def test_a_cut_is_still_a_cut(self):
        plan, _ = self._run(lambda t: 500 if t < 10 else 1400)
        jumps = [abs(a[0] - b[0]) for a, b in zip(plan, plan[1:])]
        self.assertGreater(max(jumps), 800)
        self.assertEqual(sum(j > 0 for j in jumps), 1)


if __name__ == "__main__":
    unittest.main()
