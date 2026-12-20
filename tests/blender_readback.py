"""Optional integration test. Run in background factory Blender with -- FILE.glb ..."""

import sys
from pathlib import Path
import bpy
import bmesh

for filename in sys.argv[sys.argv.index("--") + 1 :]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert "FINISHED" in bpy.ops.import_scene.gltf(filepath=str(Path(filename).resolve()))
    (obj,) = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    assert len(obj.data.color_attributes) > 0
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    mesh.transform(obj.matrix_world)
    # Attribute seams duplicate positions at hard edges in glTF.
    before = len(mesh.verts)
    bmesh.ops.remove_doubles(mesh, verts=mesh.verts[:], dist=1.0e-6)
    open_edges = sum(not e.is_manifold for e in mesh.edges)
    flipped = sum(not e.is_contiguous for e in mesh.edges)
    volume = mesh.calc_volume(signed=True)
    box = [(min(v.co[i] for v in mesh.verts), max(v.co[i] for v in mesh.verts)) for i in range(3)]
    print(
        filename,
        "seam vertices",
        before - len(mesh.verts),
        "faces",
        len(mesh.faces),
        "open",
        open_edges,
        "winding issues",
        flipped,
        "volume",
        round(volume, 5),
        "world bounds",
        box,
        flush=True,
    )
    assert len(mesh.faces) and not open_edges and not flipped and volume > 0
    mesh.free()
