"""Validate a JSON scene and encode the engine's bounded binary input."""

from math import cos, sin, radians, dist, hypot, ceil, isfinite, tan
from struct import pack
import re

KINDS = {
    "sphere": ("radius",),
    "box": ("size",),
    "cylinder": ("radius", "height"),
    "torus": ("radius", "tube"),
    "capsule": ("radius", "height"),
    "ellipsoid": ("size",),
}
OPS = ("add", "cut", "intersect")


def obj(data, path, fields):
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be an object")
    extra = data.keys() - set(fields)
    if extra:
        raise ValueError(f"{path}.{sorted(extra)[0]} is unknown")
    return data


def number(v, path, low=-1000, high=1000):
    if type(v) not in (int, float) or not low <= v <= high or not isfinite(v):
        raise ValueError(f"{path} must be a number in [{low}, {high}]")
    return v


def vec(v, path, low=-1000, high=1000):
    if not isinstance(v, list) or len(v) != 3:
        raise ValueError(f"{path} must be [x,y,z]")
    return [number(t, f"{path}[{j}]", low, high) for j, t in enumerate(v)]


def color(v, path):
    if not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        raise ValueError(f"{path} must be #RRGGBB")
    return [x / 255 for x in bytes.fromhex(v[1:])]


def key(name, path):
    if not isinstance(name, str) or not name.strip() or len(name) > 72:
        raise ValueError(f"{path} needs a name of 1 to 72 characters")
    return name


def basis(rotation):
    # Local X, Y and Z axes in world space. Apply X first, then Y, then Z.
    x, y, z = map(radians, rotation)
    a, b, c, d, e, f = cos(x), sin(x), cos(y), sin(y), cos(z), sin(z)
    return [
        e * c,
        f * c,
        -d,
        e * d * b - f * a,
        f * d * b + e * a,
        c * b,
        e * d * a + f * b,
        f * d * a - e * b,
        c * a,
    ]


def geometry(s, path, kind):
    r = number(s["radius"], path + ".radius", 0.0001) if "radius" in s else 0
    h = number(s["height"], path + ".height", 0.0001) / 2 if "height" in s else 0
    if kind in ("box", "ellipsoid"):
        dims = [t / 2 for t in vec(s.get("size"), path + ".size", 0.0001)]
        return dims, dims
    if kind == "torus":
        tube = number(s.get("tube"), path + ".tube", 0.0001, r)
        return [r, tube, 0], [r + tube, r + tube, tube]
    if kind == "sphere":
        return [r] * 3, [r] * 3
    return [r, r, h], [r, r, h + r if kind == "capsule" else h]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def unit(v):
    n = hypot(*v)
    return [x / n for x in v]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


