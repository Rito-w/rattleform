# Two small Rattle proofs

The engine builds with `--unproved`. These checks import the production functions into standalone harnesses. They cover integer operations under stated preconditions. Geometry, floating point, path planning, call sites in the full engine and generated machine code are outside their scope.

## Compact GLB indices

A glTF triangle index must avoid the reserved 16-bit value 65,535. For a mesh with `index < count < 65536`, the [production conversion](../src/index.rt) returns the original index as a `u16` and the result is strictly below 65,535. The [proof](Index.antt) checks the cast, the return contract and the [boundary example](index_check.rt). The [writer](../src/buffer.rt) checks the index against the vertex count before calling this helper.

As a negative control, replacing the body by `(index + 1) as u16` in a temporary copy failed the return contract for `index = 0` and `count = 1`.

## Why seven cache slots suffice

Marching tetrahedra reuses a vertex whenever two cells cut the same grid
edge. The three bits of a corner ID select the X, Y and Z offsets. For
the edges in [the tetrahedron table](../src/mesh.rt), the difference
between the ordered corner IDs encodes the direction, from 1 to 7.

[The production helper](../src/slot.rt) converts that difference into a
zero-based slot. For every pair of `u8` IDs with `lo < hi < 8`, the two
subtractions cannot underflow and the result satisfies both

- `result + 1 + lo = hi`
- `result < 7`

The [proof harness](edge_check.rt) imports the helper through a symlink.
[AnTT](Lib.antt) discharges five Rattle goals, including the two checks
for the harness's example call. The theorem covers the helper under its
precondition. The callers' casts, the geometry, the full engine and the
ARM64 backend are outside its scope.

## Run from the repository root

Use Python 3.12 and a prepared
[Apple Silicon Rattle checkout](https://github.com/xymoxy/rattle/releases/tag/v0.1.3-arm64-macos)
with the compiler and `libantt_facade.dylib` in its top-level `build/`.

```sh
RT=/path/to/rattle
python3.12 "$RT/rattle/bootstrap/macos/rattle-macos" prove proof/edge_check.rt \
  --proof Lib.antt=proof/Lib.antt -j 3 -o build/edge_check
./build/edge_check
python3.12 "$RT/rattle/bootstrap/macos/rattle-macos" prove proof/index_check.rt \
  --proof Lib.antt=proof/Index.antt -j 3 -o build/index_check
./build/index_check
```

Expect `theorem PROVED`, `VERDICT PASSED` and exit code zero.
As a negative control, changing `span - 1` to `span - 0` in a temporary
copy fails the return contract for `lo = 0`, `hi = 1`. The mutated
helper would return 1 where the contract requires 0.
