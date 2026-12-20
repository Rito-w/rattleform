"""Count actual GLB records and compare bounds and volume after import."""
import json
import struct
import sys
from pathlib import Path
import bpy
import bmesh


def analyze(path):
    raw = path.read_bytes()
    n, = struct.unpack_from('<I',raw,12)
    doc = json.loads(raw[20:20+n])
    primitives = doc['meshes'][0]['primitives']
    position_ids = {p['attributes']['POSITION'] for p in primitives}
    nv = sum(doc['accessors'][i]['count'] for i in position_ids)
    nf = sum(doc['accessors'][p['indices']]['count']//3 for p in primitives)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert 'FINISHED' in bpy.ops.import_scene.gltf(filepath=str(path.resolve()))
    obj, = [o for o in bpy.context.scene.objects if o.type=='MESH']
    m = bmesh.new()
    m.from_mesh(obj.data)
    m.transform(obj.matrix_world)
    assert len(m.faces) == nf
    # Blender splits vertices at hard normal and material seams in glTF.
    bmesh.ops.remove_doubles(m,verts=m.verts[:],dist=0.000001)
    volume = m.calc_volume(signed=True)
    dimensions = [max(v.co[i] for v in m.verts)-min(v.co[i] for v in m.verts) for i in range(3)]
    genus = (2-len(m.verts)+len(m.edges)-len(m.faces))//2
    assert volume>0 and genus==5 and all(e.is_manifold and e.is_contiguous for e in m.edges)
    m.free()
    return dict(triangles=nf,position_records=nv,dimensions=dimensions,
                signed_volume=volume,genus=genus,glb_bytes=len(raw))


if __name__=='__main__':
    root=Path('out/bench')
    report={e:analyze(root/e/'plate.glb') for e in ['rattleform','blender']}
    (root/'geometry.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)
