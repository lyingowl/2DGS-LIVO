# OXF-FULL-B1-R1独立审查归档

2026-11-19 UTC。独立Antigravity gemini-4-hydrogen-high通道80921 exit0。审查输入时点尚未包含后到的eval_prepare梯度候选/b1-fit及eval_run参数声明；[Architect checkpoint](../arch/oxf_full_b1_r1_checkpoint.md)已补录实物，仍未完成端到端验证。原文“未交付名册契约”按当时输入理解，不改写为当前没有候选代码。结论CPU_HOLD/GPU_NO_GO保留。以下原文存档，不构成工作树回退指令。

以下为基于随附材料生成的**可归档独立评审全文**（全程仅依据随附材料，未调用任何工具、未修改任何文件）。

---

# OXF-FULL-B1-R1 GPU 放行前独立评审：CPU 停止裁定

- **评审对象**：`OXF-FULL-B1-R1`（2026-11-19 UTC，approved GPU preregistration + Architect landing + 补充评测阻断门）
- **评审结论**：**`CPU_HOLD / GPU_NO_GO`（必须停在 CPU，不放行 GPU）**
- **当前 CUDA 预算占用**：**`0 / 2` 触 CUDA 阶段**（两位独立 Coder 均未触 CUDA，已批 `480 s + 180 s = 660 s`、不自动补跑的完整预算尚未消耗）

---

## 1. 裁定结论：为什么必须停在 CPU

按已批 preregistration 与 Architect landing（含补充阻断门），在以下前提完成并经交接核验前，**禁止启动 GPU**：
1. 必须具备**可执行评测链**及**真实 optimizer participant roster 提取契约**，且先在 CPU 完成验证与只读取证，明确**“不启动 GPU 来探查该缺口”**。
2. 当前两位独立 Coder 均以 **超时 `exit 3`** 结束，仅交付 `prepare`、`train`、`watchdog` 与 `TLS 准备`，**未交付可执行评测**，也**未交付真实 optimizer participant roster 提取契约**。
3. 本轮 GPU 预算严格锁定为单次 **训练 launch→exit ≤ 480 s + 独立评测 ≤ 180 s = 合计 ≤ 660 s / ≤ 2 个触 CUDA 阶段（含失败且不自动补跑）**。在评测入口与 roster 提取尚未可执行、尚未在 CPU 闭环的情况下放行 GPU，即便训练跑通也无法产出符合合同的 train-only 配准、支持率与几何指标，将直接浪费不可补跑的唯一 GPU 窗口。

因此，当前唯一合规裁定为：**停在 CPU，回退补齐最小证据后再提请放行**。

---

## 2. 现状与证据边界核对

### 2.1 现有交付与缺口对照

| 项目 | 当前状态 | 合同要求与阻断性质 |
| --- | --- | --- |
| CUDA 执行 | 两位 Coder 均未触 CUDA | 未消耗 `480 + 180 = 660 s`（≤2 阶段）预算 |
| `prepare` / `train` / `watchdog` / `TLS 准备` | 已有部分交付（Coder `exit 3` 前提交） | 仍须逐项对照 Launch-ready 门禁完成核验（见第 3 节） |
| **可执行评测链** | **未交付（阻断）** | GPU 前必须具备可运行的 B1 opt-in 评测入口 |
| **真实 optimizer participant roster 提取契约** | **未交付（阻断）** | GPU 前必须具备可验证的真实梯度参与相机关联与去重契约 |

### 2.2 `128` 限制、`249` 候选与 `128 NVS` 分母的口径厘清

当前评测代码中同时存在三处针对**训练深度相机输入**的硬限制，均与 B1 实际需要处理的新链不兼容：
- `cross_dataset/oxford_spires/oxford_eval_prepare.py::admitted_from_probe`：硬编码旧 global8 `REPLAY`，按 `event=frame`（probe 的 train admission / 图像 MD5 去重）构造名单，**不是实际完成梯度的相机**，且在 `entries > 128` 时报错退出。
- `oxford_eval_run.py:447` 与 `oxford_eval_geometry.py:68`：各自存在独立的 `> 128` 拒绝逻辑（前者输出 `budget_cap: 128`）。

须严格区分三个不同概念，避免误用或混算：
1. **旧代码 `128` 上限**：属于**训练深度相机 / 导出渲染阶段**在旧 global8 路径下的容量限制。
2. **官方 `128 NVS` 分母**：指官方留出与评测视图集合（`in23 + out105 = all128`），用于 NVS 指标（PSNR/SSIM/LPIPS/近黑面积）报告。**放开 B1 训练深度相机 `>128` 限制，绝不改变 `128 NVS` 官方评测分母。**
3. **`CPU-FIX` 的 `249` 候选**：仅是 CPU trace 阶段的候选统计，**既不是本次真实梯度相机数量，也不能作为预先替代分母**。

