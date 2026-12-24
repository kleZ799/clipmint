"""A tester's football clip, 2026-12-24: split in two when it had no webcam,
the picture stretched, and the caption across the split."""
import unittest
from unittest import mock

from shorts_generator import framing
from shorts_generator.local import gaming_layout


class PanelShapeTest(unittest.TestCase):
    def test_the_gameplay_window_is_never_stretched(self):
        for src in ((1920, 1080), (1080, 1920), (810, 1080), (1080, 1080), (2560, 1080)):
            for out in ((1080, 1920), (1080, 1080), (1080, 1350), (1920, 1080)):
                w, h = framing.gameplay_window(*src, *out, .42)
                panel = out[0] / (out[1] - int(out[1] * .42) // 2 * 2)
                self.assertLessEqual((w <= src[0], h <= src[1]), (True, True))
                self.assertAlmostEqual(w / h, panel, delta=panel * .02, msg=f"{src} {out}")

    def test_an_ordinary_stream_still_uses_the_full_height(self):
        self.assertEqual(framing.gameplay_window(1920, 1080, 1080, 1920, .42), (1046, 1080))


class SplitTest(unittest.TestCase):
    def test_only_a_wide_source_into_a_tall_clip(self):
        self.assertTrue(framing.can_split(1920, 1080, 1080, 1920))
        self.assertTrue(framing.can_split(1440, 1080, 1080, 1080))
        self.assertFalse(framing.can_split(1920, 1080, 1920, 1080))
        self.assertFalse(framing.can_split(1080, 1920, 1080, 1920))

    def _render(self, src, out, **kw):
        with mock.patch.object(gaming_layout, "_probe_dimensions", return_value=src), \
             mock.patch.object(gaming_layout, "locate_webcam", return_value=None) as find, \
             mock.patch.object(gaming_layout.accel, "run_encode") as encode, \
             mock.patch("shorts_generator.local.clipper.crop_clip_local",
                        return_value={"panel": framing.PICTURE}) as whole:
            info = gaming_layout.render_stacked_clip("in.mp4", 0, 5, "out.mp4",
                                                     out_w=out[0], out_h=out[1], **kw)
        return info, find.called, encode.called, whole.called

    def test_a_wide_clip_is_kept_whole(self):
        info, looked, split, whole = self._render((810, 1080), (1920, 1080))
        self.assertEqual((looked, split, whole), (False, False, True))

    def test_a_webcam_marked_by_hand_still_splits(self):
        info, _, split, whole = self._render((1920, 1080), (1920, 1080),
                                             cam_mark={"x": 0, "y": .6, "w": .3, "h": .4})
        self.assertEqual((split, whole), (True, False))


if __name__ == "__main__":
    unittest.main()
