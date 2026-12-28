"""The cold open plays a later moment first without holding the clip in memory."""
import unittest
from unittest import mock

from shorts_generator import hook_open


class ColdOpenTests(unittest.TestCase):
    def test_the_clip_is_opened_twice_and_never_split(self):
        for sound in (True, False):
            with self.subTest(sound=sound), \
                    mock.patch.object(hook_open, "_duration", return_value=30.0), \
                    mock.patch.object(hook_open, "_has_audio", return_value=sound), \
                    mock.patch.object(hook_open.os, "replace"), \
                    mock.patch.object(hook_open.accel, "run_encode") as encode:
                added = hook_open.apply("clip.mp4", {"start_time": 100.0, "hook_peak": 120.0})
                cmd = encode.call_args.args[0]([])
            self.assertAlmostEqual(added, hook_open.REPLAY_SECONDS)
            first = cmd.index("-i")
            self.assertEqual(cmd[first - 4:first + 4],
                             ["-ss", "19.200", "-t", "2.500", "-i", "clip.mp4", "-i", "clip.mp4"])
            self.assertNotIn("split", cmd[cmd.index("-filter_complex") + 1])


if __name__ == "__main__":
    unittest.main()
