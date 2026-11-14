# GS-P1 报告：标定主点投影支持、CPU 自检与单点 GPU 验收

日期：2026-10-30。范围：`plan.md` §12.8.40，用户已批准的本轮几何修复。实际 provider/model：`opencode-go` / `deepseek-v4.1-flash`。本轮未训练、未做 ROS/bag 回放、未改 `plan.md`、`review.md`、Reviewer 报告或 `docs/paper_evidence.md`；未 stage/commit/reset/checkout，未更新 submodule 远端。GPU 只做了一次实际 forward，未重试、未跑旧 P 渲染或训练 smoke。

## 0. 结论

1. 共享投影入口 `getProjectionMatrix` 已支持可选有效针孔 K（`fx,fy,cx,cy,width,height`），在构建 `P` 时编码非对称主点；无显式主点时走原分支，旧投影矩阵数值保持不变。注意：这里保持的是投影矩阵；`utils/point_utils.py` 的半像素反投影修正对所有相机（包括无显式主点的对称相机）生效，所以旧深度/法线结果不是逐值不变。
2. 在线 `CameraProvider`、固定 40 评测相机、离线 `Scene`/`loadCam`、COLMAP 内参、相机历史重建和 replay 路径均已接线；`cx/cy` 不再是建完 Camera 后挂上的展示字段，而是先进入投影。
3. 按真实 CUDA `ndc2Pix` 约定确认：像素中心为整数，图像范围 `[-0.5, S-0.5]`；旧对称 API 光轴落在 `(S-1)/2`，不是 `S/2`。实际 320×240 的标定主点为 `(164.39886474609, 122.76660919189)`，相对旧对称投影中心 `(159.5,119.5)` 的位移是 `(+4.89886474609,+3.26660919189) px`。
4. CPU 单命令直接调用生产函数，47 项断言通过，最大像素误差 `1.202e-05 px`（阈值 `1e-3`）。
5. 单点 GPU 验收通过：一个前向平行 disk surfel，生产 Camera + 生产 renderer，恰好一次 forward；峰值 `(172,118)`，独立针孔预期 `(171.996336,118.207845)`，各轴误差 `(0.003664,-0.207845) px`（阈值 `0.501`）。原对称 P 会落到 `(167.097472,114.941236)`，与预期相差 `(-4.898865,-3.266609) px`，因此该测试能区分漏主点。
6. 本轮只验证几何实现，不声明 PSNR 收益，也不自判最终审查通过。旧 14.5808 dB 仅作修复前历史；后续质量比较需用修后版本重新取基线。

## 1. 问题与配置复算

原投影由 `fovX/fovY` 左右/上下对称构造，主点固定在图心，训练和评测共用同一近似，因此两侧一致但都偏离标定 K。`config/pinhole_m3dgr.yaml` 的实际值：

| 项 | 640×480 | 320×240（实际输入，scale 0.5） |
|---|---:|---:|
| fx | 607.79772949218 | 303.89886474609 |
| fy | 607.83526613281 | 303.917633066405 |
| cx | 328.79772949218 | 164.39886474609 |
| cy | 245.53321838378 | 122.76660919189 |
| 距 `W/2,H/2` | +8.79772949218 / +5.53321838378 | +4.39886474609 / +2.76660919189 |
| 距内核像素中心 `(W-1)/2,(H-1)/2` | +9.29772949218 / +6.03321838378 | +4.89886474609 / +3.26660919189 |

Planner 的 8.7977/5.5332 是相对 `W/2,H/2` 的算术值；CUDA 内核的对称投影中心是 `(S-1)/2`，所以真实位移比该值多 0.5 px。GPU 测试报告的对称落点差正是 `-4.898865/-3.266609 px`。

## 2. 像素约定与 P 的推导

真实内核（`submodules/diff-surfel-rasterization/cuda_rasterizer/auxiliary.h`）：

```c
ndc2Pix(v, S) = ((v + 1) * S - 1) / 2
```

即像素中心在整数坐标，`v=-1 -> -0.5`，`v=+1 -> S-0.5`。`compute_transmat` 的 `ndc2pix` 矩阵为 `[W/2,0,0,(W-1)/2; 0,H/2,0,(H-1)/2; 0,0,0,1]`，与上式一致。由此对针孔 `u=fx·X/Z+cx` 需要：

```
P[0,0] = 2·fx/W
P[0,2] = (2·cx + 1 - W)/W
P[1,1] = 2·fy/H
P[1,2] = (2·cy + 1 - H)/H
```

z 行保持原值（`P[2,2]=zfar/(zfar-znear)`、`P[2,3]=-zfar·znear/(zfar-znear)`、`P[3,2]=1`）。这是针对 +z 前向 e3 行的转置约定；没有采用会翻转 x 偏移符号的“对称 frustum + 原 `(r+l)/(r-l)`”写法。旧分支在 `cx=(W-1)/2, cy=(H-1)/2` 时与新公式代数等价，但无显式主点时仍保留原分支，确保投影矩阵数值不变。

