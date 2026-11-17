> 主Planner转录/迁移注（2026-11-17 UTC）：以下初审response正文原样保留，含当时active dossier路径与初审解释。返修后的单位/时间覆盖更正及最终accept_with_limits见[独立Codex定点关闭](oxf_entry_review_codex_close.md)；实际Gemini初审＋独立Codex替代点闭，不冒称Gemini复审。dossier已移至[closed](../../research/experiments/closed/OXF-ENTRY/meta.md)。
---

# OXF-ENTRY（O-2 真实执行与单次补偿阶段）独立科学审查报告

- **审查角色**：独立科学 Reviewer（只读审查，`read_only=true`，未参与本轮设计或代码实现）
- **实际执行模型与 CLI 身份**：OpenCode CLI 独立会话，实际模型为 Go 订阅通道 `opencode-go/gemini-4-argon`（Session 对应 `job_1794903952006_3yhvwj` 的唯一有限续接）。如实记录：此前 AGY 代理（`job_1794896744449_4em63p` / `job_1794896804971_qarfb3`）因工具 CLI `argv` 解析错误（exit 2）不可用；前序 OpenCode `Gemini 3.8 Flash`（`job_1794903351366_23hx3x`）因 Models 余额不足（HTTP 402，0 工具调用）未形成审查意见。本次审查不冒称 Antigravity 或 Gemini 3.8 Flash。
- **审查对象**：
  - 合同与边界：`AGENTS.md`、`research/protocol.md`、`plan.md` `[OXF-ENTRY]`、`docs/graduation/oxf_entry_prereg.md`（含 2026-11-17 UTC 唯一补偿增补）、`research/decisions.md` `[DEC-007]/[DEC-008]`、`research/experiments/active/OXF-ENTRY/meta.md`、`docs/arch/oxf_entry_landing.md`；
  - 执行报告：`docs/graduation/oxford_user_entry_run_report.md`（重点 §0、§5、§10）；
  - 真实产物目录：`ATT = output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1` 及原运行目录 `output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8`。

---

## 一、总体裁定（Verdict）

- **当前裁定**：**`request_changes`（仅限原 Coder 的最小 CPU 代码修复与账本/报告文书口径修正；闭合后转为 `accept_with_limits`）**。
- **核心结论**：
  1. **测量有效性（有条件可引用）**：本轮唯一补偿训练导出的终端模型（`terminal_004450.pth`，$N=423,142$）、128 帧官方 cam0 NVS 评测（`in=23, out=105`）、render-only FPS 计时与 87 个实际准入训练视角的独立 TLS expected-depth 表面几何评估，**均为真实执行产物，无伪造或测试集拟参，在附加明确边界的前提下可作为单 seed 受限基线读数引用**。
  2. **不可直接 PASS 的阻断项（仅需 CPU/文书返修，严禁重跑 CUDA）**：
     - **优化步数口径缺失/混用**：报告 §10 与 `phase_ledger.json` 仅报 checkpoint 迭代号 `4450`（并把旧中断阶段 `optimizer_completed` 误写为 `2145`），未从 R4 事件流复算真实唯一 `optimizer_completed`（实测补偿阶段为 **4435**，另含 `skip=14`、`cancelled=1`；旧中断阶段 SQLite 实测为 **2139**，另含 `skip=6`）。
     - **R4 收尾 TypeError 与参与者归属缺失**：checkpoint 保存后 `utils/tmr_flow.py:522` 因 4435 条 `optimizer_completed` 的 `participant_occurrence_ids` 均为 `[null]` 触发 `TypeError` 并由 guard 在 `169.933 s` 触发 hard stop（exit 124），**不能表述为训练进程正常退出成功**，且跨事件单步输入归属/守恒必须记为 `unknown/insufficient`。
     - **预算账本精度与上界口径瑕疵**：`phase_ledger.json` 将 wrapper 粗取整 `171.0 s` 混作 guard 真实耗时（实为 `169.93316556 s < 170 s`），并将旧中断阶段 `76.0 s` 称为严格 upper bound（实际全进程组精确退出时刻未知，应以保守硬上限 `170 s` 给出一阶充分上界 `170 + 169.933 + 13.237 = 353.170 s < 430 s`）。
     - **排他性结论越界**：报告 §10.6 声称低 PSNR（9.508 dB）“not a bug artefact”属缺乏消融支撑的排他性定性，须降格为受限观测描述。

