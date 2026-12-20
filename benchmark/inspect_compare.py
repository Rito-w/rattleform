"""Read the CLI comparison exports back in Blender. Run from the repo root."""

import json
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OUT = Path("out/compare")
DIRECTIONS = 1024


def plate_metrics(mesh, path):
    body, *bores = json.loads((OUT / (path.stem + ".json")).read_text())["shapes"]
    height = body["size"][2]
    r = body["round"]
    a, b, c = (d - 2 * r for d in body["size"])
    expected = (
        a * b * c
        + 2 * r * (a * b + b * c + a * c)
        + math.pi * r * r * (a + b + c)
        + 4 * math.pi * r**3 / 3
    )
    tree = BVHTree.FromBMesh(mesh)
    errors = []
    missing = blocked = 0
    for hole in bores:
        center = Vector(hole["at"])
        radius = hole["radius"]
        expected -= math.pi * radius**2 * height
        origin = Vector((center.x, center.y, -0.1))
        if tree.ray_cast(origin, Vector((0, 0, 1)), height + 0.2)[0] is not None:
            blocked += 1
        for i in range(DIRECTIONS):
            angle = math.tau * i / DIRECTIONS
            hit = tree.ray_cast(center, Vector((math.cos(angle), math.sin(angle), 0)), 2 * radius)
            if hit[0] is None:
                missing += 1
            else:
                errors.append(abs(hit[3] / radius - 1))
    genus = (2 - len(mesh.verts) + len(mesh.edges) - len(mesh.faces)) / 2
    assert blocked == missing == 0 and genus == len(bores)
    return dict(
        genus=genus,
        blocked=blocked,
        missing_radial_rays=missing,
        radial_rays=len(errors),
        max_relative_radius_error=max(errors),
        mean_relative_radius_error=sum(errors) / len(errors),
        analytic_volume=expected,
        relative_volume_error=abs(mesh.calc_volume(signed=True) / expected - 1),
    )


def inspect(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert "FINISHED" in bpy.ops.import_scene.gltf(filepath=str(path.resolve()))
    (obj,) = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    mesh.transform(obj.matrix_world)
    count = len(obj.data.loop_triangles)
    before = len(mesh.verts)
    bmesh.ops.remove_doubles(mesh, verts=mesh.verts[:], dist=0.000001)
    volume = mesh.calc_volume(signed=True)
    bad = sum(not e.is_manifold or not e.is_contiguous for e in mesh.edges)
    assert not bad and volume > 0 and len(mesh.faces) == count
    row = dict(
        triangles=count,
        glb_bytes=path.stat().st_size,
        vertices_before_weld=before,
        vertices_after_weld=len(mesh.verts),
        unmatched_edges=bad,
        volume=volume,
    )
    if path.stem in ("mono", "drill40", "drill96"):
        row.update(plate_metrics(mesh, path))
    mesh.free()
    return row


if __name__ == "__main__":
    data = json.loads((OUT / "timings.json").read_text())
    rows = {}
    for task, versions in data["runs"].items():
        if task.endswith("_glb"):
            for name in versions:
                path = OUT / name / (task[:-4] + ".glb")
                key = str(path.relative_to(OUT))
                rows[key] = inspect(path)
                print("GLB", key, rows[key]["triangles"], flush=True)
    report = dict(blender=bpy.app.version_string, directions_per_bore=DIRECTIONS, meshes=rows)
    (OUT / "geometry.json").write_text(json.dumps(report, indent=2) + "\n")
