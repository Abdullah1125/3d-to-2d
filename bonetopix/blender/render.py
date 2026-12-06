"""Stage 1 (inside Blender): render every action/direction/frame at supersampled
resolution through a pixel-locked orthographic camera.

Writes ``<output>/raw/<anim>/<dir>/c_XXXX.png`` (colour), ``n_XXXX.png`` (camera-space
normals) and ``<output>/raw/render_manifest.json``.
"""

from __future__ import annotations

import json
import math
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

import bpy
from mathutils import Matrix, Vector

from ..config import Animation, Config, Direction
from ..process import RAW_MANIFEST

CAM_NAME = "BTP_Camera"
NORMAL_MAT = "BTP_NormalPass"

Progress = Callable[[int, int, str], None]


def _noop(done: int, total: int, msg: str) -> None:
    print(f"[{done}/{total}] {msg}", flush=True)


# ---------------------------------------------------------------- scene state


def _enum_ids(rna_owner, prop: str) -> list[str]:
    return [e.identifier for e in rna_owner.bl_rna.properties[prop].enum_items]


def resolve_engine(scene, name: str) -> str:
    """Set scene.render.engine, accepting EEVEE ids of every Blender version."""
    tries = [name]
    if "EEVEE" in name:
        tries += ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"]
    for t in tries:
        try:
            scene.render.engine = t
            return t
        except TypeError:
            continue
    raise ValueError(f"render engine {name!r} is not available in this Blender build")


@contextmanager
def preserved_scene(scene: bpy.types.Scene) -> Iterator[None]:
    """Restore everything we touch so the add-on never leaves the user's file modified."""
    r, vs = scene.render, scene.view_settings
    saved = {
        "engine": r.engine, "rx": r.resolution_x, "ry": r.resolution_y, "rp": r.resolution_percentage,
        "film": r.film_transparent, "fp": r.filepath, "fmt": r.image_settings.file_format,
        "cm": r.image_settings.color_mode, "cd": r.image_settings.color_depth,
        "vt": vs.view_transform, "look": vs.look, "exp": vs.exposure, "gamma": vs.gamma,
        "frame": scene.frame_current, "camera": scene.camera, "dither": r.dither_intensity,
    }
    vl = bpy.context.view_layer
    saved_override = vl.material_override
    target_actions = {}
    for ob in scene.objects:
        if ob.animation_data:
            target_actions[ob.name] = (ob.animation_data.action, getattr(ob.animation_data, "action_slot", None))
    try:
        yield
    finally:
        r.engine = saved["engine"]
        r.resolution_x, r.resolution_y, r.resolution_percentage = saved["rx"], saved["ry"], saved["rp"]
        r.film_transparent, r.filepath = saved["film"], saved["fp"]
        r.image_settings.file_format = saved["fmt"]
        r.image_settings.color_mode, r.image_settings.color_depth = saved["cm"], saved["cd"]
        r.dither_intensity = saved["dither"]
        vs.view_transform, vs.look = saved["vt"], saved["look"]
        vs.exposure, vs.gamma = saved["exp"], saved["gamma"]
        vl.material_override = saved_override
        for name, (act, slot) in target_actions.items():
            ob = scene.objects.get(name)
            if ob and ob.animation_data:
                ob.animation_data.action = act
                if slot is not None and hasattr(ob.animation_data, "action_slot"):
                    try:
                        ob.animation_data.action_slot = slot
                    except Exception:
                        pass
        scene.camera = saved["camera"]
        cam = bpy.data.objects.get(CAM_NAME)
        if cam is not None:
            data = cam.data
            bpy.data.objects.remove(cam, do_unlink=True)
            if data and data.users == 0:
                bpy.data.cameras.remove(data)
        mat = bpy.data.materials.get(NORMAL_MAT)
        if mat is not None and mat.users == 0:
            bpy.data.materials.remove(mat)
        scene.frame_set(saved["frame"])


