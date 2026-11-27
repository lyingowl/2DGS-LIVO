# OXF-HOLE — 独立 CPU 只读审查

2026-11-18 UTC · 独立 Reviewer（`Antigravity gemini-4-hydrogen-high`，只读审查，未参与设计或实现，未运行命令，未修改工作区或产物文件）。  
依据：[批准预注册](oxf_hole_prereg.md)、[实验报告](oxf_hole_report.md)、[完整入卡稿](oxf_hole_full_intake.md)、`cross_dataset/oxford_spires/oxf_hole/` 全部源码与 `output/cross_dataset/oxford_spires/diagnostics/oxf_hole/` 实际 JSON/CSV 产物，并对照冻结 `diff-surfel-rasterization` 内核及 `oxford_eval_run.py` / `eval_o2` 原件逐行核验。

## 裁定：**ACCEPT — 接收 `OXF-HOLE` 诊断结案（`coverage-dominated`，`status=measured`，`attributable=true`）**

两项对应门（Gate 1 与 Gate 2）均已按冻结口径独立通过，全部 `128` 帧 `2,690,940` 个冻结 PNG 近黑像素及分层/敏感性分母核算完全自洽，且报告结论严格守住了冻结 checkpoint 近黑区域诊断边界（不冒充质量提升、不替代 `OXF-DOMAIN` 未测结论、不替代 test alpha）。无阻断返修项。

---

## 一、冻结输入、实现保真度与资源合规核查

1. **冻结输入与零越界**：
   * `cpu_rasterizer.py` 的 `load_checkpoint_cpu` 使用 `torch.load(..., map_location='cpu', weights_only=False)` 严格将 `terminal_004450.pth`（`iteration=4450`、`N=423,142`、`active_sh_degree=3`）加载至 CPU，张量下标 `[0..6]` 与 `scene/gaussian_model.py` `capture()` 精确一致（`exp(scaling)`、`normalize(rotation)`、`sigmoid(opacity)`）。
   * 相机投影矩阵 `build_camera_matrices` 与 `scene/cameras.py` / `utils/graphics_utils.py` 一致（`320×240`、`fx=fy=160.0`、`cx=159.5`、`cy=119.5`、`znear=0.01`、`zfar=100.0`），姿态合成复用 `oxford_eval_run.py` 的 `_pose_w2c`（仅对旋转正交作用 `R_gauge`、对平移缩放 `s * R_gauge @ t_cam + t_gauge`），`references.json` 校验通过（`dry_run_not_actual_admitted=false`、`gates.status='ready'`），背景固定 `[0.0, 0.0, 0.0]`。
2. **CPU 光栅化器逐算子核对（`cpu_surfel_rasterizer.cpp` 对照 `forward.cu` / `auxiliary.h` / `rasterizer_impl.cu`）**：
   * **视锥与剔除**：`p_view.z <= 0.2f` 近裁剪、`DUAL_VISIABLE=1` 下 `cos == 0.0f` 掠射剔除、`TIGHTBBOX=0` 下 `cutoff=3.0f`、`FilterSize=0.707106f`、`FilterInvSquare=2.0f` 与 `auxiliary.h` / `forward.cu` 一致。
   * **投影与有效贡献**：`compute_transmat` 与 `compute_aabb`、`ndc2pix`（像素中心为整数 `0..W-1`）、`SH_C0..SH_C3` 视向方向与 `+0.5f` 后非负截断均与 `forward.cu` 一致；像素循环中 `rho = min(rho3d, rho2d)`、`depth < 0.2f` 剔除、`alpha = min(0.99f, opa * exp(-0.5f * rho))`、`alpha < 1.0f / 255.0f` 截断、`test_T < 0.0001f` 提前终止及前向后序按 `depth_bits` 升序（相同深度按 `idx` 升序，匹配 CUB 稳定排序）均一致。
   * **覆盖口径合规**：`n_eff` 仅在通过投影、深度及 `alpha >= 1/255` 有效贡献阈值的 surfel 处递增；对 `n_eff == 0` 的 `a` 类像素同时统计了 `n_tile > 0`（`aabb_overlap_in_class_a_pixels = 2,092,237`，即 100% 的 `a` 类像素均落在至少一个 surfel 的 3-sigma tile AABB 内），实证了不按有效贡献而仅按包围盒相交计数的错误性，符合预注册要求。
