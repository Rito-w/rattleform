"""Run one validated job. Rendering and queries always read the same scene."""

import os
from pathlib import Path
from struct import pack, unpack
import subprocess

from tools import queries
from tools.formats import Geometry, document, png
from tools.scene import Scene, number, obj

CORE = Path(__file__).resolve().parents[1] / "build" / "rattleform"
DEFAULTS = dict(
    size=[720, 480],
    aa=1,
    jobs=min(6, os.cpu_count() or 1),
    mesher="auto",
    grid=88,
    segments=64,
    fit=False,
)
FIELDS = {*DEFAULTS, "probes", "sweeps", "route", "png", "glb", "actor", "seconds"}


def engine(packet):
    if not CORE.is_file():
        raise ValueError("build/rattleform missing. Run python3 tools/build.py CHECKOUT first")
    result = subprocess.run([str(CORE)], input=packet, capture_output=True, timeout=300)
    if result.returncode:
        raise ValueError(f"Rattle engine exited with status {result.returncode}")
    return result.stdout


class Session:
    """Keep one native worker for sequential jobs over private pipes."""

    worker = None

    def close(self):
        proc, self.worker = self.worker, None
        if proc is not None:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            proc.stdout.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def __call__(self, packet):
        import select
        import time

        if self.worker is None:
            if not CORE.is_file():
                raise ValueError(
                    "build/rattleform missing. Run python3 tools/build.py CHECKOUT first"
                )
            self.worker = subprocess.Popen(
                [str(CORE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
            self.worker.stdin.write(b"RFS2")
        proc = self.worker
        deadline = time.monotonic() + 300

        def read_exact(n):
            data = bytearray()
            while len(data) < n:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([proc.stdout], [], [], remaining)[0]:
                    raise subprocess.TimeoutExpired(str(CORE), 300)
                block = os.read(proc.stdout.fileno(), min(n - len(data), 262144))
                if not block:
                    raise ValueError("native batch worker stopped before completing its reply")
                data.extend(block)
            return data

        try:
            proc.stdin.write(pack("<I", len(packet)) + packet)
            proc.stdin.flush()
            (length,) = unpack("<I", read_exact(4))
            return read_exact(length)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.close()
            raise


def render(scene, w, h, aa, jobs, view, worker):
    from concurrent.futures import ThreadPoolExecutor

    common = scene.packet(0) + view
    parts = min(h, jobs * 4) if jobs > 1 else 1
    dispatch = worker if parts == 1 else engine

    def strip(i):
        start, end = h * i // parts, h * (i + 1) // parts
        pixels = dispatch(common + pack("<5I", w, h, aa, start, end))
        if len(pixels) != 3 * w * (end - start):
            raise ValueError(f"missing RGB data for rows {start} through {end - 1}")
        return pixels

    if parts == 1:
        return strip(0)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        return b"".join(pool.map(strip, range(parts)))


def save(path, content):
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(content)
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in {low}..{high}")


def execute(scene, job, source=None, worker=engine):
    options = {**DEFAULTS, **obj(job, "job", FIELDS)}
    dims = options["size"]
    if not isinstance(dims, list) or len(dims) != 2:
        raise ValueError("size must be [width,height]")
    w, h = dims
    integer(w, 1, 4096, "width")
    integer(h, 1, 4096, "height")
    for name, low, high in (
        ("aa", 1, 4),
        ("grid", 16, 192),
        ("segments", 16, 256),
        ("jobs", 1, 16),
    ):
        integer(options[name], low, high, name)
    if options["segments"] % 4:
        raise ValueError("segments must be a multiple of 4")
    if options["mesher"] not in ("auto", "field", "tetra"):
        raise ValueError("mesher must be auto, field or tetra")
    if type(options["fit"]) is not bool:
        raise ValueError("fit must be boolean")
    if "seconds" in job and "actor" not in job:
        raise ValueError("seconds requires an actor")
    if "actor" in job:
        if "glb" not in job or "route" not in job:
            raise ValueError("an actor requires a route and a GLB output")
        seconds = number(job.get("seconds", 4), "seconds", 0.01, 3600)
        actor = job["actor"] if isinstance(job["actor"], Scene) else Scene(job["actor"])
    paths = [Path(job[k]).resolve() for k in ("png", "glb") if k in job]
    if (
        len(set(paths)) != len(paths)
        or CORE.resolve() in paths
        or (source and source.resolve() in paths)
    ):
        raise ValueError("use separate input, binary and output paths")
    report = dict(
        ok=True, shapes=len(scene.names), materials=len(scene.colors), bounds=[scene.lo, scene.hi]
    )
    view = scene.view
    if options["fit"]:
        report["camera"], view = scene.frame(w, h)
    for key, action in (
        ("probes", queries.probes),
        ("sweeps", queries.sweeps),
        ("route", queries.route),
    ):
        if key in job:
            report[key] = action(scene, job[key], worker)
    pending = []
    if "glb" in job:
        packet, step = scene.grid(options["grid"], options["mesher"], options["segments"])
        mesh = Geometry(worker(packet))
        info = mesh.info()
        if "actor" in job:
            from tools.motion import prepare

            actor_packet, _ = actor.grid(
                min(88, options["grid"]), options["mesher"], options["segments"]
            )
            moving = Geometry(worker(actor_packet))
            times, points, animation = prepare(scene, moving, report["route"], seconds, worker)
            binary = document([mesh, moving], (times, points))
            report["animation"] = dict(**animation, actor=moving.info())
            info["world"] = mesh.info()
            info["vertices"] += moving.nv
            info["triangles"] += moving.nt
        else:
            binary = document([mesh])
        info["bytes"] = len(binary)
        pending.append((Path(job["glb"]), binary))
        if info["mesher"] == "profile":
            info["segments"] = options["segments"]
        else:
            info["cell"] = step
        report["mesh"] = dict(path=str(job["glb"]), **info)
    if "png" in job:
        image = png(render(scene, w, h, options["aa"], options["jobs"], view, worker), w, h)
        pending.append((Path(job["png"]), image))
        report["image"] = dict(path=str(job["png"]), size=[w, h], samples=options["aa"] ** 2)
    for path, data in pending:
        save(path, data)
    return report