def configure_render(scene: bpy.types.Scene, cfg: Config, w_px: int, h_px: int) -> None:
    r = scene.render
    resolve_engine(scene, cfg.blender.engine)
    s = cfg.camera.supersample
    r.resolution_x, r.resolution_y, r.resolution_percentage = w_px * s, h_px * s, 100
    r.film_transparent = True
    r.dither_intensity = 0.0
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "8"
    if r.engine == "CYCLES":
        scene.cycles.samples = cfg.blender.samples
        if hasattr(scene.cycles, "use_denoising"):
            scene.cycles.use_denoising = False
    elif "EEVEE" in r.engine:
        scene.eevee.taa_render_samples = cfg.blender.samples
    set_view_transform(scene, cfg.blender.view_transform)


def set_view_transform(scene: bpy.types.Scene, name: str) -> None:
    vs = scene.view_settings
    for t in (name, "Standard"):
        try:
            vs.view_transform = t
            break
        except TypeError:
            continue
    try:
        vs.look = "None"
    except TypeError:
        pass
    vs.exposure, vs.gamma = 0.0, 1.0


# ---------------------------------------------------------------- objects & actions


def get_target(cfg: Config, scene: bpy.types.Scene) -> bpy.types.Object:
    if cfg.blender.target:
        ob = scene.objects.get(cfg.blender.target)
        if ob is None:
            raise ValueError(f"target object {cfg.blender.target!r} not found in scene")
        return ob
    ob = bpy.context.view_layer.objects.active
    if ob is None:
        arms = [o for o in scene.objects if o.type == "ARMATURE"]
        if len(arms) == 1:
            return arms[0]
        raise ValueError("set [blender].target to the armature that plays the actions")
    return ob


def framing_objects(cfg: Config, scene: bpy.types.Scene) -> list[bpy.types.Object]:
    if cfg.blender.frame_objects:
        obs = [scene.objects.get(n) for n in cfg.blender.frame_objects]
        missing = [n for n, o in zip(cfg.blender.frame_objects, obs) if o is None]
        if missing:
            raise ValueError(f"frame_objects not found: {missing}")
        return obs
    return [o for o in scene.objects if o.type == "MESH" and o.visible_get() and not o.hide_render]


def apply_action(target: bpy.types.Object, action: bpy.types.Action) -> None:
    if target.animation_data is None:
        target.animation_data_create()
    ad = target.animation_data
    ad.action = action
    # Blender 4.4+ slotted actions. An action imported for another object (e.g. a
    # Mixamo FBX whose armature was deleted) keeps its keys in a slot named after
    # that object, and Blender may bind an *empty* slot instead -> static renders.
    # Bind the slot that actually holds the animation.
    slots = list(getattr(action, "slots", []))
    if not hasattr(ad, "action_slot") or not slots:
        return

    def n_curves(slot) -> int:
        try:
            from bpy_extras import anim_utils
            cb = anim_utils.action_get_channelbag_for_slot(action, slot)
            return len(cb.fcurves) if cb else 0
        except Exception:
            return 0

    cur = ad.action_slot
    if cur is not None and n_curves(cur) > 0:
        return
    cands = [s for s in slots if getattr(s, "target_id_type", "OBJECT") in ("OBJECT", "UNSPECIFIED")]
    best = max(cands, key=n_curves, default=None)
    if best is not None and (cur is None or n_curves(best) > 0):
        ad.action_slot = best


def frames_for(anim: Animation, action: bpy.types.Action) -> list[int]:
    fs, fe = action.frame_range
    start = anim.frame_start if anim.frame_start is not None else int(round(fs))
    end = anim.frame_end if anim.frame_end is not None else int(round(fe))
    if end < start:
        raise ValueError(f"animation {anim.name}: frame_end < frame_start")
    return list(range(start, end + 1, anim.frame_step))


def events_for(action: bpy.types.Action, frames: list[int]) -> list[dict]:
    out = []
    for m in getattr(action, "pose_markers", []):
        idx = min(range(len(frames)), key=lambda i: abs(frames[i] - m.frame))
        out.append({"frame": idx, "name": m.name})
    out.sort(key=lambda e: e["frame"])
    return out