`tanfovx/tanfovy` 仍由 `FoVx=2·atan(W/(2fx))` 得到，故 `focal_x=W/(2·tanfovx)=fx`；它们只用于恢复焦距，不承担主点。`Camera` 保持该 FoV 定义，主点只进入 `P`。

## 3. 实际改动与接线表

| 路径 | 用途 | K 来源 | 如何进入 P | 无 K 兼容 |
|---|---|---|---|---|
| `utils/graphics_utils.py::getProjectionMatrix` | 共享投影入口 | 可选 `intrinsics` 映射/6 元组 | 直接写入 `P[0,0],P[0,2],P[1,1],P[1,2]` | `intrinsics=None` 走原代码，旧矩阵不变 |
| `scene/cameras.py::Camera` | 生产相机 | 可选 `intrinsics` | 校验尺寸后先建投影，再生成 `full_proj_transform` | 不传时保持原行为 |
| `scene/__init__.py::_keyframe_to_camera`（在线 `CameraProvider`） | 在线训练 | 标定 `fx,fy,cx,cy,width,height` 按实际帧尺寸缩放一次 | 传入 `Camera(intrinsics=...)` | 该路径始终有 K |
| `utils/terminal_eval.py::build_cameras` | 固定 40 评测 | manifest 的四键缩放内参 | 传入 `Camera(intrinsics=...)` | manifest 必须带 K |
| `scene/dataset_readers.py` | COLMAP 内参来源 | `PINHOLE` 的 `params[2:4]`、`SIMPLE_PINHOLE` 的 `params[1:3]` | 存入 `CameraInfo.cx/cy` | `cx/cy=None`（如 Blender）保持旧 API |
| `utils/camera_utils.py::loadCam` | 离线 `train.py/render.py/view.py` | `CameraInfo.cx/cy` + 输出分辨率 | 按实际输出宽高缩放一次，焦距由 FoV 恢复 | `cx/cy=None` 时不传 `intrinsics` |
| `utils/camera_utils.py::camera_to_JSON` | 相机序列化 | `CameraInfo.cx/cy` | 写入 JSON 的 `cx/cy` | 无值时写 `(S-1)/2` |
| `utils/camera_history.py::camera` | 相机历史反序列化/重建 | 存档的 `fx,fy,cx,cy` | 重建 `Camera` 时传入 | 旧存档缺键时保持旧 API |
| `replay_bridge.py::_keyframe_to_camera` | 离线 replay 训练 | 记录中的 `fx,fy,cx,cy` | 有主点则传入 | 无 `cx/cy` 的旧记录保持旧属性/旧投影 |
| `utils/point_utils.py::depths_to_points` | 深度反投影/表面法线 | 由 `full_proj_transform` 反推 K | `ndc2pix` 改为 `(S-1)/2`，与内核/`mesh_utils` 一致 | 无独立 K 入口；非对称 P 可直接消费；对无主点相机同样生效，旧深度/法线数值会变（约 0.5 px） |

审计补充：

- `metrics.py` 只从 `<model>/test/<method>/renders` 与 `gt` 读 PNG 计算 SSIM/PSNR/LPIPS，不构造 Camera，本轮无需改动。
- `utils/mesh_utils.py::to_cam_open3d` 用 `projection_matrix @ ndc2pix` 反推 K，使用 `(S-1)/2`；非对称 P 下会得到标定 `fx,fy,cx,cy`，无需改动。
- `gaussian_renderer/__init__.py` 的 `compute_cov3D_python` 分支同样用 `full_proj @ ndc2pix` 组合，非对称 P 下仍正确；默认关闭。
- `gaussian_renderer/network_gui.py::MiniCam` 接收外部 view-projection 矩阵，没有标定 K 入口；属于交互式查看器，不在训练/评测链，本轮不改。
- `scripts/research_psnr_probe.py` 里对 `projection_matrix` 的后处理是诊断脚本的旧补丁，修后已冗余；不属于生产路径。
- 深度反投影的 `_camera_intrinsics`（`train_slam.py`）读取 Camera 的 `fx/fy/cx/cy`；现在这些字段在构造投影时写入，在线/replay/离线一致。

## 4. CPU 验收

命令（一条，直接调用生产函数；oracle 为独立针孔投影，内核像素转换按真实 `ndc2Pix`/`compute_transmat` 复现）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_gs_projection_p1.py
```

结果：`PASS`，47 项断言，最大像素误差 `1.202e-05 px`（要求 `<=1e-3`）。覆盖：

- 实际 320×240、主点双向偏移（`cx/cy` 分别大于和小于图心）、非方形 400×300；
- 光轴点与多深度离轴点（0.4–60 m）、非平凡 R/T 的完整投影；
- 内核像素路径与 `compute_transmat`/`compute_aabb` surfel 中心路径分别对照独立针孔 oracle；
- 符号/转置反例（转置矩阵误差 >1 px）、半像素（旧对称 API 光轴在 `(S-1)/2`，不是 `S/2`）、重复缩放（在线/离线只缩放一次）；
- 训练/评测/离线三条接线的 `intrinsics` 实际传入断言；
- 无主点旧 API 与修前 golden 矩阵逐元素相等，并验证独立对称公式；
- 无显式主点只保证投影矩阵逐元素不变；`point_utils` 的半像素修正对无主点相机同样生效，旧深度/法线不是逐值不变（约 0.5 px）；
- `point_utils`/`mesh_utils` 的 `(S-1)/2` 组合能恢复标定 K，`S/2` 会稳定偏移 +0.5 px。

产物：`output/s6/gs_projection_p1/cpu_results.json`。另跑既有 `scripts/test_camera_projection.py`（CPU）通过。

## 5. 单点 GPU 验收

命令：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_gs_projection_p1_gpu.py
```

