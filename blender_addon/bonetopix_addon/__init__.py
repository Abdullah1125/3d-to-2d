"""BoneToPix Blender add-on: 3D animations -> pixel-art sprite sheets, one click.

Sidebar (N) > BoneToPix. Settings live on the scene and can be saved as a
bonetopix.toml so the same bake runs headless from the CLI / Unity.
"""

bl_info = {
    "name": "BoneToPix",
    "author": "BoneToPix",
    "version": (0, 1, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > BoneToPix",
    "description": "Bake 3D animations into pixel-art sprite sheets for Unity",
    "category": "Animation",
}

import math
import sys
import tempfile
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty,
                       PointerProperty, StringProperty)


def _core():
    """Import the core package: vendored inside the add-on zip, or from the repo in dev mode."""
    try:
        from . import bonetopix  # type: ignore  # vendored by tools/build_addon.py
        return bonetopix
    except ImportError:
        repo = Path(__file__).resolve().parents[2]
        if (repo / "bonetopix").is_dir() and str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        import bonetopix
        return bonetopix


# ---------------------------------------------------------------- properties


class BTP_Anim(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="", default=True)
    action: StringProperty(name="Action")
    clip: StringProperty(name="Clip name", description="Unity clip name (empty = action name)")
    loop: BoolProperty(name="Loop", default=True)
    fps: FloatProperty(name="FPS", default=0.0, min=0.0, max=60.0,
                       description="Sprite clip speed. 0 = auto (scene fps / step, i.e. the real speed)")
    in_place: EnumProperty(name="In place", default="auto",
                           items=[("auto", "Auto", "Remove forward travel if the animation moves"),
                                  ("on", "On", "Always remove forward travel"),
                                  ("off", "Off", "Keep root motion in the sprites")])
    frame_step: IntProperty(name="Step", default=2, min=1, max=12,
                            description="Render every Nth frame (2 = animate on twos)")


