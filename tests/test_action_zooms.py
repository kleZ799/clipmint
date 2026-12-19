import os
import shutil
import subprocess
import tempfile
import unittest

from shorts_generator import autoedit
from shorts_generator.layout_spec import LayoutSpec, parse_layout_prompt


def _ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


class ActionZoomSettingTests(unittest.TestCase):
    def test_prompt_words(self):
        for prompt, want in (("follow the action", True), ("zoom in on the fights", True),
                             ("no action zooms", False), ("5 funny clips", False)):
            with self.subTest(prompt=prompt):
                self.assertEqual(parse_layout_prompt(prompt, use_llm=False).action_zooms, want)

    def test_only_on_gameplay_alone(self):
        on = LayoutSpec(action_zooms=True, layout="center").validate()
        cam = LayoutSpec(action_zooms=True, layout="stacked").validate()
        self.assertTrue(autoedit.options_from_spec(on).action_zooms)
        self.assertFalse(autoedit.options_from_spec(cam).action_zooms)

    def test_captions_only_turns_it_off(self):
        self.assertFalse(LayoutSpec(captions_only=True, action_zooms=True).validate().action_zooms)


@unittest.skipUnless(_ffmpeg(), "needs ffmpeg")
class FindActionTests(unittest.TestCase):
    """A box moving in one corner is action; a whole-frame flash is not."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.path = os.path.join(cls.dir, "act.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x406040:s=360x640:d=10:r=30",
            "-f", "lavfi", "-i", "color=c=white:s=40x40:d=10:r=30",
            "-filter_complex",
            "[0:v]drawgrid=w=45:h=80:t=1:c=0x204020,format=yuv420p[bg];"
            "[bg][1:v]overlay=x='265+50*sin(8*t)':y='160+40*cos(6*t)':"
            "enable='between(t,3,4.5)'[o];"
            "[o]hue=b='if(between(t,7,8),3*sin(20*t),0)'[v]",
            "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", cls.path,
        ], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_finds_the_box_and_not_the_flash(self):
        from shorts_generator import action
        zooms = action.find(self.path)
        self.assertEqual(len(zooms), 1)
        z = zooms[0]
        self.assertLess(z["start"], 3.5)
        self.assertGreater(z["end"], 3.5)
        self.assertGreater(z["x"], 0.5)     # the box is on the right
        self.assertLess(z["y"], 0.5)        # and near the top


if __name__ == "__main__":
    unittest.main()
