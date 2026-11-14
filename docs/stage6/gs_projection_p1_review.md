# GS-P1 独立审查报告（Haiku 5.5，只读 + CPU 复算，未重跑 GPU）

**报告勘误关闭（2026-10-30，同轮）**：Coder 已修正 `gs_projection_p1_report.md` 两处。①§6 将“320×240 得 319/239”更正为 float64 中间值示例，按 kernel 真实 float32 路径为 320/240、640×480 亦正确，本配置训练路径未触发；float32 截断风险仅作一般性残余保留。②§0/§3/§4 的“旧接口数值保持”限定为投影矩阵逐元素不变，并写明 `point_utils` 半像素反投影修正对无显式主点的对称相机同样生效，旧深度/法线约 0.5 px 变化。复核两点与 §2 的修正一致，关闭。代码、CPU 47 项与单点 GPU 产物未改。下文为原审查记录，保留不改。

日期：2026-10-30。对象：`docs/stage6/gs_projection_p1_report.md`、`output/s6/gs_projection_p1/`、`output/s6/gs_projection_p1/task.patch`。范围：plan §12.8.40。未修改 Coder 实现/报告/plan/paper_evidence，未启动 GPU 或训练。

## 0. 裁定

**通过（几何实现与单点 GPU 验收关闭）；需修正报告 §6 中 backward W/H 的一处事实表述。该问题不阻碍本轮几何修复关闭。**

- 投影主点实现、CPU 独立 oracle、单点 GPU 验收的数值与日志/JSON/图像一致。
- 报告 §6 称“当前 320×240 会得到 319/239”的说法**不成立**（见 §3）。它只在双精度下成立；CUDA kernel 使用 float32，实际得到 320/240。该缺陷是真实的一般性问题，但对 320×240、640×480 不触发，不影响 forward 几何。

## 1. 验收项核验

| 项 | 结论 | 依据 |
|---|---|---|
| CPU 生产构造与独立 oracle | 通过 | 重跑 `scripts/test_gs_projection_p1.py`（CPU）：`PASS`，47 项，max |err| = 1.202e-05 px（≤1e-3）。 |
| 像素约定（ndc2Pix/compute_transmat） | 吻合 | `auxiliary.h` 的 `ndc2Pix(v,S)=((v+1)S-1)/2`；代码 `P[0,2]=(2cx+1-W)/W` 与之对应；`point_utils` 由 `W/2,(W-1)/2` 改为一致。 |
| GPU 单点（一次 forward） | 通过 | `gpu_run.log` 为 PASS；`gpu_results.json` `render_calls=1`；`gpu_run_attempt1_no_forward.log` 为启动前参数错误，未 forward。 |
| 图像独立复算 | 通过 | 对 `gpu_single_surfel_alpha.npy`（有限、非空、max 0.99）独立取峰值 (172,118)；alpha≥0.5max 质心 (172.0,118.0)。 |
| 预期落点独立复算 | 通过 | 按 `u=fx·X/Z+cx`、`v=fy·Y/Z+cy` 及实际 K：(171.996336, 118.207845)，与报告一致；峰值误差 (+0.00366, −0.20785) px ≤0.501。 |
| 能区分漏主点 | 通过 | 对称 P 落点 (167.097, 114.941)，与预期差 (−4.899, −3.267) px，远超 0.501。 |
| 无 K 旧接口 | 通过（按代码与报告） | `getProjectionMatrix` 在 `intrinsics=None` 时走原分支；CPU 测试含与 golden 逐元素相等断言。 |
| 接线（在线/评测/离线/replay/history） | 按报告与 diff 接线表通过 | diff 中 `Camera(intrinsics=...)` 一次构造；未见重复缩放。`metrics.py` 只读 PNG，无需改动（报告结论可接受）。 |
| 任务 diff 最小性 | 基本通过 | `task.patch` 共 12 个文件；核心改动为 `graphics_utils` +43、`cameras` 构造、`point_utils` 半像素 2 行。未改 loss/采样/位姿/设备管理。`git status` 中的大量其他修改为开工前已有的脏状态，不计入本任务。 |
| GPU 产物哈希 | 一致 | `hashes.txt` 与 `gpu_results.json` 时间戳（01:16）相符。ECONNRESET 不影响判断：报告、patch、结果均已落盘且互相一致。 |