class BTP_Dir(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", default="right")
    yaw: FloatProperty(name="Yaw", default=-90.0, description="Camera yaw in degrees. 0 = front view (Numpad 1)",
                       update=lambda self, ctx: _refresh_view_cam(ctx))


class BTP_Settings(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", default="character")
    target: PointerProperty(name="Rig", type=bpy.types.Object, description="Object that plays the actions")
    output_dir: StringProperty(name="Output", default="//bonetopix_build", subtype="DIR_PATH")
    unity_dir: StringProperty(name="Unity folder", default="", subtype="DIR_PATH",
                              description="A folder inside your Unity project's Assets (optional)")
    engine: EnumProperty(name="Engine", items=[("BLENDER_EEVEE", "EEVEE", ""), ("CYCLES", "Cycles", ""),
                                               ("BLENDER_WORKBENCH", "Workbench", "")], default="BLENDER_EEVEE")
    lighting: EnumProperty(name="Lighting", default="flat",
                           items=[("flat", "Flat (texture colours)", "Even white light; add lighting in Unity with normal maps"),
                                  ("scene", "Scene lights", "Use the lights in this .blend")])
    samples: IntProperty(name="Samples", default=16, min=1, max=1024)
    pixels_per_unit: FloatProperty(name="Pixels / meter", default=32.0, min=1.0,
                                   update=lambda self, ctx: _refresh_view_cam(ctx))
    supersample: IntProperty(name="Supersample", default=8, min=1, max=16)
    elevation: FloatProperty(name="Camera angle", default=0.0, min=0.0, max=math.radians(89.0), subtype="ANGLE",
                             description="How much the camera looks down. 0 = side view, 30 = 3/4, 35 = isometric, "
                                         "60 = top-down", update=lambda self, ctx: _refresh_view_cam(ctx))
    margin: IntProperty(name="Margin", default=2, min=0, max=64)
    style: EnumProperty(name="Output", default="pixel", update=lambda self, ctx: _style_changed(self),
                        items=[("pixel", "Pixel Art", "Crisp pixels, palette, outline"),
                               ("smooth", "Smooth (HD)", "Regular 2D sprite: soft edges, full colour. "
                                                         "Use a higher Pixels/meter, e.g. 100-200"),
                               ("toon", "Drawn (Toon)", "Hand-drawn / cartoon look: ink lines + cel shading. "
                                                        "Use a higher Pixels/meter, e.g. 100-200")])
    toon_bands: IntProperty(name="Shading tones", default=3, min=1, max=8,
                            description="Flat shading steps (1 = no shading, only lines)")
    line_width: FloatProperty(name="Line width", default=2.0, min=0.0, max=12.0,
                              description="Ink line width in output pixels (0 = no lines)")
    line_color: FloatVectorProperty(name="Line colour", subtype="COLOR_GAMMA", size=3, min=0, max=1,
                                    default=(0.11, 0.086, 0.133))
    toon_shadow_color: FloatVectorProperty(name="Shadow tint", subtype="COLOR_GAMMA", size=3, min=0, max=1,
                                           default=(0.54, 0.52, 0.71))
    crease_threshold: FloatProperty(name="Inner line amount", default=0.45, min=0.05, max=2.0,
                                    description="Lower = more inner lines (creases)")
    downscale: EnumProperty(name="Downscale", items=[("mode", "Mode (crisp)", ""), ("average", "Average", ""),
                                                     ("nearest", "Nearest", "")], default="mode")
    palette: StringProperty(name="Palette file", default="", subtype="FILE_PATH",
                            description=".hex/.gpl/.png palette. Empty = auto-extract")
    palette_size: IntProperty(name="Auto colours", default=24, min=2, max=256)
    outline: EnumProperty(name="Outline", items=[("outer", "Outer", ""), ("inner", "Inner", ""), ("none", "None", "")])
    outline_width: IntProperty(name="Outline width", default=1, min=1, max=4, description="Outline thickness in pixels")
    outline_color: StringProperty(name="Outline colour", default="auto", description='"auto" or #rrggbb')
    alpha_threshold: FloatProperty(name="Edge cut", default=0.5, min=0.05, max=0.95,
                                   description="How much of a pixel must be covered to be drawn. "
                                               "Lower = fuller/bolder silhouette, higher = thinner, sharper edges")
    despeckle: BoolProperty(name="Clean specks", default=True,
                            description="Replace single stray pixels surrounded by one colour")
    remove_orphans: IntProperty(name="Remove islands ≤", default=1, min=0, max=32)
    normal_map: BoolProperty(name="Normal maps", default=True)
    animations: CollectionProperty(type=BTP_Anim)
    anim_index: IntProperty()
    directions: CollectionProperty(type=BTP_Dir)
    dir_index: IntProperty(update=lambda self, ctx: _refresh_view_cam(ctx))


def _style_changed(s) -> None:
    """Smooth/toon need many pixels per meter, pixel art few: switch to a sensible value."""
    if s.style in ("smooth", "toon") and s.pixels_per_unit < 64:
        s.pixels_per_unit = 128.0
        if s.supersample > 4:
            s.supersample = 3
    elif s.style == "pixel" and s.pixels_per_unit > 64:
        s.pixels_per_unit = 32.0
        s.supersample = 8


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c)


def _abs(p: str) -> str:
    return bpy.path.abspath(p) if p else ""


def settings_to_dict(s: BTP_Settings) -> dict:
    anims = [{"action": a.action, "name": a.clip or "", "loop": a.loop, "fps": a.fps, "frame_step": a.frame_step,
              "in_place": a.in_place}
             for a in s.animations if a.enabled and a.action]
    dirs = [{"name": d.name, "yaw": d.yaw} for d in s.directions] or [{"name": "right", "yaw": -90.0}]
    return {
        "project": {"name": s.name, "blend_file": bpy.data.filepath or "unsaved.blend"},
        "blender": {"engine": s.engine, "samples": s.samples, "target": s.target.name if s.target else "",
                    "lighting": s.lighting},
        "camera": {"pixels_per_unit": s.pixels_per_unit, "supersample": s.supersample,
                   "elevation": math.degrees(s.elevation),
                   "margin": s.margin, "directions": dirs},
        "pixel": {"style": s.style, "toon_bands": s.toon_bands, "line_width": s.line_width,
                  "line_color": _hex(s.line_color), "toon_shadow_color": _hex(s.toon_shadow_color),
                  "crease_threshold": s.crease_threshold, "downscale": s.downscale, "palette": _abs(s.palette) or "auto", "palette_size": s.palette_size,
                  "outline": s.outline, "outline_width": s.outline_width, "outline_color": s.outline_color,
                  "remove_orphans": s.remove_orphans, "alpha_threshold": s.alpha_threshold, "despeckle": s.despeckle,
                  "normal_map": s.normal_map},
        "export": {"output_dir": _abs(s.output_dir), "unity_dir": _abs(s.unity_dir)},
        "animations": anims,
    }


def settings_to_config(s: BTP_Settings, allow_no_anims: bool = False):
    core = _core()
    from importlib import import_module
    C = import_module(core.__name__ + ".config")
    base = Path(bpy.data.filepath).parent if bpy.data.filepath else Path(tempfile.gettempdir())
    d = settings_to_dict(s)
    if allow_no_anims and not d["animations"]:
        d["animations"] = [{"action": "__preview__"}]
    return C.from_dict(d, base_dir=base)


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(v)


def dict_to_toml(d: dict) -> str:
    lines = []
    for sec in ("project", "blender", "camera", "pixel", "export"):
        lines.append(f"[{sec}]")
        lines += [f"{k} = {_toml_value(v)}" for k, v in d[sec].items()]
        lines.append("")
    for a in d["animations"]:
        lines.append("[[animations]]")
        lines += [f"{k} = {_toml_value(v)}" for k, v in a.items() if v != ""]
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- operators


class BTP_OT_sync_actions(bpy.types.Operator):
    bl_idname = "bonetopix.sync_actions"
    bl_label = "Sync Actions"
    bl_description = "Add every action in the file to the list (keeps existing settings)"

    def execute(self, context):
        s = context.scene.bonetopix
        have = {a.action for a in s.animations}
        for act in sorted(bpy.data.actions, key=lambda a: a.name):
            if act.name not in have:
                it = s.animations.add()
                it.action = act.name
        for i in reversed(range(len(s.animations))):
            if s.animations[i].action not in bpy.data.actions:
                s.animations.remove(i)
        if not s.directions:
            d = s.directions.add()
            d.name, d.yaw = "right", -90.0
        if s.target is None:
            arms = [o for o in context.scene.objects if o.type == "ARMATURE"]
            if arms:
                s.target = arms[0]
        return {"FINISHED"}


class BTP_OT_dir_add(bpy.types.Operator):
    bl_idname = "bonetopix.dir_add"
    bl_label = "Add Direction"
    preset: EnumProperty(items=[("ONE", "Add one", ""), ("FOUR", "4 directions", ""), ("EIGHT", "8 directions", "")])

    def execute(self, context):
        s = context.scene.bonetopix
        if self.preset == "ONE":
            d = s.directions.add()
            d.name, d.yaw = f"dir{len(s.directions)}", 0.0
            return {"FINISHED"}
        s.directions.clear()
        names = ["s", "se", "e", "ne", "n", "nw", "w", "sw"]
        step = 2 if self.preset == "FOUR" else 1
        for i in range(0, 8, step):
            d = s.directions.add()
            d.name, d.yaw = names[i], -45.0 * i
        return {"FINISHED"}


class BTP_OT_dir_remove(bpy.types.Operator):
    bl_idname = "bonetopix.dir_remove"
    bl_label = "Remove Direction"

    def execute(self, context):
        s = context.scene.bonetopix
        if s.directions:
            s.directions.remove(s.dir_index)
            s.dir_index = max(0, s.dir_index - 1)
        return {"FINISHED"}


class BTP_OT_import_fbx(bpy.types.Operator):
    """Import a character + animation FBX files (e.g. Mixamo) in one go.

    The first file becomes the character. From every other file only the
    animation is kept: it is renamed after the file (run.fbx -> "Run"), protected
    with a fake user, and the duplicate armature/mesh that came with it is deleted.
    """
    bl_idname = "bonetopix.import_fbx"
    bl_label = "Import Character / Animations (FBX)"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.fbx", options={"HIDDEN"})
    directory: StringProperty(subtype="DIR_PATH")
    files: CollectionProperty(type=bpy.types.OperatorFileListElement)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        import addon_utils
        if not hasattr(bpy.ops.import_scene, "fbx"):
            addon_utils.enable("io_scene_fbx", default_set=True)
        s = context.scene.bonetopix
        names = sorted(f.name for f in self.files if f.name.lower().endswith(".fbx"))
        if not names:
            self.report({"ERROR"}, "Select one or more .fbx files")
            return {"CANCELLED"}
        # Put the file whose name looks like a plain character first (idle/character/t-pose).
        names.sort(key=lambda n: (0 if any(k in n.lower() for k in ("idle", "character", "pose", "skin")) else 1, n))

        core = _core()
        from importlib import import_module
        render = import_module(core.__name__ + ".blender.render")

        target = s.target if s.target and s.target.type == "ARMATURE" else None
        imported = []
        for name in names:
            before = set(bpy.data.objects)
            path = str(Path(self.directory) / name)
            try:
                bpy.ops.import_scene.fbx(filepath=path)
            except Exception as e:
                self.report({"ERROR"}, f"{name}: {e}")
                return {"CANCELLED"}
            new = [o for o in bpy.data.objects if o not in before]
            arm = next((o for o in new if o.type == "ARMATURE"), None)
            if arm is None:
                self.report({"WARNING"}, f"{name}: no armature found, skipped")
                continue
            act = arm.animation_data.action if arm.animation_data else None
            if act is not None:
                act.name = Path(name).stem.replace("_", " ").title()
                act.use_fake_user = True
            if target is None:
                target = arm
                arm.name = "Armature"
                s.target = arm
                if not s.name or s.name == "character":
                    s.name = "hero"
            else:
                # keep only the animation: drop the duplicate rig and its meshes
                for o in new:
                    bpy.data.objects.remove(o, do_unlink=True)
            if act is not None:
                imported.append(act)

        if target is None:
            self.report({"ERROR"}, "No armature imported")
            return {"CANCELLED"}
        for o in context.view_layer.objects:
            o.select_set(False)
        target.select_set(True)
        context.view_layer.objects.active = target
        if imported:
            render.apply_action(target, imported[-1])
            fs, fe = imported[-1].frame_range
            context.scene.frame_start, context.scene.frame_end = int(fs), int(fe)
        _purge_orphans()
        bpy.ops.bonetopix.sync_actions()
        for a in s.animations:
            low = a.action.lower()
            if "idle" in low:
                a.fps, a.frame_step = 0.0, 3
            elif any(k in low for k in ("run", "walk", "jog", "sprint")):
                a.fps, a.frame_step = 0.0, 2
            elif any(k in low for k in ("attack", "hit", "jump", "death", "die", "slash", "punch", "kick")):
                a.loop, a.fps, a.frame_step = False, 0.0, 2
        self.report({"INFO"}, f"Rig '{target.name}', actions: {', '.join(a.name for a in imported) or '-'}")
        return {"FINISHED"}


def _purge_orphans():
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials):
        for item in list(coll):
            if item.users == 0 and not item.use_fake_user:
                coll.remove(item)