3. **资源与交付**：
   * 样本预估（`sample_cost.json`：`ckpt 0.195 s`、均帧 `0.313 s`、128 帧预计 `41.18 s`）先于全量执行；全量运行实际墙钟 `41.78 s`（`hole_summary.json`：`wall_sec=41.7752`），远低于 `1800 s` / `45 min` 预算；`output/cross_dataset/oxford_spires/diagnostics/oxf_hole/` 新增文件集为 3 个 JSON、3 个 CSV 与 `examples/` 下 3 张 `1280×240` PNG 及 `manifest.json`（报告自述总计 `528 KiB`，显著低于 `100 MiB` 上限；因只读限制未执行 `du` 命令实测字节数）。
   * 本轮仅在 `cross_dataset/oxford_spires/oxf_hole/` 与 `output/.../diagnostics/oxf_hole/` 新增诊断代码与派生输出，未改动 `forward.cu`、核心 SLAM 源码或添加核心 CLI flag（`code_metrics.py` 输出数值由 Coder 报告，本只读审查未重跑该脚本）。

---

## 二、两项对应门核查（Gate 1 & Gate 2）

| 门项 | 预注册要求 | 实际产物核验结果 | 判定 |
|---|---|---|---|
| **Gate 1（RGB 近黑掩码一致）** | `maxRGB < 8/255`；逐帧 CPU vs 冻结 PNG 掩码 `IoU ≥ 0.80` 至少 `120/128` 帧；空并集单列且不计达标 | `correspondence_gate1_per_frame.csv` 共 128 帧：`125/128` 达标（`IoU ∈ [0.8457, 1.0000]`，中位 `0.9915`，均值 `0.9758`）；`2` 帧空并集（`cam0:1710256714.678258009`、`cam0:1710256876.026369737`）均记 `empty_union=True, gate1_pass=False`，未计入达标；`1` 帧非空未达标（`cam0:1710256705.678379594`：`png_nb=0, cpu_nb=1, union=1, IoU=0.0, cpu_quant_iou=''`），符合 8-bit 量化边界舍入行为（全 128 帧 `rgb_mean_abs_diff_max = 0.000981`，约 `0.25/255`；量化后非空最小 IoU 为 `0.999931`） | **PASS** |
| **Gate 2（解析单测 + 独立训练相机 Alpha 交叉检查）** | 冻结实现解析合成与遮挡样例；首/中/末三张实际训练相机同姿态同 checkpoint 下 `A ≥ 0.5` 掩码 `IoU ≥ 0.90`，不得代作 test alpha | `tests/test_oxf_hole.py` 含 8 项解析与规则单测（静态核对全部断言与 `forward.cu` / 预注册规则一致，且 `oxf_hole_diagnostics.py` 主流程在执行时显式载入并校验 `unit_tests.main() == 0`）；`correspondence_gate2_admitted.csv` 抽检 `admitted_idx = 0, 43, 86`（87 张 `admitted_train.json` 的首/中/末），`ref_alpha_ge05_px`（`72,408 / 76,476 / 70,053`）与 `eval_o2/summary.json` `alpha_ge_0_5_frac × 76,800` 逐像素精确吻合，CPU `A ≥ 0.5` 掩码 `IoU = 1.000000 / 1.000000 / 1.000000`，`alpha_mean_abs_diff ≤ 6.86e-7`，`alpha_max_abs_diff ≤ 1.38e-3`；测试帧的 `A` 与 `n_eff` 均由 CPU 前向独立算出，未以训练相机 alpha 替代 | **PASS** |

* **门控链完整性**：`compute_mechanism_verdict` 明确要求 `gate1_pass and gate2_pass` 才允许计算归因判别，否则强制输出 `verdict='not_measured', status='blocked', attributable=False`。本轮两门均过，机制可归因（`status='measured', attributable=True`）。

---

## 三、分母、互斥分类与敏感性/分层核查

