"""Compare complete CLI jobs on plates and two characters. No network or model calls."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out/compare"
RF = ROOT / "rf"


def write(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2) + "\n")


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def fixtures():
    # Bob paints the Boolean result with one material. Match that in the
    # comparison scene and keep the colored example for Blender's own test.
    plate = json.loads((ROOT / "examples/plate.json").read_text())
    plate["materials"]["inside"] = plate["materials"]["body"]
    write("mono.json", plate)
    lines = (ROOT / "benchmark/plate.pipe").read_text().splitlines()
    scripts = {"mono": lines}
    for nx, ny in [(8, 5), (12, 8)]:
        radius = round(0.32 * min(3.6 / nx, 2.0 / ny), 6)
        work = deepcopy(plate)
        work["shapes"] = [work["shapes"][0]]
        coordinates = []
        for i in range(nx):
            for j in range(ny):
                at = [
                    round(-1.8 + 3.6 * (i + 0.5) / nx, 6),
                    round(-1 + 2 * (j + 0.5) / ny, 6),
                    0.24,
                ]
                coordinates.append("(" + ",".join(map(str, at)) + ")")
                work["shapes"].append(
                    dict(plate["shapes"][-1], name=f"cut{i}-{j}", at=at, radius=radius)
                )
        name = "drill" + str(nx * ny)
        write(name + ".json", work)
        cut = f"  | cut(cyl({radius},1.2,segs=64),at=[" + ",".join(coordinates) + "])"
        scripts[name] = lines[:2] + [cut] + lines[4:]
    for name, script in scripts.items():
        for n in (32, 64):
            Path(f"{name}-{n}.pipe").write_text(
                ("\n".join(script) + "\n").replace("segs=64", f"segs={n}")
            )
    for name in ("submarine", "sprout", "gate"):
        shutil.copyfile(ROOT / "examples" / (name + ".json"), name + ".json")
    subprocess.run([sys.executable, ROOT / "benchmark/bob_submarine.py"], check=True)


def measure(command):
    start = perf_counter_ns()
    p = subprocess.run(command, capture_output=True, timeout=180)
    ms = (perf_counter_ns() - start) / 1e6
    if p.returncode:
        raise RuntimeError(str((command[1:], p.stderr[-800:], p.stdout[-800:])))
    result = json.loads(p.stdout)
    if not result["ok"]:
        raise ValueError(result)
    return ms


def stats(values):
    return dict(warmup_excluded_ms=values[0], measured_ms=values[1:], median_ms=median(values[1:]))


def compare(name, commands, runs):
    times = {k: [] for k in commands}
    for i in range(runs + 1):
        order = list(commands)
        if i % 2:
            order.reverse()
        shift = (i // 2) % len(order) if len(order) > 2 else 0
        for engine in order[shift:] + order[:shift]:
            times[engine].append(measure(commands[engine]))
    rows = {}
    for engine, cmd in commands.items():
        row = stats(times[engine])
        row["args"] = list(cmd[1:])
        rows[engine] = row
    print(name, {k: round(row["median_ms"], 2) for k, row in rows.items()}, flush=True)
    return rows


def stream(name, default, requests):
    # Time request bytes through the reply newline, including file writes.
    # Encoding the client's request and parsing the reply happen outside.
    cmd = [RF, *([default] if default else []), "--batch", "--out-dir", "batch"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    times = []
    hashes = set()
    try:
        for job in requests:
            request = (json.dumps(job, separators=(",", ":")) + "\n").encode()
            start = perf_counter_ns()
            proc.stdin.write(request)
            proc.stdin.flush()
            raw = proc.stdout.readline()
            times.append((perf_counter_ns() - start) / 1e6)
            answer = json.loads(raw)
            assert answer["ok"], answer
            if "glb" in job:
                hashes.add(digest(Path("batch") / job["glb"]))
    finally:
        proc.stdin.close()
        proc.stdout.close()
        proc.wait(timeout=10)
    assert proc.returncode == 0
    row = stats(times)
    if hashes:
        row["distinct_glbs_including_warmup"] = len(hashes)
    print("batch", name, round(row["median_ms"], 4), flush=True)
    return row


def batch():
    plate = json.loads(Path("mono.json").read_text())
    edits = []
    for i in range(32):
        change = deepcopy(plate)
        change["shapes"][1]["radius"] = 0.53 + i * 0.001
        edits.append(dict(scene=change, glb="edit.glb"))
    fixed = [dict(glb="plate.glb")] * 32
    points = [[(i % 16 - 8) / 5, (i // 16 - 8) / 8, 0.24] for i in range(256)]
    cases = {
        "plate_loaded": ("mono.json", fixed),
        "plate_edited_inline": (None, edits),
        "points_256": ("mono.json", [dict(probes=points)] * 32),
        "gate_detour": ("gate.json", [dict(route=[-2.5, 0, 1.1, 2.5, 0, 1.1, 0.52])] * 32),
    }
    data = {k: stream(k, default, jobs) for k, (default, jobs) in cases.items()}
    assert data["plate_edited_inline"]["distinct_glbs_including_warmup"] == len(edits)
    assert data["plate_loaded"]["distinct_glbs_including_warmup"] == 1
    assert digest("batch/plate.glb") == digest("rf/mono.glb")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="path to a built Rattleform 0.1.0 rf")
    parser.add_argument("--bob", type=Path, help="path to a built Bob 0.1.10 binary")
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    versions = {"rf": RF}
    if args.baseline:
        versions["v01"] = args.baseline.resolve()
    bob = args.bob.resolve() if args.bob else None
    OUT.mkdir(exist_ok=True, parents=True)
    os.chdir(OUT)
    fixtures()
    for name in [*versions, "bob64", "bob32", "batch"]:
        Path(name).mkdir(exist_ok=True)
    data = dict(
        python=platform.python_version(),
        system=platform.system(),
        os_version=platform.mac_ver()[0] or platform.release(),
        architecture=platform.machine(),
        samples=args.repeats,
        units="ms",
        runs={},
        sha256={k: digest(v.parent / "build/rattleform") for k, v in versions.items()},
    )
    if platform.system() == "Darwin":
        data["cpu"] = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
        data["memory_bytes"] = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]))
    if bob:
        data["bob_version"] = subprocess.check_output([bob, "version"], text=True).strip()
        data["sha256"]["bob"] = digest(bob)
    for name in ("mono", "drill40", "drill96", "sprout", "submarine"):
        plate = name.startswith("drill") or name == "mono"
        grid = "88" if plate else "124"
        cmds = {
            k: [v, name + ".json", "--grid", grid, "--glb", f"{k}/{name}.glb"]
            for k, v in versions.items()
        }
        if plate and bob:
            for n in (64, 32):
                cmds[f"bob{n}"] = [
                    bob,
                    "eval",
                    "--json",
                    "--out",
                    f"bob{n}/{name}.glb",
                    f"{name}-{n}.pipe",
                ]
        task = name + "_glb"
        data["runs"][task] = compare(task, cmds, args.repeats)
        write("timings.json", data)
    for name in ("mono", "submarine", "sprout"):
        cmds = {
            k: [
                v,
                name + ".json",
                "--size",
                "720",
                "480",
                "--jobs",
                "6",
                "--aa",
                "2",
                "--png",
                f"{k}/{name}.png",
            ]
            for k, v in versions.items()
        }
        if bob and name != "sprout":
            extra = ["--scene"] if name == "submarine" else []
            pipe = "submarine.pipe" if extra else "mono-64.pipe"
            cmds["bob64"] = [bob, "eval", "--json", *extra, "--render", f"bob64/{name}.png", pipe]
        task = name + "_png"
        data["runs"][task] = compare(task, cmds, args.repeats)
        if args.baseline:
            data["runs"][task]["rf"]["same_bytes_as_v01"] = digest(f"v01/{name}.png") == digest(
                f"rf/{name}.png"
            )
        write("timings.json", data)
    data["jsonl"] = batch()
    write("timings.json", data)


if __name__ == "__main__":
    main()