# ---------------------------------------------------------------- camera maths


def camera_basis(d: Direction, elevation_deg: float) -> tuple[Vector, Vector, Vector]:
    """forward, right, up for a camera orbiting at yaw/elevation (yaw 0 = Blender front view)."""
    e, y = math.radians(elevation_deg), math.radians(d.yaw)
    f = Vector((0.0, math.cos(e), -math.sin(e)))
    rot = Matrix.Rotation(y, 3, "Z")
    f = (rot @ f).normalized()
    r = f.cross(Vector((0, 0, 1))).normalized()
    u = r.cross(f).normalized()
    return f, r, u


def measure_bounds(cfg: Config, scene, target, anchor: Vector) -> tuple[float, float, float, float]:
    """Max extent (in camera right/up units relative to anchor) over all anims, frames, directions."""
    obs = framing_objects(cfg, scene)
    if not obs:
        raise ValueError("no visible meshes to frame")
    bases = [camera_basis(d, cfg.camera.elevation) for d in cfg.camera.directions]
    umin = vmin = math.inf
    umax = vmax = -math.inf
    for anim in cfg.animations:
        action = bpy.data.actions[anim.action]
        apply_action(target, action)
        for fr in frames_for(anim, action):
            scene.frame_set(fr)
            dg = bpy.context.evaluated_depsgraph_get()
            pts = []
            for ob in obs:
                ev = ob.evaluated_get(dg)
                mw = ev.matrix_world
                pts.extend(mw @ Vector(c) for c in ev.bound_box)
            for _, r, u in bases:
                for p in pts:
                    q = p - anchor
                    a, b = q.dot(r), q.dot(u)
                    umin, umax, vmin, vmax = min(umin, a), max(umax, a), min(vmin, b), max(vmax, b)
    return umin, umax, vmin, vmax


def sprite_layout(cfg: Config, scene, target, anchor: Vector) -> tuple[int, int, float, float]:
    """(width, height, pivot_x, pivot_y) in sprite pixels; pivot measured from bottom-left."""
    c = cfg.camera
    if c.sprite_width and c.sprite_height:
        return c.sprite_width, c.sprite_height, c.pivot[0] * c.sprite_width, c.pivot[1] * c.sprite_height
    umin, umax, vmin, vmax = measure_bounds(cfg, scene, target, anchor)
    ppu, m = c.pixels_per_unit, c.margin
    px = math.ceil(max(0.0, -umin) * ppu) + m
    py = math.ceil(max(0.0, -vmin) * ppu) + m
    w = px + math.ceil(max(0.0, umax) * ppu) + m
    h = py + math.ceil(max(0.0, vmax) * ppu) + m
    return int(w), int(h), float(px), float(py)


def place_camera(cam: bpy.types.Object, d: Direction, cfg: Config, anchor: Vector,
                 w: int, h: int, pivot: tuple[float, float]) -> None:
    f, r, u = camera_basis(d, cfg.camera.elevation)
    ppu = cfg.camera.pixels_per_unit
    dist = 100.0
    center = anchor + r * ((w / 2 - pivot[0]) / ppu) + u * ((h / 2 - pivot[1]) / ppu)
    cam.matrix_world = Matrix((
        (r.x, u.x, -f.x, (center - f * dist).x),
        (r.y, u.y, -f.y, (center - f * dist).y),
        (r.z, u.z, -f.z, (center - f * dist).z),
        (0, 0, 0, 1),
    ))
    cd = cam.data
    cd.type = "ORTHO"
    cd.sensor_fit = "AUTO"
    cd.ortho_scale = max(w, h) / ppu
    cd.shift_x = cd.shift_y = 0.0
    cd.clip_start, cd.clip_end = 0.01, dist * 2 + 1000


