"""Topology and precision checks on the actual glTF payload."""

from collections import Counter
import json
import math
from pathlib import Path
from struct import pack, unpack_from
import tempfile
import unittest

from test_engine import ROOT, call, mesh_points, scene
from tools.formats import Geometry, document
from tools.runner import Session, execute
from tools.scene import Scene, basis


def manifold(file):
    """Weld exact attribute seams, then count oriented edges and signed volume."""
    verts, triangles = mesh_points(file)
    ids, edges = {}, Counter()
    mapping = []
    for vertex in verts:
        mapping.append(ids.setdefault(vertex[:3], len(ids)))
        assert abs(math.hypot(*vertex[3:6]) - 1) < 1e-4
    volume = 0
    for i, j, k in triangles:
        a, b, c = verts[i], verts[j], verts[k]
        i, j, k = mapping[i], mapping[j], mapping[k]
        assert len({i, j, k}) == 3
        edges.update([(i, j), (j, k), (k, i)])
        volume += (
            sum(
                a[d] * (b[(d + 1) % 3] * c[(d + 2) % 3] - c[(d + 1) % 3] * b[(d + 2) % 3])
                for d in range(3)
            )
            / 6
        )
    assert volume > 0
    assert all(n == 1 and edges[j, i] == 1 for (i, j), n in edges.items())
    return len(ids) - len(edges) // 2 + len(triangles), volume


