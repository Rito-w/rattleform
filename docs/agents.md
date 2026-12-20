# Agent guide

Use `./rf --help` for flags. All coordinates here are world XYZ with positive Z up. For a full scene see [the inspection gate](../examples/gate.json). A single command returns one JSON object. If validation fails it writes an error object on stderr and exits with status 2. A successful request can report a blocked path, so check the geometric status separately.

## Is the hole in the right place?

```sh
./rf examples/plate.json --probe 1.5 .75 .24 --probe 1 0 .24
./rf examples/plate.json \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .16 \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .18 \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .19
```

A point query returns the field, solid membership, and the shape and material that win the constructive solid geometry (CSG) expression. Cuts can win. The first point is empty and the second is solid.

A sweep tests the **entire straight segment** from the first triple to the second for a sphere of the specified radius. Set radius zero to trace a line or give identical endpoints to test a stationary sphere.

| Radius in a 0.18 bore | Status | How to act |
|---:|---|---|
| 0.16 | `clear` | Use the segment. `margin_lower_bound` is a conservative amount of extra clearance. |
| 0.18 | `uncertain` | Do not assume free passage. Allow a gap or inspect the geometry. |
| 0.19 | `blocked` | A `witness.at` point lies inside both the swept ball and the solid. |

The `center` and `fraction` identify a sample on the segment. For a collision, `shape` and `material` describe the witness. Otherwise they describe the lowest sampled field. The sample need not be the first impact or the exact minimum.

[The checker](../src/query.rt) uses a distance bound. The primitives have slope at most one, and the min, max and smooth combinations preserve that bound. Over an interval of length L with endpoint values a and b, the field cannot fall below (a + b − L) / 2. Intervals with insufficient clearance are split. The checker leaves exact contact, weak distance estimates and exhausted budgets unresolved. It uses floating point with a guard band and up to 2,049 center samples per segment. This is a numerical test of the continuous scene. Mesh approximation, animation between independently edited scenes and the preview floor are outside that test. Model a floor as a solid box if it should obstruct travel.

## Can the actor reach its destination?

```sh
./rf examples/gate.json --route -2.5 0 1.1 2.5 0 1.1 .52
./rf examples/gate.json --route -2.5 0 1.1 2.5 0 1.1 .52 \
  --actor examples/bee.json --seconds 4 --grid 160 --glb out/flight.glb
```

`route.direct` retains the straight sweep result. A `direct` or `detour` route returns world-space waypoints, length and a clearance bound. [The planner](../src/route.rt) tries simple bends, then samples a neighborhood from both ends with a fixed budget of 768 candidates. It shortens and rounds a path only when the resulting segments pass the same test. An empty path is accompanied by `start_blocked`, `end_blocked`, `uncertain_endpoint` or `search_exhausted`. The search has no shortest-path or completeness guarantee. A detour can go around a plate. Use a straight sweep to test a specific bore.

The actor is a second scene centered on its own local origin. The exporter measures all its mesh vertices against the requested sphere, adds eased translation keys, rounds their coordinates to float32 and checks every emitted chord again. Invalid motion stops the export. World and actor remain separate GLB nodes. The actor keeps its orientation and uses at most grid 88. A simultaneous PNG renders the static scene. The [flight demo](../tools/flight.py) reads the exported translation keys and applies them to a separate preview camera sequence.

## How should I frame it?

```sh
./rf examples/sprout.json --size 540 960 --fit --aa 2 --png out/portrait.png
```

`--fit` preserves the view direction and vertical FOV, centers the added shapes and moves the eye to leave a 5% border on each side. It evaluates projected primitive bounds against the four sides of the camera frustum. Cuts can leave extra space. Copy the returned `camera` into the scene to reuse the shot. An explicit lighting rig and the implicit floor belong to the preview.

## How do I run many edits?

```sh
./rf examples/plate.json --batch --out-dir out/jobs < examples/jobs.jsonl
```

Read and write one UTF-8 JSON object per line. `--batch` reuses a Python host and one local Rattle worker for sequential jobs. Parallel PNGs use additional independent workers. No network service starts. An error is local to its line. Optional string or integer `id` values are echoed.

* The positional scene file is a default. A full inline `scene` object overrides it for one request. With no default, each line must include `scene`.
* Use arrays of triples in `probes` (up to 4,096) and arrays of seven numbers in `sweeps` (up to 256). `route` takes one such seven-number array. `actor` takes an inline scene.
* Options include `grid`, `segments`, `mesher`, `size`, `aa`, `jobs`, `fit` and `seconds`. Each input line is limited to 1 MiB.
* Batch files require an explicit `--out-dir`. Use plain filenames such as `"glb":"part.glb"` or `"png":"view.png"`. Existing outputs of the same name are replaced. Queries need no output folder.

## Which mesh did I get?

| Requested mode | Behavior |
|---|---|
| `--mesher auto` | Try [direct profiles](../src/profile.rt), then sample the field. |
| `--mesher field` | Use [surface nets](../src/nets.rt) on a regular grid. |
| `--mesher tetra` | Use [marching tetrahedra](../src/mesh.rt) for the earlier triangulation. |

The report names the selected mesher. Direct profiles cover boxes or cylinders with optional inward fillets and disjoint parallel cylindrical cuts through opposite flat faces. The cap is partitioned by squared distance minus bore radius squared. This keeps small holes from being swallowed by a larger neighbor. Unsupported layouts, including blind, touching, blended or oblique cuts, fall back to the field.

* `--segments` controls full circles on direct profiles, in multiples of 4 from 16 to 256. The default is 64. A regular inscribed polygon approximates a circle, so the wall lies slightly inside the requested radius between vertices.
* `--grid` controls cells along the longest bound on field meshes, from 16 to 192. The default is 88. Coarse grids can lose small features. Surface nets allocate a vertex per contour in a cell and split ambiguous face crossings. Marching tetrahedra remains available as a fallback.
* GLB stores Y-up positions, normals and normalized linear vertex colors. Indices use 16 bits up to 65,535 vertices **per mesh** and 32 bits above that. A sharp edge can have multiple normals or colors at one position. Weld matching positions before measuring geometric closure. Check exported geometry independently when tolerances matter.