---

## 二、四项分项审查判定与证据核查

### 审查项 1：输入、坐标链、相机域与独立 TLS 几何
- **判定**：**支持受限几何与渲染域测量（`supported_with_limits`）**；数学/接口合同闭合，但不能将接口自洽外推为物理几何高精度或跨光度域可比。
- **核查事实与证据**：
  1. **统一 `virtual320` 渲染域与双 K 同射线映射**：
     - 训练与评测渲染均固定在 `320×240`、整数 OpenCV 像素中心约定 `K = diag(160, 160, 1) + cx=159.5, cy=119.5`（见 `train_console.log:11-19, 57, 62` 与 `oxford_eval_run.py:38-43, 147-194`）。
     - 9 射线解析投影核验（`preflight.json`）：与 global8 实际桥接 `pinhole_oxford_320x240.yaml`（699 系内参 + OpenCV 整数目标像素索引）的 remap 最大偏差为 $2.87\times 10^{-5}\text{ px} \le 0.5\text{ px}$，往返重投影误差 $1.53\times 10^{-5}\text{ px}$；官方 processed PINHOLE（`1000×534`）9 射线往返误差 $0\text{ px}$、128 帧有效域覆盖率均为 `1.0`。报告如实披露了旧归档 `sensor.yaml + 0.5` 网格与实际桥接存在最高 `3.221 px` 差异且未在评测中混用。
     - 修复后的 `_render_rgb` 完整提取 `(3, H, W)` 三通道张量并 clamp 至 `[0, 1]`（消除了此前 `rets['render'][0]` 丢弃双通道的缺陷）。
  2. **Sim(3) 相机位姿刚体保持与训练侧独立拟合**：
     - `eval_prep/admitted_train.json` 从真实训练 `frame_identity_probe.jsonl` 提取 **87** 个唯一准入训练相机（`duplicates=0, official_test_excluded=0`）。
     - `eval_prep/references.json` 仅用准入训练相机拟合：
       - `official_to_online`（Sim3）：匹配 `transforms_train.json` 中非留出 cam0 训练帧 $n=9$（容差 `0.05 s`），尺度 $s = 10.497583$，位置 RMS $0.0424\text{ m}$，旋转中位残差 $0.473^\circ$（p90 $1.338^\circ$）。`oxford_eval_run.py:_pose_w2c` 仅将 $s$ 作用于相机中心平移（$t_{\text{online}} = s R_{\text{gauge}} t_{\text{cam}} + t_{\text{gauge}}$），相机旋转 $R_{\text{online}} = R_{\text{gauge}} R_{\text{cam}}$ 严格保持 $SO(3)$ 正交且校验 $|\det(R)-1|\le 10^{-5}$。
       - `colmap_to_online`（Sim3 cross-check）：匹配 $n=12$，$s = 12.449189$，旋转中位残差 $0.582^\circ$，仅作交叉核对，未用于官方 NVS 评测相机（二者存在数据集级 gauge 差异 $s\approx 1.186$）。
       - `online_to_tls`（刚体 $s\equiv 1.0$）：经 `T_cl / T_il` 外参链还原 87 个训练时刻 `T_wi` 机体位置与独立 GT 轨迹刚体对齐，匹配 $n=87$（中位 $|\Delta t|=0.0\text{ s}$），位置 RMS $0.02715\text{ m}$（中位 $0.02312\text{ m}$，最大 $0.05012\text{ m}$）；相机中心直接拟合作为敏感性对照（RMS $0.04081\text{ m}$）单列。
  3. **独立 TLS 深度表面评估链**：
     - 导出 87 个实际准入训练相机的 `surf_depth`（expected depth, `depth_ratio=0`）与 `rend_alpha`，**未使用 Gaussian 中心替代渲染表面**。
     - 严格执行预设过滤（`stride=2, alpha >= 0.5, depth in [0.3, 60.0] m`）：反投影在线表面点 `1,598,382` $\to$ 冻结 140s 训练侧 GT 轨迹 25m 公共 ROI（`3643` 行，`1710256665.029–1710256804.977`）裁剪后 `1,583,113` $\to$ `0.02 m` 体素下采样后 **`1,565,845`** 点，与同 ROI/体素 TLS 参考云 **`28,718,341`** 点计算双向最近邻距离（单位：米，非平方）：
       - `accuracy_m`（recon$\to$TLS）：均值 **`0.379762 m`**（中位 `0.083636 m`，p95 `2.080542 m`）
       - `completeness_m`（TLS$\to$recon）：均值 **`1.538752 m`**（中位 `0.248668 m`，p95 `8.527728 m`）
       - `chamfer_mean_m`：**`0.959257 m`**
       - `@0.05 m`：P `0.324427` / R `0.103326` / **F1 `0.156734`**（matched `508,003`）
       - `@0.10 m`：P `0.561766` / R `0.263503` / **F1 `0.358736`**（matched `879,639`）
