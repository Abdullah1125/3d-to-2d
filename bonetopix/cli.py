"""Command line: ``python -m bonetopix <command> [bonetopix.toml]``."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import __version__
from . import config as C


DEFAULT_TOML = """\
[project]
name = "hero"
blend_file = "hero.blend"

[blender]
engine = "BLENDER_EEVEE"
target = "Armature"

[camera]
pixels_per_unit = 32
supersample = 8
directions = [{ name = "right", yaw = -90 }]

[pixel]
palette = "auto"
palette_size = 24
outline = "outer"               # none | outer | inner
outline_width = 1               # 1-4 px

[export]
output_dir = "build"
unity_dir = ""   # e.g. "../MyGame/Assets/Art/Hero"

[[animations]]
action = "Idle"
fps = 8
frame_step = 3

[[animations]]
action = "Run"
fps = 12
frame_step = 2
"""


def _load(path: str) -> C.Config:
    p = Path(path)
    if p.is_dir():
        p = p / "bonetopix.toml"
    return C.load(p)


def cmd_init(a) -> int:
    dst = Path(a.path)
    if dst.is_dir() or not dst.suffix:
        dst = dst / "bonetopix.toml"
    if dst.exists() and not a.force:
        print(f"{dst} already exists (use --force)")
        return 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(DEFAULT_TOML, encoding="utf-8")
    print(f"wrote {dst}")
    return 0


def cmd_check(a) -> int:
    cfg = _load(a.config)
    from .runner import find_blender
    print(f"project   : {cfg.name}")
    print(f"blend     : {cfg.blend_path} ({'ok' if cfg.blend_path.exists() else 'MISSING'})")
    try:
        print(f"blender   : {find_blender(cfg.blender.executable)}")
    except Exception as e:
        print(f"blender   : {e}")
    print(f"animations: {', '.join(x.name for x in cfg.animations)}")
    print(f"directions: {', '.join(f'{d.name}({d.yaw:g})' for d in cfg.camera.directions)}")
    print(f"output    : {cfg.output_path}")
    print(f"unity     : {cfg.path(cfg.export.unity_dir) if cfg.export.unity_dir else '-'}")
    return 0


def cmd_render(a) -> int:
    from .runner import render
    render(_load(a.config))
    return 0


def cmd_process(a) -> int:
    from .process import export_to_unity, process
    cfg = _load(a.config)
    process(cfg)
    if not a.no_unity:
        export_to_unity(cfg)
    return 0


def cmd_build(a) -> int:
    from .process import export_to_unity, process
    from .runner import render
    cfg = _load(a.config)
    t = time.time()
    render(cfg)
    process(cfg)
    if not a.no_unity:
        export_to_unity(cfg)
    print(f"BTP_DONE build finished in {time.time() - t:.1f}s")
    return 0


def cmd_watch(a) -> int:
    """Rebuild whenever the .blend or the config changes (save in Blender -> sprites in Unity)."""
    cfg_path = Path(a.config)
    if cfg_path.is_dir():
        cfg_path = cfg_path / "bonetopix.toml"

    def stamp():
        cfg = C.load(cfg_path)
        files = [cfg_path, cfg.blend_path]
        if cfg.pixel.palette not in ("auto", "none"):
            files.append(cfg.path(cfg.pixel.palette))
        return tuple(f.stat().st_mtime if f.exists() else 0 for f in files)

    print(f"watching {cfg_path} (Ctrl+C to stop)")
    last = None
    while True:
        try:
            s = stamp()
            if s != last:
                if last is not None:
                    time.sleep(a.debounce)  # let Blender finish writing the file
                    s = stamp()
                print(f"--- change detected, rebuilding ({time.strftime('%H:%M:%S')})")
                try:
                    a.config = str(cfg_path)
                    cmd_build(a)
                except Exception as e:
                    print(f"BTP_ERROR {e}")
                last = s
            time.sleep(a.interval)
        except KeyboardInterrupt:
            return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bonetopix", description="3D animation -> pixel-art sprites (Blender -> Unity)")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="write a starter bonetopix.toml")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)

    for name, fn, hlp in [("check", cmd_check, "validate config and locate Blender"),
                          ("render", cmd_render, "stage 1: render raw frames with Blender (headless)"),
                          ("process", cmd_process, "stage 2: pixelize raw frames, pack sheets, export to Unity"),
                          ("build", cmd_build, "render + process + export"),
                          ("watch", cmd_watch, "rebuild on every save of the .blend/config")]:
        p = sub.add_parser(name, help=hlp)
        p.add_argument("config", nargs="?", default="bonetopix.toml")
        if name in ("process", "build", "watch"):
            p.add_argument("--no-unity", action="store_true", help="skip copying into the Unity project")
        if name == "watch":
            p.add_argument("--interval", type=float, default=1.0)
            p.add_argument("--debounce", type=float, default=1.5)
        p.set_defaults(fn=fn)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (C.ConfigError, FileNotFoundError, RuntimeError, ValueError) as e:
        print(f"BTP_ERROR {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