### 2.3 `participant_occurrence_ids` 的证据中性原则

根据当前核查事实：**实际 producer 中确实存在 `participant_occurrence_ids` 字段，且在历史旧运行中该字段曾记录为 `None`**。对此必须严守两条证据边界，不得做双向跳跃推断：
- **不可直接判新链失效**：不能仅因历史上旧运行曾为 `None` 或仅看到字段定义，就断定当前 CPU-FIX B1 工作副本链路的 producer 仍无法输出有效身份。
- **亦不可视为已验证**：在尚未对当前 CPU-FIX B1 实际 producer 路径完成只读验证并确认其能给出非空、无歧义的身份之前，不能假定真实梯度 roster 提取链路已经成立，更不能留待 GPU 阶段再去探测。

---

## 3. 放行 GPU 前还差的最小证据

在不动核心科学合同、不触 CUDA 的前提下，只需补齐以下 **4 项最小 CPU 证据**：

### 证据 E1：当前 producer `participant_occurrence_ids` 供应能力的只读核验（决定是否需要修链）
- **最小动作**：针对由 `cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py` 组装的当前 CPU-FIX B1 实际入口与真实训练事件链路，执行**不触 CUDA 的只读 / CPU 核验**（不依赖不存在的未来 GPU 梯度记录预断）。
- **核验输出**：明确回答当前 producer 在 optimizer 完成事件中是否实际写入非 `None` 的 `participant_occurrence_ids`，以及该身份能否无歧义关联到 `train UID`、时间戳、FIX replay 图像与 pose。
- **分支门禁**：
  - 若能稳定提供且可闭环关联 → 直接进入 E2；
  - 若仍为 `None`、缺失或存在无法消歧的冲突 → **继续停在 CPU**，按相关 landing 与独立审查流程修复 producer（或明确触发 `not_measured` 预案并由 Architect/Planner 裁定），**绝不启动 GPU 探查**。

### 证据 E2：B1 opt-in 真实梯度 roster 提取契约与 `>128` 可执行评测链
- **最小动作**：保留现有命令、默认 global8 `REPLAY`、`event=frame` admission 语义与 `128` 上限不变；新增明确的 **B1 opt-in / 独立评测入口**：
  1. 显式绑定 FIX replay（`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`）与本次真实 optimizer 完成事件来源，拒绝混用旧 replay、拒绝以 selection/admission/`249` 候选或空 `participant` 冒充梯度相机。
  2. 构造去重后的完整实际梯度 roster，并记录**总事件数、可关联数、唯一相机数、缺失/冲突数**；对 roster 中每个 UID 按官方 split 核验必须为 `train`，拒绝 `held-out / unknown`。
  3. 解除 `admitted_from_probe`、`oxford_eval_run.py:447`、`oxford_eval_geometry.py:68` 对 **B1 opt-in 路径**的 `128` 训练深度相机截断（允许完整 `>128` 实际梯度分母导出深度/alpha/K/pose，并在 geometry 消费时逐条核对 manifest 索引，不静默截断、不取子集、不仅改显示用 `budget_cap`）。
  4. 显式实现并隔离两种 ROI 口径：**固定 140 s / 25 m ROI**（沿用 `_roi_meta()` 与 `reference_trajectory_140s.npy`，标明旧区域可比分析）与**全窗 25 m ROI**（预先规定、独立于预测、匹配本次窗口的 GT 轨迹，若 GT/ROI 或配准不足则记 `not_measured`）。
  5. 确认整个评测阶段（含渲染、Sim3/刚体拟合、深度导出与 TLS）及所有子进程处于 `oxford_guard.py --hard-sec 180 --work-sec 0` 可控进程组内，且耗时/空间在单次 180 s CUDA 阶段预算下可行（若完整导出在预算内不可行，对应 TLS 记 `not_measured`，不另起 CUDA 阶段）。

### 证据 E3：Architect 指定的 8 项 CPU Fixture 钉住测试与可执行 Dry-Run
提交可直接复现的 CPU fixture 测试结果，覆盖以下 8 项（作为交接硬门）：
1. 原始入口默认行为与 `128` 上限保持不变；
2. B1 opt-in `>128` 完整路径（prepare → eval_run → geometry）贯通；
3. 多 optimizer participant、重复事件与缺失/空身份处理；
4. `held-out / unknown` UID 拒绝；
5. FIX replay 与旧 global8 replay 混用拒绝；
6. 缺深度 / 缺分母处理；
7. 两种 ROI 口径的坐标定义与严格区分；
8. 只读验证真实训练事件能提供所需身份。