- **重要科学限制（评审发现）**：
  1. **光度域不可比**：可视化对比图（`contactsheet_raw_recorded_official.png` 与 `gt_render_absdiff_4frames.png`）清晰证实，global8 录制的 raw/virtual320 图像存在明显偏绿（raw 传感器未白平衡色偏），而官方 processed NVS 图像经过未知 ISP/白平衡处理。训练用 raw/virtual320 颜色，评测对比 official processed GT，存在系统性跨域色偏。但这**不影响**纯几何的独立 TLS 评估分支。
  2. **时空覆盖不匹配（关键物理事实）**：CPU 核查 `per_image.csv` 128 帧时间戳发现，本轮训练实际消费源水位止于 `1710256803.077 s`（137.698 s）。在官方 23 帧 `in` 中，前 15 帧落在训练已见时间窗内（`<=1710256803.08`，均值 PSNR `13.332 dB`），后 8 帧落在 `1710256811.5–1710256876.0`（均值 PSNR `10.927 dB`）；而**全部 105 帧 `out` 的时间戳均在 `1710256877.826–1710257019.725`**（即序列起算 `212.8 s–354.7 s`，完全处于 140 s bag 录制与训练建图轨迹时空范围之外！）。这直接解释了为何 `out` 集 PSNR 仅 `8.854 dB` 且画面大面积为空/未建图区域，以及为何 `official_to_online` 仅在 137.7 s 内匹配到 9 个官方训练帧（覆盖范围 `3.52×5.35×5.63 m`）。报告必须明确说明这一时空覆盖边界，不得将其笼统归结为“算法泛化跌幅”。

---

### 审查项 2：数值指标、渲染计时与有效优化事件复算
- **判定**：**渲染指标与 FPS 复算一致（`supported`）；优化完成步数存在口径偏差，须返修（`request_changes`）**。
- **核查事实与证据**：
  1. **128 帧 NVS 指标独立复算**：
     - CPU 逐行复算 `eval_o2/per_image.csv`（128 行，`in=23, out=105`，无缺失帧，每帧有效元素 `n_elements = 3 × 320 × 240 = 230,400`），与 `summary.json` 小数点后 7 位完全一致：
       - `in`（23）：PSNR mean **`12.4952749 dB`** / median **`11.4553794 dB`** / pooled **`11.1010920 dB`**；strict SSIM **`0.4919168`**；LPIPS-VGG **`0.5543062`**。
       - `out`（105）：PSNR mean **`8.8539183 dB`** / median **`7.8227200 dB`** / pooled **`8.0277563 dB`**；strict SSIM **`0.2393201`**；LPIPS-VGG **`0.6419698`**。
       - `all`（128）：PSNR mean **`9.5082246 dB`** / median **`8.2435820 dB`** / pooled **`8.4427787 dB`**；strict SSIM **`0.2847086`**；LPIPS-VGG **`0.6262178`**。
  2. **渲染计时与分项拆解**：
     - 5 帧 warmup（`1.742449 s`）不计入评分与 FPS；128 帧逐帧同步 CUDA event 总耗时 $\sum \Delta t_{\text{event}} = 0.720566655\text{ s}$，对应 `render_fps_events` = **`177.637973 FPS`**；同步 host 渲染耗时 `0.729922623 s`，对应 `render_fps_host` = **`175.361053 FPS`**。
     - 非渲染开销单列且未混入分母：`image_load_camera_sec = 1.902691 s`、`metric_sec = 2.588456 s`、`d2h_sec = 0.027216 s`、`write_png_sec = 2.358052 s`、`admitted_export_sec = 0.710366 s`（87 帧深度导出），评测总进程耗时 `10.079432 s`（guard 墙钟 `13.237155 s`）。
     - **边界**：该 `177.64 / 175.36 FPS` 仅为离线静态 checkpoint（$N=423,142$, SH3, $320\times 240$）的 **render-only 吞吐率**，绝不代表在线 SLAM 全流程帧率或前后端并发实时性。
  3. **真实 `optimizer_completed` 复算（报告与账本必须修正）**：
     - **补偿训练阶段（`ATT/r4/events.jsonl`）**：总事件 45,267 条。其中 `optimizer_submit_request = 4450`，第 4450 步在 stopgate 关闭时触发 `optimizer_submit_cancelled = 1`；实际提交并完成同步的步数为 `optimizer_step_submitted = optimizer_step_verified = optimizer_sync_completed = 4449`；其中 `skip = 14`（原因均为 `nonfinite_or_no_effective_gradient`），故**真实唯一 `optimizer_completed` 数量为 `4435`**（`rgb_update_seq` 为 `1..4435`），首末单调时间跨度为 `(17334378480800 - 17175251367892) ns = 159.127113 s`，真实有效优化事件率为 **`27.870800 events/s`**。报告 §10.3 与 `phase_ledger.json` 不能将 checkpoint 文件名迭代号 `4450`（或 `terminal/manifest.json` 的 `rgb_update_seq=4449`）直接当作有效完成步数。
     - **旧中断训练阶段（`root/r4/events.sqlite3`）**：SQLite 实测 `optimizer_step_submitted = 2145`，但其中包含 `skip = 6`，**真实 `optimizer_completed` 为 `2139`**（而非 `phase_ledger.json` 第 14 行所写的 `2145`）。

