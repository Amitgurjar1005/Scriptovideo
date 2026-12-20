import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import translate


class TranslationCacheTests(unittest.TestCase):
    def test_concurrent_cache_saves_keep_valid_json(self):
        with tempfile.TemporaryDirectory() as folder:
            cache_path = os.path.join(folder, "translations.json")
            with patch.object(translate, "CACHE", cache_path), patch.object(translate, "_cache", {}):
                def save_entry(index):
                    with translate._cache_lock:
                        translate._cache["entry-%d" % index] = "translation-%d" % index
                        translate._save()

                threads = [threading.Thread(target=save_entry, args=(i,)) for i in range(32)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()

                with open(cache_path, encoding="utf-8") as stream:
                    saved = json.load(stream)
                self.assertEqual(len(saved), 32)
                self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(folder)))

    def test_invalid_cache_file_is_reinitialized(self):
        with tempfile.TemporaryDirectory() as folder:
            cache_path = os.path.join(folder, "translations.json")
            with open(cache_path, "w", encoding="utf-8") as stream:
                stream.write("not json")
            with patch.object(translate, "CACHE", cache_path), patch.object(translate, "_cache", None):
                self.assertEqual(translate._load(), {})


if __name__ == "__main__":
    unittest.main()
