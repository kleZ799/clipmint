import unittest

from shorts_generator import autoedit


class NormaliseZoomsTests(unittest.TestCase):
    def test_cleans_and_orders(self):
        zooms = autoedit.normalise_zooms([
            {"start": 5, "end": 7, "level": 1.9, "x": 2, "y": -1},
            {"start": 1, "end": 3},
        ])
        self.assertEqual([z["start"] for z in zooms], [1.0, 5.0])
        self.assertEqual(zooms[1]["level"], 2.0)       # snapped to a level
        self.assertEqual((zooms[1]["x"], zooms[1]["y"]), (1.0, 0.0))
        self.assertEqual(zooms[0]["level"], 1.5)       # the default

    def test_drops_short_overlapping_and_junk(self):
        zooms = autoedit.normalise_zooms([
            {"start": 1, "end": 1.2},                   # too short
            {"start": 2, "end": 5},
            {"start": 4, "end": 6},                     # overlaps the one before
            "x", None, {"end": 3},
        ])
        self.assertEqual(len(zooms), 1)
        self.assertEqual(zooms[0]["start"], 2.0)
        self.assertEqual(autoedit.normalise_zooms("nope"), [])

    def test_chain_eases_and_puts_time_back(self):
        (z,) = autoedit.normalise_zooms([{"start": 2, "end": 4, "level": 2, "x": 0.8, "y": 0.2}])
        chain = autoedit._zoom_chain(z, 1080, 1920, 30.0)
        self.assertIn("trim=start=2.000:end=4.000", chain)
        self.assertIn("zoompan=", chain)
        self.assertIn("s=1080x1920", chain)
        self.assertTrue(chain.endswith("setpts=PTS+2.000/TB"))

    def test_frame_rate_parsing(self):
        self.assertAlmostEqual(autoedit._rate("30000/1001"), 29.97, places=2)
        self.assertEqual(autoedit._rate("0/0"), 30.0)
        self.assertEqual(autoedit._rate(None), 30.0)


if __name__ == "__main__":
    unittest.main()