class BTP_OT_save_toml(bpy.types.Operator):
    bl_idname = "bonetopix.save_toml"
    bl_label = "Save bonetopix.toml"
    bl_description = "Write these settings next to the .blend for headless/CLI/Unity builds"

    def execute(self, context):
        if not bpy.data.filepath:
            self.report({"ERROR"}, "Save the .blend first")
            return {"CANCELLED"}
        d = settings_to_dict(context.scene.bonetopix)
        blend = Path(bpy.data.filepath)
        d["project"]["blend_file"] = blend.name
        path = blend.parent / "bonetopix.toml"
        path.write_text(dict_to_toml(d), encoding="utf-8")
        self.report({"INFO"}, f"Wrote {path}")
        return {"FINISHED"}


class BTP_OT_bake(bpy.types.Operator):
    bl_idname = "bonetopix.bake"
    bl_label = "Bake Sprites"
    bl_description = "Render all enabled actions, pixelize, pack sheets and copy to Unity"

    render_only: BoolProperty(default=False)

    def execute(self, context):
        try:
            cfg = settings_to_config(context.scene.bonetopix)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        core = _core()
        from importlib import import_module
        render = import_module(core.__name__ + ".blender.render")
        process = import_module(core.__name__ + ".process")
        wm = context.window_manager
        wm.progress_begin(0, 100)

        def prog(done, total, msg):
            wm.progress_update(int(100 * done / max(total, 1)))
            print(f"BoneToPix [{done}/{total}] {msg}")

        try:
            render.render_all(cfg, progress=prog)
            if not self.render_only:
                logs = []
                process.process(cfg, log=logs.append)
                dst = process.export_to_unity(cfg, log=logs.append)
                print("\n".join(logs))
                self.report({"INFO"}, f"BoneToPix: done -> {dst or cfg.sprites_dir}")
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.report({"ERROR"}, f"BoneToPix: {e}")
            return {"CANCELLED"}
        finally:
            wm.progress_end()
        return {"FINISHED"}


