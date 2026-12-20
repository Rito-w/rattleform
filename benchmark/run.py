"""Run serial, interleaved end-to-end plate jobs, then compare warm hosts."""

import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import platform
import runpy
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "examples/plate.json"
OUT = ROOT / "out/bench"
SCRIPT = ROOT / "benchmark/blender_plate.py"
sys.path.insert(0, str(ROOT))


def version(*cmd):
    return subprocess.check_output(cmd, text=True).splitlines()[0].strip()


def cold_command(engine, mode, n=1):
    path = OUT / engine
    if engine == "blender":
        return [
            args.blender,
            "-b",
            "-t",
            "6",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(SCRIPT),
            "--",
            str(INPUT),
            str(path),
            mode,
            str(n),
        ]
    flags = (
        ["--segments", "64", "--glb", str(path / "plate.glb")]
        if mode == "mesh"
        else ["--size", "720", "480", "--aa", "2", "--jobs", "6", "--png", str(path / "plate.png")]
    )
    return [str(ROOT / "rf"), str(INPUT), *flags]


def run(cmd):
    t = time.perf_counter()
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    elapsed = time.perf_counter() - t
    output = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0:
        raise RuntimeError(output[-3000:])
    return elapsed, output


def blender_reports(log):
    return [
        json.loads(line.split("RF_RESULT ", 1)[1])
        for line in log.splitlines()
        if "RF_RESULT " in line
    ]


def warm(engine, mode):
    n = args.repeats + 1
    cmd = cold_command(engine, mode, n)
    if engine == "blender":
        rows = blender_reports(run(cmd)[1])
        assert len(rows) == n
        return [r["seconds"] for r in rows]
    # Reuse the Python CLI interpreter. Its normal subprocess launches still count.
    entry = runpy.run_path(str(ROOT / "rf"))["main"]
    saved = sys.argv
    sys.argv = cmd
    elapsed = []
    try:
        for _ in range(n):
            with contextlib.redirect_stdout(io.StringIO()):
                start = time.perf_counter()
                entry()
                elapsed.append(time.perf_counter() - start)
    finally:
        sys.argv = saved
    return elapsed


def measure():
    engines = ["rattleform", "blender"]
    for engine in engines:
        (OUT / engine).mkdir(parents=True, exist_ok=True)
    results = {
        "blender": version(args.blender, "--version"),
        "cpu": version("sysctl", "-n", "machdep.cpu.brand_string")
        if sys.platform == "darwin"
        else platform.machine(),
        "memory_bytes": int(version("sysctl", "-n", "hw.memsize"))
        if sys.platform == "darwin"
        else None,
        "os": platform.system() + " " + (platform.mac_ver()[0] or platform.release()),
        "python": platform.python_version(),
        "engine_source_digest": hashlib.sha256(
            b"".join(f.read_bytes() for f in sorted((ROOT / "src").glob("*.rt")))
        ).hexdigest(),
        "engine_sha256": hashlib.sha256((ROOT / "build/rattleform").read_bytes()).hexdigest(),
        "scene_sha256": hashlib.sha256(INPUT.read_bytes()).hexdigest(),
        "samples_per_row": args.repeats,
        "circle_segments": 64,
        "size": [720, 480],
        "samples_per_pixel": 4,
        "cpu_workers": 6,
        "seconds": {},
        "medians_seconds": {},
        "outputs": {},
    }
    for mode in ("mesh", "render"):
        samples = {e: [] for e in engines}
        for i in range(args.repeats + 1):
            for engine in engines if i % 2 == 0 else engines[::-1]:
                t, log = run(cold_command(engine, mode))
                r = blender_reports(log)[0] if engine == "blender" else json.loads(log)
                samples[engine].append(t)
                if mode == "mesh":
                    info = r if engine == "blender" else r["mesh"]
                    results["outputs"][engine] = {
                        "vertices": info["vertices"],
                        "triangles": info["triangles"],
                        "glb_bytes": (OUT / engine / "plate.glb").stat().st_size,
                    }
            print(mode, i, "new process", *(round(samples[e][-1], 4) for e in engines), flush=True)
        hot = {e: warm(e, mode) for e in engines}
        for label, batch in [("new_process", samples), ("warm_host", hot)]:
            key = mode + "_" + label
            results["seconds"][key] = {
                e: {"warmup_excluded": ts[0], "measured": ts[1:]} for e, ts in batch.items()
            }
            results["medians_seconds"][key] = {
                e: statistics.median(ts[1:]) for e, ts in batch.items()
            }
        (OUT / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results["medians_seconds"], indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender", default="blender")
    p.add_argument("--repeats", type=int, default=7)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("--repeats must be positive")
    measure()
