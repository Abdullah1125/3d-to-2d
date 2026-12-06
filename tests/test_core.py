import json
from pathlib import Path

import numpy as np
import pytest

from bonetopix import config as C
from bonetopix import pixelize as px
from bonetopix.palette import Palette, extract_palette, load_palette, parse_hex_color
from bonetopix.sheet import pack

RED, BLUE, DARK = (1, 0, 0), (0, 0, 1), (0.1, 0.05, 0.1)


def hi_square(s=4, size=8, inner=(2, 6), color=RED):
    img = np.zeros((size * s, size * s, 4), np.float32)
    a, b = inner
    img[a * s:b * s, a * s:b * s, :3] = color
    img[a * s:b * s, a * s:b * s, 3] = 1
    return img


def test_downscale_mode_is_crisp_and_on_palette():
    s = 4
    hi = hi_square(s)
    hi[2 * s:2 * s + 1, 2 * s:6 * s, :3] = BLUE  # a 1-subpixel blue line must not survive
    pal = Palette(np.array([RED, BLUE, DARK]))
    out = px.pixelize(hi, s, palette=pal, outline="none", orphans=0)
    assert out.shape == (8, 8, 4)
    opaque = out[out[..., 3] > 0][:, :3]
    assert len(opaque) == 16
    assert np.allclose(opaque, RED)


