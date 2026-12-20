#!/usr/bin/env python3
"""
script2video - turn a text script into an MP4 video with a voiceover.

Pipeline:  script -> scenes -> sentences -> (voice per sentence + slide per sentence)
           -> one clip per sentence -> joined into a single MP4.

Script format (plain text):

    title: My Video Title            <- optional, shown and spoken as an opening card
    voice: en-US-AriaNeural          <- optional, overrides --voice

    ## First scene heading
    Narration for this scene. Each sentence becomes one caption.
    [image: /path/to/picture.png]    <- optional picture shown in this scene

    ## Second scene heading
    More narration...

If there are no "##" headings, every blank-line-separated paragraph is a scene.
"""
import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

DEFAULT_VOICE = "en-US-AriaNeural"
SIZES = {"1080p": (1920, 1080), "720p": (1280, 720), "vertical": (1080, 1920), "square": (1080, 1080)}
THEMES = {
    "dark":  {"bg_top": (18, 24, 38), "bg_bottom": (32, 48, 78), "heading": (255, 255, 255),
              "text": (235, 238, 245), "caption_bg": (0, 0, 0, 150), "accent": (90, 160, 255)},
    "light": {"bg_top": (248, 249, 252), "bg_bottom": (222, 230, 242), "heading": (20, 30, 50),
              "text": (255, 255, 255), "caption_bg": (20, 30, 50, 190), "accent": (30, 110, 220)},
}
_WINDOWS_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
FONT_CANDIDATES = {
    "bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
             os.path.join(_WINDOWS_FONTS, "arialbd.ttf"),
             os.path.join(_WINDOWS_FONTS, "segoeuib.ttf"),
             os.path.join(_WINDOWS_FONTS, "NirmalaB.ttf")],
    "regular": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/System/Library/Fonts/PingFang.ttc",
                os.path.join(_WINDOWS_FONTS, "arial.ttf"),
                os.path.join(_WINDOWS_FONTS, "segoeui.ttf"),
                os.path.join(_WINDOWS_FONTS, "Nirmala.ttf"),
                os.path.join(_WINDOWS_FONTS, "msyh.ttc"),
                os.path.join(_WINDOWS_FONTS, "malgun.ttf")],
}
FPS = 25
PAUSE_AFTER_SENTENCE = 0.35   # seconds of silence after each sentence
PAUSE_AFTER_SCENE = 0.6       # extra hold at the end of a scene


# --------------------------------------------------------------------------- parsing
def parse_script(text, base_dir="."):
    """Return (meta dict, list of scenes). Scene = {heading, text, image}."""
    meta, body = {}, []
    for line in text.splitlines():
        m = re.match(r"^\s*(title|voice|rate)\s*:\s*(.+)$", line, re.I)
        if m and not body:
            meta[m.group(1).lower()] = m.group(2).strip()
        else:
            body.append(line)
    body_text = "\n".join(body).strip()

    if re.search(r"^\s*##\s+", body_text, re.M):
        blocks = re.split(r"^\s*##\s+", body_text, flags=re.M)
        raw = []
        for b in blocks:
            if not b.strip():
                continue
            heading, _, rest = b.partition("\n")
            raw.append((heading.strip(), rest))
    else:
        raw = [("", p) for p in re.split(r"\n\s*\n", body_text) if p.strip()]

    scenes = []
    for heading, rest in raw:
        image = None
        im = re.search(r"\[image:\s*(.+?)\]", rest, re.I)
        if im:
            image = os.path.expanduser(im.group(1).strip())
            if not os.path.isabs(image):
                image = os.path.join(base_dir, image)
            if not os.path.exists(image):
                print("  ! image not found: %s" % image, file=sys.stderr)
            rest = rest.replace(im.group(0), "")
        narration = " ".join(rest.split())
        if heading or narration:
            scenes.append({"heading": heading, "text": narration, "image": image})
    return meta, scenes


def split_sentences(text, max_len=170):
    """Split narration into caption-sized chunks (sentences, long ones split at commas)."""
    parts = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
    out = []
    for s in parts:
        while len(s) > max_len:
            cut = max(s.rfind(", ", 0, max_len), s.rfind("; ", 0, max_len))
            if cut < max_len // 3:
                cut = s.rfind(" ", 0, max_len)
            if cut <= 0:
                break
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            out.append(s)
    return out