class BTP_OT_preview(bpy.types.Operator):
    bl_idname = "bonetopix.preview"
    bl_label = "Preview Current Frame"
    bl_description = "Render the current frame for the selected direction and show the pixelized result"

    def execute(self, context):
        s = context.scene.bonetopix
        core = _core()
        from importlib import import_module
        render = import_module(core.__name__ + ".blender.render")
        px = import_module(core.__name__ + ".pixelize")
        pal = import_module(core.__name__ + ".palette")
        io = import_module(core.__name__ + ".imageio")
        try:
            cfg = settings_to_config(s, allow_no_anims=True)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        scene = context.scene
        d = cfg.camera.directions[min(s.dir_index, len(cfg.camera.directions) - 1)]
        tmp = Path(tempfile.gettempdir()) / "bonetopix_preview.png"
        with render.preserved_scene(scene):
            target = render.get_target(cfg, scene)
            anchor = target.matrix_world.translation.copy()
            # Frame only the current pose so the preview is fast.
            w, h, pvx, pvy = _preview_layout(render, cfg, scene, anchor, d)
            render.configure_render(scene, cfg, w, h)
            cam = render.make_camera(scene)
            render.place_camera(cam, d, cfg, anchor, w, h, (pvx, pvy))
            if cfg.blender.lighting == "flat" or cfg.pixel.style == "toon":
                render.use_flat_lighting(scene)
            render.render_file(scene, tmp)
            extra = {}
            if cfg.pixel.style == "toon":
                vl = context.view_layer
                for pas, mat in (("normal", render.normal_material()), ("depth", render.depth_material())):
                    vl.material_override = mat
                    render.set_view_transform(scene, "Raw")
                    path = tmp.with_name(f"bonetopix_preview_{pas}.png")
                    render.render_file(scene, path)
                    extra[pas] = path
                vl.material_override = None
        hi = io.load_rgba(tmp)
        hn = io.load_rgba(extra["normal"]) if "normal" in extra else None
        hd = io.load_rgba(extra["depth"]) if "depth" in extra else None
        p = cfg.pixel
        palette = None
        if p.style == "pixel" and p.palette != "none":
            if p.palette == "auto":
                low = px.downscale_average(hi, cfg.camera.supersample)
                palette = pal.extract_palette(low[low[..., 3] > 0.99][:, :3], p.palette_size)
            else:
                palette = pal.load_palette(p.palette)
        out = px.process_frame(hi, cfg.camera.supersample, p, palette, hn, hd,
                               (render.DEPTH_NEAR, render.DEPTH_FAR))
        img = bpy.data.images.get("BoneToPix Preview")
        if img is None or tuple(img.size) != (out.shape[1], out.shape[0]):
            if img is not None:
                bpy.data.images.remove(img)
            img = bpy.data.images.new("BoneToPix Preview", out.shape[1], out.shape[0], alpha=True)
        img.colorspace_settings.name = "Non-Color"  # show exact palette values
        img.pixels.foreach_set(out[::-1].ravel())
        img.update()
        for area in context.screen.areas:
            if area.type == "IMAGE_EDITOR":
                area.spaces.active.image = img
                break
        self.report({"INFO"}, f"Preview {out.shape[1]}x{out.shape[0]} px, "
                              f"{len(palette) if palette else 'all'} colours "
                              "(open an Image Editor to see 'BoneToPix Preview')")
        return {"FINISHED"}


