import os
import json
import sqlite3
import sys
import tempfile
import threading
import types
from contextlib import closing
import unittest
from unittest.mock import patch

# The job tests cover app.py's queue and file-publish boundary, not the renderer.
# Keep them runnable without the optional rendering dependencies installed.
fake_cartoon = types.ModuleType("cartoon")
fake_script2video = types.ModuleType("script2video")
fake_script2video.DEFAULT_VOICE = "test-voice"
with patch.dict(sys.modules, {"cartoon": fake_cartoon, "script2video": fake_script2video}):
    import app


class RenderJobTests(unittest.TestCase):
    def test_cpu3d_render_uses_local_background_mode(self):
        self.assertEqual(app._bg({"background": "ai", "character_style": "cpu3d"}), "drawn")

    def test_render_is_published_after_success_with_unique_name(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "OUT_DIR", folder):
            def build_video(script, output, **kwargs):
                with open(output, "wb") as stream:
                    stream.write(b"video")

            with patch.object(app.s2v, "build_video", side_effect=build_video, create=True):
                jobs = []
                for job_id in ("a" * 32, "b" * 32):
                    app.JOBS[job_id] = {"state": "running", "log": []}
                    app.run_job(job_id, {"script": "A test script", "name": "test"})
                    jobs.append(app.JOBS.pop(job_id))

            self.assertEqual([job["state"] for job in jobs], ["done", "done"])
            self.assertNotEqual(jobs[0]["file"], jobs[1]["file"])
            self.assertTrue(all(os.path.isfile(os.path.join(folder, job["file"])) for job in jobs))
            self.assertFalse(any("partial" in name for name in os.listdir(folder)))

    def test_failed_render_does_not_leave_library_video(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "OUT_DIR", folder):
            def fail_after_partial(script, output, **kwargs):
                with open(output, "wb") as stream:
                    stream.write(b"partial")
                raise RuntimeError("render failed")

            app.JOBS["failure"] = {"state": "running", "log": []}
            with patch.object(app.s2v, "build_video", side_effect=fail_after_partial, create=True), \
                    patch.object(app.traceback, "print_exc"):
                app.run_job("failure", {"script": "A test script", "name": "test"})
            self.assertEqual(app.JOBS.pop("failure")["state"], "error")
            self.assertEqual(os.listdir(folder), [])

    def test_cancelled_render_does_not_leave_library_video(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "OUT_DIR", folder):
            def cancel_after_partial(script, output, **kwargs):
                with open(output, "wb") as stream:
                    stream.write(b"partial")
                raise InterruptedError("Render cancelled")

            app.JOBS["cancelled"] = {"state": "running", "log": []}
            app.CANCEL_EVENTS["cancelled"] = threading.Event()
            app.CANCEL_EVENTS["cancelled"].set()
            with patch.object(app.s2v, "build_video", side_effect=cancel_after_partial, create=True):
                app.run_job("cancelled", {"script": "A test script", "name": "test"})
            self.assertEqual(app.JOBS.pop("cancelled")["state"], "cancelled")
            app.CANCEL_EVENTS.pop("cancelled", None)
            self.assertEqual(os.listdir(folder), [])

    def test_render_queue_is_bounded(self):
        self.assertEqual(app.JOB_QUEUE.maxsize, 3)

    def test_restart_marks_interrupted_render_as_error(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "JOB_DB", os.path.join(folder, "jobs.sqlite3")), \
                patch.dict(app.JOBS, {}, clear=True):
            snapshot = {"state": "running", "log": [], "started": 10, "updated": 10}
            with closing(sqlite3.connect(app.JOB_DB)) as db, db:
                db.execute("""CREATE TABLE jobs (
                          job_id TEXT PRIMARY KEY, payload TEXT NOT NULL, snapshot TEXT NOT NULL,
                          state TEXT NOT NULL, updated REAL NOT NULL,
                          kind TEXT NOT NULL DEFAULT 'render')""")
                db.execute("INSERT INTO jobs(job_id, payload, snapshot, state, updated) VALUES (?, ?, ?, ?, ?)",
                           ("interrupted", "{}", json.dumps(snapshot), "running", 10))
            app._initialize_job_store()
            self.assertEqual(app.JOBS["interrupted"]["state"], "error")
            self.assertIn("restarted", app.JOBS["interrupted"]["error"])

    def test_corrupt_image_upload_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "not a valid image"):
            app._validate_upload(b"not an image", ".png")

    def test_corrupt_audio_upload_is_rejected_and_temp_file_removed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "UPLOAD_DIR", folder), \
                patch.object(app.shutil, "which", return_value="/usr/bin/ffprobe"), \
                patch.object(app.subprocess, "run", return_value=types.SimpleNamespace(
                    returncode=1, stdout="{}")):
            with self.assertRaisesRegex(ValueError, "corrupt or contains no audio"):
                app._validate_upload(b"not audio", ".wav")
            self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