class Meshing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "part.glb"
        self.plate = json.loads((ROOT / "examples/plate.json").read_text())
        self.worker = Session()
        self.addCleanup(self.worker.close)

    def export(self, data, **options):
        return execute(Scene(data), dict(glb=self.file, **options), worker=self.worker)["mesh"]

    def test_plate_has_prescribed_rings_and_sharp_normals(self):
        info = self.export(self.plate)
        self.assertEqual(info["mesher"], "profile")
        self.assertLess(info["triangles"], 2500)
        self.assertLess(info["bytes"], 80000)
        euler, volume = manifold(self.file)
        self.assertEqual(euler, -8)
        self.assertAlmostEqual(volume, 3.8107044854, delta=0.004)
        verts, _ = mesh_points(self.file)
        self.assertEqual(len(set(v[6:] for v in verts)), 2)
        for h in self.plate["shapes"][1:]:
            x, y, _ = h["at"]
            rim = [v for v in verts if abs(math.hypot(v[0] - x, v[2] + y) - h["radius"]) < 2e-7]
            self.assertEqual(len({v[:3] for v in rim}), 128)
            self.assertEqual(len([v for v in rim if abs(v[4]) > 0.999]), 128)
            self.assertEqual(len([v for v in rim if abs(v[4]) < 0.001]), 128)

    def test_profile_handles_rotation_unequal_holes_and_order(self):
        rot = [21, -32, 57]
        a = basis(rot)

        def hole(x, y, radius):
            center = [x * a[k] + y * a[3 + k] for k in range(3)]
            return dict(type="cylinder", op="cut", rotate=rot, at=center, height=3, radius=radius)

        for base in [
            dict(type="box", size=[5, 5, 0.8]),
            dict(type="cylinder", radius=2.5, height=0.8),
        ]:
            for rounded in (0, 0.18):
                obj = dict(base, rotate=rot, round=rounded)
                holes = [hole(0.14, -0.3, 0.9), hole(1.14, 0, 0.08), hole(-0.86, 1.04, 0.44)]
                for items in (holes, holes[::-1]):
                    info = self.export(scene(obj, *items), segments=48)
                    self.assertEqual(info["mesher"], "profile")
                    self.assertEqual(manifold(self.file)[0], -4)

    def test_side_drilling_and_reverse_axis(self):
        for orientation in ([0, 90, 0], [0, -90, 0], [90, 0, 0], [180, 0, 0]):
            data = scene(
                dict(type="box", size=[2, 2, 2], round=0.1),
                dict(type="cylinder", height=3, radius=0.4, rotate=orientation, op="cut"),
            )
            self.assertEqual(self.export(data)["mesher"], "profile")
            self.assertEqual(manifold(self.file)[0], 0)

    def test_ordinary_csg_falls_back_to_the_field(self):
        base = dict(type="box", size=[3, 3, 0.8], round=0.15)
        cut = dict(type="cylinder", height=2, radius=0.4, op="cut")
        for cuts in [
            [dict(cut, height=0.6)],
            [dict(cut, rotate=[27, 0, 0])],
            [cut, dict(cut, at=[0.5, 0, 0])],
            [dict(cut, blend=0.1)],
            [dict(cut, at=[1.2, 0, 0])],
            [dict(cut, op="intersect")],
        ]:
            self.assertEqual(self.export(scene(base, *cuts), grid=28)["mesher"], "nets")
            manifold(self.file)

    def test_mesh_selection_and_subdivision(self):
        original = self.export(self.plate, grid=16, segments=32)
        refined = self.export(self.plate, grid=16, segments=128)
        self.assertLess(original["triangles"], refined["triangles"])
        self.assertEqual(manifold(self.file)[0], -8)
        for name, selected in (("field", "nets"), ("tetra", "tetra")):
            info = self.export(self.plate, mesher=name, grid=36)
            self.assertEqual(info["mesher"], selected)
            self.assertEqual(manifold(self.file)[0], -8)
        bad = call("examples/plate.json", "--segments", "21", success=False)
        self.assertIn("segments", bad["error"])

    def test_short_cut_program_matches_general_field(self):
        # A distant box changes the evaluation path but cannot affect the
        # solid or any sampled ray. Exercise tilted, filleted and blind cuts.
        base = dict(type="box", size=[3, 2, 0.8], round=0.2, rotate=[18, 5, 20])
        drills = [
            dict(type="cylinder", op="cut", height=1.7, radius=0.42, rotate=[-34, 7, 18]),
            dict(
                type="cylinder", op="cut", height=0.6, radius=0.35, at=[0.3, 0.21, 0.25], round=0.1
            ),
        ]
        far = dict(type="box", op="cut", size=[1, 1, 1], at=[50, 60, 70])
        image = self.file.with_suffix(".png")
        results = []
        for extra in ([], [far]):
            data = Scene(scene(base, *drills, *extra))
            execute(
                data,
                dict(png=image, glb=self.file, grid=36, size=[100, 80], jobs=1),
                worker=self.worker,
            )
            results.append((image.read_bytes(), self.file.read_bytes()))
        self.assertEqual(results[0], results[1])

    def test_all_mixed_cube_masks(self):
        # Give every selected corner a disjoint ball. A one-cell empty
        # margin closes the surface even for a four-crossing shared face.
        for mask in range(1, 256):
            shapes = [
                dict(type="sphere", radius=0.37, at=[i & 1, (i >> 1) & 1, i >> 2])
                for i in range(8)
                if mask & (1 << i)
            ]
            packet = Scene(scene(*shapes)).packet(1) + pack("<4d5I", -1, -1, -1, 1, 3, 3, 3, 1, 64)
            mesh = Geometry(self.worker(packet))
            self.assertEqual(mesh.method, "nets")
            self.file.write_bytes(document([mesh]))
            with self.subTest(mask=mask):
                euler, _ = manifold(self.file)
                if mask == 9:
                    self.assertEqual(euler, 4)

    def test_switch_to_uint32_and_exact_bounds(self):
        data = scene(dict(type="sphere", radius=1))
        for grid, width in [(32, 16), (132, 32)]:
            info = self.export(data, grid=grid)
            self.assertEqual(info["index_bits"], width)
            raw = self.file.read_bytes()
            (size,) = unpack_from("<I", raw, 12)
            doc = json.loads(raw[20 : 20 + size])
            verts, triangles = mesh_points(self.file)
            accessor = doc["accessors"][0]
            for i in range(3):
                self.assertEqual(min(p[i] for p in verts), accessor["min"][i])
                self.assertEqual(max(p[i] for p in verts), accessor["max"][i])
            self.assertLess(max(max(t) for t in triangles), 2**width - 1)


if __name__ == "__main__":
    unittest.main()
