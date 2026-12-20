# Five holes, two ways to run the job

An agent that launches a command per edit gets a different answer from one that keeps Blender open. These are medians of seven measured runs per row on one 16 GiB Apple M4, macOS 27.2.1, using CPU only. Lower is better. See [raw timings](results.json) and the [method](method.md).

| Job | Rattleform 0.1 | Blender 4.4.3 | Ratio of longer to shorter time |
|---|---:|---:|---|
| Build plate and write GLB, new process | **214.6 ms** | 1,128.2 ms | 5.26× in Rattleform’s favor |
| Build plate and write GLB, warm host | 103.8 ms | **15.6 ms** | 6.64× in Blender’s favor |
| Build plate and write PNG, new process | **508.1 ms** | 772.6 ms | 1.52× in Rattleform’s favor |
| Build plate and write PNG, warm host | 413.8 ms | **301.6 ms** | 1.37× in Blender’s favor |

Rattleform wins both fresh-command tests on this part. In a batch, Blender can reuse its runtime and is faster on both jobs. Rattleform reuses the Python host but still launches native workers per job. The data includes all samples, including the excluded warm-up for each row. The new-process GLB samples range from 167 to 328 ms for Rattleform and 684 to 1,279 ms for Blender.

## What arrived on disk

| GLB | Triangles | Bytes | Volume |
|---|---:|---:|---:|
| Rattleform, grid 88 | 94,812 | 2,655,508 | 3.79980 |
| Blender, beveled mesh and Boolean | 2,280 | 58,200 | 3.80839 |

The output volume differs by 0.23% relative to Blender. Both exports passed [readback](geometry.json) as closed, consistently oriented surfaces with five holes after welding seams. Rattleform's dense grid costs **45.6× the file size** here. For a light asset or a long batch of edits, Blender has a clear advantage on this part.

| Rattleform · 2 × 2 subpixel grid | Cycles CPU · 4 samples, no denoising |
|---|---|
| ![Rattleform preview](rattleform.png) | ![Cycles preview](blender.png) |

The 720 × 480 previews share a camera. Rattleform uses a studio lighting approximation. Cycles traces paths and shows noise at this low sample count. The images illustrate the settings timed here. They cannot establish a general render-quality ranking. The moving robot and submarine in the demo were not timed.

## 中文摘要

在同一台 M4 上制作五孔板并导出 GLB，每次都新开进程时，Rattleform 用时约为 Blender 的 19%。保持程序常驻后，Blender 用时约为 Rattleform 的 15%。同一块板，Rattleform 导出的文件约为 Blender 的 45.6 倍。两张图的光照、反射与噪点不同，渲染时间仅供比较这组预览设置。结果不能外推到其他模型或 GPU 渲染。

[Benchmark driver](run.py) · [Blender scene](blender_plate.py) · [Mesh checks](inspect_glb.py) · [How to reproduce](method.md)
