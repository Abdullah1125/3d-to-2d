"""Minimal RGBA image IO.

Images are numpy float32 arrays of shape (H, W, 4), straight (non-premultiplied)
alpha, values in 0..1, row 0 = top.

Backends, in order: Pillow, Blender's ``bpy`` (when running inside Blender),
and a pure zlib PNG writer as a last resort for saving.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

try:
    from PIL import Image as _PIL
except Exception:  # pragma: no cover - depends on environment
    _PIL = None


def _bpy():
    try:
        import bpy  # noqa: F401
        return bpy
    except Exception:
        return None


def load_rgba(path: str | Path) -> np.ndarray:
    path = str(path)
    if _PIL is not None:
        with _PIL.open(path) as im:
            a = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
        return a
    bpy = _bpy()
    if bpy is not None:
        img = bpy.data.images.load(path, check_existing=False)
        try:
            img.colorspace_settings.name = "Non-Color"  # raw byte values, no conversion
            w, h = img.size
            buf = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(buf)
            return np.ascontiguousarray(buf.reshape(h, w, 4)[::-1])
        finally:
            bpy.data.images.remove(img)
    raise RuntimeError("No image loader available: install Pillow (pip install pillow)")


def to_u8(img: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(img * 255.0), 0, 255).astype(np.uint8)


def _png_bytes(u8: np.ndarray) -> bytes:
    h, w, c = u8.shape
    assert c == 4
    raw = b"".join(b"\x00" + u8[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def save_rgba(path: str | Path, img: np.ndarray) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = to_u8(img) if img.dtype != np.uint8 else img
    if _PIL is not None:
        _PIL.fromarray(u8, "RGBA").save(str(path), optimize=True)
        return
    path.write_bytes(_png_bytes(np.ascontiguousarray(u8)))


def save_gif(path: str | Path, frames: list[np.ndarray], fps: float, scale: int = 1, loop: bool = True) -> bool:
    """Animated preview. Returns False when Pillow is unavailable."""
    if _PIL is None or not frames:
        return False
    imgs = []
    for f in frames:
        u8 = to_u8(f) if f.dtype != np.uint8 else f
        if scale > 1:
            u8 = np.repeat(np.repeat(u8, scale, axis=0), scale, axis=1)
        # composite on a neutral checker-free background for GIF (1-bit alpha)
        im = _PIL.fromarray(u8, "RGBA")
        bg = _PIL.new("RGBA", im.size, (40, 40, 48, 255))
        bg.alpha_composite(im)
        imgs.append(bg.convert("RGB").convert("P", palette=_PIL.ADAPTIVE, colors=255))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(str(path), save_all=True, append_images=imgs[1:],
                 duration=max(20, int(round(1000.0 / max(fps, 0.1)))), loop=0 if loop else 1, disposal=2)
    return True