def _preview_layout(render, cfg, scene, anchor, direction=None):
    from mathutils import Vector
    c = cfg.camera
    if c.sprite_width and c.sprite_height:
        return c.sprite_width, c.sprite_height, c.pivot[0] * c.sprite_width, c.pivot[1] * c.sprite_height
    dg = bpy.context.evaluated_depsgraph_get()
    obs = render.framing_objects(cfg, scene)
    pts = [ob.evaluated_get(dg).matrix_world @ Vector(v) for ob in obs for v in ob.evaluated_get(dg).bound_box]
    _, r, u = render.camera_basis(direction or c.directions[0], c.elevation)
    us = [(p - anchor).dot(r) for p in pts]
    vs = [(p - anchor).dot(u) for p in pts]
    ppu, m = c.pixels_per_unit, c.margin
    if cfg.pixel.style == "pixel" and cfg.pixel.outline == "outer":
        m = max(m, cfg.pixel.outline_width + 1)
    px = math.ceil(max(0, -min(us)) * ppu) + m
    py = math.ceil(max(0, -min(vs)) * ppu) + m
    return (px + math.ceil(max(0, max(us)) * ppu) + m, py + math.ceil(max(0, max(vs)) * ppu) + m, px, py)


# ---------------------------------------------------------------- camera angle helpers

