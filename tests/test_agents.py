"""Black-box checks for agent queries, streaming, camera fit and GLB motion."""

import itertools
import json
import math
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest

from test_engine import ROOT, call, scene
from tools import queries
from tools.runner import Session, execute
from tools.scene import Scene, basis, cross, dot, unit


class Agents(unittest.TestCase):
    def setUp(self):
        self.worker = Session()
        self.addCleanup(self.worker.close)
        self.plate = Scene(json.loads((ROOT / "examples/plate.json").read_text()))
        self.ball = Scene(scene(dict(type="sphere", radius=1)))
        self.gate = Scene(json.loads((ROOT / "examples/gate.json").read_text()))

    def sweeps(self, obj, rows):
        return queries.sweeps(obj, rows, self.worker)

    def test_fit_contact_and_collision(self):
        rows = [[1.5, 0.75, -0.4, 1.5, 0.75, 0.9, r] for r in [0.16, 0.18, 0.19]]
        clear, contact, blocked = self.sweeps(self.plate, rows)
        self.assertEqual(
            [clear["status"], contact["status"], blocked["status"]],
            ["clear", "uncertain", "blocked"],
        )
        self.assertGreater(clear["margin_lower_bound"], 0)
        self.assertLessEqual(clear["margin_lower_bound"], 0.02)
        self.assertNotIn("margin_lower_bound", contact)
        self.assertEqual(blocked["shape"], "ne")
        witness = blocked["witness"]
        self.assertLess(math.dist(witness["at"], blocked["center"]), 0.19)
        (sample,) = queries.probes(self.plate, [witness["at"]], self.worker)
        self.assertEqual(sample["field"], witness["field"])
        self.assertTrue(sample["inside"])

    def test_single_empty_point_can_miss_a_membrane(self):
        data = Scene(
            scene(
                dict(type="box", size=[3, 3, 1]),
                dict(type="cylinder", at=[0, 0, 0.11], radius=0.7, height=1.18, op="cut"),
            )
        )
        (p,) = queries.probes(data, [[0, 0, 0]], self.worker)
        self.assertFalse(p["inside"])
        self.assertEqual(self.sweeps(data, [[0, 0, -1, 0, 0, 1, 0]])[0]["status"], "blocked")

    def test_conservative_ellipsoid_and_thin_obstacle(self):
        data = Scene(scene(dict(type="ellipsoid", size=[20, 2, 2])))
        (result,) = self.sweeps(data, [[11, 0, 0, 11, 0, 0, 0.5]])
        self.assertEqual(result["status"], "uncertain")
        sheet = Scene(scene(dict(type="box", size=[0.0002, 1, 1], at=[0.21321, 0, 0])))
        self.assertEqual(self.sweeps(sheet, [[-7, 0, 0, 3, 0, 0, 0]])[0]["status"], "blocked")

    def test_random_sphere_sweeps_agree_with_analytic_distance(self):
        rng = random.Random(9871)
        rows = [[rng.uniform(-3, 3) for _ in range(6)] + [rng.random()] for _ in range(180)]
        for spec, result in zip(rows, self.sweeps(self.ball, rows)):
            p = spec[:3]
            delta = [b - a for a, b in zip(p, spec[3:6])]
            t = min(1, max(0, -dot(p, delta) / dot(delta, delta)))
            gap = math.hypot(*[a + b * t for a, b in zip(p, delta)]) - 1 - spec[-1]
            self.assertEqual(result["status"], "clear" if gap > 0 else "blocked")
            if gap > 0:
                self.assertLessEqual(result["margin_lower_bound"], gap + 1e-8)

    def test_route_passes_gate_and_every_segment_is_clear(self):
        line = [-2.5, 0, 1.1, 2.5, 0, 1.1, 0.52]
        route = queries.route(self.gate, line, self.worker)
        self.assertEqual(route, queries.route(self.gate, line, self.worker))
        self.assertEqual(route["direct"]["status"], "blocked")
        self.assertEqual(route["status"], "detour")
        points = route["waypoints"]
        mid = min(points, key=lambda v: abs(v[0]))
        self.assertLess(math.dist(mid, [0, 0, 2.06]), 0.24)
        checks = self.sweeps(self.gate, [[*a, *b, line[-1]] for a, b in zip(points, points[1:])])
        self.assertTrue(all(c["status"] == "clear" for c in checks))
        self.assertGreater(route["length"], 5)

    def test_no_route_is_not_a_proof_of_impossibility(self):
        shell = Scene(scene(dict(type="sphere", radius=2), dict(type="sphere", radius=1, op="cut")))
        for spec, state in [
            ([0, 0, 0, 4, 0, 0, 0.1], "search_exhausted"),
            ([1.5, 0, 0, 4, 0, 0, 0.1], "start_blocked"),
            ([0, 0, 0, 1.5, 0, 0, 0.1], "end_blocked"),
            ([1, 0, 0, 0, 0, 0, 0], "uncertain_endpoint"),
        ]:
            result = queries.route(shell, spec, self.worker)
            self.assertEqual(result["status"], state)
            self.assertFalse(result["waypoints"])
        self.assertEqual(
            queries.route(shell, [3, 0, 0, 5, 0, 0, 0.1], self.worker)["status"], "direct"
        )

    def test_camera_contains_rotated_box_in_landscape_portrait_and_polar_views(self):
        rot, size = [15, 77, -46], [2, 5, 1]
        a = basis(rot)
        corners = [
            [sum(s * size[k] * a[3 * k + j] / 2 for k, s in enumerate(signs)) for j in range(3)]
            for signs in itertools.product([-1, 1], repeat=3)
        ]
        for eye in ([2, -4, 1], [0, 0, 4]):
            obj = Scene(
                dict(
                    scene(dict(type="box", size=size, rotate=rot)),
                    camera=dict(eye=eye, target=[0, 0, 0], fov=45),
                )
            )
            for w, h in ((300, 600), (900, 300)):
                camera, _ = obj.frame(w, h)
                forward = unit([-v for v in eye])
                right = unit(cross(forward, [0, 1, 0] if eye[0] == 0 else [0, 0, 1]))
                up = unit(cross(right, forward))
                projected = []
                for p in corners:
                    d = [v - u for v, u in zip(p, camera["eye"])]
                    half = dot(d, forward) * math.tan(math.radians(22.5))
                    self.assertGreater(half, 0)
                    projected.extend([abs(dot(right, d) / (half * w / h)), abs(dot(up, d) / half)])
                self.assertAlmostEqual(max(projected), 0.9)

    def test_batch_uses_independent_jobs_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder:
            lines = [
                '{"id":1,"probes":[[0,0,0.24]]}',
                '{"id":2,"probes":[[1,2]]}',
                json.dumps(
                    dict(id=3, scene=scene(dict(type="sphere", radius=1)), probes=[[0, 0, 0]])
                ),
                '{"id":4,"glb":"../bad.glb"}',
                '{"id":5,"glb":"ok.glb","probes":[[0,0,0.24]]}',
                '{"bad":7,"bad":8}',
                "x" * 1048579,
                '{"id":8,"fit":true}',
            ]
            data = subprocess.check_output(
                [str(ROOT / "rf"), "examples/plate.json", "--batch", "--out-dir", folder],
                cwd=ROOT,
                input=("\n".join(lines) + "\n").encode(),
                timeout=15,
            )
            replies = [json.loads(line) for line in data.splitlines()]
            self.assertEqual(
                [r["ok"] for r in replies], [True, False, True, False, True, False, False, True]
            )
            self.assertEqual(replies[4]["probes"], replies[0]["probes"])
            self.assertTrue(replies[2]["probes"][0]["inside"])
            self.assertEqual(replies[-1]["id"], 8)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["ok.glb"])

    def test_batch_bounds_and_truncated_frames(self):
        points = [[1.0, 0, 0.24], [0, 0, 0.24]] * 2048
        result = queries.probes(self.plate, points, self.worker)
        self.assertEqual([r["inside"] for r in result], [True, False] * 2048)
        with self.assertRaises(ValueError):
            queries.probes(self.plate, points + [[1.0, 1.0, 1.0]], self.worker)
        for data in [
            b"RFS2\x01",
            b"RFS2" + struct.pack("<I", 150001),
            b"RFS2" + struct.pack("<I", 77) + b"RF02",
            self.plate.packet(2) + struct.pack("<I", 99),
        ]:
            p = subprocess.run(
                [str(ROOT / "build/rattleform")], input=data, capture_output=True, timeout=5
            )
            self.assertEqual((p.returncode, p.stdout), (2, b""))

    def test_actor_glb_tracks_verified_motion(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trip.glb"
            args = [
                "examples/gate.json",
                "--route",
                -2.5,
                0,
                1.1,
                2.5,
                0,
                1.1,
                0.52,
                "--actor",
                "examples/bee.json",
                "--glb",
                path,
                "--grid",
                48,
            ]
            report = call(*args)
            track = report["animation"]
            self.assertGreater(track["keys"], 32)
            self.assertLess(track["actor_radius"], 0.52)
            self.assertGreater(track["margin_lower_bound"], 0)
            raw = path.read_bytes()
            (n,) = struct.unpack_from("<I", raw, 12)
            doc = json.loads(raw[20 : 20 + n])
            self.assertEqual(len(doc["meshes"]), 2)
            (anim,) = doc["animations"]
            self.assertEqual(anim["channels"][0]["target"], {"node": 1, "path": "translation"})
            self.assertEqual(anim["samplers"][0]["interpolation"], "LINEAR")
            self.assertEqual(doc["accessors"][-1]["count"], track["keys"])
            self.assertEqual(doc["accessors"][-2]["max"], [4])
            self.assertEqual(len(raw), 28 + n + doc["buffers"][0]["byteLength"])

    def test_oversized_actor_does_not_overwrite_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trip.glb"
            path.write_bytes(b"old")
            with self.assertRaisesRegex(ValueError, "actor mesh needs"):
                execute(
                    self.gate,
                    dict(
                        route=[-2.5, 0, 1.1, 2.5, 0, 1.1, 0.52], actor=self.ball, glb=path, grid=24
                    ),
                    worker=self.worker,
                )
            self.assertEqual(path.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
