"""End-to-end tests through the public agent interface and native Rattle engine."""

from collections import Counter
from pathlib import Path
import json
import math
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def call(*args, data=None, success=True):
    p = subprocess.run(
        [str(ROOT / "rf"), *map(str, args)],
        cwd=ROOT,
        text=True,
        input=data,
        capture_output=True,
        timeout=60,
    )
    if p.returncode != (0 if success else 2):
        raise AssertionError((p.returncode, p.stdout, p.stderr))
    return json.loads(p.stdout if success else p.stderr)


def scene(*items):
    return {
        "materials": {"clay": {"color": "#ff4000"}},
        "shapes": [dict(name=str(i), material="clay", **s) for i, s in enumerate(items)],
    }


def query(data, *points):
    args = [v for point in points for v in ("--probe", *point)]
    return call("-", *args, data=json.dumps(data))["probes"]


def mesh_points(file):
    data = file.read_bytes()
    magic, version, n, size, tag = struct.unpack_from("<4sIII4s", data)
    assert (magic, version, n, tag) == (b"glTF", 2, len(data), b"JSON")
    doc = json.loads(data[20 : 20 + size])
    offset = size + 28
    assert struct.unpack_from("<I4s", data, offset - 8) == (len(data) - offset, b"BIN\0")
    count = doc["accessors"][0]["count"]
    verts = list(struct.iter_unpack("<6f4H", data[offset : offset + 32 * count]))
    indices = doc["accessors"][3]
    view = doc["bufferViews"][indices["bufferView"]]
    start = offset + view["byteOffset"]
    pattern = {5123: "<HHH", 5125: "<III"}[indices["componentType"]]
    tris = list(struct.iter_unpack(pattern, data[start : start + view["byteLength"]]))
    assert len(tris) * 3 == indices["count"]
    assert all(0 <= i < count for tri in tris for i in tri)
    return verts, tris


class Geometry(unittest.TestCase):
    def test_plate(self):
        data = json.loads((ROOT / "examples/plate.json").read_text())
        holes = [s["at"] for s in data["shapes"][1:]]
        probes = query(data, *holes, [1, 0, 0.24])
        self.assertEqual([p["inside"] for p in probes], [False] * 5 + [True])
        self.assertAlmostEqual(probes[0]["field"], 0.55)
        self.assertEqual(probes[-1]["material"], "body")

    def test_transform(self):
        data = scene(dict(type="cylinder", radius=0.5, height=4, at=[3, 1, 0], rotate=[0, 90, 0]))
        values = query(data, [4, 1, 0], [3, 1, 1])
        self.assertAlmostEqual(values[0]["field"], -0.5)
        self.assertAlmostEqual(values[1]["field"], 0.5)

    def test_intersection_and_smooth_join(self):
        a = dict(type="sphere", radius=1, at=[0.8, 0, 0])
        b = dict(type="sphere", radius=1, at=[-0.8, 0, 0])
        common = scene(a, dict(b, op="intersect"))
        self.assertEqual(
            [p["inside"] for p in query(common, [0, 0, 0], [0.8, 0, 0])], [True, False]
        )
        blend = scene(a, dict(b, blend=0.4))
        self.assertAlmostEqual(query(blend, [0, 0, 0])[0]["field"], -0.3)

    def test_closed_oriented_surface(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "solid.glb"
            for obj, euler in [
                (dict(type="sphere", radius=1), 2),
                (dict(type="torus", radius=1, tube=0.35), 0),
            ]:
                call("-", "--glb", file, "--grid", 28, data=json.dumps(scene(obj)))
                verts, triangles = mesh_points(file)
                self.assertTrue(all(abs(math.hypot(*v[3:6]) - 1) < 0.0001 for v in verts))
                edges = Counter()
                volume = 0.0
                for i, j, k in triangles:
                    self.assertEqual(len({i, j, k}), 3)
                    a, b, c = verts[i], verts[j], verts[k]
                    edges.update([(i, j), (j, k), (k, i)])
                    volume += (
                        sum(
                            a[d]
                            * (b[(d + 1) % 3] * c[(d + 2) % 3] - c[(d + 1) % 3] * b[(d + 2) % 3])
                            for d in range(3)
                        )
                        / 6
                    )
                self.assertGreater(volume, 0)
                self.assertTrue(all(n == 1 and edges[j, i] == 1 for (i, j), n in edges.items()))
                self.assertEqual(len(verts) - len(edges) // 2 + len(triangles), euler)
                if obj["type"] == "sphere":
                    self.assertAlmostEqual(volume, 4 * math.pi / 3, delta=0.03)

    def test_strips(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "demo.png"

            def frame(jobs):
                call("examples/sprout.json", "--size", 99, 61, "--jobs", jobs, "--png", file)
                return file.read_bytes()

            image = frame(1)
            self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(frame(3), image)

    def test_reject_bad_scenes(self):
        for invalid in [
            dict(type="sphere", radius=-1),
            dict(type="cylinder", radius=2),
            dict(type="box", size=[2, 2, 2], round=2),
            dict(type="sphere", radius=1, op="cut"),
            dict(type="box", size=[1, 1, 1], rotat=[0, 0, 0]),
        ]:
            self.assertIn(
                "shapes[0]", call("-", data=json.dumps(scene(invalid)), success=False)["error"]
            )
        self.assertFalse(call("-", data='{"a":1,"a":2}', success=False)["ok"])

    def test_reject_empty_mesh(self):
        ball = dict(type="sphere", radius=1)
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "empty.glb"
            ans = call(
                "-",
                "--glb",
                file,
                "--grid",
                16,
                success=False,
                data=json.dumps(scene(ball, dict(ball, op="cut"))),
            )
            self.assertIn("empty mesh", ans["error"])
            self.assertFalse(file.exists())

    def test_bad_frame(self):
        p = subprocess.run([str(ROOT / "build/rattleform")], input=b"RF02", capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (2, b""))


if __name__ == "__main__":
    unittest.main()
