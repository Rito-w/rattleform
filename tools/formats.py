"""Minimal deterministic PNG and binary glTF 2.0 writers."""

from struct import pack, unpack_from
import zlib
import json
import math


def png(data, w, h):
    def chunk(tag, body):
        return pack(">I", len(body)) + tag + body + pack(">I", zlib.crc32(tag + body))

    if len(data) != w * h * 3:
        raise ValueError("incomplete RGB frame")
    raw = b"".join(b"\0" + data[i : i + w * 3] for i in range(0, len(data), w * 3))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"sRGB", b"\0")
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


class Geometry:
    """A validated native payload, ready for glTF buffer views."""

    def __init__(self, raw):
        if len(raw) < 40:
            raise ValueError("missing mesh header")
        code, nv, nt, width, *bounds = unpack_from("<4I6f", raw)
        if code not in (1, 2, 3) or width != (2 if nv <= 65535 else 4):
            raise ValueError("invalid mesh header")
        if len(raw) != 40 + 32 * nv + 3 * nt * width:
            raise ValueError("incomplete mesh data")
        if not nv or not nt:
            raise ValueError("empty mesh. Check cuts or increase --grid")
        self.lo, self.hi = bounds[:3], bounds[3:]
        if not all(map(math.isfinite, bounds)) or any(a > b for a, b in zip(self.lo, self.hi)):
            raise ValueError("invalid mesh bounds")
        self.blob = memoryview(raw)[40:]
        self.method = ("", "tetra", "profile", "nets")[code]
        self.nv, self.nt, self.width = nv, nt, width

    def info(self):
        return dict(
            vertices=self.nv, triangles=self.nt, mesher=self.method, index_bits=8 * self.width
        )


def document(meshes, track=None):
    """Wrap one static mesh or a world and a translating actor in a GLB."""
    ids = list(range(len(meshes)))
    doc = {
        "asset": {"version": "2.0", "generator": "Rattleform 0.2"},
        "scene": 0,
        "scenes": [{"nodes": ids}],
        "nodes": [],
        "meshes": [],
        "materials": [
            {
                "name": "Vertex paint",
                "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.42},
            }
        ],
        "accessors": [],
        "bufferViews": [],
    }
    chunks = []
    offset = 0
    for index, mesh in enumerate(meshes):
        nv, nt, width = mesh.nv, mesh.nt, mesh.width
        a, b = len(doc["accessors"]), len(doc["bufferViews"])
        doc["nodes"].append({"name": ("Rattleform", "Actor")[index], "mesh": index})
        doc["meshes"].append(
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": a, "NORMAL": a + 1, "COLOR_0": a + 2},
                        "indices": a + 3,
                        "material": 0,
                    }
                ]
            }
        )
        doc["accessors"].extend(
            [
                {
                    "bufferView": b,
                    "componentType": 5126,
                    "count": nv,
                    "type": "VEC3",
                    "min": mesh.lo,
                    "max": mesh.hi,
                },
                {
                    "bufferView": b,
                    "byteOffset": 12,
                    "componentType": 5126,
                    "count": nv,
                    "type": "VEC3",
                },
                {
                    "bufferView": b,
                    "byteOffset": 24,
                    "componentType": 5123,
                    "normalized": True,
                    "count": nv,
                    "type": "VEC4",
                },
                {
                    "bufferView": b + 1,
                    "componentType": 5123 if width == 2 else 5125,
                    "count": 3 * nt,
                    "type": "SCALAR",
                },
            ]
        )
        doc["bufferViews"].extend(
            [
                {
                    "buffer": 0,
                    "byteOffset": offset,
                    "byteLength": 32 * nv,
                    "byteStride": 32,
                    "target": 34962,
                },
                {
                    "buffer": 0,
                    "byteOffset": offset + 32 * nv,
                    "byteLength": 3 * nt * width,
                    "target": 34963,
                },
            ]
        )
        pad = bytes(-len(mesh.blob) % 4)
        chunks.extend([mesh.blob, pad])
        offset += len(mesh.blob) + len(pad)
    if track:
        times, world = track
        positions = [[x, z, -y] for x, y, z in world]
        n = len(times)
        a, b = len(doc["accessors"]), len(doc["bufferViews"])
        doc["nodes"][1]["translation"] = positions[0]
        doc["animations"] = [
            {
                "name": "Checked route",
                "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}],
                "samplers": [{"input": a, "output": a + 1, "interpolation": "LINEAR"}],
            }
        ]
        doc["bufferViews"].extend(
            [
                {"buffer": 0, "byteOffset": offset, "byteLength": 4 * n},
                {"buffer": 0, "byteOffset": offset + 4 * n, "byteLength": 12 * n},
            ]
        )
        doc["accessors"].extend(
            [
                {
                    "bufferView": b,
                    "componentType": 5126,
                    "count": n,
                    "type": "SCALAR",
                    "min": [0],
                    "max": [times[-1]],
                },
                {"bufferView": b + 1, "componentType": 5126, "count": n, "type": "VEC3"},
            ]
        )
        chunks.append(pack(f"<{n}f", *times))
        chunks.append(b"".join(pack("<3f", *p) for p in positions))
        offset += 16 * n
    doc["buffers"] = [{"byteLength": offset}]
    meta = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    meta += b" " * (-len(meta) % 4)
    return b"".join(
        [
            pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + offset, len(meta), b"JSON"),
            meta,
            pack("<I4s", offset, b"BIN\0"),
            *chunks,
        ]
    )


def glb(raw):
    mesh = Geometry(raw)
    data = document([mesh])
    return data, dict(bytes=len(data), **mesh.info())
