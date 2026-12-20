# Rattleform

**A local 3D engine for AI agents, written in Rattle.** Model a solid, ask whether a moving object fits, find a detour and export a playable GLB. The CPU renderer needs Python 3.9+ and the native engine. No Blender process, GPU, model API or Python packages are required.

给 AI 用的三维引擎。用 JSON 建模，检查孔位和整段运动路径，遇到障碍时搜索绕行路线，导出带关键帧的 GLB 动画。支持批量请求和横竖屏自动取景。[中文操作指南](docs/zh-CN.md) · [下载](https://github.com/Rito-w/rattleform/releases)

[![Bee climbs to clear the gate and hovers above the other pad](docs/flight.webp)](https://github.com/Rito-w/rattleform/releases/download/v0.2.0/flight.mp4)

[Watch the four-second flight](https://github.com/Rito-w/rattleform/releases/download/v0.2.0/flight.mp4) · [Download the animated GLB](https://github.com/Rito-w/rattleform/releases/download/v0.2.0/flight.glb) · [Benchmarks](benchmark/README.md)

## Let an agent plan a flight

A straight path from one pad to the other hits the gate. The agent supplies two positions and a radius. Rattleform finds a way through the opening, checks each segment and exports two meshes with an animated translation track.

```sh
./rf examples/gate.json --route -2.5 0 1.1 2.5 0 1.1 .52 \
  --actor examples/bee.json --seconds 4 --grid 160 --glb out/flight.glb
./rf examples/plate.json --batch --out-dir out/jobs < examples/jobs.jsonl
```

The 0.52-radius check rejected the direct flight. The selected path climbed from Z = 1.10 to Z = 2.04. Blender imported the resulting GLB and [checked 97 poses](tests/blender_motion.py) from frame 0 through 96 without finding a mesh intersection. The animated preview above uses the GLB translation keys and a separate three-shot camera sequence.

The [agent guide](docs/agents.md) explains collision witnesses, uncertain results, automatic framing, meshing and batch I/O. [Version 0.1 benchmarks](https://github.com/Rito-w/rattleform/tree/v0.1.0/benchmark) remain available for comparison.

## Performance

Fresh process GLB exports on an Apple M4, medians of seven measured runs. The 0.2 profile mesher and Bob both used 64-sided bores.

| Part | Rattleform 0.1 | Rattleform 0.2 | Bob 0.1.10 |
|---|---:|---:|---:|
| 5 bores | 150.7 ms | 51.2 ms | **28.3 ms** |
| 40 bores | 286.6 ms | **54.7 ms** | 305.7 ms |
| 96 bores | 441.1 ms | **56.7 ms** | 1,055.6 ms |

For 96 bores, maximum sampled radius error fell from 7.90% to 0.121%. Bob's 64-segment result had similar bore accuracy and lower total volume error. In a separate two-color, five-hole test, the warm host took 5.23 ms to export GLB with Rattleform and 14.22 ms with Blender 4.4.3. Blender's file was slightly smaller. [Full results, preview images and scripts](benchmark/README.md)

| [Sprout · 45 shapes](examples/sprout.json) | [Submarine · 44 shapes](examples/submarine.json) |
|---|---|
| ![Sprout waving](docs/sprout.png) | ![Orange research submarine](docs/submarine.png) |

Both images were rendered by Rattleform. Inspired by [Bob](https://github.com/Bndrwe/bob), this independent engine combines constructive solid geometry, implicit surfaces and sphere tracing.

## Try it

The [Apple Silicon release](https://github.com/Rito-w/rattleform/releases) includes a built engine. Extract it, enter the directory and run `./rf` with a scene below.

To build from source, you need Python 3.9+ and a built Rattle compiler with its matching library sources. Use the top-level checkout containing the `rattle/` folder.

- **Apple Silicon** · Tested with the experimental [v0.1.3 community port](https://github.com/xymoxy/rattle/releases/tag/v0.1.3-arm64-macos). Follow the release quickstart with the matching `v0.1.3-arm64-macos` source tag. The compiler and dylib live in `build/` at that checkout's root.
- **x86-64 Linux** · See [upstream build instructions](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) or the [CI workflow](.github/workflows/engine.yml) for a pinned community compiler. The upstream compiler lives at `rattle/build/rattle`.

```sh
python3 tools/build.py /path/to/rattle-checkout
./rf examples/sprout.json --png out/sprout.png --glb out/sprout.glb
./rf examples/submarine.json --size 1200 800 --aa 2 --png out/sub.png
```

## Can the agent tell whether it cut a hole?

<img src="docs/plate.png" width="440" alt="A blue plate with five drilled holes">

```sh
./rf examples/plate.json --probe 0 0 0.24 --probe 1 0 0.24
```

The center of the bore reports `inside: false` and field +0.55. One unit to the right, the plate reports `inside: true` and field −0.24. A caller can test these facts after every edit. Points sample the continuous field. They do not certify the whole mesh.

Check the whole bore with a moving ball too.

```sh
./rf examples/plate.json --sweep 1.5 .75 -.4 1.5 .75 .9 .16 --sweep 1.5 .75 -.4 1.5 .75 .9 .19
```

The 0.16 ball clears the 0.18 bore. The 0.19 ball hits the wall. The report identifies the part and a witness point inside it.

```sh
echo '{"materials":{"red":{"color":"#e14330"}},"shapes":[{"name":"ball","type":"sphere","radius":1,"material":"red"}]}' | ./rf - --png out/ball.png
```

### Scene reference

Use right-handed Z-up coordinates. Each shape needs a unique `name`, a `type` and a `material` from the palette. Each material has `color` in #RRGGBB, optional `metal` and `rough` from 0 to 1. See [plate.json](examples/plate.json) for a complete example.

| Type | Dimensions |
|---|---|
| sphere | radius |
| box | size [width, depth, height], optional inward round |
| cylinder | radius, height, optional inward round |
| torus | radius to the tube center, tube radius |
| capsule | radius, height between cap centers |
| ellipsoid | size [full X, full Y, full Z] |

- Set `at` to the center and `rotate` to degrees around X, then Y, then Z. Both default to [0,0,0]. Axial primitives point along local Z.
- Start with `add`. Each new shape applies `op` to the entire solid so far. Choose `add`, `cut` or `intersect`. Optional `blend` smooths a join. The winning field supplies the material.
- Set `camera.eye`, `camera.target` and vertical `camera.fov` in degrees. Keep the eye outside. Optional `light` points toward the key, `floor` sets ground Z, and `background` is a hex color.
- Validate with `./rf scene.json`. Read one JSON report on stdout, or a JSON error on stderr with exit status 2. Use `-` for stdin. Limit 256 shapes, 256 materials and 1 MiB of JSON.
- For boxes and cylinders with parallel through bores, `--segments 64` controls the circular profiles. For general geometry use `--grid 124` to reproduce the example resolution. Thin details can disappear on coarse grids. [Mesher options](docs/agents.md#which-mesh-did-i-get)
- Keep the JSON to edit individual shapes. GLB stores indexed Y-up geometry with vertex colors. Floor, camera, metallic and roughness settings belong to the preview.
- Run `python3 tools/flight.py` to render a silent four-second clip of the checked route. This optional example uses FFmpeg.
- Run `python3 tools/demo.py` to render a silent eight-second clip with camera and joint motion. This optional example uses FFmpeg.

## What runs where

[Field evaluation](src/field.rt), [spatial filtering](src/spatial.rt), [rendering](src/render.rt), [profile generation](src/profile.rt), [surface nets](src/nets.rt), [clearance checks](src/query.rt), [routing](src/route.rt) and [binary I/O](src/main.rt) are native Rattle. Python validates inputs, schedules jobs, builds animation tracks and packages PNG and GLB files.

The current engine covers procedural solids and rigid translation. It has no interactive editor, sculpt mode, general physics simulation, skeletal rigging or .blend reader. Smooth joins and distance bounds can produce conservative answers. Test the exported mesh when tolerances matter.

The engine builds with `--unproved`. [Two separate machine-checked proofs](proof/README.md) cover a tetrahedral edge-cache slot and the 16-bit index conversion under their preconditions. They do not establish full engine or mesh correctness.

```sh
python3 -m unittest discover -s tests -v
# Optional Blender readback after exporting a GLB
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/blender_readback.py -- out/sprout.glb
```
