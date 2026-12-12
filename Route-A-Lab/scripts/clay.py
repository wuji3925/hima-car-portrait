"""Blender background render. Orthographic study maquettes from the checked V4 projections."""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1] / "references"
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 12
sc.cycles.use_denoising = True
sc.render.film_transparent = True
sc.render.resolution_percentage = 100
sc.render.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "Standard"
sc.view_settings.exposure = -1.4
sc.world = bpy.data.worlds.new("studio")
sc.world.color = (0.47, 0.47, 0.47)
bpy.ops.object.camera_add(location=(0, 0, 24))
sc.camera = bpy.context.object
sc.camera.data.type = "ORTHO"
sc.camera.data.ortho_scale = 10
for loc, power, size in [((-5, 7, 7), 1100, 5), ((5, 3, -3), 1050, 4), ((6, 1, 5), 330, 5)]:
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.data.energy = power
    light.data.shape = "DISK"
    light.data.size = size
    light.rotation_euler = Vector(loc).to_track_quat("Z", "Y").to_euler()
mat = bpy.data.materials.new("stone")
mat.diffuse_color = (0.40, 0.40, 0.40, 1)
mat.roughness = 0.79


def pos(p):
    x, y, z = points[p] if isinstance(p, str) else p
    return Vector((x - w / 2, h / 2 - y, z)) * scale


def surface(name, rings):
    n = 40
    verts, faces = [], []
    for c, x, z in rings:
        for i in range(n):
            t = 2 * math.pi * i / n
            verts.append(c + x * math.cos(t) + z * math.sin(t))
    for j in range(0, len(verts) - n, n):
        for i in range(n):
            a, b = j + i, j + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    faces.extend([tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new(name, mesh)
    sc.collection.objects.link(ob)
    ob.data.materials.append(mat)
    for face in mesh.polygons:
        face.use_smooth = True
    ob.modifiers.new("smooth", "SUBSURF").render_levels = 2


def segment(a, b, r, s, flat=1):
    v = pos(b) - pos(a)
    i = v.cross(Vector((0, 0, 1))).normalized() * scale
    j = i.cross(v).normalized() * scale * flat
    profile = [
        (-0.90 * r, 0.18 * r),
        (-0.68 * r, 0.76 * r),
        (0, r),
        (0.23 * v.length / scale, r * 1.05),
        (0.68 * v.length / scale, s * 1.15),
        (v.length / scale, s),
        (v.length / scale + s * 0.72, s * 0.68),
        (v.length / scale + s * 0.9, 0.12 * s),
    ]
    surface(
        str(a), [(pos(a) + v.normalized() * t * scale, i * radius, j * radius) for t, radius in profile]
    )


def sections(name, rows):
    surface(
        name,
        [(pos([x, y, z]), Vector((r * scale, 0, 0)), Vector((0, 0, d * scale))) for x, y, z, r, d in rows],
    )


for look, points in json.loads((ROOT / "pose.json").read_text()).items():
    if "--" in sys.argv and look not in sys.argv[sys.argv.index("--") + 1:]:
        continue
    for old in list(sc.objects):
        if old.type == "MESH":
            bpy.data.objects.remove(old, do_unlink=True)
    w, h = points["size"]
    male = look == "M3"
    scale = 10 / h
    sc.render.resolution_x, sc.render.resolution_y = w * 2, h * 2
    rx, ry, rz = points["head_radii"]
    # Rounded, featureless cranium tapering towards a forward chin.
    rings = []
    from mathutils import Euler

    rot = Euler((0, math.radians(points["yaw"]), math.radians(-points["roll"]))).to_matrix()
    for y, r, d in [
        (-1, 0.10, 0),
        (-0.94, 0.52, 0),
        (-0.6, 0.92, 0),
        (-0.18, 1.02, 0),
        (0.25, 0.98, 0.04),
        (0.58, 0.84, 0.16),
        (0.88, 0.55, 0.35),
        (1, 0.22, 0.46),
        (0.99, 0.09, 0.46),
    ]:
        rings.append(
            (
                pos("head") + rot @ Vector((0, -y * ry, d * rz)) * scale,
                rot @ Vector((rx * r, 0, 0)) * scale,
                rot @ Vector((0, 0, rz * r)) * scale,
            )
        )
    surface("head", rings)
    if male:
        sections(
            "torso",
            [
                (118, 175, 0, 14, 21),
                (116, 189, 0, 58, 41),
                (117, 218, 0, 67, 51),
                (130, 265, 0, 61, 52),
                (136, 304, 0, 56, 44),
                (138, 319, 0, 52, 42),
            ],
        )
        sections(
            "hips",
            [(137, 299, 0, 51, 39), (140, 323, 0, 57, 48), (142, 358, 0, 53, 44), (142, 370, 0, 32, 26)],
        )
        segment([112, 147, 0], "neck", 22, 19)
    elif look == "F1":
        sections("torso", [(257,369,0,42,44),(245,404,0,117,69),(254,477,0,137,92),
                           (268,554,0,119,86),(283,672,0,89,82)])
        sections("hips", [(283,641,0,90,79),(282,734,0,121,103),
                          (280,788,0,133,101),(275,844,0,96,67)])
        segment([245,311,0], "neck", 46, 43)
    else:
        sections(
            "torso",
            [
                (340, 376, 0, 36, 48),
                (340, 400, 0, 112, 67),
                (348, 466, 0, 134, 98),
                (360, 525, 12, 126, 107),
                (364, 620, 0, 86, 76),
                (356, 688, 0, 94, 80),
            ],
        )
        sections(
            "hips",
            [
                (356, 655, 0, 88, 76),
                (351, 733, 0, 122, 104),
                (352, 812, 0, 132, 107),
                (354, 854, 0, 112, 92),
                (355, 874, 0, 70, 51),
            ],
        )
        segment([338, 312, 0], "neck", 49, 44)
    for side in "rl":
        for a, b, r, s, flat in (
            [
                ("Shoulder", "Elbow", 26, 21, 0.98),
                ("Elbow", "Wrist", 22, 14, 0.94),
                ("Wrist", "Hand", 14, 15, 0.65),
                ("Hip", "Knee", 30, 25, 1),
                ("Knee", "Ankle", 25, 18, 1),
                ("Ankle", "Toe", 22, 16, 1.18),
            ]
            if male
            else [
                ("Shoulder", "Elbow", 49, 34, 1),
                ("Elbow", "Wrist", 36, 23, 1),
                ("Wrist", "Hand", 26, 29, 0.62),
                ("Hip", "Knee", 70, 45, 1),
                ("Knee", "Ankle", 47, 29, 1),
                ("Ankle", "Toe", 35, 21, 1.1),
            ]
        ):
            segment(side + a, side + b, r, s, flat)
    sc.render.filepath = str(ROOT / look / "clay.png")
    bpy.ops.render.render(write_still=True)
