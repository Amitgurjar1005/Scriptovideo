import unittest

import cartoon


class RendererLookupTests(unittest.TestCase):
    def test_expression_timing_is_seekable_and_does_not_use_other_speakers(self):
        renderer = self.make_renderer()
        renderer.tl["segs"][0]["expr"] = "sad"
        renderer.tl["segs"][2]["expr"] = "angry"
        renderer._index_timeline()
        for t in (0.25, 0.125, 0.0, 2.5, 0.125):
            expr, previous, blend = renderer._expression_at(0, "RAVI", t)
            self.assertEqual(expr, "sad")
            self.assertIsNone(previous)
            self.assertGreaterEqual(blend, 0)
            self.assertLessEqual(blend, 1)
        self.assertEqual(renderer._expression_at(0, "RAVI", 0.125)[2], 0.5)
        self.assertEqual(renderer._expression_at(1, "RAVI", 6.2), (None, None, 1.0))

    def make_renderer(self):
        renderer = cartoon.Renderer.__new__(cartoon.Renderer)
        renderer.tl = {
            "scenes": [{"start": 0.0}, {"start": 5.0}, {"start": 10.0}],
            "segs": [
                {"scene": 0, "start": 0.0, "until": 1.0, "speaker": "RAVI", "text": "Hi"},
                {"scene": 0, "start": 1.0, "until": 2.0, "sfx": "bell"},
                {"scene": 0, "start": 2.0, "until": 3.0, "speaker": "PRIYA", "text": "Hello"},
                {"scene": 1, "start": 5.0, "until": 6.0, "card": "intro"},
                {"scene": 1, "start": 6.0, "until": 8.0, "speaker": "RAVI", "text": "Again"},
            ],
        }
        renderer._index_timeline()
        return renderer

    def test_scene_lookup_matches_boundaries(self):
        renderer = self.make_renderer()
        self.assertEqual([renderer._scene_of(t) for t in (-1, 0, 4.99, 5, 9.99, 10)],
                         [0, 0, 0, 1, 1, 2])

    def test_segment_lookup_respects_scene_and_end_boundaries(self):
        renderer = self.make_renderer()
        self.assertEqual(renderer._seg_at(0, 0.5)["speaker"], "RAVI")
        self.assertIsNone(renderer._seg_at(0, 1.5))  # sound effect interval
        self.assertEqual(renderer._seg_at(0, 2.5)["speaker"], "PRIYA")
        self.assertIsNone(renderer._seg_at(0, 3.0))
        self.assertEqual(renderer._seg_at(1, 6.0)["speaker"], "RAVI")
        self.assertIsNone(renderer._seg_at(2, 6.5))

    def test_indexed_segment_lookup_matches_linear_reference(self):
        renderer = self.make_renderer()
        for scene in range(3):
            for step in range(0, 130):
                t = step / 10.0
                expected = None
                for segment in renderer.tl["segs"]:
                    if (segment["scene"] == scene and segment["start"] <= t < segment["until"]
                            and not segment.get("card") and not segment.get("sfx")):
                        expected = segment
                self.assertIs(renderer._seg_at(scene, t), expected)


if __name__ == "__main__":
    unittest.main()
