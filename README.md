# Rattleform

**A small 3D engine for AI agents, written in Rattle.** Describe a solid in JSON, inspect it with point queries, render a studio preview and export a colored GLB. Everything runs locally on the CPU. No Blender process, GPU, model API or Python packages required.

给 AI 用的 3D 建模与渲染引擎。输入一份 JSON，就能打孔、组合造型、查询空间里的点、渲染 PNG 和导出 GLB。第一版专注于程序化建模，可把模型导入 Blender 继续编辑。

| [Sprout · 45 shapes](examples/sprout.json) | [Submarine · 44 shapes](examples/submarine.json) |
|---|---|
| ![Sprout waving](docs/sprout.png) | ![Orange research submarine](docs/submarine.png) |

Both images were rendered directly by the Rattle engine. Inspired by [Bob](https://github.com/Bndrwe/bob), this independent implementation uses implicit surfaces, sphere tracing and marching tetrahedra.

## Performance vs Blender

Five-hole plate on Apple M4, CPU only, median of seven measured jobs. Each row includes building the part and writing the indicated file.

| Job | Rattleform | Blender 4.4.3 |
|---|---:|---:|
| GLB, fresh process | **215 ms** | 1,128 ms |
| GLB, warm host | 104 ms | **16 ms** |
| PNG, fresh process | **508 ms** | 773 ms |
| PNG, warm host | 414 ms | **302 ms** |

For this one GLB job, launching Blender each time took 5.26× as long. With a warm host, Rattleform took 6.64× as long and produced a 45.6× larger file. Ratios use unrounded times. PNGs use different lighting algorithms at 720 × 480. [Images, settings, raw timings and scripts](benchmark/README.md)

同一块五孔板，含启动时 Rattleform 更快，常驻批处理时 Blender 更快。两边都通过了网格检查，Blender 导出的模型更小。

## Try it

You need Python 3.9+ and a built Rattle compiler with its matching library sources. Use the top-level checkout containing the `rattle/` folder.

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
- Use `--grid 124` to reproduce the example mesh resolution. `--grid` ranges from 16 to 192. Thin details can disappear at coarse resolutions. The GLB contains a single indexed Y-up mesh with vertex colors and one material. Keep the JSON to edit the individual shapes. Floor, camera and studio materials belong to the preview.
- Run `python3 tools/demo.py` to render a silent eight-second clip with camera and joint motion. This optional example uses FFmpeg.

## What runs where

[Field evaluation](src/field.rt), [rendering](src/render.rt), [triangulation](src/mesh.rt) and [binary I/O](src/main.rt) are native Rattle. Python handles JSON validation, transforms, scheduling and PNG/GLB packaging. This prototype covers procedural solids. It has no interactive editor, sculpt mode, rigging system or .blend reader.

The engine builds with `--unproved`. A [separate machine-checked proof](proof/README.md) shows the edge-cache index falls in 0…6 for all ordered corner IDs satisfying the precondition. The proof does not cover mesh correctness or the full executable.

```sh
python3 -m unittest discover -s tests -v
# Optional Blender readback after exporting a GLB
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/blender_readback.py -- out/sprout.glb
```