---

### 审查项 3：Held-out 留出集与未来信息因果隔离
- **判定**：**UID 级 held-out 留出隔离与 1x 处理壁钟因果释放支持（`supported`）；R4 单步 occurrence 追踪链缺失（`participant_occurrence_ids=[null]`），跨事件细粒度归属与守恒为 `unknown/insufficient`（`supported_with_limits`）**。
- **核查事实与证据**：
  1. **留出集（in23 / out105）零泄漏核查**：
     - 源头层（global8 `replay/`）：`replay_inventory_check.json` 与 `manifest.jsonl` 共 2582 关键帧 + 1461 点云 = 4043 事件，在录制入口已拒收 14 帧官方 test 图像、1 帧 held-out 彩云及 2596 帧无颜色点云（整云拒绝，无灰色回退），录制库内官方 `in/out` 记录数为 **0**。
     - 发射与训练消费层（补偿运行）：`train_console.log:1560` 发射器释放 `released=3966`（`kf=2531, clouds=1435, drop=0`）。`ATT/frame_identity_probe.jsonl` 记录 `frame (split=train) = 87`、`drop = 2442`，无任何 `in/out/test` 进入训练窗口。
     - 历史回放池（`ATT/history_replay_log.csv`）：4450 行抽样记录中，涉及的全部唯一 `uid` 共 87 个，经脚本比对**100% 属于 `admitted_train.json` 中的 87 个合法训练帧**，与 `official_cam0_split.json` 的 `in(23) ∪ out(105)` 交集为空（`False`）。
     - 结论：前端桥接曾见到并丢弃 test 帧，**不等同于**后端 RGB/点云训练泄漏；后端 bootstrap、着色、sliding window、history replay 与评测前坐标拟合均未接触任何 `in/out` 样本。
  2. **因果水位与未知项诚实披露**：
     - 运行时 `mark_ready()` 在首帧训练相机与首个点云 bootstrap（1223 点）完成后触发（`ready_wall=1794901771.902613`），随后按已录 `recv_ts` 壁钟间隔 1x 释放，无未来预读、无倍率压缩。终端水位 `consumed_progress_max = 137.6984055 s < 140.0 s`（`cloud:admitted=1428, rgb:admitted=2529`）。
     - 点云在 global8 入口处的严格 `recv_mono` 未保存，manifest 原写入序存在 22 对逆序并按 `recv_ts` 重排；因此严格包到达序与前后端并发实时性均如实记为 **unknown**。
  3. **关于 `participant_occurrence_ids=[null]` 的独立科学裁定**：
     - 在 `ATT/r4/events.jsonl` 中，4435 条 `optimizer_completed` 的 `participant_occurrence_ids` 全部为 `[null]`（因 Oxford 因果回放适配器未注入桥接级 `flow_occurrence_id`）。
     - **对隔离结论的影响**：这**不构成** held-out 泄漏证据（因为源库 4043 事件、probe 87 帧与 history replay 87 个 UID 已在数据集身份层证明无 test 帧存在），不能将 nullable attribution 误判为测试集污染。
     - **对 R4 审计结论的限制**：由于 `participant_occurrence_ids` 为 `[null]`，R4 `flow_integrity` 无法建立“单次优化步 $\leftrightarrow$ 具体桥接接收事件（occurrence）”的端到端闭合守恒链。因此，**单步优化完成计数（4435）与帧级 UID 准入隔离（87 帧全为 train）可被独立支持**，但 **R4 跨阶段 occurrence 级归属与流量守恒必须裁定为 `unknown / insufficient`**，严禁在后续 CPU 修复中用 `0`、帧 UID 或合成字符串回填历史日志来伪造守恒通过。

