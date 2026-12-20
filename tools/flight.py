"""Export a checked GLB flight and render the same translation track as a silent MP4."""

import argparse
import bisect
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.runner import execute  # noqa: E402
from tools.scene import Scene  # noqa: E402

WORLD = json.loads((ROOT / "examples/gate.json").read_text())
ACTOR = json.loads((ROOT / "examples/bee.json").read_text())
TRIP = [-2.5, 0, 1.1, 2.5, 0, 1.1, 0.52]
FPS, COUNT = 24, 96


def export(folder):
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "flight.glb"
    report = execute(Scene(WORLD), dict(glb=path, grid=160, route=TRIP, actor=ACTOR, seconds=4))
    (folder / "flight.json").write_text(json.dumps(report, indent=2) + "\n")
    return path


def read_track(path):
    """Read the keys actually stored in our GLB. Convert Y-up back to Z-up."""
    raw = path.read_bytes()
    (size,) = struct.unpack_from("<I", raw, 12)
    doc = json.loads(raw[20 : 20 + size])
    sampler = doc["animations"][0]["samplers"][0]

    def values(name, pattern):
        accessor = doc["accessors"][sampler[name]]
        view = doc["bufferViews"][accessor["bufferView"]]
        start = 28 + size + view["byteOffset"]
        return list(struct.iter_unpack(pattern, raw[start : start + view["byteLength"]]))

    return (
        [t for (t,) in values("input", "<f")],
        [[x, -y, z] for x, z, y in values("output", "<3f")],
    )


def position(keys, time):
    times, points = keys
    j = min(max(1, bisect.bisect_right(times, time)), len(times) - 1)
    f = (time - times[j - 1]) / (times[j] - times[j - 1])
    return [a + f * (b - a) for a, b in zip(points[j - 1], points[j])]


def staged(p, frame):
    # Bee is an additive model. Translate it as one rigid group.
    materials = {**WORLD["materials"], **{"bee-" + k: v for k, v in ACTOR["materials"].items()}}
    shapes = WORLD["shapes"].copy()
    for part in ACTOR["shapes"]:
        assert part.get("op", "add") == "add"
        at = [a + b for a, b in zip(p, part["at"])]
        shapes.append(
            dict(part, at=at, name="bee-" + part["name"], material="bee-" + part["material"])
        )
    x, _, z = p
    if frame < 30:
        t = frame / 30
        eye, target, fov = (
            [-4.2 + 1.65 * t, -8.1 + 1.6 * t, 3.75 - 0.85 * t],
            [-1.27 + 0.38 * t, 0, 1.61],
            27 - 0.9 * t,
        )
    elif frame < 59:
        t = (frame - 30) / 29
        eye, target, fov = (
            [4.5 + 0.32 * t, -0.98 - 0.34 * t, 2.25 + 0.14 * t],
            [0, 0, 2.06],
            31 - 6.5 * t,
        )
    else:
        t = (frame - 59) / 36
        eye, target, fov = (
            [4.4 + 0.82 * t, -7.4 + 2.55 * t, 3.36 - 0.95 * t],
            [x * 0.79 - 0.15, 0, 0.58 * z + 0.62],
            27 - 3 * t,
        )
    return {
        **WORLD,
        "camera": dict(eye=eye, target=target, fov=fov),
        "light": [5, -2.5, 3.4] if 30 <= frame < 59 else WORLD["light"],
        "materials": materials,
        "shapes": shapes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "out/flight")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--aa", type=int, default=2)
    parser.add_argument(
        "--frames", type=int, nargs="+", help="render only the listed frames and skip FFmpeg"
    )
    args = parser.parse_args()
    if args.width % 32 or not 32 <= args.width <= 4096 or not 1 <= args.jobs <= 16:
        parser.error("use a width divisible by 32 up to 4096, and 1..16 jobs")
    frames = args.frames or range(COUNT)
    if any(f < 0 or f >= COUNT for f in frames):
        parser.error("frames must lie in 0..95")
    keys = read_track(export(args.out))
    folder = args.out / "frames"
    size = [args.width, args.width * 9 // 16]

    def render(frame):
        p = position(keys, frame / FPS)
        scene = Scene(staged(p, frame))
        execute(scene, dict(jobs=1, size=size, aa=args.aa, png=folder / f"{frame:03d}.png"))
        return frame

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for i in pool.map(render, frames):
            if args.frames or i % 8 == 0:
                print("Rendered frame", i, flush=True)
    if not args.frames:
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-framerate",
                str(FPS),
                "-i",
                str(folder / "%03d.png"),
                "-frames:v",
                str(COUNT),
                "-an",
                "-c:v",
                "libx264",
                "-crf",
                "15",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(args.out / "flight.mp4"),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
