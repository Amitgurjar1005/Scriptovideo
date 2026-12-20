# Script to Video

Turns a text script into an MP4 video with a natural voiceover, a slide for every sentence, captions and optional pictures.

## Start the app
```bash
script2video          # starts in the background and opens http://localhost:8765
script2video stop     # stops it   (script2video help = all commands)
```
Full feature notes: `PROJECT_NOTES.md`. (`./run.sh` still works too: runs in the foreground.)
Paste or write the script, choose the language, voice, speed and format, then click **Create video**.
Finished videos appear on the right, ready to play or download. They are saved in `output/`.

## Command line (no UI)
```bash
cd ~/script2video
.venv/bin/python script2video.py examples/sample.txt                       # -> output/sample.mp4
.venv/bin/python script2video.py my.txt -v en-IN-PrabhatNeural -r -10% -s vertical -t light
.venv/bin/python script2video.py --list-voices en-IN                        # list voices (hi-IN, en-US, ...)
```

## Script format
```
title: My Video Title            (optional opening card)
voice: en-IN-NeerjaNeural        (optional, overrides the chosen voice)

## Scene heading
Narration text. Each sentence becomes one caption.
[image: pictures/screen1.png]    (optional; relative to the script file)
```
Without `##` headings, each paragraph becomes one scene.

## Notes
- The voices come from Microsoft Edge's online text-to-speech service: you need the internet, and the script text is sent to Microsoft.
- 300+ voices in many languages. Non-Latin scripts (Hindi and others) get a matching font automatically.
- Needs: Python 3.8+, ffmpeg. Dependencies install into `.venv` on the first run of `run.sh`.
