"""Turn supersampled renders into clean pixel art.

All functions take/return float32 RGBA arrays (H, W, 4), straight alpha, row 0 = top.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from .palette import Palette, parse_hex_color

# ---------------------------------------------------------------- helpers


def _blocks(img: np.ndarray, s: int) -> np.ndarray:
    """(H*s, W*s, C) -> (H, W, s*s, C). Crops any remainder."""
    H, W = img.shape[0] // s, img.shape[1] // s
    img = img[:H * s, :W * s]
    C = img.shape[2]
    return img.reshape(H, s, W, s, C).transpose(0, 2, 1, 3, 4).reshape(H, W, s * s, C)


def _shift(m: np.ndarray, dy: int, dx: int, fill=0) -> np.ndarray:
    out = np.full_like(m, fill)
    H, W = m.shape[:2]
    ys, yd = (slice(0, H - dy), slice(dy, H)) if dy >= 0 else (slice(-dy, H), slice(0, H + dy))
    xs, xd = (slice(0, W - dx), slice(dx, W)) if dx >= 0 else (slice(-dx, W), slice(0, W + dx))
    out[yd, xd] = m[ys, xs]
    return out


N4 = [(-1, 0), (1, 0), (0, -1), (0, 1)]
N8 = N4 + [(-1, -1), (-1, 1), (1, -1), (1, 1)]


def dilate(mask: np.ndarray, neigh=N4) -> np.ndarray:
    out = mask.copy()
    for dy, dx in neigh:
        out |= _shift(mask, dy, dx, False)
    return out


def erode(mask: np.ndarray, neigh=N4) -> np.ndarray:
    out = mask.copy()
    for dy, dx in neigh:
        out &= _shift(mask, dy, dx, False)
    return out


# ---------------------------------------------------------------- downscale


def coverage_mask(hi: np.ndarray, s: int, threshold: float) -> np.ndarray:
    a = _blocks(hi[..., 3:4], s)[..., 0]
    return a.mean(-1) >= threshold - 1e-6


def downscale_average(hi: np.ndarray, s: int) -> np.ndarray:
    b = _blocks(hi, s)
    a = b[..., 3:4]
    wsum = a.sum(2)
    rgb = (b[..., :3] * a).sum(2) / np.maximum(wsum, 1e-8)
    alpha = a.mean(2)
    return np.concatenate([rgb, alpha], -1).astype(np.float32)


def downscale_nearest(hi: np.ndarray, s: int) -> np.ndarray:
    o = s // 2
    return np.ascontiguousarray(hi[o::s, o::s])


def downscale_mode(hi: np.ndarray, s: int, palette: Palette, alpha_cut: float = 0.5) -> np.ndarray:
    """Quantize every subpixel to the palette, then take the most frequent colour per block.

    This is what gives crisp, stable "hand-placed" pixels from cel-shaded renders:
    a thin highlight cannot smear into an in-between colour.
    """
    idx = palette.nearest_index(hi[..., :3])
    idx = np.where(hi[..., 3] >= alpha_cut, idx, -1)
    b = _blocks(idx[..., None], s)[..., 0]  # (H, W, s*s)
    P = len(palette)
    counts = np.stack([(b == p).sum(-1) for p in range(P)], -1)  # (H, W, P)
    best = counts.argmax(-1)
    rgb = palette.colors[best]
    alpha = (b >= 0).mean(-1, keepdims=True)
    return np.concatenate([rgb, alpha], -1).astype(np.float32)


def downscale_normals(hi_normal: np.ndarray, s: int) -> np.ndarray:
    """Average encoded normals (rgb = n*0.5+0.5), alpha-weighted, renormalised."""
    b = _blocks(hi_normal, s)
    a = b[..., 3:4]
    n = (b[..., :3] * 2.0 - 1.0) * a
    n = n.sum(2)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    flat = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    n = np.where(ln > 1e-6, n / np.maximum(ln, 1e-6), flat)
    return np.concatenate([n * 0.5 + 0.5, a.mean(2)], -1).astype(np.float32)


# ---------------------------------------------------------------- cleanup


def remove_orphans(img: np.ndarray, max_size: int) -> np.ndarray:
    """Clear opaque 8-connected islands with <= max_size pixels."""
    if max_size <= 0:
        return img
    mask = img[..., 3] > 0
    H, W = mask.shape
    seen = np.zeros_like(mask)
    out = img.copy()
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        comp = []
        q = deque([(y, x)])
        seen[y, x] = True
        while q:
            cy, cx = q.popleft()
            comp.append((cy, cx))
            for dy, dx in N8:
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < H and 0 <= nx < W and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((ny, nx))
        if len(comp) <= max_size:
            ys, xs = zip(*comp)
            out[list(ys), list(xs)] = 0.0
    return out


def fill_pinholes(img: np.ndarray) -> np.ndarray:
    """Fill transparent pixels whose 4 neighbours are all opaque."""
    mask = img[..., 3] > 0
    allnb = np.ones_like(mask)
    for dy, dx in N4:
        allnb &= _shift(mask, dy, dx, False)
    hole = ~mask & allnb
    if not hole.any():
        return img
    out = img.copy()
    acc = np.zeros(img.shape[:2] + (3,), np.float32)
    for dy, dx in N4:
        acc += _shift(img[..., :3], dy, dx, 0.0)
    out[hole, :3] = acc[hole] / 4.0
    out[hole, 3] = 1.0
    return out


def despeckle(img: np.ndarray) -> np.ndarray:
    """Replace an opaque pixel whose 4 opaque neighbours all share one other colour."""
    H, W = img.shape[:2]
    key = np.rint(img[..., :3] * 255).astype(np.int32)
    key = (key[..., 0] << 16) | (key[..., 1] << 8) | key[..., 2]
    key = np.where(img[..., 3] > 0, key, -1)
    nb = [_shift(key, dy, dx, -1) for dy, dx in N4]
    same = (nb[0] == nb[1]) & (nb[1] == nb[2]) & (nb[2] == nb[3]) & (nb[0] >= 0)
    lone = same & (key >= 0) & (key != nb[0])
    if not lone.any():
        return img
    out = img.copy()
    src = _shift(img, 1, 0, 0.0)  # pixel above (all neighbours are equal anyway)
    out[lone, :3] = src[lone, :3]
    return out


# ---------------------------------------------------------------- outlines


def _neighbour_mean(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
    acc = np.zeros(img.shape[:2] + (3,), np.float32)
    cnt = np.zeros(img.shape[:2] + (1,), np.float32)
    for dy, dx in N8:
        m = _shift(mask, dy, dx, False)[..., None]
        acc += _shift(img[..., :3], dy, dx, 0.0) * m
        cnt += m
    return acc / np.maximum(cnt, 1.0)


def snap_dark(rgb: np.ndarray, palette: Palette, tolerance: float = 0.08) -> np.ndarray:
    """Snap outline colours to the palette, but only to entries that are at least as dark.

    A flat-lit character often has no dark colours in its palette; snapping blindly
    would turn the outline light. Pixels with no dark-enough entry keep their colour.
    """
    from .palette import srgb_to_oklab
    lab = srgb_to_oklab(rgb)
    out = rgb.copy()
    for i in range(len(rgb)):
        ok = palette.lab[:, 0] <= lab[i, 0] + tolerance
        if ok.any():
            cand = np.nonzero(ok)[0]
            d = ((palette.lab[cand] - lab[i]) ** 2).sum(-1)
            out[i] = palette.colors[cand[d.argmin()]]
    return out


def add_outline(img: np.ndarray, mode: str, color: str, palette: Palette | None,
                darken: float = 0.35, width: int = 1) -> np.ndarray:
    """1px+ outline. Steps alternate 4- and 8-neighbourhood so thick lines stay round."""
    if mode == "none" or width < 1:
        return img
    mask = img[..., 3] > 0
    out = img.copy()
    if mode == "outer":
        grown, src = mask, img.copy()
        base = np.zeros(img.shape[:2] + (3,), np.float32)
        for i in range(width):
            nxt = dilate(grown, N4 if i % 2 == 0 else N8)
            step = nxt & ~grown
            mean = _neighbour_mean(src, grown)   # colour propagates outwards from the body
            src[step, :3] = mean[step]
            base[step] = mean[step]
            grown = nxt
        ring = grown & ~mask
    elif mode == "inner":
        core = mask
        for i in range(width):
            core = erode(core, N4 if i % 2 == 0 else N8)
        ring = mask & ~core
        base = img[..., :3]
    else:
        raise ValueError(mode)
    if not ring.any():
        return out
    if color == "auto":
        rgb = base[ring] * darken
        if palette is not None:
            rgb = snap_dark(rgb, palette)
    else:
        rgb = np.broadcast_to(parse_hex_color(color), (int(ring.sum()), 3))
    out[ring, :3] = rgb
    out[ring, 3] = 1.0
    return out


# ---------------------------------------------------------------- full pass


def pixelize(hi: np.ndarray, s: int, *, palette: Palette | None, method: str = "mode",
             alpha_threshold: float = 0.5, outline: str = "outer", outline_color: str = "auto",
             orphans: int = 1, do_despeckle: bool = True, outline_width: int = 1) -> np.ndarray:
    """Full colour pass. Returns (H/s, W/s, 4) with binary alpha."""
    if method == "mode":
        if palette is None:
            raise ValueError("mode downscale needs a palette")
        low = downscale_mode(hi, s, palette)
    elif method == "average":
        low = downscale_average(hi, s)
    elif method == "nearest":
        low = downscale_nearest(hi, s)
    else:
        raise ValueError(method)

    mask = coverage_mask(hi, s, alpha_threshold) if method != "nearest" else low[..., 3] >= 0.5
    low[..., 3] = mask.astype(np.float32)
    low[~mask, :3] = 0.0

    if palette is not None and method != "mode":
        low[mask, :3] = palette.snap(low[mask, :3])

    low = remove_orphans(low, orphans)
    low = fill_pinholes(low)
    if palette is not None:
        m = low[..., 3] > 0
        low[m, :3] = palette.snap(low[m, :3])
    if do_despeckle:
        low = despeckle(low)
    low = add_outline(low, outline, outline_color, palette, width=outline_width)
    return low


def pixelize_normals(hi_normal: np.ndarray, s: int, color_result: np.ndarray) -> np.ndarray:
    """Normal map matching the final colour sprite's silhouette (incl. outline pixels)."""
    n = downscale_normals(hi_normal, s)
    mask = color_result[..., 3] > 0
    missing = mask & (n[..., 3] <= 0)
    n[missing, :3] = (0.5, 0.5, 1.0)  # outline pixels: flat, facing camera
    n[..., 3] = mask.astype(np.float32)
    n[~mask, :3] = 0.0
    return n


