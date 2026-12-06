"""Find and drive Blender from outside (CLI / Unity)."""

from __future__ import annotations

import glob
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

from .config import Config

HEADLESS = Path(__file__).resolve().parent / "blender" / "headless.py"


class BlenderNotFound(RuntimeError):
    pass


def _candidates() -> list[str]:
    sysname = platform.system()
    if sysname == "Windows":
        pats = [r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Blender Foundation\Blender*\blender.exe"),
                r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"]
    elif sysname == "Darwin":
        pats = ["/Applications/Blender*.app/Contents/MacOS/Blender",
                os.path.expanduser("~/Applications/Blender*.app/Contents/MacOS/Blender")]
    else:
        pats = ["/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender",
                os.path.expanduser("~/blender*/blender"), "/opt/blender*/blender"]
    found = []
    for p in pats:
        found.extend(sorted(glob.glob(p), reverse=True))  # newest version first
    return found


def find_blender(explicit: str = "") -> str:
    """Return the Blender command. The special value ``bpy`` means "use the pip bpy module"."""
    for c in (explicit, os.environ.get("BONETOPIX_BLENDER", ""), os.environ.get("BLENDER_PATH", "")):
        if c:
            if c == "bpy" or Path(c).exists() or shutil.which(c):
                return c
            raise BlenderNotFound(f"Blender not found at {c!r}")
    w = shutil.which("blender")
    if w:
        return w
    cands = _candidates()
    if cands:
        return cands[0]
    try:
        import bpy  # noqa: F401
        return "bpy"
    except Exception:
        pass
    raise BlenderNotFound("Blender not found. Set [blender].executable or BONETOPIX_BLENDER")


def render(cfg: Config, log: Callable[[str], None] = print, also_process: bool = False) -> None:
    exe = find_blender(cfg.blender.executable)
    blend = cfg.blend_path
    if not blend.exists():
        raise FileNotFoundError(f"blend file not found: {blend}")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        tf.write(cfg.to_json())
        job = tf.name
    try:
        extra = ["--process"] if also_process else []
        if exe == "bpy":
            cmd = [sys.executable, str(HEADLESS), "--job", job, "--open", str(blend)] + extra
        else:
            cmd = [exe, "-b", str(blend), "--python-exit-code", "1", "--python", str(HEADLESS), "--", "--job", job] + extra
        log("$ " + " ".join(cmd))
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace")
        assert proc.stdout is not None
        error = None
        for line in proc.stdout:
            line = line.rstrip()
            if line.startswith("BTP"):
                if line.startswith("BTP_ERROR"):
                    error = line[len("BTP_ERROR "):]
                log(line)
            elif "Error" in line or "Traceback" in line:
                log(line)
        code = proc.wait()
        if code != 0 or error:
            raise RuntimeError(f"Blender render failed (exit {code}): {error or 'see log'}")
    finally:
        os.unlink(job)
