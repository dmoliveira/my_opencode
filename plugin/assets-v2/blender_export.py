"""Run only in a fresh, background Blender. Input is numeric data or a generated GLB."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def make_part(name, shape, dims, at, rot, color, segs):
    mesh = bpy.ops.mesh
    transform = {"location": at, "rotation": tuple(map(math.radians, rot))}
    if shape == "box":
        mesh.primitive_cube_add(size=1, **transform)
        bpy.context.object.scale = dims
    elif shape == "sphere":
        mesh.primitive_uv_sphere_add(radius=dims[0], segments=segs, ring_count=max(12, segs // 2), **transform)
    elif shape == "cyl":
        mesh.primitive_cylinder_add(radius=dims[0], depth=dims[1], vertices=segs, **transform)
    elif shape == "cone":
        mesh.primitive_cone_add(radius1=dims[0], radius2=dims[1], depth=dims[2], vertices=segs, **transform)
    elif shape == "torus":
        mesh.primitive_torus_add(major_radius=dims[0], minor_radius=dims[1], major_segments=segs,
                                minor_segments=max(12, segs // 2), **transform)
    else:
        raise ValueError("Unknown shape")
    obj = bpy.context.object
    obj.name = name
    # Sculta starts each ring on +X; Blender starts these three on +Y.
    # Rotate local vertices, not the object's placement or Euler rotation.
    if shape in ("cyl", "cone", "sphere"):
        obj.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z"))
    if shape != "box":
        for face in obj.data.polygons:
            face.use_smooth = True
        obj.data.set_sharp_from_angle(angle=math.radians(35))
    if color:
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*map(linear, color), 1.0)
        # The glTF exporter reads the shader, not the viewport swatch.
        if not material.node_tree:
            material.use_nodes = True
        shader = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = material.diffuse_color
        obj.data.materials.append(material)


bpy.ops.wm.read_factory_settings(use_empty=True)
if Path("parts.json").exists():
    for name, part in json.loads(Path("parts.json").read_text()).items():
        make_part(name, **part)
else:
    bpy.ops.import_scene.gltf(filepath=str(Path.cwd() / "source.glb"))
if not any(obj.type == "MESH" and obj.data.polygons for obj in bpy.context.scene.objects):
    raise ValueError("Empty scene")

target = Path.cwd() / sys.argv[-1]
options = {"filepath": str(target), "check_existing": False}
if target.suffix == ".blend":
    bpy.ops.wm.save_as_mainfile(**options, compress=False)
elif target.suffix == ".glb":
    bpy.ops.export_scene.gltf(**options, export_format="GLB")
elif target.suffix == ".obj":
    bpy.ops.wm.obj_export(**options, export_materials=False, forward_axis="Y", up_axis="Z")
elif target.suffix == ".stl":
    bpy.ops.wm.stl_export(**options)
