#!/usr/bin/env python3
"""Repeatable cartoon render benchmark with isolated cold/warm asset caches.

Example:
  python benchmarks/render_benchmark.py --script benchmarks/fixtures/P01_park.txt \
      --case P01 --size 720p --runs 3 --cache both

Outputs CSV into .cache/benchmarks by default. Video files are removed unless
--keep-videos is supplied. This measures full rendering; it does not rate visual
quality or replace playback review.
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _worker(args):
    import cartoon
    import scenery
    import translate

    cache = Path(args.cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    cartoon.TTS_CACHE = str(cache / "tts")
    scenery.BG_CACHE = str(cache / "backgrounds")
    translate.CACHE = str(cache / "translations.json")
    translate._cache = None

    usage_before = None
    usage_children_before = None
    try:
        import resource
        usage_before = resource.getrusage(resource.RUSAGE_SELF)
        usage_children_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    except ImportError:
        resource = None

    script = Path(args.script).read_text(encoding="utf-8")
    start = time.perf_counter()
    cpu_start = time.process_time()
    cartoon.build_cartoon(script, args.video, size=args.size, bg_mode=args.background,
                          music=args.music, anim=args.animation, workers=1, progress=print)
    wall = time.perf_counter() - start
    cpu = time.process_time() - cpu_start

    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration,size",
        "-show_entries", "stream=codec_type,width,height,duration", "-of", "json", args.video,
    ], check=True, stdout=subprocess.PIPE, text=True)
    info = json.loads(probe.stdout)
    streams = info.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
    fmt = info.get("format", {})
    av_delta = None
    if video.get("duration") and audio.get("duration"):
        av_delta = abs(float(video["duration"]) - float(audio["duration"]))

    peak_rss_mb = None
    cpu_total = cpu
    if usage_before is not None:
        usage_after = resource.getrusage(resource.RUSAGE_SELF)
        children_after = resource.getrusage(resource.RUSAGE_CHILDREN)
        scale = 1 if sys.platform == "darwin" else 1024
        peak_rss_mb = max(usage_after.ru_maxrss, children_after.ru_maxrss) * scale / (1024 * 1024)
        cpu_total += ((usage_after.ru_utime + usage_after.ru_stime -
                       usage_before.ru_utime - usage_before.ru_stime) +
                      (children_after.ru_utime + children_after.ru_stime -
                       usage_children_before.ru_utime - usage_children_before.ru_stime))

    print("BENCHMARK_JSON=" + json.dumps({
        "wall_seconds": wall,
        "cpu_seconds": cpu_total,
        "peak_rss_mb": peak_rss_mb,
        "size_bytes": int(fmt.get("size", os.path.getsize(args.video))),
        "duration_seconds": float(fmt.get("duration", 0)),
        "width": video.get("width"),
        "height": video.get("height"),
        "av_duration_delta_seconds": av_delta,
        "srt": os.path.isfile(os.path.splitext(args.video)[0] + ".srt"),
    }, sort_keys=True))


def _command():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", required=True, help="Input script file")
    parser.add_argument("--case", default="manual", help="Case label written to CSV")
    parser.add_argument("--size", default="720p", choices=("720p", "1080p", "vertical"))
    parser.add_argument("--background", default="drawn", choices=("drawn", "ai", "ai-3d", "ai-flat", "ai-storybook"))
    parser.add_argument("--animation", default="full", choices=("full", "gentle", "simple"))
    parser.add_argument("--music", default="off")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cache", choices=("cold", "warm", "both"), default="both")
    parser.add_argument("--csv", default=str(ROOT / ".cache" / "benchmarks" / "renders.csv"))
    parser.add_argument("--keep-videos", action="store_true")
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cache-dir", help=argparse.SUPPRESS)
    parser.add_argument("--video", help=argparse.SUPPRESS)
    return parser


def _next_run(csv_path, case, cache):
    if not csv_path.is_file():
        return 1
    with csv_path.open(newline="", encoding="utf-8") as stream:
        runs = [int(row["run"]) for row in csv.DictReader(stream)
                if row.get("case") == case and row.get("cache") == cache and row.get("run", "").isdigit()]
    return max(runs, default=0) + 1


def main():
    args = _command().parse_args()
    if args._worker:
        _worker(args)
        return
    if args.runs < 1:
        raise SystemExit("--runs must be at least one")
    script = Path(args.script).resolve()
    if not script.is_file():
        raise SystemExit("script file not found: %s" % script)

    csv_path = Path(args.csv).resolve()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    modes = ("cold", "warm") if args.cache == "both" else (args.cache,)
    fields = ("case", "cache", "run", "wall_seconds", "cpu_seconds", "peak_rss_mb", "size_bytes",
              "duration_seconds", "width", "height", "av_duration_delta_seconds", "srt", "outcome", "notes")
    write_header = not csv_path.exists() or csv_path.stat().st_size == 0

    with tempfile.TemporaryDirectory(prefix="s2v-benchmark-") as root:
        root = Path(root)
        with csv_path.open("a", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            if write_header:
                writer.writeheader()
            for mode in modes:
                warm_cache = root / "warm-cache"
                first_run = _next_run(csv_path, args.case, mode)
                if mode == "warm":
                    prime_video = root / "warm-prime.mp4"
                    prime_command = [sys.executable, str(Path(__file__).resolve()), "--_worker", "--script",
                                     str(script), "--case", args.case, "--size", args.size,
                                     "--background", args.background, "--animation", args.animation,
                                     "--music", args.music, "--cache-dir", str(warm_cache),
                                     "--video", str(prime_video)]
                    prime = subprocess.run(prime_command, cwd=ROOT, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True)
                    print(prime.stdout, end="")
                    if prime.returncode:
                        raise SystemExit(prime.returncode)
                    print("Warm-cache priming run complete (not included in measurements).")
                for offset in range(args.runs):
                    run = first_run + offset
                    cache = root / ("cold-%d" % run) if mode == "cold" else warm_cache
                    video = root / ("%s-%s-%02d.mp4" % (args.case, mode, run))
                    command = [sys.executable, str(Path(__file__).resolve()), "--_worker", "--script", str(script),
                               "--case", args.case, "--size", args.size, "--background", args.background,
                               "--animation", args.animation, "--music", args.music,
                               "--cache-dir", str(cache), "--video", str(video)]
                    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True)
                    print(result.stdout, end="")
                    if result.returncode:
                        writer.writerow({"case": args.case, "cache": mode, "run": run,
                                         "outcome": "failed", "notes": "worker exit %d" % result.returncode})
                        stream.flush()
                        raise SystemExit(result.returncode)
                    metrics_line = next((line for line in reversed(result.stdout.splitlines())
                                         if line.startswith("BENCHMARK_JSON=")), None)
                    if not metrics_line:
                        raise SystemExit("benchmark worker returned no metrics")
                    metrics = json.loads(metrics_line.split("=", 1)[1])
                    writer.writerow({"case": args.case, "cache": mode, "run": run, **metrics,
                                     "outcome": "passed", "notes": ""})
                    stream.flush()
                    if args.keep_videos:
                        saved = csv_path.parent / video.name
                        shutil.copy2(video, saved)
                        for ext in (".srt",):
                            sidecar = video.with_suffix(ext)
                            if sidecar.exists():
                                shutil.copy2(sidecar, saved.with_suffix(ext))
                    print("Recorded %s %s run %d in %s" % (args.case, mode, run, csv_path))


if __name__ == "__main__":
    main()