# --------------------------------------------------------------------------- voice
async def _tts(text, voice, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(path)


async def _tts_many(jobs, voice, rate, limit=2):
    sem = asyncio.Semaphore(limit)

    async def one(text, path):
        async with sem:
            last = None
            for attempt in range(6):
                try:
                    await _tts(text, voice, rate, path)
                    if os.path.getsize(path) > 0:
                        return
                except Exception as e:
                    last = e
                await asyncio.sleep(2 * (attempt + 1))
            raise RuntimeError("The voice service did not return audio for \"%s\" (voice %s) after 6 tries: %s. "
                               "Check the internet connection and try again." % (text[:60], voice, last))

    await asyncio.gather(*(one(t, p) for t, p in jobs))


def list_voices(filter_text=""):
    import edge_tts
    voices = asyncio.run(edge_tts.list_voices())
    f = filter_text.lower()
    return sorted(
        [{"name": v["ShortName"], "gender": v.get("Gender", ""), "locale": v.get("Locale", "")}
         for v in voices if f in v["ShortName"].lower() or f in v.get("Locale", "").lower()],
        key=lambda v: v["name"])


# --------------------------------------------------------------------------- drawing
_font_cache = {}


def _font_for_text(kind, text):
    """Find a font file that has the letters used in `text` (Hindi, Tamil, Arabic, ...)."""
    # first real letter of a non-Latin script (skip emoji, flags and symbols, which would pick an emoji font)
    ch = next((c for c in text if ord(c) > 0x24F and c.isalpha()), None)
    key = (kind, ch and ord(ch))
    if key in _font_cache:
        return _font_cache[key]
    path = None
    if ch and shutil.which("fc-match"):
        style = ":bold" if kind == "bold" else ""
        try:
            out = subprocess.run(["fc-match", "-f", "%{file}", "sans%s:charset=%x" % (style, ord(ch))],
                                 stdout=subprocess.PIPE, universal_newlines=True, timeout=5).stdout.strip()
            if out and os.path.exists(out):
                path = out
        except Exception:
            pass
    if not path:
        path = next((p for p in FONT_CANDIDATES[kind] if os.path.exists(p)), None)
    _font_cache[key] = path
    return path


def _font(kind, size, text=""):
    path = _font_for_text(kind, text)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


def _text_w(draw, text, font):
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if _text_w(draw, trial, font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _background(size, theme):
    w, h = size
    top, bot = theme["bg_top"], theme["bg_bottom"]
    grad = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(h - 1, 1)
        grad.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return grad.resize((w, h))


def render_frame(path, size, theme, heading="", caption="", image=None, is_title=False, footer=""):
    w, h = size
    scale = min(w, h) / 1080
    img = _background(size, theme).convert("RGBA")
    draw = ImageDraw.Draw(img)
    margin = int(90 * scale)

    if is_title:
        f = _font("bold", int(96 * scale), heading)
        lines = _wrap(draw, heading, f, w - 2 * margin)
        lh = int(f.size * 1.2)
        y = (h - lh * len(lines)) // 2 - int(40 * scale)
        for ln in lines:
            draw.text(((w - _text_w(draw, ln, f)) // 2, y), ln, font=f, fill=theme["heading"])
            y += lh
        bar_w = int(220 * scale)
        draw.rectangle([(w - bar_w) // 2, y + int(25 * scale), (w + bar_w) // 2, y + int(35 * scale)],
                       fill=theme["accent"])
        if footer:
            ff = _font("regular", int(40 * scale), footer)
            draw.text(((w - _text_w(draw, footer, ff)) // 2, y + int(70 * scale)), footer, font=ff,
                      fill=theme["heading"])
        img.convert("RGB").save(path)
        return

    # caption box (bottom)
    cap_font = _font("regular", int(46 * scale), caption)
    cap_lines = _wrap(draw, caption, cap_font, w - 2 * margin - int(60 * scale)) if caption else []
    cap_lh = int(cap_font.size * 1.35)
    cap_h = cap_lh * len(cap_lines) + int(50 * scale) if cap_lines else 0
    cap_top = h - margin // 2 - cap_h

    has_pic = bool(image and os.path.exists(image))

    # no picture: heading large in the centre of the free area
    if heading and not has_pic:
        hf = _font("bold", int(84 * scale), heading)
        lines = _wrap(draw, heading, hf, w - 2 * margin)[:3]
        lh = int(hf.size * 1.22)
        area_bottom = cap_top if cap_lines else h
        y = (area_bottom - lh * len(lines)) // 2 - int(10 * scale)
        for ln in lines:
            draw.text(((w - _text_w(draw, ln, hf)) // 2, y), ln, font=hf, fill=theme["heading"])
            y += lh
        bar_w = int(160 * scale)
        draw.rectangle([(w - bar_w) // 2, y + int(18 * scale), (w + bar_w) // 2, y + int(27 * scale)],
                       fill=theme["accent"])
        heading = ""

    # heading (top, when there is a picture)
    content_top = margin // 2
    if heading:
        hf = _font("bold", int(64 * scale), heading)
        hy = int(60 * scale)
        for ln in _wrap(draw, heading, hf, w - 2 * margin)[:2]:
            draw.text((margin, hy), ln, font=hf, fill=theme["heading"])
            hy += int(hf.size * 1.2)
        draw.rectangle([margin, hy + int(10 * scale), margin + int(140 * scale), hy + int(18 * scale)],
                       fill=theme["accent"])
        content_top = hy + int(50 * scale)

    # picture (middle)
    if has_pic:
        try:
            pic = Image.open(image).convert("RGBA")
            box_w, box_h = w - 2 * margin, max(cap_top - content_top - int(30 * scale), 50)
            pic.thumbnail((box_w, box_h), Image.LANCZOS)
            img.alpha_composite(pic, ((w - pic.width) // 2, content_top + (box_h - pic.height) // 2))
        except Exception as e:  # bad image should not kill the whole video
            print("  ! could not use image %s: %s" % (image, e), file=sys.stderr)

    if cap_lines:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rounded_rectangle([margin, cap_top, w - margin, cap_top + cap_h], radius=int(22 * scale),
                             fill=theme["caption_bg"])
        img = Image.alpha_composite(img, overlay)
        draw = ImageDraw.Draw(img)
        y = cap_top + int(25 * scale)
        for ln in cap_lines:
            draw.text(((w - _text_w(draw, ln, cap_font)) // 2, y), ln, font=cap_font, fill=theme["text"])
            y += cap_lh
    img.convert("RGB").save(path)


# --------------------------------------------------------------------------- video
def _run(cmd, cancel_check=None):
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        proc = subprocess.Popen(cmd, stdout=stdout, stderr=stderr)
        try:
            while proc.poll() is None:
                if cancel_check and cancel_check():
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    raise InterruptedError("Render cancelled")
                time.sleep(0.1)
            stdout.seek(0)
            stderr.seek(0)
            out = stdout.read().decode(errors="replace")
            err = stderr.read().decode(errors="replace")
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            raise
    if proc.returncode != 0:
        raise RuntimeError("Command failed: %s\n%s" % (" ".join(cmd[:4]), err[-1500:]))
    return out


def audio_duration(path, cancel_check=None):
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", path], cancel_check)
    return float(out.strip())


def make_clip(frame, audio, out, hold, cancel_check=None):
    dur = audio_duration(audio, cancel_check) + hold
    _run(["ffmpeg", "-y", "-loglevel", "error",
          "-loop", "1", "-framerate", str(FPS), "-i", frame, "-i", audio,
          "-af", "apad", "-t", "%.3f" % dur,
          "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
          "-r", str(FPS), "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "160k", out], cancel_check)
    return dur


def concat(clips, out, workdir, cancel_check=None):
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w") as f:
        for c in clips:
            f.write("file '%s'\n" % c.replace("'", "'\\''"))
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
          "-c", "copy", "-movflags", "+faststart", out], cancel_check)


def build_video(script_text, output, voice=None, rate="+0%", size="1080p", theme="dark",
                title_card=True, keep_temp=False, progress=print, base_dir=".", cancel_check=None):
    """Main entry point. Returns path of the MP4."""
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError("%s is not installed" % tool)
    meta, scenes = parse_script(script_text, base_dir)
    if not scenes:
        raise ValueError("The script is empty - nothing to turn into video.")
    voice = meta.get("voice") or voice or DEFAULT_VOICE
    rate = meta.get("rate") or rate
    if not re.match(r"^[+-]\d+%$", rate):
        raise ValueError("rate must look like +10% or -15%")
    dims, colors = SIZES[size], THEMES[theme]

    # Build the list of segments: (heading, caption, image, spoken text, is_title, hold)
    segs = []
    title = meta.get("title")
    if title and title_card:
        segs.append((title, "", None, title, True, PAUSE_AFTER_SCENE))
    for sc in scenes:
        sentences = split_sentences(sc["text"]) or [sc["heading"]]
        for i, s in enumerate(sentences):
            last = i == len(sentences) - 1
            segs.append((sc["heading"], s if sc["text"] else "", sc["image"], s, False,
                         PAUSE_AFTER_SENTENCE + (PAUSE_AFTER_SCENE if last else 0)))

    workdir = tempfile.mkdtemp(prefix="script2video_")
    try:
        progress("Generating voice for %d segments (voice: %s)..." % (len(segs), voice))
        jobs = [(s[3], os.path.join(workdir, "a%04d.mp3" % i)) for i, s in enumerate(segs)]
        asyncio.run(_tts_many(jobs, voice, rate))
        if cancel_check and cancel_check():
            raise InterruptedError("Render cancelled")

        progress("Drawing %d slides..." % len(segs))
        frames = []
        for i, (heading, caption, image, _, is_title, _) in enumerate(segs):
            if cancel_check and cancel_check():
                raise InterruptedError("Render cancelled")
            fp = os.path.join(workdir, "f%04d.png" % i)
            render_frame(fp, dims, colors, heading, caption, image, is_title)
            frames.append(fp)

        progress("Encoding clips...")
        clips = [os.path.join(workdir, "c%04d.mp4" % i) for i in range(len(segs))]
        with ThreadPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) // 2)) as ex:
            durs = list(ex.map(lambda i: make_clip(frames[i], jobs[i][1], clips[i], segs[i][5], cancel_check),
                               range(len(segs))))

        progress("Joining %d clips into the final video..." % len(clips))
        os.makedirs(os.path.dirname(os.path.abspath(output)) or ".", exist_ok=True)
        if cancel_check and cancel_check():
            raise InterruptedError("Render cancelled")
        concat(clips, output, workdir, cancel_check)
        progress("Done: %s (%.0f seconds)" % (output, sum(durs)))
        return output
    finally:
        if keep_temp:
            progress("Temp files kept in %s" % workdir)
        else:
            shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------------------- CLI
def main():
    p = argparse.ArgumentParser(description="Turn a text script into an MP4 video with voiceover.")
    p.add_argument("script", nargs="?", help="script text file")
    p.add_argument("-o", "--output", help="output .mp4 (default: output/<script name>.mp4)")
    p.add_argument("-v", "--voice", default=DEFAULT_VOICE, help="voice name (see --list-voices)")
    p.add_argument("-r", "--rate", default="+0%", help="speaking speed, e.g. -10%% or +15%%")
    p.add_argument("-s", "--size", choices=SIZES, default="1080p")
    p.add_argument("-t", "--theme", choices=THEMES, default="dark")
    p.add_argument("--no-title-card", action="store_true", help="skip the opening title card")
    p.add_argument("--keep-temp", action="store_true", help="keep intermediate files for debugging")
    p.add_argument("--list-voices", nargs="?", const="", metavar="FILTER",
                   help="list voices, optionally filtered (e.g. en-IN, hi-IN, en-US)")
    a = p.parse_args()

    if a.list_voices is not None:
        for v in list_voices(a.list_voices):
            print("%-34s %-7s %s" % (v["name"], v["gender"], v["locale"]))
        return
    if not a.script:
        p.error("give a script file, or use --list-voices")
    with open(a.script, encoding="utf-8") as f:
        text = f.read()
    out = a.output or os.path.join(os.path.dirname(os.path.abspath(__file__)), "output",
                                   os.path.splitext(os.path.basename(a.script))[0] + ".mp4")
    build_video(text, out, a.voice, a.rate, a.size, a.theme, not a.no_title_card, a.keep_temp,
                base_dir=os.path.dirname(os.path.abspath(a.script)))


if __name__ == "__main__":
    main()
