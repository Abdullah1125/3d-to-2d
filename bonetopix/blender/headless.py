"""Headless entry point, run by the CLI:

    blender -b character.blend --python bonetopix/blender/headless.py -- --job job.json [--process]

Also works with the ``bpy`` pip module:  python headless.py --job job.json --open character.blend
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="bonetopix-headless")
    ap.add_argument("--job", required=True, help="config JSON written by the CLI")
    ap.add_argument("--open", help="open this .blend first (bpy module mode)")
    ap.add_argument("--process", action="store_true", help="also run the pixel stage inside Blender")
    args = ap.parse_args(argv)

    import bpy

    from bonetopix import config as C
    from bonetopix.blender import render

    cfg = C.from_json(Path(args.job).read_text(encoding="utf-8"))
    if args.open:
        bpy.ops.wm.open_mainfile(filepath=args.open)
    print(f"BTP: rendering '{cfg.name}' with Blender {bpy.app.version_string}", flush=True)
    out = render.render_all(cfg, progress=lambda d, t, m: print(f"BTP_PROGRESS {d}/{t} {m}", flush=True))
    print(f"BTP: raw manifest {out}", flush=True)
    if args.process:
        from bonetopix import process
        process.process(cfg)
    return 0


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    try:
        code = main(argv)
    except Exception as e:  # make failures visible to the CLI and give a non-zero exit code
        import traceback
        traceback.print_exc()
        print(f"BTP_ERROR {e}", flush=True)
        code = 1
    sys.stdout.flush()
    # inside the Blender binary sys.exit inside --python does exit Blender with the code
    sys.exit(code)