---

### 审查项 4：预算总账、事前冻结、失败/异常账本与结论强度边界
- **判定**：**真实 CUDA 消耗未超 430s 补偿上限（`supported`）；但 `phase_ledger.json` 与报告 §10 存在两处账本口径失准及两处定性表述越界，须返修（`request_changes`）**。
- **核查事实与证据**：
  1. **事前冻结与失败总账完整性**：
     - 评测前冻结清单 `eval_prep/eval_input_freeze.json`（`07:53:55Z`）早于有效评测启动（`07:54:46Z`），记录了文件大小与 mtime（未做全量 hash，符合指令）。
     - 3 次 pre-CUDA 启动失败均发生在 CUDA 初始化前（0 GPU 消耗）且已留痕：训练 2 次（`1.ros_distro.sh: ROS_DISTRO unbound`、`10.roslaunch.sh: ROS_MASTER_URI unbound`）与评测 1 次（`attempts/20261117T_precuda_env1`：`scene/__init__.py` 缺 `rospy`，`torch.cuda.is_initialized()=False`）。通过仅在 `source` 外部环境块前后包裹 `set +u / set -u` 修复，符合最小改动原则。
  2. **两个真实账本差异的核实与裁定**：
     - **差异 A（补偿训练耗时 `169.933 s` vs `171.0 s`）**：
       - `ATT/governance/guard_status.json` 实测单调时钟：`started_monotonic = 17168.567146992 s`，`group_exit_monotonic = 17338.500290723 s`，`hard_deadline_monotonic = 17338.567146992 s`，**真实受控进程组耗时 `elapsed_sec = 169.93316556199716 s < 170.0 s`**，`post_hard_overrun_sec = 0.0`。
       - `phase_ledger.json` 中的 `171.0 s`（`1794901935 - 1794901764`）是外层 shell wrapper 的秒级粗取整墙钟。**裁定**：CUDA 子进程组真实运行严格遵守了 `launch+170 s` 硬上限；账本与报告必须将 **guard 精确单调耗时 `169.933 s`** 与 **wrapper 粗墙钟 `171 s`** 分列，不得抹除任一数字，也不得将 `169.933 s` 误写成超限 `171 s`。
     - **差异 B（旧中断阶段时长 unknown 与累计预算口径）**：
       - 第一次 O-2 训练被主 Planner 误取消（exit 143，责任在 Planner 干预而非算法/guard，CPU 核实原目录无 `model/*.pth`）。其 `started_wall = 1794900480.480843`、`ready_wall = 1794900486.9862566`、最后日志 `1794900556.330048`（活动约 `75.849 s`），但原 `guard_status.json` 停留在 `state: "ready"`，`group_exit_monotonic_sec: null`。
       - **裁定**：由于缺乏 guard 终态记录，`75.849 s` 只是观测到的活动下界，**`phase_ledger.json` 将 `76.0 s` 称为全进程组退出的“upper bound（上界）”在证据上不充分，连带 `260.237 s` 不能作为严格证明的精确累计总和**。同时，主 Planner 在 `07:30:38 UTC`（早于旧 guard 硬上限 `1794900650.48` 即 `07:30:50.48 UTC`）已核实无残留训练进程，故旧阶段真实存续时间严格 $\le 170\text{ s}$。正确且严密的账本表述应为：
         - **观测活动参考值（非精确退出总账）**：`~75.849 s (old active) + 169.933 s (comp guard) + 13.237 s (eval guard) ≈ 259.019 s`（若按 wrapper 粗计为 `~260.2 s`）；
         - **严格保守上界（Conservative Upper Bound）**：按旧阶段硬上限 `170.0 s` 计，**`170.0 + 169.933166 + 13.237155 = 353.170320 s ≤ 430.0 s`**（若补偿按 wrapper `171 s` 计则为 `354.237 s ≤ 430.0 s`）。两种保守口径均严格满足用户批准的“最多 3 CUDA 阶段、累计上限 430 秒”（DEC-008）。
  3. **训练终态性质与报告 §10.6 结论强度修正**：
     - 补偿训练在 `1794901933.905806` 成功写出 `terminal_004450.pth`，随后在 `1794901934.05+` 执行 `r4_flow.close()` 时因 `flow_integrity` 的 `NoneType + str` 崩溃，最终由 guard 在 `1794901935.358844` 触发 `hard_limit_launch_plus_170s` 并以 `exit_code=124` 收割进程组。因此，**checkpoint 真实有效，但训练进程本身属于“checkpoint 保存后因遥测缺陷异常崩溃并由 guard 硬超时收尾（rc=124）”，绝不能写成正常退出成功**。
     - 报告 §10.6 称 9.5 dB 结果“not a bug artefact”缺乏对照消融支持。在存在（a）raw 偏绿 vs official processed 白平衡跨域色偏、（b）`out` 105 帧完全落在 137.7 s 建图时间窗之外、（c）在线日志存在多次 `Drop outlier pose: step=12.67m / 13.75m / 14.72m`（`train_console.log:1486, 1552, 1555`）的情况下，只能如实报告该读数为当前配置与部分源水位下的真实测量值，不能下达排他性的“无实现缺陷/纯算法固有上限”结论。

