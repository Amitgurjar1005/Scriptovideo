#!/usr/bin/env python3
"""Local web app for script2video. Run:  ./run.sh   then open http://localhost:8765"""
import json
import os
import re
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

import base64
import io

import cartoon
import script2video as s2v

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "output")
UPLOAD_DIR = os.path.join(HERE, "uploads")
HOST, PORT = "127.0.0.1", int(os.environ.get("PORT", "8765"))
JOBS = {}
_voice_cache = []


def safe_name(name):
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "video"
    return name[:60]


def run_job(job_id, data):
    job = JOBS[job_id]

    def log(msg):
        job["log"].append(msg)

    try:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        fname = "%s_%s.mp4" % (safe_name(data.get("name") or "video"), stamp)
        out = os.path.join(OUT_DIR, fname)
        if data.get("mode") == "cartoon":
            size = data.get("size") if data.get("size") in cartoon.SIZES else "720p"
            cartoon.build_cartoon(data["script"], out, size=size, language=data.get("language") or None,
                                  progress=log, bg_mode="ai" if data.get("background") == "ai" else "drawn")
        else:
            s2v.build_video(data["script"], out, voice=data.get("voice") or s2v.DEFAULT_VOICE,
                            rate=data.get("rate") or "+0%", size=data.get("size") or "1080p",
                            theme=data.get("theme") or "dark",
                            title_card=bool(data.get("title_card", True)), progress=log)
        job.update(state="done", file=fname)
    except Exception as e:
        traceback.print_exc()
        job.update(state="error", error=str(e))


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

    def _file(self, path, ctype):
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
                    _voice_cache = s2v.list_voices()
                self._json(_voice_cache)
            except Exception as e:
                self._json({"error": "Could not load voices (internet needed): %s" % e}, 502)
        elif u.path.startswith("/status/"):
            job = JOBS.get(u.path.split("/")[-1])
            self._json(job or {"state": "missing"}, 200 if job else 404)
        elif u.path == "/videos":
            files = sorted((f for f in os.listdir(OUT_DIR) if f.endswith(".mp4")),
                           key=lambda f: os.path.getmtime(os.path.join(OUT_DIR, f)), reverse=True)
            self._json(files[:30])
        elif u.path.startswith("/video/"):
            name = os.path.basename(unquote(u.path[len("/video/"):]))
            path = os.path.join(OUT_DIR, name)
            if name.endswith(".mp4") and os.path.isfile(path):
                self._file(path, "video/mp4")
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > 50 * 1024 * 1024:
            return self._json({"error": "too large (max 50 MB)"}, 413)
        raw = self.rfile.read(length)
        if u.path == "/generate":
            try:
                data = json.loads(raw.decode("utf-8"))
            except ValueError:
                return self._json({"error": "bad request"}, 400)
            if not (data.get("script") or "").strip():
                return self._json({"error": "Script is empty"}, 400)
            job_id = uuid.uuid4().hex[:10]
            JOBS[job_id] = {"state": "running", "log": [], "file": None, "error": None}
            threading.Thread(target=run_job, args=(job_id, data), daemon=True).start()
            self._json({"job": job_id})
        elif u.path == "/cartoon/preview":
            try:
                data = json.loads(raw.decode("utf-8"))
                size = data.get("size") if data.get("size") in cartoon.SIZES else "720p"
                img, plan = cartoon.preview(data.get("script") or "", size, video_lang=data.get("language") or "auto",
                                            bg_mode="ai" if data.get("background") == "ai" else "drawn")
            except Exception as e:
                traceback.print_exc()
                return self._json({"error": str(e)}, 400)
            buf = io.BytesIO()
            img.save(buf, "PNG")
            self._json({"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                        "understood": plan["understood"], "notes": plan["warnings"],
                        "cast": {n: c["type"] for n, c in plan["characters"].items()}})
        elif u.path == "/upload":
            orig = parse_qs(u.query).get("name", ["image.png"])[0]
            ext = os.path.splitext(orig)[1].lower()
            if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
                return self._json({"error": "only image files"}, 400)
            path = os.path.join(UPLOAD_DIR, uuid.uuid4().hex[:8] + "_" + safe_name(orig))
            with open(path, "wb") as f:
                f.write(raw)
            self._json({"path": path})
        else:
            self.send_error(404)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Script to Video</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#f4f6fa;--card:#fff;--ink:#1b2333;--muted:#667085;--line:#dde3ec;--accent:#1e6edc}