VIEW_CAM = "BoneToPix View"
ANGLE_PRESETS = [("SIDE", "Side", 0.0), ("LOW", "Low", 20.0), ("THREE_Q", "3/4", 30.0),
                 ("ISO", "Iso", 35.264), ("TOP", "Top", 60.0)]


def _refresh_view_cam(context) -> None:
    """Keep the 'BoneToPix View' camera in sync with the angle/direction settings."""
    scene = context.scene if context else bpy.context.scene
    cam = bpy.data.objects.get(VIEW_CAM)
    if cam is None or scene is None:
        return
    s = scene.bonetopix
    try:
        cfg = settings_to_config(s, allow_no_anims=True)
    except Exception:
        return
    core = _core()
    from importlib import import_module
    render = import_module(core.__name__ + ".blender.render")
    try:
        target = render.get_target(cfg, scene)
    except Exception:
        return
    d = cfg.camera.directions[min(s.dir_index, len(cfg.camera.directions) - 1)]
    anchor = target.matrix_world.translation.copy()
    w, h, pvx, pvy = _preview_layout(render, cfg, scene, anchor, d)
    render.place_camera(cam, d, cfg, anchor, w, h, (pvx, pvy))
    # aspect of the camera frame = sprite cell (only resolution is touched, not engine/output)
    scene.render.resolution_x, scene.render.resolution_y = max(4, w * 4), max(4, h * 4)
    scene.render.resolution_percentage = 100


class BTP_OT_angle_preset(bpy.types.Operator):
    bl_idname = "bonetopix.angle_preset"
    bl_label = "Camera Angle Preset"
    bl_description = "Side 0, Low 20, 3/4 30, Isometric 35.26, Top-down 60 degrees"
    angle: FloatProperty()

    def execute(self, context):
        context.scene.bonetopix.elevation = math.radians(self.angle)
        return {"FINISHED"}


class BTP_OT_view_camera(bpy.types.Operator):
    bl_idname = "bonetopix.view_camera"
    bl_label = "Look Through BoneToPix Camera"
    bl_description = ("Create/update a camera that shows exactly what will be baked for the selected direction "
                      "and look through it. It follows angle and direction changes")

    def execute(self, context):
        scene = context.scene
        cam = bpy.data.objects.get(VIEW_CAM)
        if cam is None:
            cam = bpy.data.objects.new(VIEW_CAM, bpy.data.cameras.new(VIEW_CAM))
            scene.collection.objects.link(cam)
        cam.hide_render = True
        scene.camera = cam
        _refresh_view_cam(context)
        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                break
        return {"FINISHED"}


class BTP_OT_view_camera_remove(bpy.types.Operator):
    bl_idname = "bonetopix.view_camera_remove"
    bl_label = "Remove View Camera"

    def execute(self, context):
        cam = bpy.data.objects.get(VIEW_CAM)
        if cam is not None:
            data = cam.data
            bpy.data.objects.remove(cam, do_unlink=True)
            if data and data.users == 0:
                bpy.data.cameras.remove(data)
        return {"FINISHED"}


# ---------------------------------------------------------------- UI


class BTP_UL_anims(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "enabled")
        row.label(text=item.action, icon="ACTION")
        row.prop(item, "fps", text="")
        row.prop(item, "loop", text="", icon="FILE_REFRESH")


class BTP_UL_dirs(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "name", text="", emboss=False)
        row.prop(item, "yaw", text="")