## 2. 事实修正：报告 §6 的 backward 截断表述

报告称：`backward.cu` 用 `int(focal_x*tan_fovx*2)`，当前 320×240 得到 319/239。

核验（CPU，重现 kernel 的 float32 运算，`gcc -O3 -ffp-contract=off`，无 fast-math，`setup.py` 无 fast-math 标志）：

- 320×240：`tanfov=0.526490927/0.394843817`，`focal=303.898865/303.917633`，`focal*tan*2` 在 float32 下为 **320 / 240**，`int` 得 320/240。
- 双精度中间结果为 319.99998987 / 239.99999643，`int` 得 319/239。这是报告的来源，但 kernel 不是双精度。
- 640×480 同样得到 640/480。

因此报告“当前 320×240 会得到 319/239”的表述不符合 kernel 的实际计算，应改为：在双精度中间值下会误得 319/239，kernel 的 float32 结果为 320/240。

一般性缺陷仍然存在：随机 81,320 组 (W, fx) 中，float32 `int(...)` 截断错误 4,677 组（约 5.8%），双精度为 40,811 组。例：对任意非整数比的 focal/tan 组合，`int` 可能差 1。证据：`docs/stage6/gs_projection_p1_review_evidence/`（`trunc.c`、`scan.c`、`backward_wh_trunc_cpu.txt`）。

**影响范围**：
- 仅 backward（`compute_transmat_aabb` 的 W,H、`dL_dmean2Ds` 的 `float(W)`、`float(H)` 缩放）；forward 几何、CPU 验收、本次 GPU forward 均使用正确的 W/H，不受影响。
- 对本轮 320×240 训练路径的 float32 结果未触发；其他分辨率/焦距组合可能触发，但本审查未对训练分辨率做梯度验证。
- 不阻碍 GS-P1 几何修复关闭。

**建议（不在本轮执行，不由 Reviewer 修改 CUDA）**：后续若修 CUDA，应直接传入 `width/height`，或用 `int(roundf(...))`；修复需单独的 CUDA 重编译与梯度验证，不属于 GS-P1。

## 3. 其他残余问题（非阻塞）

1. `utils/point_utils.py::depths_to_points` 的 `(S-1)/2` 修正也改变了无显式主点（对称 FoV）相机的深度反投影数值（约 0.5 px）。这是“深度反投影不应与内核不一致”的要求所需，但报告 §0/§3 的“旧接口数值保持”应补充此例外说明。
2. 该 `point_utils` 修正发生在 GPU 运行之后。GPU 断言读取的是 forward 的 `rgb/rend_alpha`，不经过 `depths_to_points`，故结论不受影响。报告已说明此时序。
3. `gaussian_renderer/network_gui.py::MiniCam` 仍无标定 K 入口，属于交互查看器，报告已登记。
4. 本轮不声明 PSNR 收益；旧 14.5808 dB 仅为历史读数，修后需重新取基线。该口径正确，本审查不作质量判断。
5. 固定 40 的 33/40 身份对照（GS-S1 已登记）与本轮无关，未处理。

## 4. 对本轮关闭的结论

- GS-P1 的几何实现与验收项（CPU 47 项、单点 GPU 1 次 forward）**关闭**。
- 报告 §6 的 backward 表述需按 §2 修正后，再作为交付物引用。
- backward W/H 的 float32 截断列为**独立残余问题**，登记为后续 CUDA 修复项，不作为 GS-P1 阻塞。

## 5. 证据

- `docs/stage6/gs_projection_p1_review_evidence/trunc.c`、`scan.c`、`backward_wh_trunc_cpu.txt`
- CPU 测试重跑输出：`PASS: 47 checks, max |err| = 1.202e-05 px`
- GPU 结果：`output/s6/gs_projection_p1/gpu_results.json`（`status: PASS`，未重跑）