*{box-sizing:border-box} body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{padding:18px 28px;border-bottom:1px solid var(--line);background:var(--card)} h1{margin:0;font-size:20px}
header p{margin:2px 0 0;color:var(--muted);font-size:13px}
main{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:20px;padding:20px 28px;max-width:1400px}
@media(max-width:900px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px}
label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin:10px 0 4px;text-transform:uppercase;letter-spacing:.03em}
textarea,input,select{width:100%;font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:7px;background:#fff;color:var(--ink)}
textarea{min-height:380px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13.5px;resize:vertical}
.row{display:grid;grid-template-columns:repeat(4,1fr);gap:10px} @media(max-width:700px){.row{grid-template-columns:1fr 1fr}}
button{font:inherit;font-weight:600;padding:10px 18px;border-radius:7px;border:1px solid var(--line);background:#fff;cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)} button:disabled{opacity:.55;cursor:default}
.actions{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap;align-items:center}
.hint{font-size:12.5px;color:var(--muted)} code{background:#eef2f8;padding:1px 5px;border-radius:4px}
#log{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;background:#0f1522;color:#cfe0ff;border-radius:7px;padding:10px;min-height:90px;white-space:pre-wrap;margin-top:10px}
video{width:100%;border-radius:8px;background:#000;margin-top:10px}
#list a{display:block;padding:4px 0;color:var(--accent);text-decoration:none;font-size:13.5px} #list a:hover{text-decoration:underline}
.err{color:#b42318}
.tabs{display:flex;gap:6px;margin-top:12px} .tab{padding:7px 16px;border-radius:999px;border:1px solid var(--line);background:#fff;font-weight:600;font-size:14px}
.tab.on{background:var(--ink);color:#fff;border-color:var(--ink)}
#preview img{width:100%;border-radius:8px;margin-top:10px;border:1px solid var(--line)}
details.help{margin-top:12px;font-size:13px} details.help summary{cursor:pointer;font-weight:600}
details.help table{border-collapse:collapse;margin-top:6px;width:100%} details.help td{padding:4px 6px;border-top:1px solid var(--line);vertical-align:top}
details.help td:first-child{white-space:nowrap;color:var(--muted);font-weight:600}
</style></head><body>
<header><h1>Script to Video</h1><p>Write a script and get an MP4 with voices: simple slides, or an animated cartoon with characters.</p>
<div class="tabs"><button class="tab on" data-tab="cartoon">Cartoon video</button><button class="tab" data-tab="slides">Slides video</button></div></header>
<main>
<section class="card" id="tab-cartoon">
  <label for="cname">Video name</label><input id="cname" value="my-cartoon">
  <label for="cscript">Your script or story</label>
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
  <p class="hint">Just paste your script, in English or Hindi. Any style works: a story with quotes, <code>Name: line</code> dialogue, or a screenplay.
The app works out the characters, scenes, feelings and actions by itself. Click <b>Preview</b> to see what it understood.</p>
  <details class="help"><summary>Want more control? (optional)</summary>
  <table>
   <tr><td>Characters</td><td><code>character: NAME, type, shirt=blue, skin=tan, hair=black</code><br>Types: man, woman, boy, girl, grandpa, grandma, officer · Skin: light, medium, tan, brown, dark · Colours: red, blue, green, yellow, orange, purple, pink, teal, navy, gray, black, white or #hex</td></tr>
   <tr><td>Scenes</td><td><code>scene: park | a sunny park with a lake</code> — the text after | is what the AI background draws. Drawings: park, street, parking, city, office, home, classroom, night, hospital, shop, kitchen, restaurant, village, beach, forest, busstop. Add names to put silent characters on stage: <code>scene: home, RAVI, MINU</code></td></tr>
   <tr><td>Feelings</td><td>(happy) (sad) (angry) (surprised) (think) (laugh) — put them in a line to override the guess</td></tr>
   <tr><td>Actions</td><td>(wave) (jump) (point)</td></tr>
   <tr><td>Voices</td><td>per character: <code>voice=en-IN-NeerjaNeural, pitch=+10Hz, rate=-10%</code></td></tr>
  </table></details>
  <div class="row">
    <div><label for="clang">Video language</label><select id="clang"><option value="auto">Same as script</option><option value="en">English</option><option value="hi">Hindi (हिंदी)</option></select></div>
    <div><label for="cbg">Background</label><select id="cbg"><option value="ai">AI picture from the script (free, online)</option><option value="drawn">Built-in drawing (offline)</option></select></div>
    <div><label for="csize">Format</label><select id="csize"><option value="720p">720p (16:9)</option><option value="1080p">1080p (16:9, slower)</option><option value="vertical">Vertical 9:16 (Reels/Shorts)</option></select></div>
  </div>
  <div class="actions">
    <button id="cprev">Preview</button>
    <button class="primary" id="cgo">Create cartoon</button>
    <span class="hint" id="cstatus">Preview shows what the app understood and one frame. If the script and video languages differ, the dialogue is translated.</span>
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
  </div>
  <div class="row">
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
  <div id="log">Ready.</div>
  <div id="result"></div>
  <div id="understood" hidden>
    <p style="margin:16px 0 4px"><strong>What the app understood</strong> <span class="hint">— characters, scenes, (feelings) and (actions)</span></p>
    <textarea id="utext" style="min-height:220px" readonly></textarea>
    <div class="actions"><button id="uedit">Edit this version</button><span class="hint">Copies it into the script box so you can fix anything.</span></div>
  </div>
  <p style="margin-top:18px"><strong>Your videos</strong></p>
  <div id="list" class="hint">No videos yet.</div>
</section>
</main>
<script>
const $ = id => document.getElementById(id);
let voices = [];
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

async function refreshList(){
  const files = await (await fetch('/videos')).json();
  $('list').innerHTML = files.length ? files.map(f=>`<a href="#" data-f="${f}">${f}</a>`).join('') : 'No videos yet.';
  $('list').querySelectorAll('a').forEach(a=>a.onclick=e=>{e.preventDefault();show(a.dataset.f)});
}
function show(f){
  $('result').innerHTML = `<video controls src="/video/${encodeURIComponent(f)}"></video>
    <div class="actions"><a href="/video/${encodeURIComponent(f)}" download="${f}"><button>Download MP4</button></a>
    <span class="hint">Saved in output/${f}</span></div>`;
}

$('img').onclick = () => $('file').click();
$('file').onchange = async () => {
  const f = $('file').files[0]; if(!f) return;
  const r = await fetch('/upload?name='+encodeURIComponent(f.name), {method:'POST', body:f});
  const d = await r.json(); $('file').value='';
  if(d.error){ $('status').textContent = d.error; return; }
  const ta = $('script'), p = ta.selectionStart, line = `[image: ${d.path}]\n`;
  ta.value = ta.value.slice(0,p) + line + ta.value.slice(p); ta.focus();
  ta.selectionStart = ta.selectionEnd = p + line.length;
};

function startJob(body, btn){
  btn.disabled = true; $('result').innerHTML=''; $('log').textContent='Starting...';
  fetch('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  .then(r=>r.json()).then(d=>{
    if(d.error){ $('log').innerHTML = '<span class="err">'+d.error+'</span>'; btn.disabled=false; return; }
    const t = setInterval(async ()=>{
      const s = await (await fetch('/status/'+d.job)).json();
      $('log').textContent = s.log.join('\n') || 'Working...';
      if(s.state==='done'){ clearInterval(t); btn.disabled=false; show(s.file); refreshList(); }
      if(s.state==='error'){ clearInterval(t); btn.disabled=false;
        $('log').innerHTML += '\n<span class="err">Error: '+s.error.replace(/</g,'&lt;')+'</span>'; }
    }, 1000);
  });
}
$('go').onclick = () => startJob({name:$('name').value, script:$('script').value, voice:$('voice').value,
  rate:$('rate').value, size:$('size').value, theme:$('theme').value, title_card:$('tc').value==='1'}, $('go'));
$('cgo').onclick = () => startJob({mode:'cartoon', name:$('cname').value, script:$('cscript').value,
  language:$('clang').value, size:$('csize').value, background:$('cbg').value}, $('cgo'));
$('cprev').onclick = async () => {
  $('cprev').disabled = true; $('log').textContent = $('cbg').value==='ai' ? 'Reading the script and painting the first background (about 10 seconds)...' : 'Reading the script...';
  try{
    const r = await fetch('/cartoon/preview',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({script:$('cscript').value, size:$('csize').value, language:$('clang').value, background:$('cbg').value})});
    const d = await r.json();
    if(d.error){ $('log').innerHTML = '<span class="err">'+d.error.replace(/</g,'&lt;')+'</span>'; return; }
    $('result').innerHTML = '<div id="preview"><img src="'+d.image+'"></div>';
    const cast = Object.entries(d.cast).map(([n,t])=>n+' ('+t+')').join(', ');
    $('log').textContent = 'Characters: ' + cast + (d.notes.length ? '\nNotes:\n- '+d.notes.join('\n- ') : '');
    $('utext').value = d.understood; $('understood').hidden = false;
  } catch(e){ $('log').innerHTML = '<span class="err">'+e+'</span>'; }
  finally { $('cprev').disabled = false; }
};
$('uedit').onclick = () => { $('cscript').value = $('utext').value; $('clang').value = 'auto'; $('cscript').focus(); };
document.querySelectorAll('.tab').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x===b));
  $('tab-cartoon').hidden = b.dataset.tab !== 'cartoon';
  $('tab-slides').hidden = b.dataset.tab !== 'slides';
});
loadVoices(); refreshList();
</script></body></html>"""


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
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
