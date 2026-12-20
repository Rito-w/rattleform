# What changed in Rattleform 0.2

The largest gain was exporting plates with many holes. The 96-hole file went from **4.58 MB to 0.96 MB**, while the largest sampled radius error fell from **7.90% to 0.121%**. On a simple five-hole job, Bob still took less time to launch and export.

All results are CPU timings on one Apple M4 with 16 GiB of memory, macOS 27.2.1 and Python 3.9.6. CLI and warm-host tables use seven measured jobs after one warm-up. Each cell shows a median. The [method](method.md) includes exact commands, fixture generation, a description of the rendering differences and the limits of the comparison.

## Exporting GLB from a new process

Milliseconds from launch to exit, including input parsing, modeling and the file write. The plate finishes are monochrome. Both 64-segment versions approximate the bores with the same number of sides. The 32-segment Bob column trades circular accuracy for shorter processing time.

| Part | Rattleform 0.1 | Rattleform 0.2 | Bob 0.1.10 · 64 | Bob 0.1.10 · 32 |
|---|---:|---:|---:|---:|
| 5 bores | 150.7 | 51.2 | 28.3 | **16.2** |
| 40 bores | 286.6 | **54.7** | 305.7 | 119.5 |
| 96 bores | 441.1 | **56.7** | 1,055.6 | 344.2 |
| Sprout, grid 124 | 718.6 | **160.5** | — | — |
| Submarine, grid 124 | 594.3 | **152.5** | — | — |

At 96 holes Bob's 64-segment job took **18.6×** as long as Rattleform 0.2. At five holes the order reversed, with Rattleform taking **1.81×** as long. The direct profile algorithm applies to a restricted family of solids. The two character exports use surface nets. Dashes indicate jobs we did not compare. [CLI commands, individual timings and executable hashes](timings.json) · [Comparison driver](compare.py)

## Did the holes survive?

[Blender readback](comparison-geometry.json) checked all 16 exports after welding matching positions at normal and color seams. All had positive signed volume and zero unmatched or inconsistently wound edges. Each plate retained its expected hole count. All center rays passed through, and every radial ray hit a wall.

| GLB | 0.1 triangles → 0.2 | 0.1 bytes → 0.2 | Bob 64 bytes | Max sampled radius error, 0.1 → 0.2 |
|---|---:|---:|---:|---:|
| 5 bores | 94,812 → 2,048 | 2,655,508 → 66,260 | 182,068 | 1.376% → 0.120% |
| 40 bores | 133,356 → 11,316 | 3,732,500 → 411,284 | 892,332 | 3.152% → 0.121% |
| 96 bores | 163,796 → 26,128 | 4,581,236 → 962,940 | 2,116,716 | 7.899% → 0.121% |
| Sprout | 218,008 → 68,588 | 6,105,360 → 1,510,040 | — | — |
| Submarine | 251,148 → 78,538 | 7,032,852 → 1,728,556 | — | — |

Each bore was measured in 1,024 directions at mid-height. Bob's maximum radius error was about 0.121% at 64 segments and 0.482% at 32. Bob 64 had lower **volume error** on every plate. For 96 holes it used 25,180 triangles versus 26,128 here, with 0.0073% volume error versus 0.0554%. File size also depends on attributes, indexing and materials.

## The Blender comparison

A separate experiment uses a blue body with gold bore walls, reading [plate.json](../examples/plate.json) on both sides. This explains why the inputs and timing series below differ from the monochrome comparison above. [Timings](results.json) · [GLB measurements](geometry.json) · [Driver](run.py) · [Blender script](blender_plate.py)

| 5-hole plate, milliseconds | Rattleform 0.2 | Blender 4.4.3 |
|---|---:|---:|
| Export GLB, fresh process | **64.1** | 700.7 |
| Export GLB, warm host | **5.23** | 14.22 |
| Render PNG, fresh process | **359.0** | 813.9 |
| Render PNG, warm host | **303.8** | 344.9 |

The warm Rattleform number includes native process creation inside a running Python host. For GLB the two measured ranges were 4.27–5.52 ms and 13.30–14.74 ms. For warm PNG the ranges overlapped at 288–426 ms and 296–363 ms. Blender's GLB was smaller at 58,200 bytes against 66,260 bytes. The two signed volumes differed by 0.0023%. Both meshes had five holes.

| Rattleform studio lighting | Cycles CPU, four samples |
|---|---|
| ![Rattleform preview](rattleform.png) | ![Cycles preview](blender.png) |

## Preview latency in the separate Bob run

| 720 × 480 PNG, fresh process | Rattleform 0.1 | Rattleform 0.2 | Bob 0.1.10 |
|---|---:|---:|---:|
| Monochrome plate | 471.9 ms | 368.3 ms | 1,990.5 ms |
| Submarine | 1,779.9 ms | 1,378.7 ms | 2,902.0 ms |
| Sprout | 2,262.0 ms | 1,990.0 ms | — |

Rattleform produced byte-identical PNG files across both versions in all three tests. Bob used two-bounce path tracing and denoising. Rattleform used direct studio lighting. Both used four samples per pixel and six CPU workers. The corresponding 44-part submarine scenes use different representations at joints. The timings do not establish equivalent image quality.

| Rattleform | Bob |
|---|---|
| ![Rattleform submarine](rattleform-submarine.png) | ![Bob submarine](bob-submarine.png) |

## A running agent session

The new `--batch` interface keeps the Python host and a Rattle worker open. The medians below cover 31 round trips, from sending a prepared line of JSON to receiving its response. The [raw data](timings.json) includes the excluded first request. Timing ranges overlap, so small differences between the two export modes are inconclusive.

| Request | Median | Range |
|---|---:|---:|
| Export loaded five-hole plate | 1.05 ms | 0.55–2.23 ms |
| Submit a complete edited plate and export | 0.94 ms | 0.58–1.78 ms |
| Query 256 positions | 0.96 ms | 0.83–2.38 ms |
| Plan the gate detour | 1.11 ms | 0.41–3.46 ms |

Every edit changed the center bore and produced a different file hash. The loaded-scene export matched the command-line GLB byte for byte. This session test measures Rattleform alone.

## 中文摘要

五孔板单次启动时 Bob 更快，40 孔和 96 孔时 Rattleform 更快。96 孔板从旧版 441.1 毫秒缩短到 56.7 毫秒。每个孔在中间高度测 1,024 个方向，最大半径误差从 7.90% 降到约 0.121%，与 Bob 的 64 段圆孔接近。Bob 的整板体积误差更小。机器人和潜艇的 GLB 文件都缩小了约四分之三。

Blender 对照使用蓝色板身、金色孔壁，和 Bob 对照里的单色板分开计时。在这一台机器上，五孔板常驻宿主导出 GLB 的中位数为 Rattleform 5.23 毫秒、Blender 14.22 毫秒。Blender 的文件仍略小。不同引擎的预览图光照算法和画质有差异，不能据此推断所有场景或 GPU 渲染的速度。
