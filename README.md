# Script to Video

Turns a text script into an MP4 video with voiceover, captions and optional pictures.

## Install

Python 3.8 or newer is required. Install the pinned project dependencies and check for FFmpeg and FFprobe:

```bash
./install.sh
```

On Windows, open PowerShell in the project folder and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\install.ps1
```

FFmpeg and FFprobe are installed separately. If diagnostics report either tool missing, install FFmpeg for your operating system and run the installer again. The installers can be rerun after an interrupted setup and use a project-local `.venv`. `requirements.txt` contains the supported dependency ranges; `requirements.lock` pins transitive versions and hashes across supported Python versions and platforms.

## Start the app

On Linux:

```bash
./run.sh
```

On Windows, run this in PowerShell:

```powershell
& .\.venv\Scripts\python.exe .\app.py
```

Open `http://localhost:8765`. Paste a script, choose a language, voice, speed and format, then click **Create video**. Finished videos are saved in `output/`.

## Command line

```bash
.venv/bin/python script2video.py examples/sample.txt
.venv/bin/python script2video.py my.txt -v en-IN-PrabhatNeural -r -10% -s vertical -t light
.venv/bin/python script2video.py --list-voices en-IN
```

## Script format

```text
title: My Video Title
voice: en-IN-NeerjaNeural

## Scene heading
Narration text. Each sentence becomes one caption.
[image: pictures/screen1.png]
```

Without `##` headings, each paragraph becomes one scene. Image paths are relative to the script file.

## Diagnostics and notes

Run `python diagnostics.py` (or use the virtual environment's Python) to check Python packages, FFmpeg and FFprobe. The voices use Microsoft Edge's online text-to-speech service; internet access is required and spoken script text is sent to Microsoft. Non-Latin scripts get a matching font automatically.

Full feature notes: [PROJECT_NOTES.md](PROJECT_NOTES.md).

## CPU character controls

Choose **CPU low-poly 3D** for locally rendered characters and built-in backgrounds.
Preview includes an **Appearance** editor for colors, hair, clothing, hats and glasses.
Saved cartoon projects restore those overrides, render style, music, logo and intro/outro.
Voices still use free online Edge TTS; this is not an offline speech model.

Character declarations retain explicit settings through preview and final rendering:

```text
character: RAVI, boy, shirt=blue, hairstyle=side, glasses=yes, hat=red
character: PRIYA, girl
scene: park, RAVI, PRIYA
stage: RAVI wear outfit=jacket, shirt=red, hat=none
stage: RAVI hold book
RAVI: Here is my book.
stage: RAVI give PRIYA
RAVI: This book is for you to read.
scene: home, RAVI, PRIYA
PRIYA: I brought the book home.
stage: PRIYA release book
stage: RAVI wear reset
RAVI: Back to my original clothes.
```

Clothing and held objects persist across scenes until changed or released. `give`
transfers the held object after approaching the recipient, if their hands are free.
Simple English and Hindi clothing-change narration is recognized; explicit stage
directives are available for ambiguous scripts. CPU3D speech uses amplitude plus
spelling-based mouth-shape hints within TTS word timings, not phoneme recognition.
The renderer remains stylized, with head turns rather than full-body 3D rotations.

To refresh the dependency lock with [uv](https://docs.astral.sh/uv/):

```bash
uv pip compile --universal --python-version 3.8 --generate-hashes -o requirements.lock requirements.txt
```
