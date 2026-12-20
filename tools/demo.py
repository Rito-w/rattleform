"""Render a silent two-shot reel. Use from the repo root with ffmpeg on PATH."""
import json
import math
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor

FRAMES = 96
OUT = Path("out/reel")


def frame(i):
    robot = i < FRAMES
    t = (i % FRAMES) / (FRAMES-1)
    source = Path("examples") / ("sprout.json" if robot else "submarine.json")
    data = json.loads(source.read_text())
    cam = data["camera"]
    x,y,z = cam["eye"]
    tx,ty,tz = cam["target"]
    a = math.atan2(y-ty,x-tx)
    distance = math.hypot(x-tx,y-ty)
    sweep = (1-math.cos(t*math.pi))/2
    a += math.radians((-32 + 55*sweep) if robot else (-61+94*sweep))
    if robot:
        # Swing the entire arm assembly around the elbow in world space.
        angle = math.radians(23*math.sin(t*math.pi*6)*math.sin(t*math.pi))
        s,c = math.sin(angle),math.cos(angle)
        for shape in data["shapes"]:
            name = shape["name"]
            if name.startswith("finger-") or name in ("palm","thumb","cuff","forearm"):
                u,v,w = shape["at"]
                dx,dz = u-1.668,w-1.524
                shape["at"] = [1.668+c*dx+s*dz,v,1.524-s*dx+c*dz]
                shape["rotate"][1] += math.degrees(angle)
            if name.startswith("eye-"):
                blink = max(0,1-abs(t-.32)/.05)
                shape["height"] *= 1-.98*blink
                shape["radius"] *= 1-.5*blink
    else:
        z += .95*math.cos(t*math.pi)
        cam["fov"] = 31
    cam["eye"] = [tx+distance*math.cos(a),ty+distance*math.sin(a),z]
    image = OUT / f"{i:03d}.png"
    subprocess.run(["./rf","-","--jobs","1","--size","960","640","--png",str(image)],
                   input=json.dumps(data).encode(),check=True,stdout=subprocess.DEVNULL)
    return i


if __name__ == "__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i in pool.map(frame,range(FRAMES*2)):
            if i % 12 == 0:
                print(i,flush=True)
    subprocess.run(["ffmpeg","-v","error","-y","-framerate","24","-i",str(OUT/"%03d.png"),
                    "-frames:v",str(2*FRAMES),"-an","-c:v","libx264","-pix_fmt","yuv420p",
                    "-crf","16","-movflags","+faststart","out/rattleform.mp4"],check=True)
