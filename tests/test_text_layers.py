import unittest

from shorts_generator import captions


class NormaliseLayersTests(unittest.TestCase):
    def test_fills_in_defaults(self):
        (layer,) = captions.normalise_layers([{"text": "  twitch.tv/me  "}])
        self.assertEqual(layer["text"], "twitch.tv/me")
        self.assertEqual(layer["font"], captions.LAYER_FONT)
        self.assertEqual(layer["color"], "FFFFFF")
        self.assertEqual(layer["size"], "m")
        self.assertEqual(layer["start"], 0.0)
        self.assertIsNone(layer["end"])

    def test_drops_empty_and_junk(self):
        self.assertEqual(captions.normalise_layers([{"text": "   "}, "x", None, 3]), [])
        self.assertEqual(captions.normalise_layers("not a list"), [])

    def test_keeps_boxes_on_the_frame(self):
        (layer,) = captions.normalise_layers([{"text": "a", "x": 5, "y": -1}])
        self.assertLessEqual(layer["x"], 0.95)
        self.assertGreaterEqual(layer["y"], 0.03)

    def test_unknown_font_colour_and_size_fall_back(self):
        (layer,) = captions.normalise_layers(
            [{"text": "a", "font": "comic sans", "color": "red", "size": "gigantic"}])
        self.assertEqual(layer["font"], captions.LAYER_FONT)
        self.assertEqual(layer["color"], "FFFFFF")
        self.assertEqual(layer["size"], "m")

    def test_caps_the_count(self):
        many = [{"text": str(i)} for i in range(20)]
        self.assertEqual(len(captions.normalise_layers(many)), captions.LAYERS_MAX)


class LayerEventsTests(unittest.TestCase):
    def test_timed_box_and_whole_clip_box(self):
        layers = captions.normalise_layers([
            {"text": "name", "y": 0.92},
            {"text": "BRUH", "start": 2, "end": 4, "x": 0.94},
        ])
        events = captions.layer_events(layers, 1080, 1920, 10.0)
        self.assertEqual(len(events), 2)
        self.assertIn("0:00:00.00,0:00:10.00", events[0])
        self.assertIn("0:00:02.00,0:00:04.00", events[1])
        # Near the right edge it grows leftwards instead of off the frame.
        self.assertIn("\\an6", events[1])

    def test_box_after_the_clip_ends_is_dropped(self):
        layers = captions.normalise_layers([{"text": "late", "start": 30}])
        self.assertEqual(captions.layer_events(layers, 1080, 1920, 10.0), [])

    def test_override_codes_in_the_text_are_drawn_not_obeyed(self):
        layers = captions.normalise_layers([{"text": "{\\fs200}hi"}])
        (event,) = captions.layer_events(layers, 1080, 1920, 5.0)
        self.assertTrue(event.endswith("(/fs200)hi"))

    def test_script_with_only_text_boxes(self):
        layers = captions.normalise_layers([{"text": "name"}])
        script = captions.build_ass([], captions.DEFAULT, 1080, 1920, 0.7,
                                    layers=layers, length=5.0)
        self.assertIn("Style: Txt", script)
        self.assertIn(",Txt,,", script)


if __name__ == "__main__":
    unittest.main()