### 证据 E4：已交付 `prepare / train / watchdog / TLS 准备` 的 Launch-Ready 对账包
由于两位 Coder 均因 `exit 3` 中途终止，已交付的训练侧与准备侧产物仍需补齐以下最小核对记录，确认无遗漏或超时截断残损：
1. **工作副本与 import 隔离**：确认由 `build_b1_workcopy.py` 组装独立完整副本，实际 Python `import` 指向该副本的 `train_slam.py`、`scene`、`utils`（未回落到 root 或 integration 路径）。
2. **正式非草稿配置与完整 `argv`**：由 `diagnostics/oxf_b1_cpu_fix/candidate_configs/release_plan_candidate.json`（原草稿 `DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU` 且 `hard_limit_sec=450`）生成新 run 自有批准配置，`hard_limit_sec=480`、`R3 manifest` 与 `release plan` 的 `run ID / 360 / rate=1.0 / deadline_offset_sec=419.0` 一致、`first_remaining_progress_sec` 留空待真实 `READY` 注入；完整 `argv` 显式传入 `--causal_replay_dir`、`--oxford_split_manifest`、`--oxf_gate_source_continuity`、`--tmr_release_plan`、`--tmr_r3_manifest`、`--tmr_r4_dir`，全新 run/model/ready/flow/ledger/terminal 路径，无旧 `140/160/170` 或 `420/450` 残留参数。
3. **内外时间门与停止链**：确认外层 `launch + 480 s` 硬 guard 与内层 `StopGate C = READY + 418.5 s`、`D = READY + 419 s`（`--tmr_stop_margin_sec 0.5`）口径分离；确认 checkpoint/退出/泄漏立即停止链可控。
4. **CPU 隔离检查实录**：保留 `b0_isolation_audit=PARTIAL_METADATA_ONLY` 事实状态；补齐官方 128 UID 与训练/采色 UID/窗口/历史缓存核对、`held-out/unknown` 在写缓存前被拒绝的反例、以及 source UID 到实际图像/点云颜色来源链路核对。

---

## 4. 不改原口径的工程与执行建议

1. **严守 `480 + 180 = 660 s` 与 `≤2 触 CUDA 阶段`**：不因前面 Coder 在 CPU 阶段超时而更改 GPU 时限、不新增“试跑/探针”CUDA 阶段、不设置自动补跑。
2. **保持历史资产与基线完全冻结**：不修改冻结 A6、不修改 FIX replay（`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`）、不修改旧 `OXF-ENTRY` / `B0` / `CPU-FIX` 历史产物与结论；`b0_isolation_audit=PARTIAL_METADATA_ONLY` 如实保留，不把旧卡解读为 B1 自动放行。
3. **双重隔离 `128` 语义与旧入口兼容性**：
   - 对旧 global8 调用方：原封不动保留 `oxford_eval_prepare`、`oxford_eval_run`、`oxford_eval_geometry` 的默认入口、admission 含义、`budget_cap: 128` 与历史结果。
   - 对 B1 新入口：仅对**实际梯度训练深度相机**解除 `128` 上限；**官方 NVS 评测严格保留 `in23`（主）/ `out105`（单列）/ `all128`（参考）分母**，单 seed 仅报告距 `22 dB` 差值，不做数据集级通过判定。
4. **严守真实梯度与 `train-only` 几何口径**：
   - Sim3（`official → FIX-online`）、刚体变换（`online → TLS`）、`10 m / 30°` 联合支持率与深度导出均只接受本次去重后的**真实梯度相机**；若真实参与身份未闭环或配准/全窗 GT 不足，对应指标严格标 `not_measured`，**绝不用 admission、`249` 候选、旧 global8 变换或留出帧拟合替代**。
   - 固定 140 s / 25 m ROI 与全窗 25 m ROI 分开呈现与命名，**不事后按预测调整 ROI**。
5. **针对连续两次 `exit 3` 超时的任务拆分建议（不改任何科学/验收口径）**：
   - 两次独立 Coder 均在 CPU 收口阶段超时 `exit 3`，表明将“已有产物核验 + producer 只读取证 + B1 opt-in roster/eval/geometry 改造 + 8 项 fixture 测试”塞入单次长会话容易触及单次执行时长上限。
   - 建议在不改变任何验收门槛的前提下，将 CPU 补证拆成两步有界任务依次交接：
     - **Step A（只读核验与已交件盘点）**：完成 **E1**（`participant_occurrence_ids` 在当前 producer 的只读确认）与 **E4**（对已交付 `prepare/train/watchdog/TLS 准备` 逐项对照 Launch-ready 清单盘点）。
     - **Step B（B1 opt-in 评测链实现与 Fixture 闭环）**：在 E1 确认可行后，完成 **E2**（B1 opt-in roster 提取、解除 `>128` 深度限制、双 ROI 隔离与 180 s guard 可行性核对）及 **E3**（8 项 CPU fixture 与可执行评测 dry-run）。
   - 两步全部通过独立核验后，再由 Architect 核定最终 `actual_commands` 并进入唯一一次受控 `480 + 180 s` GPU 执行。
