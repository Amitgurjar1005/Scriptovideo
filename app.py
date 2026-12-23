#!/usr/bin/env python3
"""Local web app for script2video. Run:  ./run.sh   then open http://localhost:8765"""
import base64
import io
import json
import os
import queue
import re
import shutil
import sqlite3
import sys
import subprocess
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

import cartoon
import script2video as s2v

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "output")
UPLOAD_DIR = os.path.join(HERE, "uploads")
HOST, PORT = "127.0.0.1", int(os.environ.get("PORT", "8765"))
JOBS = {}
CANCEL_EVENTS = {}
JOB_QUEUE = queue.Queue(maxsize=3)  # one active render and at most three waiting jobs
JOB_DB = os.path.join(OUT_DIR, "jobs.sqlite3")
_job_db_lock = threading.RLock()
_worker_lock = threading.Lock()
_worker_started = False
_voice_cache = []
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac")


@contextmanager
def _job_connection():
    """Use a transaction and always close the SQLite connection on exit."""
    db = sqlite3.connect(JOB_DB)
    try:
        with db:
            yield db
    finally:
        db.close()


def safe_name(name):
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "video"
    return name[:60]


def _uploaded(path):
    """Only files inside uploads/ may be used as logo / music."""
    if not path:
        return None
    p = os.path.realpath(path)
    return p if p.startswith(os.path.realpath(UPLOAD_DIR) + os.sep) and os.path.isfile(p) else None


def _validate_upload(raw, ext):
    """Reject corrupt media before it can enter the user's upload library."""
    if ext in IMAGE_EXT:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
        except Exception as e:
            raise ValueError("The uploaded picture is not a valid image.") from e
        return
    if ext in AUDIO_EXT:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            raise RuntimeError("FFprobe is required to validate audio uploads.")
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(prefix="validate-", suffix=ext, dir=UPLOAD_DIR,
                                             delete=False) as temp:
                name = temp.name
                temp.write(raw)
            result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type",
                                     "-of", "json", name], capture_output=True, text=True,
                                    timeout=15, check=False)
            if result.returncode or not any(stream.get("codec_type") == "audio"
                                            for stream in json.loads(result.stdout).get("streams", [])):
                raise ValueError("The uploaded sound file is corrupt or contains no audio track.")
        except subprocess.TimeoutExpired as e:
            raise ValueError("Audio validation timed out. Try a smaller sound file.") from e
        except json.JSONDecodeError as e:
            raise ValueError("FFprobe could not read the uploaded sound file.") from e
        finally:
            if name:
                try:
                    os.unlink(name)
                except FileNotFoundError:
                    pass


def _bg(data):
    if data.get("character_style") == "cpu3d":
        return "drawn"
    b = data.get("background") or "ai"
    return b if b in ("ai", "ai-3d", "ai-storybook", "ai-flat", "drawn") else "ai"


def _cleanup_jobs():
    """Bound the in-memory job history while keeping recent polling results."""
    cutoff = time.time() - 24 * 60 * 60
    for job_id, job in list(JOBS.items()):
        if job.get("state") in ("done", "error") and job.get("updated", job.get("started", 0)) < cutoff:
            JOBS.pop(job_id, None)
            CANCEL_EVENTS.pop(job_id, None)
    with _job_db_lock, _job_connection() as db:
        db.execute("DELETE FROM jobs WHERE state IN ('done', 'error') AND updated < ?", (cutoff,))


def _persist_job(job_id, data=None, kind=None):
    job = JOBS.get(job_id)
    if job is None:
        return
    with _job_db_lock:
        os.makedirs(os.path.dirname(JOB_DB), exist_ok=True)
        with _job_connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                        job_id TEXT PRIMARY KEY, payload TEXT NOT NULL, snapshot TEXT NOT NULL,
                        state TEXT NOT NULL, updated REAL NOT NULL, kind TEXT NOT NULL DEFAULT 'render')""")
            row = db.execute("SELECT payload, kind FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            payload = json.dumps(data, ensure_ascii=False) if data is not None else (row[0] if row else "{}")
            job_kind = kind or (row[1] if row else "render")
            db.execute("""INSERT OR REPLACE INTO jobs(job_id, payload, snapshot, state, updated, kind)
                          VALUES (?, ?, ?, ?, ?, ?)""",
                       (job_id, payload, json.dumps(job, ensure_ascii=False), job.get("state", "queued"),
                        job.get("updated", time.time()), job_kind))


def _initialize_job_store():
    global _worker_started
    os.makedirs(OUT_DIR, exist_ok=True)
    with _job_db_lock, _job_connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY, payload TEXT NOT NULL, snapshot TEXT NOT NULL,
                    state TEXT NOT NULL, updated REAL NOT NULL, kind TEXT NOT NULL DEFAULT 'render')""")
        rows = db.execute("SELECT job_id, payload, snapshot, state, kind FROM jobs ORDER BY updated").fetchall()
        for job_id, payload, snapshot, state, kind in rows:
            try:
                job = json.loads(snapshot)
                data = json.loads(payload)
            except (TypeError, ValueError):
                continue
            if state == "running":
                job.update(state="error", error="Application restarted while this job was running.",
                           stage="Interrupted by application restart", updated=time.time())
                db.execute("UPDATE jobs SET snapshot = ?, state = 'error', updated = ? WHERE job_id = ?",
                           (json.dumps(job, ensure_ascii=False), job["updated"], job_id))
            JOBS[job_id] = job
            CANCEL_EVENTS[job_id] = threading.Event()
            if state == "queued":
                try:
                    JOB_QUEUE.put_nowait((job_id, kind, data))
                except queue.Full:
                    job.update(state="error", error="Could not restore queued job: render queue is full.",
                               stage="Restore failed", updated=time.time())
                    db.execute("UPDATE jobs SET snapshot = ?, state = 'error', updated = ? WHERE job_id = ?",
                               (json.dumps(job, ensure_ascii=False), job["updated"], job_id))
    if not JOB_QUEUE.empty():
        with _worker_lock:
            if not _worker_started:
                threading.Thread(target=_job_worker, name="scriptovideo-job-worker", daemon=True).start()
                _worker_started = True


def _job_worker():
    while True:
        job_id, kind, data = JOB_QUEUE.get()
        try:
            job = JOBS.get(job_id)
            if not job:
                continue
            if CANCEL_EVENTS.get(job_id, threading.Event()).is_set():
                job.update(state="cancelled", stage="Cancelled before starting", updated=time.time())
                _persist_job(job_id)
                continue
            job.update(state="running", updated=time.time())
            _persist_job(job_id)
            if kind == "render":
                run_job(job_id, data)
            else:
                run_writer(job_id, data)
            _persist_job(job_id)
        finally:
            CANCEL_EVENTS.pop(job_id, None)
            JOB_QUEUE.task_done()


