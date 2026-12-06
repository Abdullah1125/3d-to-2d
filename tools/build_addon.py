"""Package the Blender add-on with the core library vendored inside.

    python tools/build_addon.py        ->  dist/bonetopix_addon.zip
Install it in Blender: Edit > Preferences > Add-ons > Install from Disk.
"""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> Path:
    out = ROOT / "dist" / "bonetopix_addon.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in (ROOT / "blender_addon" / "bonetopix_addon").rglob("*.py"):
            z.write(f, Path("bonetopix_addon") / f.relative_to(ROOT / "blender_addon" / "bonetopix_addon"))
        for f in (ROOT / "bonetopix").rglob("*.py"):
            if "__pycache__" in f.parts:
                continue
            z.write(f, Path("bonetopix_addon") / "bonetopix" / f.relative_to(ROOT / "bonetopix"))
    print(f"wrote {out}")
    return out


if __name__ == "__main__":
    main()
