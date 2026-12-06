"""Project configuration (bonetopix.toml) loading and validation."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:  # Python 3.11+ (Blender 4.x/5.x ships 3.11+)
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore


class ConfigError(ValueError):
    pass


@dataclass
class Direction:
    name: str
    yaw: float  # degrees, rotation of the camera around world Z. 0 = Blender front view (Numpad 1)


@dataclass
class Animation:
    action: str                 # Blender action name
    name: str = ""              # clip name in Unity (default: action name lowercased)
    loop: bool = True
    fps: float = 0.0            # playback fps of the sprite clip; 0 = auto (scene fps / frame_step = real speed)
    frame_step: int = 2         # render every Nth Blender frame (Dead Cells-like "on twos")
    frame_start: int | None = None
    frame_end: int | None = None
    in_place: str = "auto"      # auto | on | off: remove forward travel (root motion) from the render
    drop_duplicate_last: bool = True  # loops: skip the last frame when it repeats the first pose

    def __post_init__(self):
        if not self.name:
            self.name = self.action.lower().replace(" ", "_")
        if self.frame_step < 1:
            raise ConfigError(f"animation '{self.name}': frame_step must be >= 1")
        if self.fps < 0:
            raise ConfigError(f"animation '{self.name}': fps must be >= 0 (0 = auto)")
        if self.in_place not in ("auto", "on", "off"):
            raise ConfigError(f"animation '{self.name}': in_place must be auto | on | off")


@dataclass
class BlenderSettings:
    executable: str = ""                # empty = auto-detect
    engine: str = "BLENDER_EEVEE"       # BLENDER_EEVEE | CYCLES | BLENDER_WORKBENCH
    samples: int = 16
    target: str = ""                    # object that receives the actions (armature). empty = active object
    frame_objects: list[str] = field(default_factory=list)  # objects used for auto-framing (empty = all visible meshes)
    view_transform: str = "Standard"    # keep colors exact for palette mapping
    lighting: str = "flat"              # flat: uniform white light (true texture colours, light it in Unity)
                                        # scene: use the lights of the .blend


@dataclass
class CameraSettings:
    pixels_per_unit: float = 32.0       # sprite pixels per Blender unit (meter)
    elevation: float = 0.0              # degrees, 0 = pure side/front view, 30 = looking down
    sprite_width: int = 0               # 0 = auto from animation bounds
    sprite_height: int = 0
    pivot: list[float] = field(default_factory=lambda: [0.5, 0.0])  # normalized; used only with fixed size
    margin: int = 2                     # pixels of padding around auto-framed bounds
    supersample: int = 8                # render at N x resolution, then downsample
    directions: list[Direction] = field(default_factory=lambda: [Direction("right", -90.0)])


@dataclass
class PixelSettings:
    style: str = "pixel"                # pixel: crisp pixel art | smooth: regular HD sprite (soft edges, full colour)
                                        # toon: drawn/cartoon look - ink lines + cel shading, soft edges
    downscale: str = "mode"             # mode | average | nearest
    alpha_threshold: float = 0.5        # subpixel coverage needed for a pixel to be opaque
    palette: str = "auto"               # "auto", "none" or path to .hex/.gpl/.png palette
    palette_size: int = 24              # for "auto"
    outline: str = "outer"              # none | outer | inner
    outline_width: int = 1              # outline thickness in output pixels (1-4)
    outline_color: str = "auto"         # "auto" (darkened neighbour) or "#rrggbb"
    remove_orphans: int = 1             # drop opaque islands of <= N pixels (0 = off)
    despeckle: bool = True              # replace lone pixels surrounded by one colour
    normal_map: bool = True             # export *_n.png normal maps for Unity 2D lights
    # --- toon style ---
    toon_bands: int = 3                 # number of flat shading tones (1 = no shading)
    toon_light: list[float] = field(default_factory=lambda: [-0.5, 0.6, 0.6])  # camera space: x right, y up, z to viewer
    toon_shadow_color: str = "#8a84b4"  # tint of the darkest tone (multiplied with the texture)
    line_width: float = 2.0             # ink line width in output pixels (0 = no lines)
    line_color: str = "#1c1622"
    crease_threshold: float = 0.45      # 0..2: normal change that draws an inner line (lower = more lines)
    depth_threshold: float = 0.08       # metres of depth jump that draws a line (arm in front of body)


@dataclass
class ExportSettings:
    output_dir: str = "build"           # raw renders + processed sprites
    unity_dir: str = ""                 # e.g. ../MyGame/Assets/Art/Hero (copied there after build)
    max_columns: int = 8
    padding: int = 1
    preview_gif: bool = True
    preview_scale: int = 4


@dataclass
class Config:
    name: str
    blend_file: str
    blender: BlenderSettings
    camera: CameraSettings
    pixel: PixelSettings
    export: ExportSettings
    animations: list[Animation]
    base_dir: str = "."

    # ---- path helpers -------------------------------------------------
    def path(self, p: str) -> Path:
        pp = Path(os.path.expanduser(p))
        return pp if pp.is_absolute() else (Path(self.base_dir) / pp).resolve()

    @property
    def blend_path(self) -> Path:
        return self.path(self.blend_file)

    @property
    def output_path(self) -> Path:
        return self.path(self.export.output_dir)

    @property
    def raw_dir(self) -> Path:
        return self.output_path / "raw"

    @property
    def sprites_dir(self) -> Path:
        return self.output_path / "sprites"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)


def _section(data: dict, key: str, cls, conv=None):
    raw = dict(data.get(key, {}) or {})
    if conv:
        raw = conv(raw)
    try:
        return cls(**raw)
    except TypeError as e:
        raise ConfigError(f"[{key}]: {e}") from None


def _conv_camera(raw: dict) -> dict:
    dirs = raw.get("directions")
    if dirs is not None:
        out = []
        for d in dirs:
            if isinstance(d, (int, float)):
                out.append(Direction(name=f"{int(d)}", yaw=float(d)))
            elif isinstance(d, dict):
                out.append(Direction(name=str(d["name"]), yaw=float(d.get("yaw", 0.0))))
            elif isinstance(d, Direction):
                out.append(d)
            else:
                raise ConfigError(f"invalid direction entry: {d!r}")
        if not out:
            raise ConfigError("[camera].directions must not be empty")
        raw["directions"] = out
    return raw


def from_dict(data: dict, base_dir: str | os.PathLike = ".") -> Config:
    project = data.get("project", {})
    if "name" not in project:
        raise ConfigError("[project].name is required")
    if "blend_file" not in project:
        raise ConfigError("[project].blend_file is required")
    anims_raw = data.get("animations", [])
    if not anims_raw:
        raise ConfigError("at least one [[animations]] entry is required")
    anims = []
    for a in anims_raw:
        try:
            anims.append(Animation(**a))
        except TypeError as e:
            raise ConfigError(f"[[animations]]: {e}") from None
    names = [a.name for a in anims]
    if len(set(names)) != len(names):
        raise ConfigError(f"duplicate animation names: {names}")

    cfg = Config(
        name=str(project["name"]),
        blend_file=str(project["blend_file"]),
        blender=_section(data, "blender", BlenderSettings),
        camera=_section(data, "camera", CameraSettings, _conv_camera),
        pixel=_section(data, "pixel", PixelSettings),
        export=_section(data, "export", ExportSettings),
        animations=anims,
        base_dir=str(Path(base_dir).resolve()),
    )
    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    c, p = cfg.camera, cfg.pixel
    if c.supersample < 1:
        raise ConfigError("[camera].supersample must be >= 1")
    if c.pixels_per_unit <= 0:
        raise ConfigError("[camera].pixels_per_unit must be > 0")
    if (c.sprite_width == 0) != (c.sprite_height == 0):
        raise ConfigError("[camera] set both sprite_width and sprite_height, or neither (auto)")
    if p.style not in ("pixel", "smooth", "toon"):
        raise ConfigError("[pixel].style must be pixel | smooth | toon")
    if p.style == "toon":
        if p.toon_bands < 1:
            raise ConfigError("[pixel].toon_bands must be >= 1")
        if len(p.toon_light) != 3:
            raise ConfigError("[pixel].toon_light must be [x, y, z]")
        if p.line_width < 0:
            raise ConfigError("[pixel].line_width must be >= 0")
    if cfg.blender.lighting not in ("flat", "scene"):
        raise ConfigError("[blender].lighting must be flat | scene")
    if p.downscale not in ("mode", "average", "nearest"):
        raise ConfigError("[pixel].downscale must be mode | average | nearest")
    if p.outline not in ("none", "outer", "inner"):
        raise ConfigError("[pixel].outline must be none | outer | inner")
    if not 1 <= p.outline_width <= 8:
        raise ConfigError("[pixel].outline_width must be 1..8")
    if not 0.0 < p.alpha_threshold < 1.0:
        raise ConfigError("[pixel].alpha_threshold must be between 0 and 1")
    if not 0.0 < p.alpha_threshold <= 1.0:
        raise ConfigError("[pixel].alpha_threshold must be in (0, 1]")
    if p.style == "pixel" and p.palette == "none" and p.downscale == "mode":
        raise ConfigError('[pixel] downscale = "mode" needs a palette ("auto" or a file)')
    if p.palette == "auto" and not 2 <= p.palette_size <= 256:
        raise ConfigError("[pixel].palette_size must be in [2, 256]")
    dnames = [d.name for d in c.directions]
    if len(set(dnames)) != len(dnames):
        raise ConfigError(f"duplicate direction names: {dnames}")


def load(path: str | os.PathLike) -> Config:
    path = Path(path)
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        if tomllib is None:
            raise ConfigError("TOML needs Python 3.11+; use a .json config instead")
        with open(path, "rb") as f:
            data = tomllib.load(f)
    return from_dict(data, base_dir=path.parent)


def from_json(text: str) -> Config:
    """Rebuild a Config produced by :meth:`Config.to_json` (used for the Blender job file)."""
    d = json.loads(text)
    data = {
        "project": {"name": d["name"], "blend_file": d["blend_file"]},
        "blender": d["blender"],
        "camera": d["camera"],
        "pixel": d["pixel"],
        "export": d["export"],
        "animations": d["animations"],
    }
    return from_dict(data, base_dir=d.get("base_dir", "."))
