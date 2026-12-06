"""Stage 2: raw supersampled renders -> pixel-art sheets + Unity manifest."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Callable

import numpy as np

from . import pixelize as px
from .config import Config
from .imageio import load_rgba, save_gif, save_rgba
from .palette import Palette, extract_palette, load_palette
from .sheet import pack

RAW_MANIFEST = "render_manifest.json"
MANIFEST_VERSION = 1

Log = Callable[[str], None]


def _print(msg: str) -> None:
    print(msg, flush=True)


def read_raw_manifest(cfg: Config) -> dict:
    p = cfg.raw_dir / RAW_MANIFEST
    if not p.exists():
        raise FileNotFoundError(f"{p} not found - run the render stage first")
    return json.loads(p.read_text(encoding="utf-8"))


def build_palette(cfg: Config, raw: dict, log: Log = _print) -> Palette | None:
    spec = cfg.pixel.palette
    if spec == "none" or cfg.pixel.style in ("smooth", "toon"):
        return None
    if spec != "auto":
        pal = load_palette(cfg.path(spec))
        log(f"palette: {len(pal)} colours from {spec}")
        return pal
    # Auto: one palette for the whole character so every clip uses the same colours.
    s = raw["supersample"]
    samples = []
    all_frames = [f for a in raw["animations"] for d in a["directions"] for f in d["color"]]
    stride = max(1, len(all_frames) // 48)
    for rel in all_frames[::stride]:
        low = px.downscale_average(load_rgba(cfg.raw_dir / rel), max(1, s // 2))
        samples.append(low[low[..., 3] > 0.99][:, :3])
    pixels = np.concatenate(samples) if samples else np.zeros((0, 3), np.float32)
    pal = extract_palette(pixels, cfg.pixel.palette_size)
    log(f"palette: auto-extracted {len(pal)} colours")
    return pal


def process(cfg: Config, log: Log = _print) -> Path:
    raw = read_raw_manifest(cfg)
    s = int(raw["supersample"])
    W, H = int(raw["sprite_width"]), int(raw["sprite_height"])
    out_dir = cfg.sprites_dir
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    palette = build_palette(cfg, raw, log)
    if palette is not None:
        palette.save_hex(out_dir / f"{cfg.name}_palette.hex")

    p = cfg.pixel
    clips = []
    for anim in raw["animations"]:
        for d in anim["directions"]:
            clip = f"{anim['name']}_{d['name']}"
            frames, normals = [], []
            for i, rel in enumerate(d["color"]):
                hi = load_rgba(cfg.raw_dir / rel)
                if hi.shape[0] != H * s or hi.shape[1] != W * s:
                    raise ValueError(f"{rel}: expected {W * s}x{H * s}, got {hi.shape[1]}x{hi.shape[0]}")
                hn = load_rgba(cfg.raw_dir / d["normal"][i]) if d.get("normal") else None
                hd = load_rgba(cfg.raw_dir / d["depth"][i]) if d.get("depth") else None
                lo = px.process_frame(hi, s, p, palette, hn, hd, tuple(raw.get("depth_range", (98.0, 102.0))))
                frames.append(lo)
                if p.normal_map and hn is not None:
                    normals.append(px.process_normals(hn, s, lo, p))

            # mipmapped (HD/toon) sheets need room so smaller mip levels do not bleed between frames
            pad = cfg.export.padding if p.style == "pixel" else max(cfg.export.padding, 8)
            sheet, rects = pack(frames, cfg.export.max_columns, pad)
            tex = f"{cfg.name}_{clip}.png"
            save_rgba(out_dir / tex, sheet)
            entry = {
                "name": clip,
                "animation": anim["name"],
                "direction": d["name"],
                "loop": bool(anim["loop"]),
                "fps": float(anim["fps"]),
                "texture": tex,
                "normalTexture": "",
                "frames": rects,
                "events": anim.get("events", []),
                "moveSpeed": float(anim.get("move_speed", 0.0)),
            }
            if normals:
                nsheet, _ = pack(normals, cfg.export.max_columns, pad)
                entry["normalTexture"] = f"{cfg.name}_{clip}_n.png"
                save_rgba(out_dir / entry["normalTexture"], nsheet)
            if cfg.export.preview_gif:
                save_gif(cfg.output_path / "previews" / f"{cfg.name}_{clip}.gif", frames, anim["fps"],
                         cfg.export.preview_scale, anim["loop"])
            clips.append(entry)
            log(f"  {clip}: {len(frames)} frames -> {tex}")

    pivot = raw["pivot_px"]
    manifest = {
        "bonetopix": MANIFEST_VERSION,
        "name": cfg.name,
        "pixelsPerUnit": float(raw["pixels_per_unit"]),
        "style": cfg.pixel.style,
        "cellWidth": W,
        "cellHeight": H,
        "pivot": {"x": pivot[0] / W, "y": pivot[1] / H},
        "palette": palette.to_hex() if palette is not None else [],
        "clips": clips,
    }
    mpath = out_dir / f"{cfg.name}.bonetopix.json"
    mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"manifest: {mpath}")
    return mpath


def export_to_unity(cfg: Config, log: Log = _print) -> Path | None:
    """Copy the processed sprites into the Unity project. The Unity importer does the rest."""
    if not cfg.export.unity_dir:
        return None
    dst = cfg.path(cfg.export.unity_dir)
    if "Assets" not in dst.parts:
        raise ValueError(f"[export].unity_dir must be inside a Unity 'Assets' folder: {dst}")
    dst.mkdir(parents=True, exist_ok=True)
    keep = set()
    for f in sorted(cfg.sprites_dir.iterdir()):
        if f.is_file():
            shutil.copy2(f, dst / f.name)
            keep.add(f.name)
    # Remove sheets of clips that no longer exist (keep .meta files of live assets,
    # Unity regenerates/deletes the rest).
    prefix = f"{cfg.name}_"
    for f in dst.iterdir():
        base = f.name[:-5] if f.name.endswith(".meta") else f.name
        if base.startswith(prefix) and base.endswith(".png") and base not in keep:
            f.unlink()
    log(f"exported to Unity: {dst}")
    return dst
