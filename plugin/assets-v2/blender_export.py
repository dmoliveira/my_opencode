"""Run only in a fresh, background Blender. Input is numeric data or a generated GLB."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def order_sphere_faces(mesh):
    """Blender's UV sphere operator emits faces in process-dependent order."""
    import bmesh

    bm = bmesh.new(use_operators=False)
    try:
        bm.from_mesh(mesh)
        bm.verts.index_update()
        # Each directed edge belongs to exactly one face on this closed sphere.
        # Move whole faces with their UV corners, without changing their winding.
        count = len(bm.verts)
        bm.faces.sort(key=lambda face: face.verts[0].index * count + face.verts[1].index)
        bm.to_mesh(mesh)
    finally:
        bm.free()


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
    if shape == "sphere":
        order_sphere_faces(obj.data)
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


def make_scene(parts, meters, suffix):
    for name, part in parts.items():
        make_part(name, **part)
    # Like Sculta, leave OBJ/STL in model units and frame previews at source scale.
    if suffix == ".blend" and meters != 1:
        # Keep the part's local origin and rotation editable.
        for obj in bpy.context.scene.objects:
            obj.location *= meters
            obj.scale *= meters
    elif suffix == ".glb":
        bpy.context.view_layer.update()
        for obj in bpy.context.scene.objects:
            # glTF export rounds translations within 2 µm of zero. Write vertex
            # positions directly: Mesh.transform also skips near-identity moves.
            if meters != 1 or any(0 < abs(x) <= 2e-6 for x in obj.location):
                transform = Matrix.Scale(meters, 4) @ obj.matrix_world
                for vertex in obj.data.vertices:
                    vertex.co = transform @ vertex.co
                obj.matrix_world = Matrix.Identity(4)


