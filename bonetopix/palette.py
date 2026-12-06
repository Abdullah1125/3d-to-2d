"""Palettes: loading, OKLab nearest-colour mapping and automatic extraction."""

from __future__ import annotations

from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- colour space


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]], dtype=np.float32)
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]], dtype=np.float32)


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """rgb (..., 3) in sRGB 0..1 -> OKLab (..., 3)."""
    lin = srgb_to_linear(rgb.astype(np.float32))
    lms = lin @ _M1.T
    lms = np.cbrt(np.maximum(lms, 0.0))
    return lms @ _M2.T


def oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    lms = lab @ np.linalg.inv(_M2).T
    lin = (lms ** 3) @ np.linalg.inv(_M1).T
    return linear_to_srgb(lin)


# ---------------------------------------------------------------- palette type


class Palette:
    """An ordered list of sRGB colours (float32, shape (N, 3))."""

    def __init__(self, colors: np.ndarray):
        colors = np.asarray(colors, dtype=np.float32).reshape(-1, 3)
        if len(colors) == 0:
            raise ValueError("empty palette")
        self.colors = np.clip(colors, 0.0, 1.0)
        self.lab = srgb_to_oklab(self.colors)

    def __len__(self) -> int:
        return len(self.colors)

    def nearest_index(self, rgb: np.ndarray, chunk: int = 1 << 16) -> np.ndarray:
        """Index of the perceptually nearest palette colour for each rgb (..., 3)."""
        shape = rgb.shape[:-1]
        flat = rgb.reshape(-1, 3)
        out = np.empty(len(flat), dtype=np.int32)
        for i in range(0, len(flat), chunk):
            lab = srgb_to_oklab(flat[i:i + chunk])
            d = ((lab[:, None, :] - self.lab[None, :, :]) ** 2).sum(-1)
            out[i:i + chunk] = d.argmin(1)
        return out.reshape(shape)

    def snap(self, rgb: np.ndarray) -> np.ndarray:
        return self.colors[self.nearest_index(rgb)]

    def darkest_index(self) -> int:
        return int(self.lab[:, 0].argmin())

    def to_hex(self) -> list[str]:
        u8 = np.clip(np.rint(self.colors * 255), 0, 255).astype(int)
        return ["#%02x%02x%02x" % tuple(c) for c in u8]

    def save_hex(self, path: str | Path) -> None:
        Path(path).write_text("\n".join(h[1:] for h in self.to_hex()) + "\n", encoding="utf-8")


def parse_hex_color(s: str) -> np.ndarray:
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) not in (6, 8):
        raise ValueError(f"bad colour: {s!r}")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def load_palette(path: str | Path) -> Palette:
    """Load .hex (one colour per line), .gpl (GIMP) or .png (every unique opaque pixel)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".png":
        from .imageio import load_rgba
        img = load_rgba(path)
        px = img[img[..., 3] > 0.5][:, :3]
        u8 = np.unique(np.rint(px * 255).astype(np.int32), axis=0)
        return Palette(u8 / 255.0)
    cols = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        if ext == ".gpl":
            parts = line.split()
            if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
                cols.append([int(p) / 255.0 for p in parts[:3]])
        else:
            cols.append(parse_hex_color(line))
    return Palette(np.array(cols))


# ---------------------------------------------------------------- extraction


def extract_palette(pixels_rgb: np.ndarray, k: int, iters: int = 20, seed: int = 0,
                    max_samples: int = 60000) -> Palette:
    """k-means in OKLab over (N, 3) sRGB pixels. Deterministic for a given seed."""
    px = np.asarray(pixels_rgb, dtype=np.float32).reshape(-1, 3)
    if len(px) == 0:
        return Palette(np.array([[0, 0, 0], [1, 1, 1]], dtype=np.float32))
    rng = np.random.default_rng(seed)
    if len(px) > max_samples:
        px = px[rng.choice(len(px), max_samples, replace=False)]
    # Unique colours (weighted) speeds things up a lot for already-flat renders.
    q = np.rint(px * 255).astype(np.int32)
    uniq, counts = np.unique(q, axis=0, return_counts=True)
    if len(uniq) <= k:
        return Palette(uniq / 255.0)
    lab = srgb_to_oklab(uniq / 255.0).astype(np.float64)
    w = counts.astype(np.float64)

    # k-means++ init (weighted)
    centers = [lab[rng.choice(len(lab), p=w / w.sum())]]
    d2 = ((lab - centers[0]) ** 2).sum(1)
    for _ in range(1, k):
        p = d2 * w
        if p.sum() <= 0:
            break
        centers.append(lab[rng.choice(len(lab), p=p / p.sum())])
        d2 = np.minimum(d2, ((lab - centers[-1]) ** 2).sum(1))
    c = np.array(centers)

    for _ in range(iters):
        d = ((lab[:, None, :] - c[None]) ** 2).sum(-1)
        lbl = d.argmin(1)
        new = np.array([
            np.average(lab[lbl == j], axis=0, weights=w[lbl == j]) if (lbl == j).any() else c[j]
            for j in range(len(c))
        ])
        if np.allclose(new, c, atol=1e-5):
            c = new
            break
        c = new
    # Snap centres to the nearest real colour so no "invented" colours appear,
    # then sort by lightness for a tidy palette.
    d = ((c[:, None, :] - lab[None]) ** 2).sum(-1)
    real = uniq[d.argmin(1)] / 255.0
    real = np.unique(np.rint(real * 255).astype(np.int32), axis=0) / 255.0
    order = np.argsort(srgb_to_oklab(real)[:, 0])
    return Palette(real[order])
