import os
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import AsyncMock
from unittest.mock import patch

import cartoon
import translate


class AudioTranslationTests(unittest.TestCase):
    def test_tts_cache_recovers_from_corrupt_word_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, "sample.mp3")
            source = os.path.join(folder, "source.mp3")
            destination = os.path.join(folder, "copy.mp3")
            with open(source, "wb") as f:
                f.write(b"audio-bytes")
            with open(cache, "wb") as f:
                f.write(b"stale-audio")
            with open(cache + ".json", "w", encoding="utf-8") as f:
                f.write("broken json")

            job = {"path": destination, "words": []}
            self.assertFalse(cartoon._load_tts_cache(cache, job))
            self.assertFalse(os.path.exists(cache + ".json"))

            cartoon._save_tts_cache(cache, source, [(0.0, 0.4, "hello")])
            self.assertTrue(cartoon._load_tts_cache(cache, job))
            with open(destination, "rb") as f:
                self.assertEqual(f.read(), b"audio-bytes")
            self.assertEqual(job["words"], [(0.0, 0.4, "hello")])

    def test_concurrent_tts_cache_publication_has_no_shared_temp_file(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, "sample.mp3")
            source = os.path.join(folder, "source.mp3")
            with open(source, "wb") as f:
                f.write(b"audio-bytes")
            threads = [threading.Thread(target=cartoon._save_tts_cache,
                                        args=(cache, source, [(0.0, 0.4, "hello")])) for _ in range(16)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(sorted(os.listdir(folder)), ["sample.mp3", "sample.mp3.json", "source.mp3"])
            job = {"path": os.path.join(folder, "copy.mp3"), "words": []}
            self.assertTrue(cartoon._load_tts_cache(cache, job))

    def test_word_timings_are_relative_to_the_subtitle_segment(self):
        words = [(0.58, 0.8, "Hello"), (0.85, 1.1, "world"), (1.3, 1.5, "later")]
        result = cartoon._voice_words(words, 0.6, 1.2)
        self.assertEqual([word[2] for word in result], ["Hello", "world"])
        self.assertEqual(result[0][0], 0.0)
        self.assertAlmostEqual(result[1][1], 0.5)

    def test_srt_uses_speech_start_and_audio_duration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "captions.srt")
            cartoon.write_srt({"segs": [{"text": "Hello!", "speaker": "RAVI", "start": 1.25,
                                         "dur": 0.75}]}, path)
            with open(path, encoding="utf-8") as f:
                result = f.read()
            self.assertIn("00:00:01,250 --> 00:00:02,050", result)
            self.assertIn("Ravi: Hello!", result)

    def test_multiple_characters_receive_stable_distinct_voice_settings(self):
        characters = {
            "RAVI": {"male": True, "voice": None, "pitch": None, "rate": None, "type": "boy"},
            "ARJUN": {"male": True, "voice": None, "pitch": None, "rate": None, "type": "boy"},
            "PRIYA": {"male": False, "voice": None, "pitch": None, "rate": None, "type": "woman"},
        }
        voices = [{"name": "en-US-GuyNeural", "locale": "en-US", "gender": "Male"},
                  {"name": "en-US-JennyNeural", "locale": "en-US", "gender": "Female"}]
        with patch.object(cartoon, "_voices", return_value=voices):
            cartoon._assign_voices({"language": "en-US", "characters": characters, "narrator": None},
                                   lambda *_: None)
        self.assertEqual(characters["RAVI"]["voice"], "en-US-GuyNeural")
        self.assertEqual(characters["ARJUN"]["voice"], "en-US-GuyNeural")
        self.assertNotEqual(characters["RAVI"]["pitch"], characters["ARJUN"]["pitch"])
        self.assertEqual(characters["PRIYA"]["voice"], "en-US-JennyNeural")

    def test_tts_service_failure_is_reported_with_recovery_guidance(self):
        class BrokenCommunicate:
            def __init__(self, *args, **kwargs):
                pass

            async def stream(self):
                raise OSError("offline")
                yield None

        fake_edge_tts = types.SimpleNamespace(Communicate=BrokenCommunicate)
        job = {"text": "Hello", "voice": "en-US-GuyNeural", "rate": "+0%", "pitch": "+0Hz",
               "path": os.path.join(tempfile.gettempdir(), "scriptovideo-offline-test.mp3"),
               "words": [], "who": "RAVI's"}
        with patch.dict(sys.modules, {"edge_tts": fake_edge_tts}), \
                patch.object(cartoon.asyncio, "sleep", new=AsyncMock()):
            with self.assertRaisesRegex(RuntimeError, "Check the internet connection and try again"):
                cartoon.asyncio.run(cartoon._tts_all([job], lambda *_: None))

    def test_translation_keeps_cast_and_stage_lines_and_fixes_gender(self):
        script = ("character: RAVI, boy\nscene: home\nstage: RAVI wave\nRAVI: (happy) Hello?!")
        with patch.object(translate, "translate_text", return_value="मैं रही थी"):
            result, changed = translate.translate_script(script, "hi", progress=lambda *_: None)
        self.assertTrue(changed)
        self.assertIn("character: RAVI, boy", result)
        self.assertIn("stage: RAVI wave", result)
        self.assertIn("RAVI: (happy) मैं रहा था?!", result)


if __name__ == "__main__":
    unittest.main()
