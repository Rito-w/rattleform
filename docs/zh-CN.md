# 用 Rattleform 给 AI 做一次三维任务

Rattleform 在本机 CPU 上运行。AI 可以提交 JSON、检查空间、规划运动、渲染预览和导出 GLB。建模时无需启动 Blender，导出的文件可以再交给 Blender 编辑。

## 先跑一个例子

Apple Silicon Mac 可从 [v0.2.0](https://github.com/Rito-w/rattleform/releases/tag/v0.2.0) 下载 `rattleform-macos-arm64.tar.gz` 和 `SHA256SUMS.txt`。需要 Python 3.9 或更高版本。可执行文件采用本地临时签名，未经过 Apple 公证。Linux 用户可按[源码编译说明](../README.md#try-it)操作。

```sh
grep ' rattleform-macos-arm64.tar.gz$' SHA256SUMS.txt | shasum -a 256 -c -
tar xzf rattleform-macos-arm64.tar.gz
cd rattleform-macos-arm64
./rf examples/sprout.json --fit --size 540 960 --png out/robot.png --glb out/robot.glb
```

`--fit` 会保留相机方向和视角，按照目标画幅重新取景。返回值里的 `camera` 可以复制回 JSON，供下次渲染使用。

## 检查一个孔能不能穿过去

[五孔板](../examples/plate.json)右上角的孔半径为 0.18。先检查孔中心，再让三个不同大小的球沿同一条直线穿过它。

```sh
./rf examples/plate.json --probe 1.5 .75 .24 \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .16 \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .18 \
  --sweep 1.5 .75 -.4 1.5 .75 .9 .19
```

每条 `--sweep` 的前 3 个数是起点，中间 3 个数是终点，最后一个数是球半径。场景使用右手坐标系，Z 轴朝上。

| 球半径 | 结果 | AI 接下来怎么做 |
|---:|---|---|
| 0.16 | `clear` | 可以通过。查看 `margin_lower_bound` 给出的保守余量。 |
| 0.18 | `uncertain` | 贴边或证据不足。留出更多间隙再测。 |
| 0.19 | `blocked` | 球和孔壁重叠。查看 `shape` 和 `witness.at` 定位碰撞。 |

`ok` 表示请求执行成功。判断能不能通过要看 `status`。即使孔中心是空的，底下也可能留有薄膜。检查通孔请用 `--sweep`，因为自动绕行可能从板边经过。

## 让飞行器自己找路

```sh
./rf examples/gate.json --route -2.5 0 1.1 2.5 0 1.1 .52 \
  --actor examples/bee.json --seconds 4 --grid 160 --glb out/flight.glb
```

飞行器起点和终点都在 1.10 的高度。直飞撞到门框，引擎就搜索其他路线。这个例子里，它升到约 2.04 穿过门洞，再下降到另一块停机坪上方。

- `route.direct` 保留直线检测结果。`route.waypoints` 是最终使用的折线路径。搜索有次数上限，找不到路时请检查返回状态。
- `--actor` 接受另一个局部场景。把模型中心放在局部原点附近，并给运动球留足半径。导出前程序会测量实际网格，再逐段检查写入 GLB 的关键帧。
- 这一版支持静态障碍物和刚体平移。不会模拟关节、重力或旋转碰撞。预览中的 `floor` 只参与画面，做碰撞地面请显式添加一个盒子。
- 安装 FFmpeg 后，运行 `python3 tools/flight.py` 可生成带三个机位的无声 MP4。相机剪辑只用于视频，GLB 包含模型和运动轨迹。

## 让 AI 连续修改模型

```sh
./rf examples/plate.json --batch --out-dir out/jobs < examples/jobs.jsonl
```

常驻模式每行读取一个 JSON 请求，返回一行结果。可在请求中传入完整 `scene` 临时替换默认场景。单行支持 4,096 个查询点或 256 次直线检测。批量输出需指定目录，文件名相同会覆盖该目录里的同名文件。

## 选择导出精度

- 规则盒子和圆柱上的平行通孔优先按轮廓生成。用 `--segments 128` 增加圆周分段，默认值为 64。
- 斜孔、盲孔、相交孔、平滑融合和其他组合造型会使用距离场。用 `--grid 124` 提高网格分辨率，默认值为 88。
- 查询针对连续场，GLB 是网格近似。细小特征可能在低分辨率下消失。对尺寸敏感时要检查实际导出物。参见[实测数据](../benchmark/README.md)和[两项局部证明](../proof/README.md)。
