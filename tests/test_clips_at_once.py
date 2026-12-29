"""Clips are rendered side by side, one per video encoder, when the PC can feed them."""
import threading
import time
import types
import unittest
from unittest import mock

from shorts_generator import accel, limits, nvenc
from webapp.jobs import _JobStdout

NVENC = ("h264_nvenc", "NVIDIA GPU (NVENC)")


class EncoderTests(unittest.TestCase):
    def count(self, encoder=NVENC, **driver):
        with mock.patch.object(accel, "video_encoder", return_value=encoder), \
                mock.patch.dict(accel._encoders, clear=True), \
                mock.patch.object(nvenc, "_ask", **driver) as asked:
            return accel.encoders(), accel.encoders(), asked.call_count

    def test_the_driver_is_asked_once(self):
        self.assertEqual(self.count(return_value=2), (2, 2, 1))

    def test_a_driver_that_cannot_say_means_one(self):
        for error in (OSError("no such library"), AttributeError("no such function")):
            self.assertEqual(self.count(side_effect=error), (1, 1, 1))
        self.assertEqual(self.count(return_value=0)[0], 1)

    def test_only_nvidia_is_asked(self):
        for encoder in ((accel.CPU_ENCODER, ""), ("h264_qsv", "")):
            self.assertEqual(self.count(encoder, return_value=2), (1, 1, 0))


class ClipsAtOnceTests(unittest.TestCase):
    def at_once(self, clips=7, power="full", cores=16, total=32.0, planned=None, encoders=2):
        with mock.patch.object(limits, "power", return_value=power), \
                mock.patch.object(limits, "_cores", return_value=cores), \
                mock.patch.object(limits, "total_memory_gb", return_value=total), \
                mock.patch.object(limits, "memory_gb", return_value=planned), \
                mock.patch.object(accel, "encoders", return_value=encoders):
            return accel.clips_at_once(clips)

    def test_one_for_each_encoder(self):
        self.assertEqual(self.at_once(), 2)
        self.assertEqual(self.at_once(encoders=1), 1)
        self.assertEqual(self.at_once(clips=1), 1)

    def test_only_on_full_speed_with_the_processor_and_memory_for_it(self):
        for less in ({"power": "balanced"}, {"power": "light"}, {"cores": 8}, {"total": 15.8},
                     {"planned": 4}, {"total": 0.0}):
            with self.subTest(less):
                self.assertEqual(self.at_once(**less), 1)

    def test_results_keep_their_order_and_no_more_run_than_should(self):
        running, most, lock = [0], [0], threading.Lock()

        def render(i, clip):
            with lock:
                running[0] += 1
                most[0] = max(most[0], running[0])
            time.sleep(0.03 if i % 2 else 0.01)
            with lock:
                running[0] -= 1
            return i, clip

        for n in (1, 2):
            most[0] = 0
            with mock.patch.object(accel, "clips_at_once", return_value=n):
                got = accel.each_clip(render, list("abcde"))
            self.assertEqual(got, list(enumerate("abcde", 1)))
            self.assertEqual(most[0], n)


class LogTests(unittest.TestCase):
    def test_lines_printed_at_once_are_not_mixed(self):
        lines = []
        out = _JobStdout(types.SimpleNamespace(_log=lambda _job, line: lines.append(line)), None)
        turn = threading.Barrier(2)

        def say(word):
            for _ in range(20):
                turn.wait()
                out.write(word)
                turn.wait()
                out.write(word + "\n")

        threads = [threading.Thread(target=say, args=(w,)) for w in ("aa", "bb")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(lines), ["aaaa"] * 20 + ["bbbb"] * 20)


if __name__ == "__main__":
    unittest.main()
