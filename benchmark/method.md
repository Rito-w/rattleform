## Reproduction

From the repository root, build the engine once. The runs write into `out/bench/`.

```sh
python3 benchmark/run.py --blender /path/to/blender --repeats 7
/path/to/blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P benchmark/inspect_glb.py
```

### What gets timed

Both programs read [plate.json](../examples/plate.json), construct a 4 × 2.4 × 0.48 plate with a 0.16 edge radius and five bores, and write one file. The GLB and PNG jobs start independently from the JSON.

* **New process.** Measure wall time from an external Python runner until the command exits. Start a new CLI process or background Blender for each job, alternate order, and exclude the first pair. This includes launching programs, loading modules, output and shutdown. Blender also does a short mesh sanity check before exiting. File caches stay warm. This measures a fresh invocation on a running system.
* **Warm host.** Keep Python or Blender open. Time each job from input to output inside that host. Exclude the first job and Blender's scene cleanup and validation. Rattleform still starts native workers on each request. Each engine gets its own block of runs.
* Each table entry is the median of seven measured runs on one machine. Variability is visible in the raw data. The compiler and engine build do not run in the timed region. The experiment uses a single asset. It cannot predict other scenes, GPU performance or a general language speedup.

### How the outputs differ

**Modeling.** Rattleform samples a signed field on an 88-cell longest axis and uses marching tetrahedra. Blender bevels the box with eight segments, then uses a single FAST difference with five 64-sided cutters. Its boundary representation is much more compact here. Rattleform stores linear vertex colors, Blender stores two materials. One mesh worker handles Rattleform extraction. Blender uses background mode with a six-thread limit.

**Rendering.** Both write 720 × 480 RGB PNGs with the same camera, 23° vertical field of view, six CPU workers and four samples per pixel. Rattleform uses a 2 × 2 subpixel grid with direct sphere tracing, approximate studio lighting, soft shadows and ambient occlusion. Blender Cycles uses four path samples, a disk light, world lighting and a two-bounce limit, with adaptive sampling and denoising disabled. Lighting, noise and reflections differ. Compare these times as preview latency at the stated settings. The images have different visual quality.

**Output checks.** The readback script imports each GLB in Blender, joins coincident vertices within 0.000001 units at normal and material seams, checks face winding and edge incidence, and measures volume and bounds. The GLB position count includes seam splits. In the timing log, Blender's vertex count refers to the native mesh before glTF export.
