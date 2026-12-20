"""Translate the 44 primitive additive submarine fixture into a Bob scene for preview comparison."""

from pathlib import Path
import json
import math

doc = json.loads(Path("submarine.json").read_text())


def linear(x):
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def tuple_text(xs):
    return "(" + ",".join(f"{x:.8f}" for x in xs) + ")"


def rgb(hex_color):
    return tuple_text([linear(x / 255) for x in bytes.fromhex(hex_color[1:])])


def profile(radius, half, outer, steps):
    c = []
    for j in range(steps + 1):
        a = math.pi / 2 * j / steps
        c.append([radius - outer + outer * math.sin(a), -half + outer - outer * math.cos(a)])
    return "[" + ",".join(tuple_text(pair) for pair in c + [[x, -z] for x, z in reversed(c)]) + "]"


script = []
for i, s in enumerate(doc["shapes"]):
    assert s.get("op", "add") == "add" and not s.get("blend")
    k = s["type"]
    r = s.get("radius")
    fillet = s.get("round", 0)
    segs = 48 if (r or max(s.get("size", [0])) / 2) > 0.35 else 32
    if k == "capsule":
        expr = f"revolve({profile(r, s['height'] / 2 + r, r, 10)},segs={segs})"
    elif k == "cylinder":
        expr = (
            f"revolve({profile(r, s['height'] / 2, fillet, 5)},segs={segs})"
            if fillet
            else f"cyl({r},{s['height']},segs={segs})"
        )
    elif k == "box":
        expr = "box" + tuple_text(s["size"])
        if fillet:
            expr += f" | bevel(all,{fillet},segs=6)"
    elif k == "sphere":
        expr = f"sphere({r},segs={segs},rings={segs // 2})"
    elif k == "ellipsoid":
        expr = f"sphere(0.5,segs={segs},rings={segs // 2}) | scale" + tuple_text(s["size"])
    elif k == "torus":
        expr = f"torus({r},{s['tube']},segs={segs},rings=16)"
    else:
        raise ValueError(s)
    if "rotate" in s:
        expr += " | rot" + tuple_text(s["rotate"])
    expr += " | move" + tuple_text(s["at"])
    m = doc["materials"][s["material"]]
    expr += f' | smooth() | mat("p{i}",color={rgb(m["color"])},metallic={m["metal"]},roughness={m["rough"]})'
    script.append(s["name"].replace("-", "_") + " = " + expr)
cam = doc["camera"]
light = [x + y for x, y in zip(cam["target"], doc["light"])]
script.extend(
    [
        "world(color=(0.86,0.93,1.0),strength=0.62)",
        f"ground(color={rgb(doc['background'])},roughness=0.6)",
        f'light("area",at={tuple_text(light)},look={tuple_text(cam["target"])},power=575,size=5.0)',
        f"camera({tuple_text(cam['eye'])},{tuple_text(cam['target'])},fov={cam['fov']})",
        "render(size=(720,480),spp=4,bounces=2,denoise=true,threads=6,seed=42)",
    ]
)
Path("submarine.pipe").write_text("\n".join(script) + "\n")