1. **主分母与互斥划分**：
   * 全部 128 帧总像素 `128 × 320 × 240 = 9,830,400`，冻结 PNG 近黑像素（`maxRGB < 8/255`）共 **`2,690,940`**（占总像素 `27.37%`），未丢弃任何未达 Gate 1 的帧。
   * 经 `classify_near_black_pixels` 互斥划分为：`a` 无有效投影（`n_eff == 0`）**`2,092,237`**（`77.75%`）、`b` 有有效投影且 `A < 0.5` **`596,723`**（`22.18%`）、`c` 有有效投影且 `A ≥ 0.5` **`1,980`**（`0.07%`）；三者之和精确等于 `2,690,940`。`a + b = 2,688,960`（`99.93% ≥ 70%`），满足 `coverage-dominated` 规则。
2. **达标帧敏感性**：
   * 被排除的 3 帧（2 帧空并集、1 帧 `png_nb=0` 的量化边界单像素失败）在冻结 PNG 中近黑像素均为 `0`。因此仅保留 Gate-1 达标的 `125` 帧时（总像素 `9,600,000`，近黑面积占比升至 `28.03%`），近黑像素分母及 `a/b/c` 计数、比例和 SSE 份额与全体 128 帧完全一致（`a+b = 99.93%`），两口径均判 `coverage-dominated`，未触发 `mixed/不稳定`。
3. **“多数像素”与“多数误差（SSE）”**：
   * 在冻结 PNG 口径下，128 帧对官方重采样 GT 的总 RGB 平方误差和 `sse_total_png = 4,221,139.02`，近黑区域 `sse_nb_png = 3,387,120.71`（占总 SSE `80.24%`）；其中 `sse_a = 3,058,609.44`（占近黑 SSE `90.30%`）、`sse_b = 328,032.87`（`9.68%`）、`sse_c = 478.40`（`0.01%`），`sse_a + sse_b` 占近黑 SSE `99.99%`、占 128 帧总 SSE `80.23%`。CPU 浮点 RGB 交叉检验结果一致（`sse_nb_cpu = 3,386,992.26`，`a/b/c` 份额 `90.30% / 9.68% / 0.01%`）。“多数像素”与“多数误差”高度一致地集中于未覆盖/低不透明度区域（`a+b`）。
4. **`in23`/`out105` 与距离分层**：
   * `in23`（23 帧，`nb=199,434`，`a+b=99.84%`）与 `out105`（105 帧，`nb=2,491,506`，`a+b=99.93%`）加和精确回落主分母；按 online 度量尺度下最近准入训练相机距离分层：`<2 m`（18 帧，`a+b=99.80%`）、`[2,5) m`（8 帧，`99.99%`）、`[5,10) m`（17 帧，`99.68%`）、`≥10 m`（85 帧，`99.95%`），无空组，全部子组均为 `coverage-dominated`，且近黑面积占比随距离从 `5.84%`（`<2 m`）单调/显著上升至 `35.04%`（`≥10 m`，贡献该组 `84.37%` 的总 SSE）。

---

## 四、结论边界与不可外推项（保留限制）

* **仅解释单一冻结状态**：所有结论仅适用于 `terminal_004450.pth` 在黑背景 `[0,0,0]` 下渲染的 128 张预测图中的近黑区域（`maxRGB < 8/255`），`c` 类仅作为高累计不透明度近黑代理；本诊断不改动任何训练代码、不提升任何画质指标，不构成 G7 目标 PASS。
* **非近黑与域差异仍未测**：全图剩余 `72.63%` 的非近黑像素（占 128 帧总 SSE 的 `19.76%`）以及 raw virtual320 与官方 processed GT 之间的光度域差异不在本卡归因范围内（`OXF-DOMAIN` 原光度归因保持 `not_measured`）。
* **近黑的直接机制与上游根因区分**：本轮实证了近黑预测几乎完全由“无有效投影（`a`, `77.75%`）或低累计不透明度（`b`, `22.18%`）”直接造成，而非高不透明度黑块（`c`, `0.07%`）；至于低覆盖是由训练相机准入过早截断（`B0`/`B1` 拟检）还是局部几何/致密化不足引起，需在后续对应实验卡中单独检验，不能由本卡单独归因。
* **流程备注（非技术阻断）**：报告记录 Coder 在交互会话执行，未改动核心代码与 flag；本独审为只读静态核查，未在本地重新执行脚本。

## 最终独审裁定

* **`OXF-HOLE`：接收（ACCEPT）**，允许推进后续结案登记与 `B0` 独立审批决策；无需代码或数据返修。