class BTP_PT_main(bpy.types.Panel):
    bl_label = "BoneToPix"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BoneToPix"

    def draw(self, context):
        s = context.scene.bonetopix
        L = self.layout
        L.operator("bonetopix.import_fbx", icon="IMPORT")
        col = L.column(align=True)
        col.prop(s, "name")
        col.prop(s, "target")
        col.prop(s, "output_dir")
        col.prop(s, "unity_dir")
        L.prop(s, "style", text="Output")
        row = L.row(align=True)
        row.prop(s, "pixels_per_unit")

        L.label(text="Animations")
        row = L.row()
        row.template_list("BTP_UL_anims", "", s, "animations", s, "anim_index", rows=4)
        row.operator("bonetopix.sync_actions", text="", icon="FILE_REFRESH")
        if s.animations and 0 <= s.anim_index < len(s.animations):
            a = s.animations[s.anim_index]
            box = L.box()
            box.prop(a, "clip")
            r = box.row(align=True)
            r.prop(a, "frame_step")
            r.prop(a, "fps")
            box.prop(a, "in_place")

        L.label(text="Camera angle")
        box = L.box()
        box.prop(s, "elevation", slider=True)
        r = box.row(align=True)
        for _, label, ang in ANGLE_PRESETS:
            op = r.operator("bonetopix.angle_preset", text=label, depress=abs(math.degrees(s.elevation) - ang) < 0.05)
            op.angle = ang
        r = box.row(align=True)
        has_cam = bpy.data.objects.get(VIEW_CAM) is not None
        r.operator("bonetopix.view_camera", icon="VIEW_CAMERA", text="Update View" if has_cam else "Look Through")
        if has_cam:
            r.operator("bonetopix.view_camera_remove", icon="X", text="")

        L.label(text="Directions")
        row = L.row()
        row.template_list("BTP_UL_dirs", "", s, "directions", s, "dir_index", rows=2)
        c = row.column(align=True)
        c.operator("bonetopix.dir_add", text="", icon="ADD").preset = "ONE"
        c.operator("bonetopix.dir_remove", text="", icon="REMOVE")
        r = L.row(align=True)
        r.operator("bonetopix.dir_add", text="4 dirs").preset = "FOUR"
        r.operator("bonetopix.dir_add", text="8 dirs").preset = "EIGHT"

        L.operator("bonetopix.preview", icon="IMAGE_DATA")
        L.operator("bonetopix.bake", icon="RENDER_ANIMATION").render_only = False
        L.operator("bonetopix.save_toml", icon="FILE_TICK")


class BTP_PT_render(bpy.types.Panel):
    bl_label = "Camera & Render"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BoneToPix"
    bl_parent_id = "BTP_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.bonetopix
        col = self.layout.column(align=True)
        for p in ("engine", "samples", "lighting", "pixels_per_unit", "supersample", "margin"):
            col.prop(s, p)


class BTP_PT_pixel(bpy.types.Panel):
    bl_label = "Pixel Art"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BoneToPix"
    bl_parent_id = "BTP_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.bonetopix
        col = self.layout.column(align=True)
        col.prop(s, "style")
        if s.style == "pixel":
            col.label(text="Sharpness")
            for p in ("downscale", "alpha_threshold", "palette", "palette_size", "remove_orphans", "despeckle"):
                col.prop(s, p)
            col.separator()
            col.label(text="Outline")
            col.prop(s, "outline", text="")
            if s.outline != "none":
                col.prop(s, "outline_width")
                col.prop(s, "outline_color")
        elif s.style == "toon":
            for p in ("toon_bands", "toon_shadow_color", "line_width", "line_color", "crease_threshold"):
                col.prop(s, p)
        col.prop(s, "normal_map")


classes = (BTP_Anim, BTP_Dir, BTP_Settings, BTP_OT_sync_actions, BTP_OT_dir_add, BTP_OT_dir_remove,
           BTP_OT_import_fbx, BTP_OT_save_toml, BTP_OT_bake, BTP_OT_preview, BTP_OT_angle_preset,
           BTP_OT_view_camera, BTP_OT_view_camera_remove, BTP_UL_anims, BTP_UL_dirs,
           BTP_PT_main, BTP_PT_render, BTP_PT_pixel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.bonetopix = PointerProperty(type=BTP_Settings)


def unregister():
    del bpy.types.Scene.bonetopix
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
