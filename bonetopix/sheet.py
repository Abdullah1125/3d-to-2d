"""Pack equally sized frames into a sprite sheet."""

from __future__ import annotations

import math

import numpy as np


def grid_for(n: int, max_columns: int) -> tuple[int, int]:
    cols = max(1, min(n, max_columns))
    rows = max(1, math.ceil(n / cols))
    return cols, rows


def pack(frames: list[np.ndarray], max_columns: int = 8, padding: int = 1):
    """Returns (sheet, rects). rects are dicts x, y, w, h with a *bottom-left* origin (Unity)."""
    if not frames:
        raise ValueError("no frames")
    h, w = frames[0].shape[:2]
    cols, rows = grid_for(len(frames), max_columns)
    cw, ch = w + 2 * padding, h + 2 * padding
    sheet = np.zeros((rows * ch, cols * cw, frames[0].shape[2]), dtype=np.float32)
    rects = []
    for i, f in enumerate(frames):
        if f.shape[:2] != (h, w):
            raise ValueError("all frames must have the same size")
        c, r = i % cols, i // cols
        x0, y0 = c * cw + padding, r * ch + padding
        sheet[y0:y0 + h, x0:x0 + w] = f
        rects.append({"x": x0, "y": sheet.shape[0] - (y0 + h), "w": w, "h": h})
    return sheet, rects