def make_camera(scene) -> bpy.types.Object:
    cam = bpy.data.objects.get(CAM_NAME)
    if cam is None:
        cam = bpy.data.objects.new(CAM_NAME, bpy.data.cameras.new(CAM_NAME))
        scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def normal_material() -> bpy.types.Material:
    """Emission shader writing camera-space normals as colour (n * 0.5 + 0.5)."""
    mat = bpy.data.materials.get(NORMAL_MAT)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(NORMAL_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    xf = nt.nodes.new("ShaderNodeVectorTransform")
    xf.vector_type, xf.convert_from, xf.convert_to = "NORMAL", "WORLD", "CAMERA"
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY_ADD"
    mul.inputs[1].default_value = (0.5, 0.5, -0.5)  # camera looks down -Z: flip Z so "towards viewer" = +B
    mul.inputs[2].default_value = (0.5, 0.5, 0.5)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs["Normal"], xf.inputs["Vector"])
    nt.links.new(xf.outputs["Vector"], mul.inputs[0])
    nt.links.new(mul.outputs["Vector"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------- main entry


def render_file(scene, path: Path) -> None:
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def render_all(cfg: Config, progress: Progress = _noop) -> Path:
    scene = bpy.context.scene
    raw_dir = cfg.raw_dir
    if raw_dir.exists():
        shutil.rmtree(raw_dir)
    raw_dir.mkdir(parents=True)

    for a in cfg.animations:
        if a.action not in bpy.data.actions:
            raise ValueError(f"action {a.action!r} not found. Available: {sorted(bpy.data.actions.keys())}")

    with preserved_scene(scene):
        target = get_target(cfg, scene)
        anchor = target.matrix_world.translation.copy()
        w, h, pvx, pvy = sprite_layout(cfg, scene, target, anchor)
        progress(0, 1, f"sprite cell {w}x{h}px, pivot ({pvx:.1f}, {pvy:.1f})")
        configure_render(scene, cfg, w, h)
        cam = make_camera(scene)
        vl = bpy.context.view_layer
        passes = ["color"] + (["normal"] if cfg.pixel.normal_map else [])

        plan = []
        for anim in cfg.animations:
            action = bpy.data.actions[anim.action]
            plan.append((anim, action, frames_for(anim, action)))
        total = sum(len(fr) for _, _, fr in plan) * len(cfg.camera.directions) * len(passes)
        done = 0

        manifest_anims = []
        for anim, action, frames in plan:
            apply_action(target, action)
            dirs_out = []
            for d in cfg.camera.directions:
                place_camera(cam, d, cfg, anchor, w, h, (pvx, pvy))
                files = {"color": [], "normal": []}
                for pas in passes:
                    if pas == "normal":
                        vl.material_override = normal_material()
                        set_view_transform(scene, "Raw")
                    else:
                        vl.material_override = None
                        set_view_transform(scene, cfg.blender.view_transform)
                    for i, fr in enumerate(frames):
                        scene.frame_set(fr)
                        rel = f"{anim.name}/{d.name}/{pas[0]}_{i:04d}.png"
                        render_file(scene, raw_dir / rel)
                        files[pas].append(rel)
                        done += 1
                        progress(done, total, f"{anim.name}/{d.name} {pas} frame {fr}")
                vl.material_override = None
                dirs_out.append({"name": d.name, "yaw": d.yaw, **files})
            manifest_anims.append({
                "name": anim.name, "action": anim.action, "loop": anim.loop, "fps": anim.fps,
                "frames": frames, "events": events_for(action, frames), "directions": dirs_out,
            })

    manifest = {
        "name": cfg.name,
        "blender_version": bpy.app.version_string,
        "sprite_width": w, "sprite_height": h,
        "pivot_px": [pvx, pvy],
        "pixels_per_unit": cfg.camera.pixels_per_unit,
        "supersample": cfg.camera.supersample,
        "elevation": cfg.camera.elevation,
        "animations": manifest_anims,
    }
    out = raw_dir / RAW_MANIFEST
    out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out