设置：320×240、实际非图心 `K=(303.898865,303.917633,164.398865,122.766609)`；一个前向平行 disk surfel，位置 `(0.05,-0.03,2.0)`，半径约 4 px、opacity 0.995；真实 `Camera` 与 `gaussian_renderer.render`，恰好一次 forward。

结果（`output/s6/gs_projection_p1/gpu_results.json`）：

| 项 | x | y |
|---|---:|---:|
| 独立针孔预期 | 171.996336 | 118.207845 |
| 生产 Camera 矩阵投影 | 171.996337 | 118.207845 |
| 渲染 alpha 峰值 | 172.000000 | 118.000000 |
| 峰值误差 | +0.003664 | −0.207845 |
| 原对称 P 落点 | 167.097472 | 114.941236 |
| 对称落点 − 预期 | −4.898865 | −3.266609 |

`rgb`/`alpha` 均有限非空，`alpha_max=0.99`；峰值各轴误差 `<=0.501 px`（最近整数像素 0.5 + 0.001 数值容差）。对称 P 的偏差远大于 `0.501 px`，该测试能区分漏主点。图像与落点保存在 `gpu_single_surfel.png`、`gpu_single_surfel_crop.png`、`gpu_single_surfel.npy`、`gpu_single_surfel_alpha.npy`。

**运行记录透明说明**：第一次进程启动在构造 `PipelineParams(None)` 时、任何 forward 之前因测试脚本自身的 `ArgumentParser` 用法错误退出；该日志保留为 `gpu_run_attempt1_no_forward.log`，没有执行渲染。修正脚本后启动一次，完成唯一一次实际 forward，日志为 `gpu_run.log`；之后未再重试。另：`utils/point_utils.py` 的半像素修正发生在该次 GPU 运行之后；GPU 断言读取的 `rgb`/`rend_alpha` 位于 `depth_to_normal` 之前，不受该修正影响，修正本身由 CPU 的 K 反推断言覆盖。

## 6. 未闭合项/边界

- **backward 的 W/H 截断（既有问题，未改）**：`backward.cu` 用 `int(focal_x*tan_fovx*2)` 恢复宽高。此前报告称“当前 320×240 得到 319/239”，该示例是 float64 中间值的结果；按 kernel 的真实 float32 路径独立 C 复算，320×240 得到 320/240，640×480 同样正确，本配置训练路径未触发。一般性截断风险仍存在（其他 W/fx 组合可能差 1；审查证据的 81,320 组中 float32 有 4,677 组），仅影响 backward 的 `compute_transmat_aabb` 及 `dL_dmean2Ds` 的 W/H 缩放，不影响 forward 几何、CPU 验收或本次 GPU forward。按本轮边界不新增 CUDA 修复或调查；后续若修应直接传入 `width/height` 或用 `int(roundf(...))`，并单独做梯度验证。
- `MiniCam`（network GUI）没有标定 K 入口，保持外部 view-projection 矩阵；交互式查看器不在训练/评测链。
- 本轮不量化主点修复对 PSNR/几何质量的收益；旧 14.5808 dB 只是修前历史，不能与修后单次结果直接归因。
- 固定 40 的 33/40 身份仍无同次训练侧相机对照（GS-S1 已登记），与本轮几何实现无关。
- 未改 loss、采样、训练停止、位姿/外参、图像内容、设备管理；未恢复历史副本 `Scene`。

## 7. 产物与哈希

- 本报告：`docs/stage6/gs_projection_p1_report.md`
- 代码/脚本：`utils/graphics_utils.py`、`scene/cameras.py`、`scene/__init__.py`、`scene/dataset_readers.py`、`utils/camera_utils.py`、`utils/camera_history.py`、`utils/terminal_eval.py`、`utils/point_utils.py`、`replay_bridge.py`、`scripts/test_gs_projection_p1.py`、`scripts/test_gs_projection_p1_gpu.py`
- 原始基线副本/哈希：`output/s6/gs_projection_p1/baseline/`（开工 dirty `git status`、tracked diff、untracked 列表、9 个待改文件原副本与 `sha256.txt`）
- 结果：`output/s6/gs_projection_p1/cpu_results.json`、`gpu_results.json`、`gpu_run.log`、`gpu_run_attempt1_no_forward.log`、结果图/数组
- 本任务 patch：`output/s6/gs_projection_p1/task.patch`；文件哈希见 `output/s6/gs_projection_p1/hashes.txt`

本报告不替 Reviewer 作最终通过裁定。