def _enqueue(job_id, kind, data):
    global _worker_started
    with _worker_lock:
        if not _worker_started:
            threading.Thread(target=_job_worker, name="scriptovideo-job-worker", daemon=True).start()
            _worker_started = True
    _persist_job(job_id, data, kind)
    try:
        JOB_QUEUE.put_nowait((job_id, kind, data))
    except queue.Full:
        JOBS.pop(job_id, None)
        CANCEL_EVENTS.pop(job_id, None)
        with _job_db_lock, _job_connection() as db:
            db.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
        return False
    return True


def run_job(job_id, data):
    job = JOBS[job_id]

    def log(msg):
        job["log"].append(msg)

    def prog(frac, eta, stage):
        job.update(pct=round(frac * 100, 1), eta=None if eta is None else int(eta), stage=stage,
                   updated=time.time())

    try:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        fname = "%s_%s_%s.mp4" % (safe_name(data.get("name") or "video"), stamp, job_id)
        final_out = os.path.join(OUT_DIR, fname)
        out = os.path.join(OUT_DIR, os.path.splitext(fname)[0] + ".partial.mp4")
        if data.get("mode") == "cartoon":
            size = data.get("size") if data.get("size") in cartoon.SIZES else "720p"
            music = data.get("music") or "auto"
            if music == "file":
                music = _uploaded(data.get("music_file")) or "auto"
            cartoon.build_cartoon(data["script"], out, size=size, language=data.get("language") or None,
                                  progress=log, bg_mode=_bg(data),
                                  kind=data.get("kind") or "auto", music=music,
                                  anim=data.get("animation") or "full", cast=data.get("cast") or None,
                                  character_style=data.get("character_style") or "vector",
                                  logo=_uploaded(data.get("logo")), intro=data.get("intro"),
                                  outro=data.get("outro"), on_progress=prog,
                                  cancel_check=lambda: CANCEL_EVENTS[job_id].is_set())
        else:
            job.update(stage="Recording and drawing slides")
            s2v.build_video(data["script"], out, voice=data.get("voice") or s2v.DEFAULT_VOICE,
                            rate=data.get("rate") or "+0%", size=data.get("size") or "1080p",
                            theme=data.get("theme") or "dark",
                            title_card=bool(data.get("title_card", True)), progress=log,
                            cancel_check=lambda: CANCEL_EVENTS[job_id].is_set())
        meta = {k: v for k, v in data.items() if k != "script"}
        if data.get("mode") == "cartoon":
            meta["background"] = _bg(data)
        meta.update(script=data["script"], created=time.strftime("%Y-%m-%d %H:%M"))
        temp_meta = os.path.splitext(out)[0] + ".json"
        with open(temp_meta, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        temp_srt = os.path.splitext(out)[0] + ".srt"
        final_meta = os.path.splitext(final_out)[0] + ".json"
        final_srt = os.path.splitext(final_out)[0] + ".srt"
        if os.path.isfile(temp_srt):
            os.replace(temp_srt, final_srt)
        os.replace(temp_meta, final_meta)
        os.replace(out, final_out)  # publish the video only after all its sidecars are ready
        job.update(state="done", file=fname, srt=os.path.isfile(final_srt), pct=100, eta=0,
                   stage="Done", updated=time.time())
    except InterruptedError as e:
        for path in (out, locals().get("temp_meta"), locals().get("temp_srt"),
                     locals().get("final_meta"), locals().get("final_srt"), locals().get("final_out")):
            if path:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
        job.update(state="cancelled", error=str(e), stage="Cancelled", updated=time.time())
    except Exception as e:
        traceback.print_exc()
        for path in (out, locals().get("temp_meta"), locals().get("temp_srt"),
                     locals().get("final_meta"), locals().get("final_srt"), locals().get("final_out")):
            if path:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
        job.update(state="error", error=str(e), updated=time.time())


def run_writer(job_id, data):
    job = JOBS[job_id]
    try:
        import writer
        text, source = writer.write_script(data.get("topic"), data.get("kind") or "story",
                                           data.get("language") or "English", data.get("length") or "short",
                                           progress=lambda m: job["log"].append(m))
        job.update(state="done", text=text, source=source, updated=time.time())
    except Exception as e:
        job.update(state="error", error=str(e), updated=time.time())


def library():
    out = []
    for f in os.listdir(OUT_DIR):
        if not f.endswith(".mp4"):
            continue
        p = os.path.join(OUT_DIR, f)
        base = os.path.splitext(p)[0]
        meta = {}
        if os.path.exists(base + ".json"):
            try:
                with open(base + ".json", encoding="utf-8") as fh:
                    meta = json.load(fh)
            except Exception:
                meta = {}
        title = ""
        m = re.match(r"\s*(?:title\s*:\s*)?([^\n]{1,80})", meta.get("script") or "")
        if m:
            title = m.group(1).strip()
        out.append({"file": f, "size": os.path.getsize(p), "mtime": os.path.getmtime(p),
                    "srt": os.path.exists(base + ".srt"), "script": bool(meta.get("script")), "title": title,
                    "mode": meta.get("mode") or ("cartoon" if meta else ""), "kind": meta.get("kind") or ""})
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _sidecars(name):
    base = os.path.splitext(name)[0]
    return [base + ext for ext in (".mp4", ".srt", ".json")]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype, download=None):
        size = os.path.getsize(path)
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m:
            if m.group(1):
                start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            elif m.group(2):
                start = max(size - int(m.group(2)), 0)
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % download)
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def _out_file(self, name):
        name = os.path.basename(unquote(name))
        path = os.path.join(OUT_DIR, name)
        return (name, path) if os.path.isfile(path) else (name, None)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/voices":
            global _voice_cache
            try:
                if not _voice_cache:
                    _voice_cache = cartoon._voices(lambda *_: None)
                self._json(_voice_cache)
            except Exception as e:
                self._json({"error": "Could not load voices (internet needed): %s" % e}, 502)
        elif u.path.startswith("/status/"):
            job = JOBS.get(u.path.split("/")[-1])
            self._json(job or {"state": "missing"}, 200 if job else 404)
        elif u.path == "/videos":
            self._json(library())
        elif u.path == "/templates":
            import templates
            q = parse_qs(u.query)
            if q.get("key"):
                self._json({"text": templates.fill(q["key"][0], q.get("topic", [""])[0])})
            else:
                self._json(templates.listing())
        elif u.path.startswith("/video/"):
            name, path = self._out_file(u.path[len("/video/"):])
            if path and name.endswith(".mp4"):
                self._file(path, "video/mp4", name if "dl" in parse_qs(u.query) else None)
            else:
                self.send_error(404)
        elif u.path.startswith("/srt/"):
            name, path = self._out_file(u.path[len("/srt/"):])
            if path and name.endswith(".srt"):
                self._file(path, "application/x-subrip", name)
            else:
                self.send_error(404)
        elif u.path.startswith("/meta/"):
            name, path = self._out_file(os.path.splitext(u.path[len("/meta/"):])[0] + ".json")
            if path:
                with open(path, encoding="utf-8") as f:
                    self._json(json.load(f))
            else:
                self._json({"error": "No saved script for this video"}, 404)
        else:
            self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > 60 * 1024 * 1024:
            return self._json({"error": "too large (max 60 MB)"}, 413)
        raw = self.rfile.read(length)
        if u.path == "/upload":
            orig = parse_qs(u.query).get("name", ["file.png"])[0]
            ext = os.path.splitext(orig)[1].lower()
            if ext not in IMAGE_EXT + AUDIO_EXT:
                return self._json({"error": "only picture or music files"}, 400)
            try:
                _validate_upload(raw, ext)
            except RuntimeError as e:
                return self._json({"error": str(e)}, 503)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            path = os.path.join(UPLOAD_DIR, uuid.uuid4().hex[:8] + "_" + safe_name(orig))
            with open(path, "wb") as f:
                f.write(raw)
            return self._json({"path": path})
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            return self._json({"error": "bad request"}, 400)
        if u.path.startswith("/cancel/"):
            job_id = u.path.rsplit("/", 1)[-1]
            job = JOBS.get(job_id)
            if not job:
                return self._json({"error": "job not found"}, 404)
            if job.get("state") in ("done", "error", "cancelled"):
                return self._json({"error": "job is already finished"}, 409)
            if job.get("kind") == "writer" and job.get("state") == "running":
                return self._json({"error": "script writing is already in progress and cannot be stopped"}, 409)
            event = CANCEL_EVENTS.setdefault(job_id, threading.Event())
            event.set()
            if job.get("state") == "queued":
                job.update(state="cancelled", stage="Cancelled", updated=time.time())
            _persist_job(job_id)
            return self._json({"ok": True, "state": job.get("state")})
        elif u.path == "/generate":
            if not (data.get("script") or "").strip():
                return self._json({"error": "Script is empty"}, 400)
            _cleanup_jobs()
            job_id = uuid.uuid4().hex
            JOBS[job_id] = {"state": "queued", "log": [], "file": None, "error": None, "pct": 0, "eta": None,
                            "stage": "Waiting in render queue", "kind": "render",
                            "started": time.time(), "updated": time.time()}
            CANCEL_EVENTS[job_id] = threading.Event()
            if not _enqueue(job_id, "render", data):
                return self._json({"error": "Render queue is full. Wait for a job to finish and try again."}, 429)
            self._json({"job": job_id})
        elif u.path == "/write":
            _cleanup_jobs()
            job_id = uuid.uuid4().hex
            JOBS[job_id] = {"state": "queued", "log": [], "error": None,
                            "stage": "Waiting in job queue", "kind": "writer",
                            "started": time.time(), "updated": time.time()}
            CANCEL_EVENTS[job_id] = threading.Event()
            if not _enqueue(job_id, "writer", data):
                return self._json({"error": "Job queue is full. Wait for a job to finish and try again."}, 429)
            self._json({"job": job_id})
        elif u.path == "/cartoon/preview":
            try:
                size = data.get("size") if data.get("size") in cartoon.SIZES else "720p"
                img, plan = cartoon.preview(data.get("script") or "", size, video_lang=data.get("language") or "auto",
                                            bg_mode=_bg(data),
                                            kind=data.get("kind") or "auto", anim=data.get("animation") or "full",
                                            cast=data.get("cast") or None, logo=_uploaded(data.get("logo")),
                                            character_style=data.get("character_style") or "vector")
            except Exception as e:
                traceback.print_exc()
                return self._json({"error": str(e)}, 400)
            if _bg(data) != "drawn":
                # start painting every scene's picture now, so "Create cartoon" doesn't have to wait for them
                try:
                    import scenery
                    W, H = cartoon.SIZES[size]
                    scenery.prefetch([{"bg": sc["bg"], "desc": sc.get("desc", ""),
                                       "text": " ".join(l["text"] for l in sc["lines"])} for sc in plan["scenes"]],
                                     W, H, progress=lambda *_: None, mode=_bg(data))
                except Exception:
                    traceback.print_exc()
            buf = io.BytesIO()
            img.save(buf, "PNG")
            import storyboard
            structured = storyboard.to_dict(storyboard.from_plan(plan, source_text=data.get("script") or ""))
            lang = plan.get("language") or "en-IN"
            self._json({"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                        "understood": plan["understood"], "notes": plan["warnings"], "style": plan.get("style"),
                        "storyboard": structured,
                        "cast": {n: {"type": c["type"], "voice": (c.get("opts") or {}).get("voice") or "",
                                     "appearance": cartoon.appearance_options(c)}
                                 for n, c in plan["characters"].items()},
                        "types": list(cartoon.TYPES), "looks": cartoon.LOOK_CHOICES, "language": lang})
        elif u.path == "/library/rename":
            name, path = self._out_file(data.get("file") or "")
            new = safe_name(re.sub(r"\.mp4$", "", data.get("to") or "")) + ".mp4"
            if not path or not name.endswith(".mp4"):
                return self._json({"error": "video not found"}, 404)
            if os.path.exists(os.path.join(OUT_DIR, new)):
                return self._json({"error": "a video with that name already exists"}, 409)
            for old, nw in zip(_sidecars(name), _sidecars(new)):
                if os.path.exists(os.path.join(OUT_DIR, old)):
                    os.rename(os.path.join(OUT_DIR, old), os.path.join(OUT_DIR, nw))
            self._json({"file": new})
        elif u.path == "/library/delete":
            name, path = self._out_file(data.get("file") or "")
            if not path or not name.endswith(".mp4"):
                return self._json({"error": "video not found"}, 404)
            for f in _sidecars(name):
                if os.path.exists(os.path.join(OUT_DIR, f)):
                    os.remove(os.path.join(OUT_DIR, f))
            self._json({"ok": True})
        else:
            self.send_error(404)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Script to Video</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#f4f6fa;--card:#fff;--ink:#1b2333;--muted:#667085;--line:#dde3ec;--accent:#1e6edc;--soft:#eef4ff}
