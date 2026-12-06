"""Build a small rigged demo character (two actions + an event marker) for testing.

    blender -b --python tools/make_demo_scene.py -- examples/demo/demo.blend
    # or with the pip module:  python tools/make_demo_scene.py examples/demo/demo.blend
"""
import math
import sys

import bpy

out = (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:] or ["demo.blend"])[0]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# --- armature: root -> body -> arm
arm_data = bpy.data.armatures.new("Rig")
rig = bpy.data.objects.new("Rig", arm_data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones
body = eb.new("body"); body.head = (0, 0, 0.0); body.tail = (0, 0, 1.0)
arm = eb.new("arm"); arm.head = (0, 0, 0.9); arm.tail = (0, -0.6, 0.9); arm.parent = body
bpy.ops.object.mode_set(mode="OBJECT")


def mat(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    return m


def part(name, prim, loc, scale, bone, material):
    prim(location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    ob.data.materials.append(material)
    ob.parent = rig
    ob.parent_type = "BONE"
    ob.parent_bone = bone
    # bone parenting attaches to the bone *tail*
    tail = rig.pose.bones[bone].matrix @ __import__("mathutils").Matrix.Translation((0, rig.data.bones[bone].length, 0))
    ob.matrix_parent_inverse = (rig.matrix_world @ tail).inverted()
    return ob


part("Body", bpy.ops.mesh.primitive_cube_add, (0, 0, 0.5), (0.25, 0.2, 0.5), "body", mat("Cloth", (0.2, 0.35, 0.8)))
part("Head", bpy.ops.mesh.primitive_uv_sphere_add, (0, 0, 1.2), (0.22, 0.22, 0.22), "body", mat("Skin", (0.95, 0.75, 0.6)))
part("Arm", bpy.ops.mesh.primitive_cube_add, (0, -0.3, 0.9), (0.07, 0.3, 0.07), "arm", mat("Sleeve", (0.8, 0.2, 0.2)))

# light
sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
sun.rotation_euler = (math.radians(50), 0, math.radians(-40))
sun.data.energy = 3
scene.collection.objects.link(sun)
scene.world = bpy.data.worlds.new("World")
scene.world.color = (0.3, 0.3, 0.3)


def action(name, keys, markers=(), travel=0.0):
    act = bpy.data.actions.new(name)
    rig.animation_data_create()
    rig.animation_data.action = act
    pb = rig.pose.bones["arm"]
    pb.rotation_mode = "XYZ"
    f_last = keys[-1][0]
    for f, angle, bob in keys:
        pb.rotation_euler = (math.radians(angle), 0, 0)
        pb.keyframe_insert("rotation_euler", frame=f)
        # bone-local Z of the upright "body" bone is world -Y (= forward for this character)
        rig.pose.bones["body"].location = (0, bob, travel * (f - 1) / (f_last - 1))
        rig.pose.bones["body"].keyframe_insert("location", frame=f)
    if travel:
        for fc in getattr(act, "fcurves", []) or []:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    for f, n in markers:
        act.pose_markers.new(n).frame = f
    act.use_fake_user = True
    return act


action("Idle", [(1, -10, 0), (12, 10, 0.03), (24, -10, 0)])
# Not in place on purpose (like a Mixamo run without "In Place"): moves 1.2 m forward per cycle,
# and the last frame repeats the first pose.
action("Walk", [(1, -30, 0), (7, 0, 0.04), (13, 30, 0), (19, 0, 0.04), (25, -30, 0)], travel=1.2)
action("Attack", [(1, -60, 0), (6, 80, 0), (12, 0, 0)], markers=[(6, "hit")])
rig.animation_data.action = None
bpy.ops.wm.save_as_mainfile(filepath=bpy.path.abspath(out) if out.startswith("//") else __import__("os").path.abspath(out))
print("saved", out)
