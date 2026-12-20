#!/usr/bin/env python3
"""Check Scriptovideo's Python dependencies and external render tools."""
import importlib.metadata
import importlib.util
import platform
import shutil
import subprocess
import sys


PACKAGES = (("edge-tts", "edge_tts"), ("Pillow", "PIL"), ("numpy", "numpy"))


def _tool_version(name):
    path = shutil.which(name)
    if not path:
        return None, None
    try:
        result = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=5, check=False)
        first_line = (result.stdout or result.stderr).splitlines()
        return path, first_line[0] if first_line else "version unavailable"
    except (OSError, subprocess.SubprocessError):
        return path, "version unavailable"


def main():
    print("Scriptovideo diagnostics")
    print("Platform: %s" % platform.platform())
    print("Python: %s (%s)" % (platform.python_version(), sys.executable))
    missing = []
    for distribution, module in PACKAGES:
        available = importlib.util.find_spec(module) is not None
        try:
            version = importlib.metadata.version(distribution) if available else "not installed"
        except importlib.metadata.PackageNotFoundError:
            version = "installed (version unknown)"
        print("%s: %s" % (distribution, version))
        if not available:
            missing.append(distribution)
    for name in ("ffmpeg", "ffprobe"):
        path, version = _tool_version(name)
        print("%s: %s%s" % (name, path or "not found", " — " + version if version else ""))
        if not path:
            missing.append(name)

    if missing:
        print("Missing requirements: " + ", ".join(missing))
        print("Install Python dependencies with install.sh or install.ps1, then install FFmpeg for your OS.")
        return 1
    print("All required dependencies and render tools were found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