*{box-sizing:border-box} body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{padding:18px 28px;border-bottom:1px solid var(--line);background:var(--card)} h1{margin:0;font-size:20px}
header p{margin:2px 0 0;color:var(--muted);font-size:13px}
main{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:20px;padding:20px 28px;max-width:1440px}
@media(max-width:960px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px}
label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin:10px 0 4px;text-transform:uppercase;letter-spacing:.03em}
textarea,input,select{width:100%;font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:7px;background:#fff;color:var(--ink)}
textarea{min-height:340px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13.5px;resize:vertical}
.row{display:grid;grid-template-columns:repeat(3,1fr);gap:10px} @media(max-width:700px){.row{grid-template-columns:1fr 1fr}}
.row2{display:grid;grid-template-columns:2fr 1fr 1fr auto;gap:8px;align-items:end}
button{font:inherit;font-weight:600;padding:9px 16px;border-radius:7px;border:1px solid var(--line);background:#fff;cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)} button:disabled{opacity:.55;cursor:default}
button.small{padding:4px 9px;font-size:12.5px;font-weight:600} button.danger{color:#b42318}
.actions{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap;align-items:center}
.hint{font-size:12.5px;color:var(--muted)} code{background:#eef2f8;padding:1px 5px;border-radius:4px}
#log{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;background:#0f1522;color:#cfe0ff;border-radius:7px;padding:10px;min-height:90px;max-height:260px;overflow:auto;white-space:pre-wrap;margin-top:10px}
video{width:100%;border-radius:8px;background:#000;margin-top:10px}
.err{color:#b42318}
.tabs{display:flex;gap:6px;margin-top:12px} .tab{padding:7px 16px;border-radius:999px;border:1px solid var(--line);background:#fff;font-weight:600;font-size:14px}
.tab.on{background:var(--ink);color:#fff;border-color:var(--ink)}
#preview img{width:100%;border-radius:8px;margin-top:10px;border:1px solid var(--line)}
details{margin-top:12px;font-size:13.5px} details>summary{cursor:pointer;font-weight:600}
details.help table{border-collapse:collapse;margin-top:6px;width:100%} details.help td{padding:4px 6px;border-top:1px solid var(--line);vertical-align:top}
details.help td:first-child{white-space:nowrap;color:var(--muted);font-weight:600}
.box{background:var(--soft);border:1px solid #d6e3fb;border-radius:9px;padding:10px 12px;margin-top:12px}
.bar{height:12px;border-radius:99px;background:#e6ebf3;overflow:hidden;margin-top:10px}
.bar>div{height:100%;width:0;background:linear-gradient(90deg,#4f9bff,#1e6edc);transition:width .4s}
#stage{display:flex;justify-content:space-between;font-size:13px;margin-top:6px;color:var(--muted)}
table.cast{width:100%;border-collapse:collapse;margin-top:6px;font-size:13.5px} table.cast td{padding:4px;border-top:1px solid var(--line)}
table.cast td:first-child{font-weight:600;white-space:nowrap}
.lib{margin-top:8px} .item{border:1px solid var(--line);border-radius:8px;padding:8px 10px;margin-top:6px}
.item .t{font-weight:600;font-size:13.5px;word-break:break-all} .item .m{font-size:12px;color:var(--muted)}
.item .b{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:99px;background:#eef2f8;color:#445;margin-left:4px}
</style></head><body>
<header><h1>Script to Video</h1><p>Write a script, story or poem and get an animated cartoon MP4 with voices, music, sound effects and subtitles.</p>
<div class="tabs"><button class="tab on" data-tab="cartoon">Cartoon video</button><button class="tab" data-tab="slides">Slides video</button></div></header>
<main>
<section class="card" id="tab-cartoon">
  <div class="box">
    <strong>Start from…</strong> <span class="hint">a ready template (offline) or the free AI writer (online, no account)</span>
    <div class="row2" style="margin-top:6px">
      <div><label for="topic">Topic</label><input id="topic" placeholder="e.g. why we should not park in front of a gate"></div>
      <div><label for="wkind">Kind</label><select id="wkind"><option value="story">Story</option><option value="dialogue">Dialogue</option><option value="poem">Poem / rhyme</option><option value="lesson">Kids lesson</option></select></div>
      <div><label for="tpl">Template</label><select id="tpl"></select></div>
      <div style="display:flex;gap:6px"><button id="usetpl">Use template</button><button id="write">Write with AI</button></div>
    </div>
    <div class="hint" id="wstatus" style="margin-top:6px">The AI writer uses Pollinations.ai's free text service (1 reply every 45 s). If it is busy, a template with your topic is used.</div>
  </div>
  <label for="cname">Video name</label><input id="cname" value="my-cartoon">
  <label for="cscript">Your script, story or poem</label>
<textarea id="cscript">The Lost Kitten

One sunny morning, Ravi and his little daughter Minu went to the park.
"Look, Papa! A kitten!" shouted Minu.
"Oh no, it looks lost," said Ravi sadly.
Minu picked up the kitten. "Don't worry, little one. We will find your home," she said.

That evening they reached home. Their grandmother was waiting.
"Where did you find this cute kitten?" asked Grandma.
"In the park! Can we keep it, please?" Minu asked.
Grandma smiled. "Of course, my dear. Welcome to our family!"
</textarea>
  <p class="hint">Paste anything in English or Hindi: a story with quotes, <code>Name: line</code> dialogue, a screenplay, or a poem.
The app works out characters, scenes, feelings, actions, music, sound effects and teaching pictures (numbers, letters, objects) by itself. Click <b>Preview</b> to check.</p>
  <details class="help"><summary>Want more control? (optional)</summary>
  <table>
   <tr><td>Characters</td><td><code>character: NAME, type, shirt=blue, skin=tan, hair=black, glasses=yes, hat=red</code><br>Types: man, woman, boy, girl, grandpa, grandma, officer, teacher, doctor, shopkeeper, guard, dog, cat</td></tr>
   <tr><td>Scenes</td><td><code>scene: park | a sunny park with a lake</code> · drawings: park, street, parking, city, office, home, classroom, night, hospital, shop, kitchen, restaurant, village, beach, forest, busstop · <code>scene: home, RAVI, MINU</code> puts silent characters on stage</td></tr>
   <tr><td>Feelings</td><td>(happy) (sad) (angry) (surprised) (think) (laugh)</td></tr>
   <tr><td>Actions</td><td>(wave) (jump) (point) (dance) (clap) (walk) (nod) (shake)</td></tr>
   <tr><td>Sound</td><td><code>SFX: car horn</code> on its own line · <code>music: happy</code> (calm, happy, sad, playful, adventure, mystery, poem, off)</td></tr>
   <tr><td>Poem</td><td><code>style: poem</code> forces poem reading (normally detected by itself)</td></tr>
   <tr><td>Voices</td><td>per character: <code>voice=en-IN-NeerjaNeural, pitch=+10Hz, rate=-10%</code> — or use the cast table after Preview</td></tr>
  </table></details>
  <div class="row">
    <div><label for="ckind">Read it as</label><select id="ckind"><option value="auto">Detect (story or poem)</option><option value="story">Story / script</option><option value="poem">Poem / rhyme</option></select></div>
    <div><label for="clang">Video language</label><select id="clang"><option value="auto">Same as script</option><option value="en">English</option><option value="hi">Hindi (हिंदी)</option><option value="mr">Marathi (मराठी)</option><option value="bn">Bengali (বাংলা)</option><option value="gu">Gujarati (ગુજરાતી)</option><option value="ta">Tamil (தமிழ்)</option><option value="te">Telugu (తెలుగు)</option><option value="kn">Kannada (ಕನ್ನಡ)</option><option value="ml">Malayalam (മലയാളം)</option><option value="ur">Urdu (اردو)</option></select></div>
    <div><label for="csize">Format</label><select id="csize"><option value="720p">720p (16:9)</option><option value="1080p">1080p (16:9, slower)</option><option value="vertical">Vertical 9:16 (Reels/Shorts)</option></select></div>
    <div><label for="cbg">Background</label><select id="cbg"><option value="ai">AI picture – cinematic 3D (free, online)</option><option value="ai-storybook">AI picture – storybook painting</option><option value="ai-flat">AI picture – flat 2D cartoon</option><option value="drawn">Built-in drawing (offline)</option></select></div>
    <div><label for="cmusic">Music</label><select id="cmusic"><option value="auto">Auto (fits the story)</option><option value="calm">Calm</option><option value="happy">Happy</option><option value="playful">Playful</option><option value="poem">Soft poem / lullaby</option><option value="adventure">Adventure</option><option value="mystery">Mystery</option><option value="sad">Sad</option><option value="file">My own music file…</option><option value="off">No music</option></select></div>
    <div><label for="canim">Animation</label><select id="canim"><option value="full">Full (camera, effects, teaching pictures)</option><option value="gentle">Gentle (calmer camera)</option><option value="simple">Simple (no extra effects)</option></select></div>
    <div><label for="ccharstyle">Character render</label><select id="ccharstyle"><option value="vector">Current shaded drawing</option><option value="cpu3d">CPU low-poly 3D (experimental)</option></select></div>
  </div>
  <input type="file" id="musicfile" accept="audio/*" hidden><div class="hint" id="musicname"></div>
  <details id="brand"><summary>Logo, intro and outro (optional, remembered)</summary>
    <div class="row" style="margin-top:6px">
      <div><label>Logo</label><button id="logobtn" class="small">Choose logo…</button> <button id="logoclear" class="small">Remove</button><input type="file" id="logofile" accept="image/*" hidden><div class="hint" id="logoname">No logo</div></div>
      <div><label for="intro">Intro card</label><input id="intro" placeholder="Presented by …"></div>
      <div><label for="outro">Outro card</label><input id="outro" placeholder="Visit www.example.com"></div>
    </div>
    <p class="hint">The logo sits in the top corner of every frame and on the intro/outro cards. The intro and outro are read out by the narrator.</p>
  </details>
  <div class="actions">
    <button id="cprev">Preview</button>
    <button class="primary" id="cgo">Create cartoon</button>
    <span class="hint" id="cstatus">Preview shows what the app understood and one frame.</span>
  </div>
</section>
<section class="card" id="tab-slides" hidden>
  <label for="name">Video name</label><input id="name" value="my-video">
  <label for="script">Script</label>
<textarea id="script">title: Welcome to Script to Video
## What this does
Write your script here. Each sentence becomes a caption, and a natural voice reads it out loud.

## Scenes
Start a new scene with two hash signs and a heading. The heading stays at the top of the screen while that scene is narrated.

## Pictures
To show a picture in a scene, use the Add image button. It inserts an image line at the cursor.
</textarea>
  <p class="hint"><code>title: ...</code> adds an opening card · <code>## Heading</code> starts a scene · <code>[image: /path/pic.png]</code> shows a picture · Without headings, each paragraph is a scene.</p>
  <div class="row">
    <div><label for="lang">Language</label><select id="lang"></select></div>
    <div><label for="voice">Voice</label><select id="voice"><option>en-US-AriaNeural</option></select></div>
    <div><label for="rate">Speed</label><select id="rate"><option value="-20%">Slow</option><option value="-10%">Slightly slow</option><option value="+0%" selected>Normal</option><option value="+10%">Slightly fast</option><option value="+20%">Fast</option></select></div>
    <div><label for="size">Format</label><select id="size"><option value="1080p">1080p (16:9)</option><option value="720p">720p (16:9)</option><option value="vertical">Vertical 9:16</option><option value="square">Square 1:1</option></select></div>
    <div><label for="theme">Theme</label><select id="theme"><option value="dark">Dark</option><option value="light">Light</option></select></div>
    <div><label for="tc">Title card</label><select id="tc"><option value="1">Yes</option><option value="0">No</option></select></div>
  </div>
  <div class="actions">
    <button class="primary" id="go">Create video</button>
    <button id="img">Add image</button><input type="file" id="file" accept="image/*" hidden>
    <span class="hint" id="status"></span>
  </div>
</section>
<section class="card">
  <strong>Progress</strong>
  <div class="bar"><div id="barfill"></div></div>
  <div id="stage"><span id="stagetxt">Ready.</span><span><span id="eta"></span> <button id="canceljob" hidden>Cancel job</button></span></div>
  <details><summary>Details</summary><div id="log">Ready.</div></details>
  <div id="result"></div>
  <div id="castbox" hidden>
    <p style="margin:16px 0 4px"><strong>Cast</strong> <span class="hint">— change a character's type or voice, then Preview or Create again</span></p>
    <table class="cast" id="casttable"></table>
  </div>
  <div id="understood" hidden>
    <p style="margin:16px 0 4px"><strong>What the app understood</strong> <span class="hint">— characters, scenes, (feelings), (actions), sounds</span></p>
    <textarea id="utext" style="min-height:200px" readonly></textarea>
    <div class="actions"><button id="uedit">Edit this version</button><span class="hint">Copies it into the script box so you can fix anything.</span></div>
  </div>
  <p style="margin-top:18px"><strong>Your videos</strong></p>
  <input id="search" placeholder="Search videos…">
  <div id="list" class="lib hint">No videos yet.</div>
</section>
</main>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let voices = [], cast = {}, castTypes = [], castLooks = {}, castLang = 'en-IN', logoPath = '', musicPath = '';
async function loadVoices(){
  try{
    const r = await fetch('/voices'); const d = await r.json();
    if(d.error){ $('status').textContent = $('cstatus').textContent = d.error; return; }
    voices = d;
    const locs = [...new Set(voices.map(v=>v.locale))].sort();
    $('lang').innerHTML = locs.map(l=>`<option ${l==='en-US'?'selected':''}>${l}</option>`).join('');
    fillVoices();
  }catch(e){ $('status').textContent = 'Could not load voices: '+e; }
}
function fillVoices(){
  const l = $('lang').value;
  $('voice').innerHTML = voices.filter(v=>v.locale===l)
    .map(v=>`<option value="${v.name}">${v.name.replace(l+'-','').replace('Neural','')} (${v.gender})</option>`).join('');
}
$('lang').onchange = fillVoices;

// ---------------- settings remembered in this browser
const KEEP = ['clang','csize','cbg','cmusic','canim','ccharstyle','ckind','intro','outro'];
function saveSettings(){ const s={}; KEEP.forEach(k=>s[k]=$(k).value); s.logo=logoPath; s.logoname=$('logoname').textContent;
  localStorage.setItem('s2v', JSON.stringify(s)); }
function loadSettings(){ try{ const s=JSON.parse(localStorage.getItem('s2v')||'{}');
  KEEP.forEach(k=>{ if(s[k]!==undefined && s[k]!=='file') $(k).value=s[k]; });
  if(s.logo){ logoPath=s.logo; $('logoname').textContent=s.logoname||'Logo set'; } }catch(e){} }
KEEP.forEach(k=>$(k).addEventListener('change', saveSettings)); ['intro','outro'].forEach(k=>$(k).addEventListener('input', saveSettings));

async function upload(file){
  const r = await fetch('/upload?name='+encodeURIComponent(file.name), {method:'POST', body:file});
  return r.json();
}
$('logobtn').onclick = () => $('logofile').click();
$('logofile').onchange = async () => { const f=$('logofile').files[0]; if(!f) return; const d=await upload(f); $('logofile').value='';
  if(d.error){ $('logoname').textContent=d.error; return; } logoPath=d.path; $('logoname').textContent=f.name; saveSettings(); };
$('logoclear').onclick = () => { logoPath=''; $('logoname').textContent='No logo'; saveSettings(); };
$('cmusic').onchange = () => { if($('cmusic').value==='file') $('musicfile').click(); else $('musicname').textContent=''; saveSettings(); };
$('musicfile').onchange = async () => { const f=$('musicfile').files[0]; if(!f){ $('cmusic').value='auto'; return; }
  $('musicname').textContent='Uploading '+f.name+'…'; const d=await upload(f); $('musicfile').value='';
  if(d.error){ $('musicname').textContent=d.error; $('cmusic').value='auto'; return; } musicPath=d.path; $('musicname').textContent='Music: '+f.name; };

// ---------------- templates and the free AI writer
async function loadTemplates(){
  const t = await (await fetch('/templates')).json();
  $('tpl').innerHTML = t.map(x=>`<option value="${x.key}">${esc(x.name)}</option>`).join('');
}
$('usetpl').onclick = async () => {
  const d = await (await fetch('/templates?key='+$('tpl').value+'&topic='+encodeURIComponent($('topic').value))).json();
  $('cscript').value = d.text; if($('tpl').value==='poem') $('ckind').value='poem';
  $('wstatus').textContent = 'Template inserted - change anything you like, then Preview.';
};
$('write').onclick = async () => {
  $('write').disabled = true; $('wstatus').textContent = 'Writing… (the free service can take up to a minute)';
  const lang = {hi:'Hindi'}[$('clang').value] || 'English';
  let d;
  try { const r = await fetch('/write',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({topic:$('topic').value, kind:$('wkind').value, language:lang})});
    d = await r.json(); if(!r.ok || d.error) throw new Error(d.error||'Could not start writing.');
  } catch(e) { $('write').disabled=false; $('wstatus').textContent=String(e); return; }
  let failures = 0;
  const t = setInterval(async ()=>{
    try {
    const response = await fetch('/status/'+d.job);
    if(!response.ok) throw new Error('Job status is unavailable.');
    const s = await response.json(); failures=0;
    if(s.log && s.log.length) $('wstatus').textContent = s.log[s.log.length-1];
    else if(s.state==='queued') $('wstatus').textContent='Waiting in job queue…';
    if(s.state==='done'){ clearInterval(t); $('write').disabled=false; $('cscript').value=s.text;
      if($('wkind').value==='poem') $('ckind').value='poem';
      $('wstatus').textContent = s.source==='ai' ? 'Written by the free AI - check it and Preview.' : 'The free AI is not available right now, so a template with your topic was used.'; }
    if(s.state==='error'){ clearInterval(t); $('write').disabled=false; $('wstatus').innerHTML='<span class="err">'+esc(s.error)+'</span>'; }
    } catch(e) { if(++failures>=8){ clearInterval(t); $('write').disabled=false; $('wstatus').textContent=String(e); } }
  }, 1500);
};

// ---------------- library
let lib = [];
async function refreshList(){ lib = await (await fetch('/videos')).json(); drawList(); }
function fmtSize(b){ return b>1e6 ? (b/1e6).toFixed(1)+' MB' : Math.round(b/1e3)+' KB'; }
function drawList(){
  const q = $('search').value.toLowerCase();
  const items = lib.filter(v => !q || (v.file+' '+v.title).toLowerCase().includes(q)).slice(0,60);
  $('list').innerHTML = items.length ? items.map(v=>`<div class="item"><div class="t">${esc(v.title||v.file)}${v.kind==='poem'?'<span class="tag">poem</span>':''}${v.mode==='cartoon'?'<span class="tag">cartoon</span>':''}</div>
   <div class="m">${esc(v.file)} · ${fmtSize(v.size)} · ${new Date(v.mtime*1000).toLocaleString()}</div>
   <div class="b"><button class="small" data-a="play" data-f="${esc(v.file)}">Play</button>
   <a href="/video/${encodeURIComponent(v.file)}?dl=1"><button class="small">Download</button></a>
   ${v.srt?`<a href="/srt/${encodeURIComponent(v.file.replace(/\.mp4$/,'.srt'))}"><button class="small">Subtitles .srt</button></a>`:''}
   ${v.script?`<button class="small" data-a="load" data-f="${esc(v.file)}">Load script</button>`:''}
   <button class="small" data-a="rename" data-f="${esc(v.file)}">Rename</button>
   <button class="small danger" data-a="delete" data-f="${esc(v.file)}">Delete</button></div></div>`).join('')
   : (lib.length ? 'No match.' : 'No videos yet.');
  $('list').querySelectorAll('button[data-a]').forEach(b => b.onclick = () => libAction(b.dataset.a, b.dataset.f));
}
$('search').oninput = drawList;
async function post(url, body){ const r = await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}); return r.json(); }
async function libAction(a, f){
  if(a==='play') return show(f, true, true);
  if(a==='load'){ const m = await (await fetch('/meta/'+encodeURIComponent(f))).json(); if(m.error) return alert(m.error);
    if(m.mode==='cartoon'){ document.querySelector('.tab[data-tab=cartoon]').click(); $('cscript').value=m.script; $('cname').value=m.name||'my-cartoon';
      ['language:clang','size:csize','background:cbg','animation:canim','kind:ckind','character_style:ccharstyle','music:cmusic'].forEach(p=>{const [k,id]=p.split(':'); if(m[k]!==undefined) $(id).value=m[k];});
      cast = Object.fromEntries(Object.entries(m.cast||{}).map(([name,value])=>[name,{...value,changed:true}]));
      $('castbox').hidden=true;
      logoPath=m.logo||''; musicPath=m.music_file||'';
      $('logoname').textContent=logoPath ? logoPath.split(/[\\/]/).pop() : 'No logo';
      $('musicname').textContent=musicPath ? musicPath.split(/[\\/]/).pop() : '';
      $('intro').value=m.intro||''; $('outro').value=m.outro||''; saveSettings(); }
    else { document.querySelector('.tab[data-tab=slides]').click(); $('script').value=m.script;
      ['name:name','rate:rate','size:size','theme:theme'].forEach(p=>{const [k,id]=p.split(':'); if(m[k]!==undefined) $(id).value=m[k];});
      if(m.voice){ if(![...$('voice').options].some(o=>o.value===m.voice)) $('voice').add(new Option(m.voice,m.voice)); $('voice').value=m.voice; }
      $('tc').value=m.title_card===false?'0':'1'; }
    return; }
  if(a==='rename'){ const to = prompt('New name for '+f, f.replace(/\.mp4$/,'')); if(!to) return;
    const d = await post('/library/rename',{file:f,to}); if(d.error) alert(d.error); return refreshList(); }
  if(a==='delete'){ if(!confirm('Delete '+f+' (and its subtitles)? This cannot be undone.')) return;
    const d = await post('/library/delete',{file:f}); if(d.error) alert(d.error); $('result').innerHTML=''; return refreshList(); }
}
function show(f, hasSrt=true, autoplay=false){
  const srt = f.replace(/\.mp4$/,'.srt');
  $('result').innerHTML = `<video controls src="/video/${encodeURIComponent(f)}"></video>
    <div class="actions"><a href="/video/${encodeURIComponent(f)}?dl=1"><button>Download MP4</button></a>
    ${hasSrt ? `<a href="/srt/${encodeURIComponent(srt)}"><button>Subtitles .srt</button></a>` : ''}
    <span class="hint">Saved in output/${esc(f)}</span></div>`;
  if(autoplay){
    const video=$('result').querySelector('video');
    const started=video.play();
    if(started && started.catch) started.catch(()=>{ $('stagetxt').textContent='Use the video controls to start playback.'; });
  }
}

$('img').onclick = () => $('file').click();
$('file').onchange = async () => {
  const f = $('file').files[0]; if(!f) return;
  const d = await upload(f); $('file').value='';
  if(d.error){ $('status').textContent = d.error; return; }
  const ta = $('script'), p = ta.selectionStart, line = `[image: ${d.path}]\n`;
  ta.value = ta.value.slice(0,p) + line + ta.value.slice(p); ta.focus();
  ta.selectionStart = ta.selectionEnd = p + line.length;
};

// ---------------- progress
function fmtEta(s){ if(s==null) return ''; if(s<60) return 'about '+Math.max(1,s)+' s left'; return 'about '+Math.round(s/60)+' min left'; }
function setProgress(pct, stage, eta){ $('barfill').style.width = (pct||0)+'%'; $('stagetxt').textContent = stage||''; $('eta').textContent = fmtEta(eta); }
let activeJobId = null;
let activePoll = null;
const ACTIVE_JOB_KEY = 's2v.activeJob';
function rememberJob(id, buttonId){
  activeJobId=id;
  try { localStorage.setItem(ACTIVE_JOB_KEY, JSON.stringify({id, buttonId})); } catch(e) {}
}
function forgetJob(){
  activeJobId=null;
  try { localStorage.removeItem(ACTIVE_JOB_KEY); } catch(e) {}
}
$('canceljob').onclick = async () => {
  if(!activeJobId) return;
  $('canceljob').disabled = true; $('stagetxt').textContent = 'Cancelling…';
  try { const r=await fetch('/cancel/'+activeJobId,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    const d=await r.json(); if(d.error){ $('stagetxt').textContent=d.error; $('canceljob').disabled=false; }
  } catch(e) { $('stagetxt').textContent='Could not request cancellation: '+e; $('canceljob').disabled=false; }
};
function watchJob(jobId, btn){
  if(activePoll) clearInterval(activePoll);
  rememberJob(jobId, btn.id);
  btn.disabled=true; $('canceljob').hidden=false; $('canceljob').disabled=false;
  setProgress(1,'Restoring render status');
  let failures = 0;
  const stop = () => { if(activePoll) clearInterval(activePoll); activePoll=null; };
  const poll = async () => {
      try {
      const response = await fetch('/status/'+jobId);
      if(response.status===404){
        stop(); forgetJob(); $('canceljob').hidden=true; btn.disabled=false;
        setProgress(0,'Render status is no longer available');
        $('log').textContent='This job is no longer in the render history.';
        return;
      }
      if(!response.ok) throw new Error('Job status is unavailable.');
      const s = await response.json(); failures = 0;
      $('log').textContent = (s.log||[]).join('\n') || (s.state==='queued' ? 'Waiting in queue...' : 'Working...'); $('log').scrollTop = 1e9;
      setProgress(s.pct, s.stage, s.eta);
      if(s.state==='done'){ stop(); forgetJob(); $('canceljob').hidden=true; btn.disabled=false; setProgress(100,'Done - '+s.file); show(s.file,s.srt); refreshList(); }
      if(s.state==='error'){ stop(); forgetJob(); btn.disabled=false; setProgress(0,'Error');
        $('canceljob').hidden=true;
        $('stagetxt').innerHTML = '<span class="err">Error: '+esc(s.error)+'</span>';
        $('log').innerHTML += '\n<span class="err">Error: '+esc(s.error)+'</span>'; }
      if(s.state==='cancelled'){ stop(); forgetJob(); $('canceljob').hidden=true; btn.disabled=false; setProgress(0,'Cancelled'); $('log').textContent=s.error||'Job cancelled.'; }
      } catch(e) { if(++failures >= 8){ stop(); activeJobId=null; $('canceljob').hidden=true; btn.disabled=false; setProgress(0,'Status unavailable'); $('log').textContent=String(e); } }
  };
  poll(); activePoll=setInterval(poll,1000);
}
function startJob(body, btn){
  btn.disabled = true; $('result').innerHTML=''; $('log').textContent='Starting...'; setProgress(1,'Starting');
  fetch('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  .then(r=>r.json()).then(d=>{
    if(d.error){ $('log').innerHTML = '<span class="err">'+esc(d.error)+'</span>'; setProgress(0,d.error); btn.disabled=false; return; }
    watchJob(d.job, btn);
  }).catch(e=>{ forgetJob(); $('canceljob').hidden=true; btn.disabled=false; setProgress(0,'Could not submit job'); $('log').textContent=String(e); });
}
function castChanges(){ const out={}; Object.entries(cast).forEach(([n,c])=>{ if(c.changed) out[n]={type:c.type, voice:c.voice, appearance:c.appearance||{}}; }); return out; }
function cartoonBody(){ return {mode:'cartoon', name:$('cname').value, script:$('cscript').value, language:$('clang').value,
  size:$('csize').value, background:$('cbg').value, kind:$('ckind').value, music:$('cmusic').value, music_file:musicPath,
  animation:$('canim').value, character_style:$('ccharstyle').value, cast:castChanges(), logo:logoPath,
  intro:$('intro').value, outro:$('outro').value}; }
$('go').onclick = () => startJob({name:$('name').value, script:$('script').value, voice:$('voice').value,
  rate:$('rate').value, size:$('size').value, theme:$('theme').value, title_card:$('tc').value==='1'}, $('go'));
$('cgo').onclick = () => startJob(cartoonBody(), $('cgo'));
function drawCast(){
  const names = Object.keys(cast);
  $('castbox').hidden = !names.length;
  const lv = voices.filter(v => v.locale===castLang);
  const other = voices.filter(v => v.locale!==castLang && /-IN$|en-US|en-GB/.test(v.locale));
  const vopt = (sel) => `<option value="">Automatic</option>` + [...lv, ...other].map(v=>`<option value="${v.name}" ${v.name===sel?'selected':''}>${v.name.replace('Neural','')} (${v.gender})</option>`).join('');
  const appearanceEditor = n => {
    const c=cast[n], a=c.appearance||{};
    const colors=['shirt','pants','skin','hair'].map(k=>`<label>${esc(k)}<input type="color" data-n="${esc(n)}" data-appearance="${k}" value="${esc(a[k]||'#808080')}"></label>`).join('');
    const select=(key,label,values)=>`<label>${label}<select data-n="${esc(n)}" data-appearance="${key}">${values.map(v=>`<option value="${esc(v)}" ${a[key]===v?'selected':''}>${esc(v)}</option>`).join('')}</select></label>`;
    return `<details><summary>Appearance</summary><div class="row">${colors}${select('hairstyle','Hairstyle',(castLooks.hair||{})[c.type]||['short'])}${select('outfit','Outfit',(castLooks.outfit||{})[c.type]||['uniform'])}${select('glasses','Glasses',['no','yes'])}${select('hat','Hat',[...new Set(['none',a.hat||'none','red','blue','green','yellow'])])}</div></details>`;
  };
  $('casttable').innerHTML = names.map(n=>`<tr><td>${esc(n)}</td><td><select data-n="${esc(n)}" data-k="type">${castTypes.map(t=>`<option ${t===cast[n].type?'selected':''}>${t}</option>`).join('')}</select></td>
    <td><select data-n="${esc(n)}" data-k="voice">${vopt(cast[n].voice)}</select>${appearanceEditor(n)}</td></tr>`).join('');
  $('casttable').querySelectorAll('select,input').forEach(s => s.onchange = () => { const c=cast[s.dataset.n];
    if(s.dataset.appearance){ c.appearance=c.appearance||{}; c.appearance[s.dataset.appearance]=s.value; }
    else c[s.dataset.k]=s.value;
    c.changed=true; });
}
$('cprev').onclick = async () => {
  $('cprev').disabled = true; setProgress(5, $('cbg').value!=='drawn' ? 'Reading the script and painting the first background (about 10 seconds)...' : 'Reading the script...');
  try{
    const d = await post('/cartoon/preview', cartoonBody());
    if(d.error){ $('log').innerHTML = '<span class="err">'+esc(d.error)+'</span>'; setProgress(0,'Error: '+d.error); return; }
    $('result').innerHTML = '<div id="preview"><img src="'+d.image+'"></div>';
    const keep = castChanges();
    cast = {}; Object.entries(d.cast).forEach(([n,c])=>{ cast[n] = {...c,changed:!!keep[n]}; });
    castTypes = d.types; castLooks = d.looks||{}; castLang = d.language; drawCast();
    setProgress(100, (d.style==='poem' ? 'Read as a poem. ' : '') + 'Preview ready.' +
      ($('cbg').value!=='drawn' ? ' The scene pictures are being painted now, so Create will be faster.' : ''));
    $('log').textContent = 'Characters: ' + (Object.entries(d.cast).map(([n,c])=>n+' ('+c.type+')').join(', ')||'none (narrator only)') + (d.notes.length ? '\nNotes:\n- '+d.notes.join('\n- ') : '');
    $('utext').value = d.understood; $('understood').hidden = false;
  } catch(e){ $('log').innerHTML = '<span class="err">'+esc(e)+'</span>'; }
  finally { $('cprev').disabled = false; }
};
$('uedit').onclick = () => { $('cscript').value = $('utext').value; $('clang').value = 'auto'; $('cscript').focus(); };
document.querySelectorAll('.tab').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x===b));
  $('tab-cartoon').hidden = b.dataset.tab !== 'cartoon';
  $('tab-slides').hidden = b.dataset.tab !== 'slides';
});
function restoreActiveJob(){
  try {
    const saved=JSON.parse(localStorage.getItem(ACTIVE_JOB_KEY)||'null');
    if(saved && typeof saved.id==='string'){
      const btn=$(saved.buttonId) || $('go');
      $('stagetxt').textContent='Restoring render status…';
      watchJob(saved.id, btn);
    }
  } catch(e) { forgetJob(); }
}
loadSettings(); loadTemplates(); loadVoices(); refreshList(); restoreActiveJob();
</script></body></html>"""


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    _initialize_job_store()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = "http://localhost:%d" % PORT
    print("Script to Video is running at %s  (Ctrl+C to stop)" % url)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