---

## 三、测量可引用范围与不可引用主张边界

| 类别 | 可引用内容（须附带限定条件） | 严禁引用的主张 / 必须撤回的表述 |
|---|---|---|
| **训练完成与资源** | 唯一补偿训练达到源水位 **`137.698406 s`**（相对 140 s 目标为 **partial**），保存终端模型 `terminal_004450.pth`（`423,142` 个 2D 高斯），准入唯一训练关键帧 **87** 帧；R4 实测唯一 `optimizer_completed = 4435`（另 `skip=14, cancelled=1`），有效优化率 **`27.871 events/s`**；guard 实测耗时 **`169.933 s`**（外层 wrapper 粗计 `171 s`）。 | 严禁把 `4450` 当作实际完成的优化更新次数；严禁将 `rc=124` + post-checkpoint `TypeError` 表述为“训练进程正常退出成功”；严禁把旧中断阶段 `2145` raw iter 当作 `2139` `optimizer_completed`。 |
| **NVS 质量（G7）** | 统一 `virtual320`（`320×240, K=160,160,159.5,119.5`）下官方 cam0 128 帧完整留出评测：`in(23)` PSNR **`12.495 dB`** / strict SSIM **`0.4919`** / LPIPS **`0.5543`**；`out(105)` PSNR **`8.854 dB`** / strict SSIM **`0.2393`** / LPIPS **`0.6420`**；`all(128)` PSNR **`9.508 dB`** / strict SSIM **`0.2847`** / LPIPS **`0.6262`**。 | 严禁声称达到 G10（`≈22 dB`）或原开题目标（`>30 dB / SSIM > 0.9`）；严禁声称 SOTA、多 seed 稳定性或动态场景泛化；严禁跨光度域与官方原尺寸/色彩平衡离线结果直接宣称优劣；严禁断言低 PSNR“已证明无实现/前端位姿缺陷（not a bug artefact）”。 |
| **渲染帧率（G7）** | 离线独立评测（5 warmup 排除，逐帧同步）render-only FPS：CUDA event **`177.638 FPS`**、host **`175.361 FPS`**（N=423,142, SH3, 320×240）。 | 严禁将该数字称为在线 SLAM 全流程 FPS（`≥30 FPS` 目标仍为 `not_measured`）或前后端并发实时速度。 |
| **独立 TLS 几何（G5）** | 87 个准入训练相机 expected-depth 反投影表面（`1,565,845` 体素点 vs TLS `28,718,341` 点，25 m 公共 ROI，scale=1 刚体对齐）：Accuracy **`0.379762 m`**、Completeness **`1.538752 m`**、Chamfer **`0.959257 m`**、F1@5cm **`0.156734`**、F1@10cm **`0.358736`**。 | 严禁将其升级为法向正则（TB-N1/N2）在 Oxford 上的独立几何因果收益证明（本轮无开/关法向消融，且未导出法向图）。 |
| **因果隔离与预算（G6）** | 录制库、发射器、训练窗口、history replay（87 UID）与参考拟合对官方 `in23/out105` 零泄漏；3 阶段累计 CUDA 保守上界 **`353.170 s ≤ 430.0 s`**（观测活动参考和约 `259.02 s`）。 | 严禁声称点云具备严格入口 `recv_mono` 保序；严禁声称 R4 occurrence 级单步参与归属/流量守恒已验证通过（实为 `[null]` / `unknown`）；严禁将旧阶段 `76 s` 与累计 `260.237 s` 称为严格证明的精确全组退出时长。 |

