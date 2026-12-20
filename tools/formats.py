"""Minimal deterministic PNG and binary glTF 2.0 writers."""
from struct import pack, unpack_from, iter_unpack
import zlib
import json
import math


def png(data, w, h):
    def chunk(tag, body):
        return pack(">I", len(body)) + tag + body + pack(">I", zlib.crc32(tag+body))
    if len(data) != w*h*3:
        raise ValueError("incomplete RGB frame")
    raw = b"".join(b"\0"+data[i:i+w*3] for i in range(0,len(data),w*3))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",pack(">IIBBBBB",w,h,8,2,0,0,0))
            + chunk(b"sRGB",b"\0") + chunk(b"IDAT",zlib.compress(raw,6)) + chunk(b"IEND",b""))


def linear(v):
    return v/12.92 if v <= 0.04045 else ((v+.055)/1.055)**2.4


def glb(raw, palette):
    if len(raw) < 8:
        raise ValueError("missing mesh header")
    nv, nt = unpack_from("<II",raw)
    cutoff = 8 + 28*nv
    if len(raw) != cutoff + 12*nt:
        raise ValueError("incomplete mesh data")
    if not nv or not nt:
        raise ValueError("empty mesh. Check cuts or increase --grid")
    blob = bytearray()
    lo, hi = [math.inf]*3, [-math.inf]*3
    colors = [pack("<4H",*(round(linear(c)*65535) for c in rgb),65535) for rgb in palette]
    for x,y,z,a,b,c,m in iter_unpack("<6fI",memoryview(raw)[8:cutoff]):
        if m >= len(colors) or not all(map(math.isfinite,(x,y,z,a,b,c))):
            raise ValueError("invalid vertex data")
        # Z-up -> Y-up is a rotation by -90 degrees about X. Preserve winding.
        blob.extend(pack("<6f", x,z,-y,a,c,-b))
        blob.extend(colors[m])
        for k,v in enumerate((x,z,-y)):
            lo[k],hi[k] = min(lo[k],v),max(hi[k],v)
    indices = memoryview(raw)[cutoff:]
    if any(x >= nv for (x,) in iter_unpack("<I",indices)):
        raise ValueError("invalid index in engine output")
    blob.extend(indices)
    doc = {
        "asset":{"version":"2.0","generator":"Rattleform 0.1"},
        "scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"name":"Rattleform","mesh":0}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1,"COLOR_0":2},
                                  "indices":3,"material":0}]}],
        "materials":[{"name":"Vertex paint","pbrMetallicRoughness":{
            "metallicFactor":0.0,"roughnessFactor":.42}}],
        "accessors":[
            {"bufferView":0,"componentType":5126,"count":nv,"type":"VEC3","min":lo,"max":hi},
            {"bufferView":0,"byteOffset":12,"componentType":5126,"count":nv,"type":"VEC3"},
            {"bufferView":0,"byteOffset":24,"componentType":5123,"normalized":True,
             "count":nv,"type":"VEC4"},
            {"bufferView":1,"componentType":5125,"count":3*nt,"type":"SCALAR"}],
        "bufferViews":[
            {"buffer":0,"byteLength":32*nv,"byteStride":32,"target":34962},
            {"buffer":0,"byteOffset":32*nv,"byteLength":12*nt,"target":34963}],
        "buffers":[{"byteLength":len(blob)}],
    }
    meta = json.dumps(doc,separators=(",",":"),allow_nan=False).encode()
    meta += b" "*(-len(meta)%4)
    return (pack("<4sIII4s",b"glTF",2,28+len(meta)+len(blob),len(meta),b"JSON") +
            meta + pack("<I4s",len(blob),b"BIN\0") + blob), nv, nt