# ---------------------------------------------------------------- smooth (HD) style


def smooth(hi: np.ndarray, s: int) -> np.ndarray:
    """Regular sprite: box-filtered downsample with soft (anti-aliased) alpha, full colour."""
    low = downscale_average(hi, s) if s > 1 else hi.astype(np.float32).copy()
    clear = low[..., 3] < (0.5 / 255.0)
    low[clear] = 0.0
    return low


def smooth_normals(hi_normal: np.ndarray, s: int, color_result: np.ndarray) -> np.ndarray:
    n = downscale_normals(hi_normal, s) if s > 1 else hi_normal.astype(np.float32).copy()
    a = color_result[..., 3]
    n[..., 3] = a
    n[a <= 0, :3] = 0.0
    return n


# ---------------------------------------------------------------- toon (drawn) style


def _dilate_radius(mask: np.ndarray, r: int) -> np.ndarray:
    for i in range(max(0, r)):
        mask = dilate(mask, N8 if i % 2 else N4)  # alternate -> roughly round brush
    return mask


def toon(hi: np.ndarray, hi_normal: np.ndarray, hi_depth: np.ndarray | None, s: int, settings,
         depth_range: tuple[float, float] = (98.0, 102.0)) -> np.ndarray:
    """Cartoon / hand-drawn look, computed at render resolution then box-filtered down.

    * cel shading: half-Lambert from the normal pass, quantised into ``toon_bands`` flat tones,
      darkest tone tinted with ``toon_shadow_color``;
    * ink lines: silhouette + creases (normal change) + overlaps (depth jumps), ``line_width``
      output pixels wide, anti-aliased by the downsample.
    """
    a = hi[..., 3]
    inside = a >= 0.5
    rgb = hi[..., :3].copy()

    n = hi_normal[..., :3] * 2.0 - 1.0
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    n = np.where(ln > 1e-4, n / np.maximum(ln, 1e-4), np.array([0, 0, 1], np.float32))

    bands = int(settings.toon_bands)
    if bands > 1:
        L = np.asarray(settings.toon_light, np.float32)
        L = L / max(float(np.linalg.norm(L)), 1e-6)
        lam = np.clip((n @ L) * 0.5 + 0.5, 0.0, 1.0)              # half-Lambert: soft, never pitch black
        level = np.minimum(np.floor(lam * bands), bands - 1) / (bands - 1)  # 0 = darkest .. 1 = lit
        shadow = parse_hex_color(settings.toon_shadow_color)
        tint = shadow + (1.0 - shadow) * level[..., None]
        rgb = rgb * tint

    width = float(settings.line_width)
    if width > 0:
        edge = np.zeros_like(inside)
        # creases: normal changes between neighbours
        thr = float(settings.crease_threshold)
        for dy, dx in ((0, 1), (1, 0)):
            nb = _shift(n, dy, dx, 0.0)
            both = inside & _shift(inside, dy, dx, False)
            edge |= both & ((1.0 - (n * nb).sum(-1)) > thr)
        # overlaps: depth jumps (arm in front of the body has the same normal, different depth)
        if hi_depth is not None:
            near, far = depth_range
            z = near + hi_depth[..., 0] * (far - near)
            for dy, dx in ((0, 1), (1, 0)):
                nb = _shift(z, dy, dx, 0.0)
                both = inside & _shift(inside, dy, dx, False)
                edge |= both & (np.abs(z - nb) > float(settings.depth_threshold))
        # silhouette (drawn half outside, half inside the shape)
        r = max(1, int(round(width * s / 2.0)))
        edge |= inside & ~erode(inside, N4)
        ink = _dilate_radius(edge, r - 1)
        outer = _dilate_radius(inside, r) & ~inside
        ink |= outer
        rgb[ink] = parse_hex_color(settings.line_color)
        a = np.where(ink, 1.0, a)

    out = np.concatenate([rgb, a[..., None]], -1).astype(np.float32)
    out[out[..., 3] <= 0] = 0.0
    return smooth(out, s)


# ---------------------------------------------------------------- one entry point


def process_frame(hi: np.ndarray, s: int, settings, palette: Palette | None,
                  hi_normal: np.ndarray | None = None, hi_depth: np.ndarray | None = None,
                  depth_range: tuple[float, float] = (98.0, 102.0)) -> np.ndarray:
    """Colour frame according to PixelSettings (pixel art, smooth or toon)."""
    if settings.style == "toon":
        if hi_normal is None:
            raise ValueError("toon style needs the normal pass (re-render)")
        return toon(hi, hi_normal, hi_depth, s, settings, depth_range)
    if settings.style == "smooth":
        return smooth(hi, s)
    return pixelize(hi, s, palette=palette, method=settings.downscale, alpha_threshold=settings.alpha_threshold,
                    outline=settings.outline, outline_color=settings.outline_color,
                    orphans=settings.remove_orphans, do_despeckle=settings.despeckle,
                    outline_width=settings.outline_width)


def process_normals(hi_normal: np.ndarray, s: int, color_result: np.ndarray, settings) -> np.ndarray:
    if settings.style in ("smooth", "toon"):
        return smooth_normals(hi_normal, s, color_result)
    return pixelize_normals(hi_normal, s, color_result)