---

## 四、最小返修清单（无新 CUDA / 无新实验，交原 Owner 一次收口）

1. **R4 缺身份容错与评估收口（Owner：Coder，遵循 Architect 已交落点，纯 CPU）**：
   - 在 `utils/tmr_flow.py`（实验副本及同构 root）中修复 `participant_occurrence_ids` 含 `None` 时的 `flow_integrity` 拼接崩溃，将缺失 occurrence 的跨事件归属与守恒显式记为 `unknown/insufficient`（严禁将 `None` 合并为同一实体或用 `0`/UID 伪造守恒 pass），保留已验证的 `optimizer_completed = 4435` 计数；在只读拷贝/fixture 上完成 CPU 回归测试，**不修改 `ATT/r4/events.jsonl` 原始历史文件**。
2. **`ATT/phase_ledger.json` 口径修正（Owner：Coder，纯文书/JSON）**：
   - `old_phase_reconstruction`：将 `optimizer_completed` 从 `2145` 更正为 SQLite 实测值 **`2139`**（保留 `raw_iter: 2145, skip: 6`）；将 `settled_charge_sec: 76.0` 的说明从“upper bound”修正为“observed console activity reference (~75.85 s); true group exit monotonic unknown; conservative hard-cap bound is 170.0 s”。
   - `compensation_train` 与 `results.train_guard`：并列记录 `guard_elapsed_sec: 169.93316556199716`（`< 170 s` 硬上限）与 `wrapper_wall_sec_coarse: 171.0`，并补齐补偿训练实测 `optimizer_completed: 4435`（`submitted: 4449, skip: 14, cancelled: 1, checkpoint_iter: 4450, effective_rate_hz: 27.8708`）。
   - `results` 累计 CUDA 预算：并列给出 `cumulative_cuda_observed_active_ref_sec: 259.019`（或 wrapper 口径 `260.237`）与 **严格保守上界 `cumulative_cuda_conservative_upper_bound_sec: 353.17032`（wrapper 口径 `354.237`）$\le 430$**。
3. **执行报告 `docs/graduation/oxford_user_entry_run_report.md` §10 修正（Owner：Coder / Doc Editor）**：
   - 同步修正 §10.1 / §10.3 / §10.6 中的 `optimizer_completed`（旧 `2139`、补偿 `4435`）、guard `169.933 s` vs wrapper `171 s`、保守累计上界 `353.170 s < 430 s`；
   - 明确写出 `out(105)` 全部位于 `1710256877.8 s` 之后（超出 137.7 s 训练消费水位与 140 s 录制段）的时空覆盖事实；
   - 删除 §10.6 中“not a bug artefact”这一排他性断言，改为客观陈述实测读数及其已知限制（partial 水位、跨域色偏、未见轨迹段、单 seed、post-checkpoint R4 TypeError）。