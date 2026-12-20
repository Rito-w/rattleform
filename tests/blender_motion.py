"""Read the included gate flight in Blender and check its actual mesh motion."""

import json
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

path = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
assert "FINISHED" in bpy.ops.import_scene.gltf(filepath=str(path))
world, actor = bpy.data.objects["Rattleform"], bpy.data.objects["Actor"]
assert actor.animation_data and actor.animation_data.action


def topology(obj):
    assert obj.data.color_attributes
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    bmesh.ops.remove_doubles(mesh, verts=mesh.verts[:], dist=1e-6)
    assert mesh.calc_volume(signed=True) > 0
    assert all(e.is_manifold and e.is_contiguous for e in mesh.edges)
    mesh.free()


def tree(obj):
    vertices = [obj.matrix_world @ v.co for v in obj.data.vertices]
    triangles = [p.vertices[:] for p in obj.data.polygons]
    return BVHTree.FromPolygons(vertices, triangles, all_triangles=True)


topology(world)
topology(actor)
static = tree(world)
frames = [round(v) for v in actor.animation_data.action.frame_range]
assert frames[1] - frames[0] == 96, frames
positions = []
for frame in range(frames[0], frames[1] + 1):
    scene.frame_set(frame)
    p = actor.matrix_world.translation.copy()
    positions.append(p)
    if static.overlap(tree(actor)):
        raise AssertionError(f"mesh intersection at frame {frame}")
assert (positions[0] - Vector((-2.5, 0, 1.1))).length < 1e-5
assert (positions[-1] - Vector((2.5, 0, 1.1))).length < 1e-5
assert 1.8 < positions[48].z < 2.3 and abs(positions[48].x) < 0.01
assert all(p.x < q.x for p, q in zip(positions, positions[1:]))
print(
    "RF_FLIGHT",
    json.dumps(
        dict(
            blender=bpy.app.version_string,
            fps=scene.render.fps,
            frames=frames,
            positions_checked=len(positions),
            mesh_overlaps=0,
            start=list(positions[0]),
            middle=list(positions[48]),
            end=list(positions[-1]),
        )
    ),
    flush=True,
)