def test_alpha_is_binary_and_threshold():
    s = 4
    hi = np.zeros((4 * s, 4 * s, 4), np.float32)
    hi[..., :3] = RED
    hi[:s, :s, 3] = 1.0                      # full coverage
    hi[:s, s:s + s // 4, 3] = 1.0            # 25% coverage
    out = px.pixelize(hi, s, palette=Palette(np.array([RED])), outline="none", orphans=0, alpha_threshold=0.5)
    assert set(np.unique(out[..., 3])) <= {0.0, 1.0}
    assert out[0, 0, 3] == 1 and out[0, 1, 3] == 0


def test_outer_outline_ring():
    pal = Palette(np.array([RED, DARK]))
    out = px.pixelize(hi_square(), 4, palette=pal, outline="outer", outline_color="#000000", orphans=0)
    assert out[3, 1, 3] == 1 and np.allclose(out[3, 1, :3], 0)   # left of the square
    assert out[1, 1, 3] == 0                                       # corner stays empty (4-neighbour ring)
    assert np.allclose(out[3, 3, :3], RED)


def test_auto_outline_snaps_to_palette():
    pal = Palette(np.array([RED, DARK, (0.4, 0, 0)]))
    out = px.pixelize(hi_square(), 4, palette=pal, outline="outer", orphans=0)
    ring = out[3, 1, :3]
    assert any(np.allclose(ring, c) for c in pal.colors)


def test_orphans_and_pinholes():
    img = np.zeros((10, 10, 4), np.float32)
    img[1:8, 1:8] = (1, 0, 0, 1)
    img[4, 4, 3] = 0          # pinhole
    img[9, 9] = (1, 0, 0, 1)  # orphan
    img = px.remove_orphans(img, 1)
    img = px.fill_pinholes(img)
    assert img[9, 9, 3] == 0
    assert img[4, 4, 3] == 1


def test_despeckle():
    img = np.zeros((5, 5, 4), np.float32)
    img[...] = (1, 0, 0, 1)
    img[2, 2] = (0, 0, 1, 1)
    assert np.allclose(px.despeckle(img)[2, 2, :3], RED)


def test_normals_downscale_renormalised():
    s = 2
    n = np.zeros((2 * s, 2 * s, 4), np.float32)
    n[..., :3] = (0.5, 0.5, 1.0)
    n[..., 3] = 1
    color = np.ones((2, 2, 4), np.float32)
    out = px.pixelize_normals(n, s, color)
    v = out[..., :3] * 2 - 1
    assert np.allclose(np.linalg.norm(v, axis=-1), 1, atol=1e-5)


def test_extract_palette_finds_dominant_colours():
    rng = np.random.default_rng(1)
    cols = np.array([RED, BLUE, (0, 1, 0)], np.float32)
    pix = cols[rng.integers(0, 3, 3000)] + rng.normal(0, 0.01, (3000, 3)).astype(np.float32)
    pal = extract_palette(np.clip(pix, 0, 1), 3)
    assert len(pal) == 3
    for c in cols:
        assert np.min(np.abs(pal.colors - c).sum(1)) < 0.15


def test_palette_files(tmp_path: Path):
    (tmp_path / "p.hex").write_text("ff0000\n#00ff00\n0000ff\n")
    (tmp_path / "p.gpl").write_text("GIMP Palette\nName: t\nColumns: 0\n#\n255 0 0 red\n0 0 255 blue\n")
    assert len(load_palette(tmp_path / "p.hex")) == 3
    assert len(load_palette(tmp_path / "p.gpl")) == 2
    assert np.allclose(parse_hex_color("#f00"), RED)


def test_pack_bottom_left_rects():
    f = [np.full((4, 3, 4), i, np.float32) for i in range(5)]
    sheet, rects = pack(f, max_columns=2, padding=1)
    assert sheet.shape[:2] == (3 * 6, 2 * 5)
    r0 = rects[0]
    # frame 0 is in the top-left in image space -> highest y in Unity space
    assert (r0["x"], r0["y"], r0["w"], r0["h"]) == (1, sheet.shape[0] - 5, 3, 4)
    top = sheet.shape[0] - (r0["y"] + r0["h"])
    assert np.all(sheet[top:top + 4, r0["x"]:r0["x"] + 3] == 0)


MIN = {"project": {"name": "x", "blend_file": "x.blend"}, "animations": [{"action": "Run"}]}


def test_config_defaults_and_roundtrip():
    cfg = C.from_dict(MIN)
    assert cfg.animations[0].name == "run"
    assert cfg.camera.directions[0].name == "right"
    again = C.from_json(cfg.to_json())
    assert again.to_dict() == cfg.to_dict()


@pytest.mark.parametrize("patch", [
    {"pixel": {"downscale": "bogus"}},
    {"camera": {"sprite_width": 32}},
    {"pixel": {"palette": "none", "downscale": "mode"}},
    {"animations": []},
    {"animations": [{"action": "A", "name": "a"}, {"action": "B", "name": "a"}]},
])
def test_config_errors(patch):
    with pytest.raises(C.ConfigError):
        C.from_dict({**MIN, **patch})


def test_cli_init_and_check(tmp_path, capsys):
    from bonetopix.cli import main
    assert main(["init", str(tmp_path)]) == 0
    assert main(["check", str(tmp_path / "bonetopix.toml")]) == 0
    assert "hero" in capsys.readouterr().out


def test_process_stage_end_to_end(tmp_path):
    """Fake the Blender stage with synthetic renders and run process + Unity export."""
    from bonetopix.imageio import save_rgba
    from bonetopix.process import export_to_unity, process
    s, W, H = 4, 8, 8
    raw = tmp_path / "build" / "raw"
    files = []
    for i in range(3):
        img = hi_square(s, 8, (2, 6 if i < 2 else 7))
        rel = f"run/right/c_{i:04d}.png"
        save_rgba(raw / rel, img)
        n = img.copy(); n[..., :3] = (0.5, 0.5, 1.0)
        save_rgba(raw / f"run/right/n_{i:04d}.png", n)
        files.append(rel)
    (raw / "render_manifest.json").write_text(json.dumps({
        "name": "t", "sprite_width": W, "sprite_height": H, "pivot_px": [4, 1], "pixels_per_unit": 16,
        "supersample": s, "animations": [{"name": "run", "loop": True, "fps": 10, "frames": [1, 3, 5],
                                          "events": [{"frame": 1, "name": "step"}],
                                          "directions": [{"name": "right", "yaw": -90, "color": files,
                                                          "normal": [f.replace("/c_", "/n_") for f in files]}]}]}))
    cfg = C.from_dict({**MIN, "project": {"name": "t", "blend_file": "x.blend"},
                       "pixel": {"palette_size": 4},
                       "export": {"output_dir": "build", "unity_dir": "Game/Assets/Art/T"}}, base_dir=tmp_path)
    m = json.loads(process(cfg, log=lambda *_: None).read_text())
    assert m["pivot"] == {"x": 0.5, "y": 0.125}
    assert m["clips"][0]["name"] == "run_right" and len(m["clips"][0]["frames"]) == 3
    assert m["clips"][0]["events"] == [{"frame": 1, "name": "step"}]
    dst = export_to_unity(cfg, log=lambda *_: None)
    names = sorted(p.name for p in dst.iterdir())
    assert names == ["t.bonetopix.json", "t_palette.hex", "t_run_right.png", "t_run_right_n.png"]


def test_auto_outline_stays_dark_with_light_palette():
    light = Palette(np.array([(0.9, 0.8, 0.7), (0.5, 0.6, 0.9)]))
    out = px.pixelize(hi_square(color=(0.5, 0.6, 0.9)), 4, palette=light, outline="outer", orphans=0)
    assert out[3, 1, :3].max() < 0.4   # outline pixel is dark even though the palette has no dark colour


def test_smooth_style_keeps_soft_edges_and_colours():
    s = 4
    hi = hi_square(s, color=(0.3, 0.6, 0.9))
    hi[2 * s:6 * s, 6 * s:6 * s + 2, :3] = (0.3, 0.6, 0.9)   # half-covered column -> alpha 0.5
    hi[2 * s:6 * s, 6 * s:6 * s + 2, 3] = 1
    st = C.PixelSettings(style="smooth")
    out = px.process_frame(hi, s, st, None)
    assert out.shape == (8, 8, 4)
    assert np.isclose(out[3, 6, 3], 0.5)                      # soft alpha kept
    assert np.allclose(out[3, 3, :3], (0.3, 0.6, 0.9), atol=1e-5)  # exact colour, no palette
    assert out[3, 1, 3] == 0                                  # no outline


def test_smooth_config_needs_no_palette():
    cfg = C.from_dict({**MIN, "pixel": {"style": "smooth", "palette": "none"}})
    assert cfg.pixel.style == "smooth"
    with pytest.raises(C.ConfigError):
        C.from_dict({**MIN, "pixel": {"style": "fancy"}})


def _toon_inputs(s=4):
    hi = hi_square(s, color=(0.9, 0.6, 0.3))
    n = np.zeros_like(hi)
    n[..., :3] = (0.5, 0.5, 1.0)
    n[..., 3] = hi[..., 3]
    n[:, :6 * s // 2, :3] = (0.0, 0.5, 0.5)   # left half faces left (normal -X): crease in the middle
    d = np.full_like(hi, 0.5)
    return hi, n, d


def test_toon_draws_ink_and_cel_tones():
    s = 4
    hi, n, d = _toon_inputs(s)
    st = C.PixelSettings(style="toon", line_width=1.0, line_color="#000000", toon_bands=2)
    out = px.process_frame(hi, s, st, None, n, d)
    assert out.shape == (8, 8, 4)
    assert out[3, 1, 3] > 0 and out[3, 1, :3].max() < 0.25        # outer ink line
    assert out[3, 2, :3].max() < 0.5                                # crease/silhouette ink inside the edge
    lit, shade = out[4, 4, :3], out[4, 3, :3]
    assert not np.allclose(lit, shade)                              # two different cel tones


def test_toon_depth_line_for_overlaps():
    s = 4
    hi, n, d = _toon_inputs(s)
    n[..., :3] = (0.5, 0.5, 1.0)                 # same normal everywhere: no crease...
    d[:, :4 * s] = 0.6                           # ...but a depth jump in the middle
    st = C.PixelSettings(style="toon", line_width=1.0, line_color="#000000", toon_bands=1)
    out = px.process_frame(hi, s, st, None, n, d, (98.0, 102.0))
    assert out[4, 3:5, :3].mean(-1).min() < 0.3  # ink where depth jumps
    st_no_depth = C.PixelSettings(style="toon", line_width=1.0, line_color="#000000", toon_bands=1)
    out2 = px.process_frame(hi, s, st_no_depth, None, n, None)
    assert out2[4, 3:5, :3].mean(-1).min() > 0.5  # without depth there is no line there


def test_outline_width():
    import numpy as np
    from bonetopix import pixelize as px
    img = np.zeros((20, 20, 4), np.float32)
    img[8:12, 8:12] = (0.8, 0.4, 0.2, 1.0)
    one = px.add_outline(img, "outer", "#000000", None, width=1)
    three = px.add_outline(img, "outer", "#000000", None, width=3)
    assert (one[..., 3] > 0).sum() < (three[..., 3] > 0).sum()
    assert three[8, 5, 3] == 1.0 and three[8, 4, 3] == 0.0      # exactly 3 px out to the left
    auto = px.add_outline(img, "outer", "auto", None, width=2)
    assert auto[8, 6, 3] == 1.0 and auto[8, 6, :3].sum() > 0    # colour propagated to 2nd ring
    inner = px.add_outline(img, "inner", "#000000", None, width=2)
    assert (inner[..., 3] > 0).sum() == 16 and (inner[8:12, 8:12, :3].sum(-1) == 0).all()
