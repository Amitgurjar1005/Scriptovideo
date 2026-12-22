import io
import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import scenery
import cartoon


class BackgroundTests(unittest.TestCase):
    def test_cpu3d_uses_location_grounded_builtin_backgrounds(self):
        self.assertEqual(cartoon.effective_background_mode("ai", "cpu3d"), "drawn")
        self.assertEqual(cartoon.effective_background_mode("ai-storybook", "cpu3d"), "drawn")
        self.assertEqual(cartoon.effective_background_mode("ai", "vector"), "ai")

    def test_background_does_not_add_animal_sticker_when_sprite_is_present(self):
        seen = []
        with patch.object(scenery, "draw_props", side_effect=lambda img, props, *a: seen.extend(props) or (img, [])):
            scenery.scene_background({"bg": "home", "text": "Minu brought the kitten home.",
                                      "animal_entities": ["cat"]}, 320, 180, "drawn", lambda *_: None)
        self.assertNotIn("cat", seen)

    def test_default_ai_prompt_uses_cinematic_3d_art_direction_and_stage_composition(self):
        prompt = scenery.ai_prompt("park", "huge treehouse beside a floating island", [], False)
        for phrase in ("cinematic stylized 3D animated feature film", "global illumination",
                       "volumetric sun rays", "central lower third open", "no characters"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, prompt)

    def test_ai_cache_publication_is_atomic_and_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Image.new("RGB", (256, 144), (80, 150, 210))
            payload = io.BytesIO()
            source.save(payload, format="PNG")
            with patch.object(scenery, "BG_CACHE", folder), \
                    patch.object(scenery.urllib.request, "urlopen", return_value=io.BytesIO(payload.getvalue())) as fetch:
                first = scenery.ai_background("a classroom", 320, 180, lambda *_: None)
                self.assertEqual(first.size, (320, 180))
                fetch.assert_called_once()
                fetch.reset_mock()

                second = scenery.ai_background("a classroom", 320, 180, lambda *_: None)
                self.assertEqual(second.size, (320, 180))
                fetch.assert_not_called()
                self.assertEqual(len(os.listdir(folder)), 1)

    def test_corrupt_ai_cache_is_removed_and_retried(self):
        with tempfile.TemporaryDirectory() as folder:
            prompt = "a sunny park"
            import hashlib
            import zlib
            key = hashlib.sha1(("%s|%dx%d" % (prompt, 320, 180)).encode("utf-8")).hexdigest()[:20]
            cache = os.path.join(folder, key + ".jpg")
            with open(cache, "wb") as f:
                f.write(b"not an image")
            source = Image.new("RGB", (256, 144), (80, 150, 210))
            payload = io.BytesIO()
            source.save(payload, format="PNG")
            with patch.object(scenery, "BG_CACHE", folder), \
                    patch.object(scenery.urllib.request, "urlopen", return_value=io.BytesIO(payload.getvalue())) as fetch:
                result = scenery.ai_background(prompt, 320, 180, lambda *_: None)
                self.assertEqual(result.size, (320, 180))
                fetch.assert_called_once()
                self.assertEqual(os.listdir(folder), [key + ".jpg"])

    def test_ai_failure_uses_builtin_background(self):
        scene = {"bg": "classroom", "desc": "a teacher writes", "text": "Lesson time"}
        with patch.object(scenery, "ai_background", return_value=None):
            img, clouds = scenery.scene_background(scene, 320, 180, "ai", lambda *_: None)
        self.assertEqual(img.size, (320, 180))
        self.assertEqual(clouds, [])

    def test_builtin_places_render_at_landscape_and_vertical_sizes(self):
        for width, height in ((320, 180), (180, 320)):
            with self.subTest(size=(width, height)):
                img, _ = scenery.scene_background({"bg": "park", "desc": "", "text": ""},
                                                   width, height, "drawn", lambda *_: None)
                self.assertEqual(img.size, (width, height))


if __name__ == "__main__":
    unittest.main()
