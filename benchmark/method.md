# Reproduction and measurement boundaries

Build the current engine once. For the historical comparison, also build [v0.1.0](https://github.com/Rito-w/rattleform/tree/v0.1.0) and [Bob 0.1.10](https://github.com/Bndrwe/bob/tree/33a5c5ef2a81eccae001b11f43aeecffea0dd092) in separate directories. The recorded runs use ARM64 executables from the same [community compiler](https://github.com/xymoxy/rattle/releases/tag/v0.1.3-arm64-macos), with optimization level 3, whole-program compilation, no fallback and proofs disabled. The scripts do not download anything. The binary hashes are in the result files.

Run from the repository root.

```sh
BLENDER=/absolute/path/to/blender
python3 benchmark/run.py --blender "$BLENDER" --repeats 7
"$BLENDER" -b -t 2 --factory-startup --disable-autoexec --python-exit-code 1 -P benchmark/inspect_glb.py

python3 benchmark/compare.py --baseline /path/to/v0.1.0/rf --bob /path/to/bob-macos --repeats 7
"$BLENDER" -b -t 2 --factory-startup --disable-autoexec --python-exit-code 1 -P benchmark/inspect_compare.py
```

The first pair writes into `out/bench`, the second into `out/compare`. Both flags on `compare.py` are optional for a local run with only the current engine. Use the same outputs and input settings when comparing runs. File caches stay warm. The two experiments run separately. System load and process startup affect the results, even for similar geometry.

## Rattleform and Blender

[The Blender script](blender_plate.py) and Rattleform both read [plate.json](../examples/plate.json) and produce a 4 × 2.4 × 0.48 plate. The edge fillet radius is 0.16. Five bores use 64-sided cutters or ring profiles. The outer fillets use eight subdivisions. Rattleform triangulates caps and curved walls directly. Blender bevels a box and applies a single FAST Boolean difference. Rattleform stores two colors with vertex attributes. Blender uses two materials.

The [timing driver](run.py) alternates order, excludes the first pair of runs and measures seven more for each fresh process comparison. The wall clock includes launch, reading and building the part, the export or rendering work, file writes and shutdown. Blender also performs a short mesh check before exiting.

For the **warm host** comparison the driver keeps Python or Blender running. Each host receives a block of eight jobs, dropping the first. The Rattleform command still reads the file, parses CLI arguments and starts native workers on each job. Blender's per-job timer excludes scene cleanup and post-export checks. For comparability with the [earlier test](https://github.com/Rito-w/rattleform/tree/v0.1.0/benchmark) this experiment never uses the new JSON Lines session.

Both preview commands use the same camera, 23° vertical FOV, six CPU workers, 720 × 480 and four samples per pixel. Rattleform uses a regular 2 × 2 subpixel grid, sphere tracing, studio lighting, approximate soft shadows and ambient occlusion. Cycles uses four path samples, a disk light, world lighting and a two-bounce limit. Denoising and adaptive sampling are off.

## Rattleform versions and Bob

[The comparison script](compare.py) builds fixtures and runs fresh CLI processes in alternating or rotating order. It measures from process launch to exit, capturing stdout and stderr. The normal front ends and checks are included. Each output type has an independent command, one excluded warm-up and seven recorded samples.

* The [Bob plate](plate.pipe) and the corresponding JSON input both use one blue finish. The five bores have radii 0.55 and 4 × 0.18. Dense plates keep the outer dimensions. A regular 8 × 5 layout uses radius 0.128 and a 12 × 8 layout uses 0.08. Thus the tests change spacing and radius as well as count.
* Bob uses eight bevel steps and either 64 or 32 segments per bore. Rattleform 0.2 uses 64 circular segments by default. The plate command passes `--grid 88` to both versions. Only 0.1 samples a grid on these parts. Rattleform 0.2 uses direct profiles. Both versions use grid 124 for the two non-plate GLBs.
* Bob's 720 × 480 PNG uses path tracing, four samples, two bounces, a fixed seed and denoising on six CPU threads. Rattleform uses the same preview settings as in the Blender test. [The translated submarine](bob_submarine.py) uses 44 separate Bob parts, including surfaces of revolution for capsules and rounded cylinders. Rattleform uses an implicit union. The camera and base colors correspond, while geometry at joints, materials, lighting and sampling differ. Render timings describe preview latency at these settings.
* The [GLB readback](inspect_compare.py) imports the actual files in Blender, welds coincident positions at attribute seams within 0.000001 world units, and checks volume, edge incidence and orientation. Each bore gets a through-ray and 1,024 radial rays at mid-height. Error is the absolute deviation of measured radius divided by nominal radius. Measurements cover the sampled directions. The volume reference is a rounded cuboid assembled analytically from its core, flat face slabs, quarter cylinders and spherical octants, less the exact cylindrical holes.
* The separate Rattleform **JSON Lines** test keeps both Python and a native worker open. Each entry includes the pipe round trip, server validation and work, file replacement when requested, and the reply through the newline. Request encoding, reply parsing and hashing are outside the timer. The first request is excluded. The 31 measured edits submit a whole scene each time and increment the center bore radius by 0.001. Every GLB must have a different hash. The fixed-scene export must match the standalone command byte for byte. There is no comparison with a resident Bob process.