def reset_file_browsers():
    """Use Blender's project-relative directory instead of the worker's HOME."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    # Blender serializes the whole fixed-size buffer. A shorter
                    # string alone leaves the old path after its NUL terminator.
                    params = space.params
                    params.directory = b"/" * len(params.directory)
                    params.directory = b"//"


DIRECTIONS = {
    "iso": (1, -1, 0.82), "front": (0, -1, 0), "back": (0, 1, 0),
    "right": (1, 0, 0), "left": (-1, 0, 0),
}


def view_bounds(scene, direction):
    """Return a rotation, center and size in view space, even far from the origin."""
    # Straight down needs an explicit roll to put +Y at the top, as in Sculta.
    rotation = Quaternion() if direction == "top" else Vector(DIRECTIONS[direction]).to_track_quat("Z", "Y")
    view = rotation.inverted()
    corners = [view @ (obj.matrix_world @ Vector(point))
               for obj in scene.objects if obj.type == "MESH" for point in obj.bound_box]
    low = Vector(map(min, zip(*corners)))
    high = Vector(map(max, zip(*corners)))
    return rotation, (high + low) / 2, high - low


def frame_layout():
    """Open the editable model in the same orientation as its isometric preview."""
    screen = bpy.context.screen
    if not screen:
        return
    bpy.context.view_layer.update()
    rotation, center, size = view_bounds(bpy.context.scene, "iso")
    span = max(size.x, size.y)
    if span <= 0:
        return
    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue
        space = area.spaces.active
        view = space.region_3d
        view.view_perspective = "ORTHO"
        view.view_rotation = rotation
        view.view_location = rotation @ center
        # Blender's viewport uses a 36 mm sensor and 2x zoom factor. Fit
        # the shorter side of a 2:1 editor with 15% room to spare.
        view.view_distance = span * 2.3 * space.lens / 72
        extent = max(size)
        space.clip_start = min(space.clip_start, extent * 0.001)
        space.clip_end = max(0.001, extent * 1000)


def frame(scene, direction):
    rotation, center, size = view_bounds(scene, direction)
    extent = max(size)
    if extent <= 0:
        raise ValueError("Empty bounds")
    scene.camera.location = rotation @ (center + Vector((0, 0, 2 * extent)))
    scene.camera.rotation_euler = rotation.to_euler()
    camera = scene.camera.data
    camera.type = "ORTHO"
    camera.ortho_scale = max(size.x, size.y) * 1.12
    camera.clip_start = extent * 0.01
    camera.clip_end = extent * 4


def quad(scene, target):
    """Render four quarter-size panels in one CPU worker and one engine lease."""
    from array import array

    half = 256
    stride = half * 4  # RGBA floats per panel row
    panel = array("f", [0]) * (half * stride)
    sheet = array("f", [0]) * (4 * len(panel))
    scene.render.resolution_x = scene.render.resolution_y = half
    scene.render.use_persistent_data = True
    for index, direction in enumerate(("front", "right", "top", "iso")):
        frame(scene, direction)
        scene.render.filepath = str(target.with_name(direction + ".png"))
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        image.pixels.foreach_get(panel)
        bpy.data.images.remove(image)
        # Blender stores rows bottom-up. Match Sculta's quadrant order.
        offset = (1 - index // 2) * 2 * len(panel) + (index % 2) * stride
        for row in range(half):
            start = offset + row * 2 * stride
            sheet[start:start + stride] = panel[row * stride:(row + 1) * stride]
    image = bpy.data.images.new("Views", width=2 * half, height=2 * half, alpha=scene.render.film_transparent)
    image.pixels.foreach_set(sheet)
    image.file_format = "PNG"
    image.filepath_raw = str(target)
    image.save()


def preview(target, direction, mode):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    bpy.ops.object.camera_add()
    scene.camera = bpy.context.object
    scene.world = bpy.data.worlds.new("Studio")
    if not scene.world.node_tree:
        scene.world.use_nodes = True
    background = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.6, 0.65, 0.72, 1)
    for light, power in [((-2, -3, 5), 1.9), ((3, 1, 4), 0.9)]:
        angle = Vector(light).to_track_quat("Z", "Y").to_euler()
        bpy.ops.object.light_add(type="SUN", rotation=angle)
        bpy.context.object.data.energy = power
        bpy.context.object.data.angle = 0.25

    # Cycles CPU works without a window or GPU. The worker already limits
    # threads, elapsed time and file size; keep the render cost fixed too.
    render = scene.render
    render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 6
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "Standard"
    render.resolution_x = render.resolution_y = 512
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.film_transparent = mode == "RGBA"
    render.image_settings.color_mode = mode
    render.image_settings.color_depth = "8"
    render.dither_intensity = 0
    render.use_stamp_filename = False
    if direction == "quad":
        return quad(scene, target)
    frame(scene, direction)
    render.filepath = str(target)
    bpy.ops.render.render(write_still=True)


mode, view, name = sys.argv[sys.argv.index("--") + 1:]
target = Path.cwd() / name
bpy.ops.wm.read_factory_settings(use_empty=True)
if Path("parts.json").exists():
    make_scene(**json.loads(Path("parts.json").read_text()), suffix=target.suffix)
else:
    bpy.ops.import_scene.gltf(filepath=str(Path.cwd() / "source.glb"))
if not any(obj.type == "MESH" and obj.data.polygons for obj in bpy.context.scene.objects):
    raise ValueError("Empty scene")

options = {"filepath": str(target), "check_existing": False}
if target.suffix == ".blend":
    reset_file_browsers()
    frame_layout()
    bpy.ops.wm.save_as_mainfile(**options, compress=False)
elif target.suffix == ".glb":
    bpy.ops.export_scene.gltf(**options, export_format="GLB")
elif target.suffix == ".obj":
    bpy.ops.wm.obj_export(**options, export_materials=False, forward_axis="Y", up_axis="Z")
elif target.suffix == ".stl":
    bpy.ops.wm.stl_export(**options)
elif target.suffix == ".png":
    preview(target, view, mode)
