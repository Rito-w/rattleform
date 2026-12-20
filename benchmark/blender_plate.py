"""Blender 4.4 benchmark for examples/plate.json. Run in a fresh background process."""

import json
from math import radians, tan
from pathlib import Path
import sys
from time import perf_counter

import bmesh
import bpy
from mathutils import Matrix, Vector


def rgba(s):
    def linear(x):
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return (*[linear(c / 255) for c in bytes.fromhex(s[1:])], 1.0)


def material(name, spec):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    inputs = m.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = rgba(spec["color"])
    inputs["Metallic"].default_value = spec.get("metal", 0)
    inputs["Roughness"].default_value = spec.get("rough", 0.6)
    return m


def link(name, data):
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def mesh_object(name, bm, materials):
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    for m in materials:
        data.materials.append(m)
    return link(name, data)


def make_plate(spec):
    box, *bores = spec["shapes"]
    assert box["type"] == "box" and len(bores) == 5
    palette = [material(key, spec["materials"][key])
               for key in (box["material"], bores[0]["material"])]
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=box["size"], verts=bm.verts[:])
    bmesh.ops.translate(bm, vec=box["at"], verts=bm.verts[:])
    bm.normal_update()
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=box["round"], segments=8,
                    profile=0.5, affect="EDGES")
    plate = mesh_object("plate", bm, palette)

    # One Boolean on a single mesh containing the five disconnected cutters.
    bm = bmesh.new()
    for hole in bores:
        assert hole["type"] == "cylinder" and hole["op"] == "cut"
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=64,
                              radius1=hole["radius"], radius2=hole["radius"],
                              depth=hole["height"], matrix=Matrix.Translation(hole["at"]))
    for face in bm.faces:
        face.material_index = 1
    cutters = mesh_object("cutters", bm, palette)
    plate.select_set(True)
    bpy.context.view_layer.objects.active = plate
    op = plate.modifiers.new("bores", "BOOLEAN")
    op.object = cutters
    op.operation = "DIFFERENCE"
    # Separate cutters, no coincident faces. The 4.4 fast solver suffices.
    op.solver = "FAST"
    op.material_mode = "INDEX"
    bpy.ops.object.modifier_apply(modifier=op.name)
    bpy.data.objects.remove(cutters, do_unlink=True)
    mesh = plate.data
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.set_sharp_from_angle(angle=radians(35))
    return plate


def render(spec, path):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.render.film_transparent = False
    scene.render.resolution_x = 720
    scene.render.resolution_y = 480
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"

    view = spec["camera"]
    target = Vector(view["target"])
    cam = link("camera", bpy.data.cameras.new("camera"))
    cam.data.sensor_fit = "VERTICAL"
    cam.data.lens = cam.data.sensor_height / (2 * tan(radians(view["fov"]) / 2))
    cam.location = view["eye"]
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.82, 0.91, 1, 1)
    bg.inputs["Strength"].default_value = 0.5
    scene.world = world
    key = link("key", bpy.data.lights.new("key", "AREA"))
    key.location = target + Vector(spec.get("light", [-4, -5, 8]))
    key.rotation_euler = (target - key.location).to_track_quat("-Z", "Y").to_euler()
    key.data.shape = "DISK"
    key.data.size = 6.5
    key.data.energy = 2200
    key.data.color = (1, 0.94, 0.86)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=40)
    ground = mesh_object("floor", bm, [material("floor", {"color": spec["background"]})])
    ground.location.z = spec["floor"] - 0.00001
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def run(source, output, mode, repeats):
    if not bpy.app.background or mode not in ("render", "mesh"):
        raise ValueError("Use background Blender and mesh or render mode")
    for _ in range(int(repeats)):
        # Discard the preceding job (or startup scene) before the clock starts.
        bpy.context.scene.world = None
        bpy.data.batch_remove(ids=list(bpy.data.objects))
        bpy.data.orphans_purge(do_recursive=True)
        start = perf_counter()
        spec = json.loads(Path(source).read_text(encoding="utf-8"))
        plate = make_plate(spec)
        if mode == "mesh":
            bpy.ops.export_scene.gltf(filepath=str(Path(output) / "plate.glb"),
                                      export_format="GLB", use_selection=True,
                                      export_texcoords=False, export_normals=True)
        else:
            render(spec, Path(output) / "plate.png")
        elapsed = perf_counter() - start
        # Measurements and sanity checks are outside the timed section.
        mesh = plate.data
        bm = bmesh.new()
        bm.from_mesh(mesh)
        assert all(e.is_manifold for e in bm.edges)
        assert {f.material_index for f in bm.faces} == {0, 1}
        result = dict(seconds=elapsed, triangles=len(mesh.loop_triangles),
                      vertices=len(mesh.vertices), volume=bm.calc_volume(signed=True))
        bm.free()
        print("RF_RESULT " + json.dumps(result), flush=True)


if __name__ == "__main__":
    run(*sys.argv[sys.argv.index("--") + 1:])