class Scene:
    def __init__(self, data):
        obj(data, "scene", ("camera", "background", "light", "floor", "materials", "shapes"))
        mats = data.get("materials")
        if not isinstance(mats, dict) or not 1 <= len(mats) <= 256:
            raise ValueError("materials must be an object with 1 to 256 named entries")
        shapes = data.get("shapes")
        if not isinstance(shapes, list) or not 1 <= len(shapes) <= 256:
            raise ValueError("shapes must be an array of 1 to 256 items")
        self.colors, self.names, self.mat_names = [], [], list(mats)
        self.part_materials = []
        raw = bytearray()
        for name, m in mats.items():
            path = "materials." + key(name, "material")
            obj(m, path, ("color", "metal", "rough"))
            rgb = color(m.get("color"), path + ".color")
            self.colors.append(rgb)
            raw.extend(
                pack(
                    "<5d",
                    *rgb,
                    number(m.get("metal", 0), path + ".metal", 0, 1),
                    number(m.get("rough", 0.4), path + ".rough", 0, 1),
                )
            )

        self.additions = []
        lo, hi = [1e9] * 3, [-1e9] * 3
        for i, s in enumerate(shapes):
            path = f"shapes[{i}]"
            if (
                not isinstance(s, dict)
                or not isinstance(s.get("type"), str)
                or s["type"] not in KINDS
            ):
                raise ValueError(path + ".type must be one of " + ", ".join(KINDS))
            kind = s["type"]
            allowed = ["type", "at", "rotate", "name", "op", "blend", "material", *KINDS[kind]]
            if kind in ("box", "cylinder"):
                allowed.append("round")
            obj(s, path, allowed)
            for req in KINDS[kind]:
                if req not in s:
                    raise ValueError(f"{path}.{req} is required for {kind}")
            name = key(s.get("name"), path + ".name")
            if name in self.names:
                raise ValueError(f"{path}.name duplicates {name}")
            self.names.append(name)
            m = s.get("material")
            if m not in self.mat_names:
                raise ValueError(path + ".material must reference a named material")
            self.part_materials.append(m)
            op = s.get("op", "add")
            if op not in OPS or (i == 0 and op != "add"):
                raise ValueError(f"{path}.op must be add, cut or intersect. Start with add.")
            center = vec(s.get("at", [0, 0, 0]), path + ".at")
            axes = basis(vec(s.get("rotate", [0, 0, 0]), path + ".rotate", -36000, 36000))
            dims, ext = geometry(s, path, kind)
            rounded = number(s.get("round", 0), path + ".round", 0, min(dims))
            blend = number(s.get("blend", 0), path + ".blend", 0, 100)
            bound = hypot(*ext) if kind == "box" else max(ext)
            if kind == "cylinder":
                bound = hypot(dims[0], dims[2])
            raw.extend(
                pack(
                    "<III18d",
                    list(KINDS).index(kind),
                    OPS.index(op),
                    self.mat_names.index(m),
                    *center,
                    *axes,
                    *dims,
                    rounded,
                    blend,
                    bound,
                )
            )
            if op == "add":
                self.additions.append((kind, center, axes, dims, rounded, blend))
                for k in range(3):
                    span = sum(abs(axes[k + 3 * j]) * ext[j] for j in range(3))
                    lo[k] = min(lo[k], center[k] - span) - blend / 4
                    hi[k] = max(hi[k], center[k] + span) + blend / 4
        # A smooth union can expand the zero set. An elongated ellipsoid's
        # conservative field can expand faster than the blend in world units.
        if any(s[0] == "ellipsoid" for s in self.additions) and any(s[-1] for s in self.additions):
            tight_lo, tight_hi = self.tight_bounds()
            lo = [min(a, b) for a, b in zip(lo, tight_lo)]
            hi = [max(a, b) for a, b in zip(hi, tight_hi)]
        self.lo, self.hi = lo, hi
        self.raw = bytes(raw)
        cam = obj(data.get("camera", {}), "camera", ("eye", "target", "fov"))
        mid = [(a + b) / 2 for a, b in zip(lo, hi)]
        target = vec(cam["target"], "camera.target") if "target" in cam else mid
        span = dist(lo, hi)
        eye = (
            vec(cam["eye"], "camera.eye")
            if "eye" in cam
            else [a + b * span for a, b in zip(target, [0.85, -1.35, 0.7])]
        )
        if dist(target, eye) < 0.0001:
            raise ValueError("camera.eye must be different from camera.target")
        light = vec(data.get("light", [-4, -5, 8]), "light")
        if hypot(*light) < 0.0001:
            raise ValueError("light cannot be zero")
        bg = color(data.get("background", "#dbe3eb"), "background")
        floor = -10000 if data.get("floor") is None else number(data["floor"], "floor")
        fov = number(cam.get("fov", 35), "camera.fov", 5, 120)
        self.eye, self.target, self.fov = eye, target, fov
        self.view = pack("<14d", *eye, *target, *light, *bg, floor, fov)

    def support(self, axis):
        """Upper bound for dot(point, axis) over the modeled solid."""
        norm = hypot(*axis)
        pad = 0.0
        value = -float("inf")
        # Cuts and intersections can only shrink the set. Any later smooth
        # union lowers the field by at most blend/4 at each evaluation.
        for kind, center, axes, (a, b, c), fillet, blend in reversed(self.additions):
            pad += blend / 4
            x, y, z = [abs(dot(axis, axes[i : i + 3])) for i in (0, 3, 6)]
            if kind == "ellipsoid":
                span = hypot(a * x, b * y, c * z) * (1 + pad / min(a, b, c))
            elif kind == "box":
                span = (
                    (a - fillet) * x + (b - fillet) * y + (c - fillet) * z + (fillet + pad) * norm
                )
            elif kind == "cylinder":
                span = (a - fillet) * hypot(x, y) + (c - fillet) * z + (fillet + pad) * norm
            elif kind == "capsule":
                span = c * z + (a + pad) * norm
            elif kind == "torus":
                span = a * hypot(x, y) + (b + pad) * norm
            else:
                span = (a + pad) * norm
            value = max(value, dot(axis, center) + span)
        return value

    def tight_bounds(self):
        axes = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        return ([-self.support([-x for x in v]) for v in axes], [self.support(v) for v in axes])

    def frame(self, w, h):
        """Preserve view direction and FOV, with 5% margins on all four sides."""
        forward = unit([t - e for e, t in zip(self.eye, self.target)])
        pole = [0, 1, 0] if forward[2] ** 2 > 0.99999 else [0, 0, 1]
        right = unit(cross(forward, pole))
        up = unit(cross(right, forward))
        target = [(a + b) / 2 for a, b in zip(*self.tight_bounds())]
        half = 0.9 * tan(radians(self.fov / 2))
        distance = 0.0001
        for normal, slope in ((up, half), (right, half * w / h)):
            for sign in (-1, 1):
                axis = [sign * n / slope - f for n, f in zip(normal, forward)]
                distance = max(distance, self.support(axis) - dot(axis, target))
        eye = [t - distance * f for t, f in zip(target, forward)]
        camera = dict(eye=eye, target=target, fov=self.fov)
        return camera, pack("<6d", *eye, *target) + self.view[48:]

    def packet(self, mode):
        return pack("<4sIII", b"RF02", mode, len(self.names), len(self.colors)) + self.raw

    def grid(self, res, method="auto", segments=64):
        # Two empty cells around the object on each side.
        step = max(b - a for a, b in zip(self.lo, self.hi)) / res
        start = [a - 2 * step for a in self.lo]
        n = [ceil((b - a) / step) + 4 for a, b in zip(self.lo, self.hi)]
        code = ("auto", "field", "tetra").index(method)
        return self.packet(1) + pack("<4d5I", *start, step, *n, code, segments), step
