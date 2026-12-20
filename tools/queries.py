"""Encode bounded geometric queries and decode Rattle's measurements."""

from math import dist, isfinite
from struct import Struct, pack, unpack_from, iter_unpack

from tools.scene import number, vec

CHECK = Struct("<3I7d")
STATES = ("clear", "blocked", "uncertain")
ROUTES = (
    "direct",
    "detour",
    "start_blocked",
    "end_blocked",
    "uncertain_endpoint",
    "search_exhausted",
)


def probes(scene, points, engine):
    if not isinstance(points, list) or not 1 <= len(points) <= 4096:
        raise ValueError("provide 1..4096 probes")
    xyz = [vec(v, f"probes[{i}]") for i, v in enumerate(points)]
    body = b"".join(pack("<3d", *p) for p in xyz)
    data = engine(scene.packet(2) + pack("<I", len(xyz)) + body)
    if len(data) != 12 * len(xyz):
        raise ValueError("incomplete probe response")
    results = []
    for p, (d, k) in zip(xyz, iter_unpack("<dI", data)):
        if k >= len(scene.names) or not isfinite(d):
            raise ValueError("invalid probe response")
        results.append(
            dict(
                at=p, field=d, inside=d < 0, shape=scene.names[k], material=scene.part_materials[k]
            )
        )
    return results


def segment(values, name):
    if not isinstance(values, list) or len(values) != 7:
        raise ValueError(f"{name} needs [x0,y0,z0,x1,y1,z1,radius]")
    return [
        *vec(values[:3], name + ".start"),
        *vec(values[3:6], name + ".end"),
        number(values[6], name + ".radius", 0, 1000),
    ]


def decode_check(scene, spec, raw, offset=0):
    code, samples, idx, t, field, gap, x, y, z, inside = CHECK.unpack_from(raw, offset)
    if (
        code >= len(STATES)
        or idx >= len(scene.names)
        or not 0 <= t <= 1
        or not all(map(isfinite, [field, gap, x, y, z, inside]))
    ):
        raise ValueError("invalid sweep result")
    a, b, r = spec[:3], spec[3:6], spec[6]
    p = [u + (v - u) * t for u, v in zip(a, b)]
    result = dict(
        status=STATES[code],
        start=a,
        end=b,
        radius=r,
        samples=samples,
        fraction=t,
        center=p,
        field=field,
        shape=scene.names[idx],
        material=scene.part_materials[idx],
    )
    if code == 0:
        if gap <= 0:
            raise ValueError("missing positive clearance bound")
        result["margin_lower_bound"] = gap
    if code == 1:
        if inside >= 0 or dist(p, [x, y, z]) > r + 1e-10:
            raise ValueError("invalid collision witness")
        result["witness"] = dict(at=[x, y, z], field=inside)
    return result


def sweeps(scene, requests, engine):
    if not isinstance(requests, list) or not 1 <= len(requests) <= 256:
        raise ValueError("provide 1..256 sweeps")
    specs = [segment(v, f"sweeps[{i}]") for i, v in enumerate(requests)]
    body = b"".join(pack("<7d", *spec) for spec in specs)
    data = engine(scene.packet(3) + pack("<I", len(specs)) + body)
    if len(data) != len(specs) * CHECK.size:
        raise ValueError("incomplete sweep response")
    return [decode_check(scene, spec, data, i * CHECK.size) for i, spec in enumerate(specs)]


def route(scene, request, engine):
    spec = segment(request, "route")
    data = engine(scene.packet(4) + pack("<7d", *spec))
    if len(data) < CHECK.size + 12:
        raise ValueError("incomplete route response")
    check = decode_check(scene, spec, data)
    code, attempts, n = unpack_from("<3I", data, CHECK.size)
    pos = CHECK.size + 12
    if (
        code >= len(ROUTES)
        or len(data) != pos + n * 24 + max(0, n - 1) * 8
        or (code < 2 and n < 2)
        or (code >= 2 and n)
    ):
        raise ValueError("invalid route result")
    points, margins = [], []
    for i in range(n):
        points.append(vec(list(unpack_from("<3d", data, pos)), "waypoint"))
        pos += 24
        if i:
            (gap,) = unpack_from("<d", data, pos)
            if not (isfinite(gap) and gap > 0):
                raise ValueError("unverified route segment")
            margins.append(gap)
            pos += 8
    result = dict(status=ROUTES[code], direct=check, attempts=attempts, waypoints=points)
    if points:
        if points[0] != spec[:3] or points[-1] != spec[3:6]:
            raise ValueError("route did not reach both endpoints")
        result["length"] = sum(dist(a, b) for a, b in zip(points, points[1:]))
        result["margin_lower_bound"] = min(margins)
    return result
