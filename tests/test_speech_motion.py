import unittest

from speech_motion import timed_visemes, word_shapes


class SpeechMotionTests(unittest.TestCase):
    def test_word_boundaries_and_silence_gate_all_hints(self):
        levels = [2] * 24
        levels[8] = 0
        shapes = timed_visemes([(0.25, 0.5, "पापा"), (0.75, 1.0, "blue")], levels, 24)
        self.assertTrue(all(shape is None for shape in shapes[:6] + shapes[12:18]))
        self.assertIsNone(shapes[8])
        self.assertIn("closed", shapes[6:12])
        self.assertIn("round", shapes[18:24])
        self.assertEqual(len(shapes), len(levels))

    def test_missing_or_invalid_timings_preserve_amplitude_fallback(self):
        self.assertEqual(timed_visemes([], [1, 2], 24), [])
        self.assertEqual(timed_visemes([(0, 1, "hi")], None, 24), [])
        self.assertEqual(timed_visemes([(1, 0, "hi"), (float("nan"), 1, "hi")], [1, 2], 24), [None, None])

    def test_hindi_and_english_have_closed_rounded_and_wide_shapes(self):
        for word in ("पोई", "poi"):
            self.assertEqual(word_shapes(word), ["closed", "round", "wide"])


if __name__ == "__main__":
    unittest.main()
