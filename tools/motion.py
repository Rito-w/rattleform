"""Build translation tracks and recheck their serialized coordinates."""

from math import acos, ceil, dist, hypot, pi
from struct import iter_unpack, pack, unpack

from tools.queries import sweeps


def f32(value):
    return unpack("<f", pack("<f", value))[0]


def track(points, seconds):
    """Cosine ease, with every original waypoint retained as a linear key."""
    lengths = [dist(a, b) for a, b in zip(points, points[1:])]
    total = sum(lengths)
    times = [0.0]
    positions = [[f32(x) for x in points[0]]]
    if total == 0:
        return [0.0, f32(seconds)], positions * 2
    done = 0.0
    for a, b, length in zip(points, points[1:], lengths):
        if not length:
            continue
        n = ceil(64 * length / total)
        for j in range(1, n + 1):
            fraction = min(1.0, (done + length * j / n) / total)
            t = f32(seconds * acos(1.0 - 2.0 * fraction) / pi)
            p = [f32(x + (y - x) * j / n) for x, y in zip(a, b)]
            if t <= times[-1]:
                if p == positions[-1]:
                    continue
                raise ValueError("two motion keys coincide at float32 precision")
            positions.append(p)
            times.append(t)
        done += length
    times[-1] = f32(seconds)
    return times, positions


def prepare(scene, actor, route, seconds, worker):
    """A ball is convex, so a vertex bound contains every actor triangle."""
    radius = route["direct"]["radius"]
    if not route["waypoints"]:
        raise ValueError("cannot animate an unresolved route (" + route["status"] + ")")
    vertices = memoryview(actor.blob)[: actor.nv * 32]
    extent = max(hypot(*v) for v in iter_unpack("<3f20x", vertices))
    if extent > radius:
        raise ValueError(
            f"actor mesh needs a route radius of at least {extent:.9g} around its local origin"
        )
    times, points = track(route["waypoints"], seconds)
    specs = [[*a, *b, radius] for a, b in zip(points, points[1:])]
    # glTF uses single precision. Validate those actual endpoints again after
    # rounding and easing, including cuts too small to resolve in the mesh.
    gap = float("inf")
    for i in range(0, len(specs), 256):
        for check in sweeps(scene, specs[i : i + 256], worker):
            if check["status"] != "clear":
                raise ValueError(
                    "float32 animation track lacks clearance. Increase the route radius"
                )
            gap = min(gap, check["margin_lower_bound"])
    return (
        times,
        points,
        dict(
            seconds=times[-1],
            keys=len(points),
            actor_radius=extent,
            radius=radius,
            margin_lower_bound=gap,
        ),
    )
