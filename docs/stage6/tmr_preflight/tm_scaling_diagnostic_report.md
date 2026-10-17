# SCALE-D `_scaling` 快照失败定位报告（证据分级修订）

日期：2026-10-21  
范围：只读 `output/s6/tmr_preflight/m2v_run/` 本轮 OFF/ON 产物，检查 `scene/gaussian_model.py`、`utils/render_snapshot.py`、`utils/tmr_boundary.py` 与 `simple-knn` 源码；CPU 数值复算与命令/停止机制自检。未启动 GPU、ROS、publisher 或训练，未改旧 M2V-R 文件/报告、plan/review/paper_evidence、用户配置，未 git commit/reset/clean/rm。

## 1. 结论与证据分级

**旧 run 已观测的事实只有失败字段：`snapshot_missing.reason = "invalid render tensor: _scaling"`。旧 run 没有保存失败快照张量、checkpoint 或 PLY，因此“谓词是 `finite`”“值是 `+inf`”“没有 NaN”都不是旧 run 事实。**

已确认的代码级机制（CPU float32 复算，不是 GPU 实测）：

1. `simple-knn` 的 `boxMeanDist` 以 3 个 `FLT_MAX` 槽位初始化（`submodules/simple-knn/simple_knn.cu:154-182`），邻居不足时未用槽位不归零。
2. 第 182 行直接 `(best[0]+best[1]+best[2])/3.0f`。在 float32 下：
   - `N=1/2`：求和溢出为 `+inf`；
   - `N=3`：得到约 `1.134e38` 的有限距离平方，`_scaling≈43.812`，激活尺度约 `1e19 m`；
   - `N>=4`：正常。
3. `extend_xyz` 随后写 `log(sqrt(clamp_min(dist2, 1e-7)))`；`N=1/2` 时写入 `+inf`，`N=3` 时写入有限但异常巨大的尺度。

**旧 run 的根因判定：高置信候选，未确认。** 时间线（§5）支持“最后一次成功快照之后出现了小批量 extend”，但缺少失败张量直接落盘；terminal 1146 与 exit 851 只有相同 reason，不能据此确认同因。

其他必须保留的限定：

- CPU 结论来自 `output/s6/tmr_preflight/scaling_diagnostic/repro/run_cpu_repro.py` 的 float32 机制级复现，不是 GPU kernel 实测，也不是旧 run 捕获。
- 有限 loss 不能排除参数已非有限：一个 Inf surfel 可能被视锥/光栅化剔除，loss 仍可有限。
- “正常 digest 未变”仅指诊断补丁和 `n>=4` 原路径；`n<4` 修复本来就会改变 `_scaling` 内容与快照 digest。
- `n=2/3` 修复只用**新批次内部**邻居，不是 existing map 邻居；这是有限性/稳健性规则，不宣称几何最优。
- `n=1` 使用现有地图的有限激活尺度中位数；地图为空时用 `max(1e-6, 0.01*spatial_lr_scale)`。该 fallback 是明确参数规则，不是实测最优。
- `create_from_pcd` 仍无条件调用 `distCUDA2`，bootstrap 的同类路径仍要求点数 `>=4`。本轮 bootstrap 为 559 点，满足该前提；本轮不扩 scope 修 bootstrap，因此不能写“所有路径已修复”。
- 诊断 payload 没有单独的 `operation` 字段；操作通过 `events.jsonl` 的 `map_mutation.kind` 与 `map_epoch_before→after` 连接。不能说最后 writer 就是根因。

## 2. 旧 run 已观测/未观测项

| 主张 | 直接证据 | 判定 |
|---|---|---|
| 旧 run 失败字段是 `_scaling` | `on_s0/model/tmr_r3/events.jsonl` 两条 `snapshot_missing.reason` | 已观测 |
| 旧 run 失败谓词是 `finite` | 旧 events 无 `failure_detail`；无失败张量 | **未观测** |
| 旧 run 失败值是 `+inf`、无 NaN | 同上 | **未观测** |
| `N=1/2` 的 `distCUDA2` 为 `+inf` | `simple_knn.cu:154-182` + float32 CPU 复算 | 代码/CPU 确认 |
| `N=3` 为巨大有限值 | 同上，`FLT_MAX/3` | 代码/CPU 确认 |
| `N>=4` 正常 | 3 个有限槽位 | 代码/CPU 确认 |
| 小批量 extend 是旧 run 候选根因 | iteration 792 成功、851 失败、两次 `added=2` 位于两者之间 | 时间线支持，未直接落盘 |
| terminal 1146 与 851 同因 | 只有相同 reason；无 terminal 张量 | 一致但未确认 |
| 并发读取不是原因 | capture 在 `map_lock` 内、失败前后 `map_epoch` 稳定 | 代码/事件支持，非直接张量证据 |
| 修复的 `n<4` 分支不再产生 Inf | CPU mock `extend_xyz` 与数值复算 | 分支/CPU 确认，非 GPU 实测 |

旧 run 的 shape/dtype/device/requires_grad 也没有逐项落盘；只能从 `validate_state` 的字段顺序和“失败停在 `_scaling`”推断其前面的字段已通过，这不是直接张量证据。

## 3. CPU 机制级复算

复现脚本：`output/s6/tmr_preflight/scaling_diagnostic/repro/run_cpu_repro.py`  
结果：`output/s6/tmr_preflight/scaling_diagnostic/repro/results.json`  
诊断 JSON 样例：`output/s6/tmr_preflight/scaling_diagnostic/repro/diagnostic_output/`

CPU 用 float32 复现 3 槽位 `FLT_MAX` 求和，并调用真实的 `validate_state`：

| `N` | 基线 `dist2` | 基线 `_scaling` | validate |
|---:|---|---|---|
| 1 | `+inf` | `+inf` | fail (`finite`) |
| 2 | `+inf` | `+inf` | fail (`finite`) |
| 3 | `≈1.13e38` | `≈43.7`（有限但异常巨大） | pass |
| ≥4 | 有限 | 有限 | pass |

CPU 合成失败样例：`message=invalid render tensor: _scaling`，`failed_predicates=['finite']`，`nan_count=0`，`posinf_count=4`，`invalid_flat_indices=[0,1,2,3]`。这些是 **CPU synthetic** 样例；JSON 顶层与 `metadata` 均带 `synthetic=true`、`evidence_kind=cpu_float32_mechanism`、`not_old_m2v_run=true`。它们不是旧 run 851 的实测张量。

该复算只验证关键求和语义，不模拟 Morton 排序、局部窗口或 box 剪枝；对 `N<=3` 的槽位数与溢出结论不受这些细节影响，但不能表述为逐指令 GPU 复现。

## 4. 初始化与 extend 实际路径

- `extend_xyz` 对新增点调用 `distCUDA2`（`scene/gaussian_model.py:441-458`；`n>=4` 原路径保留）。
- `[EXTEND] added=` 在两处调用点都记录 `len(new_xyz)`，而 `pcd_new` 正是由同一 `new_xyz` 构造：`scene/__init__.py:1270-1277,1287-1290` 与 `:1395,1402-1405`。因此就本轮代码而言，`added` 等于 `distCUDA2` 输入点数，不只是“可能相关”。
- 但“失败前最后一个 map writer 是 iteration 850 的 `pointcloud_extend`”不等于“该次 writer 就是小批量”。两次 `added=2` 分别位于 792 之后、851 之前，是候选支持证据；850 只是时间线上的后继结构写入，不能单独当作小批量因果。
- `create_from_pcd` 仍在 `scene/gaussian_model.py:406` 无条件调用 `distCUDA2`；bootstrap 点数 `<4` 时同类缺陷仍存在。旧 run 的 bootstrap 点数远大于 4（日志/状态事实为 559），故“本轮不是 bootstrap”成立，但这是未被本次修复覆盖的同类潜在路径。

## 5. 时间线与持久性

可观测时间线：

1. 最后一次成功快照：iteration 792，phase `first`，`map_epoch 1191`，`n_gaussians=30535`。
2. `[EXTEND] added=3` 共 3 次（ROS `326.220335`、`326.542913`、`345.167495`），均在 792 之前；`[EXTEND] added=2` 共 2 次（ROS `381.105686`、`386.825905`），均在该快照之后、exit 851 之前。792 快照的 `n_gaussians=30535` 与 ROS `379.634` 的 `added=55 total=30535` 对齐，随后 381.105 才出现首次 `added=2`。
3. 792 之后到 851 失败之间没有成功快照；exit 851 的 `snapshot_missing` 是下一次快照。
4. 851 前最后一次 `map_mutation` 是 iteration 850 的 `pointcloud_extend`（`map_epoch 1292→1293`），但这次不是 `added=2`。
5. terminal 1146 的 `snapshot_missing` 仍是 `_scaling`，其前最后一次 `map_mutation` 是 iteration 1146 的 `pointcloud_extend`（`map_epoch 1753→1754`，已跨 deadline）。

`added=3` 在 792 之前出现，意味着 792 的成功快照很可能已经包含 `N=3` 的巨大有限 scale；这与“`N=3` 通过 finite 校验但异常”一致，也说明 finite 校验不能发现巨大尺度。

terminal 持久性的间接证据：`prune_log.csv` 在 iteration 900/1000/1100 的 `n_prune_world` 均为 0，主要按 opacity 剪枝；新扩展点初始化 opacity 为 0.1，高于 `min_opacity=0.05`，且 extend 追加的 `xyz_gradient_accum/denom` 为 0。因此 851 引入的非有限点**可以**存活到 1146；但这不是 terminal 张量直证。`densify_and_split` 的选择条件是 `max(scale) > percent_dense*extent`，不能把“大尺度”误写成“不会进入 split”。

结论：时间线足以把“小批量 extend 机制”列为**高置信候选根因**；仍不足以把旧 run 的谓词/值/terminal 同因写成“已确认”。

## 6. 修复复核

`scene/gaussian_model.py:441-458`：

- `n_new<4` 时不再调用带 `FLT_MAX` 哨兵的 `distCUDA2`；`n=2/3` 使用**新批次内部** `cdist` 的 `min(3,n-1)` 个最近平方距离均值；`n=1` 使用现有地图 `get_scaling` 的有限值中位数，地图为空时用 `max(1e-6, 0.01*spatial_lr_scale)`。
- 没有跳过点、没有改地图输入、没有改预算、没有任意 clip；`n>=4` 的原 CUDA 路径保留。
- `n=1` 的来源/边界基本明确：`get_scaling` 是激活后的正尺度；先过滤非有限值；空地图 fallback 有下界；最后 `clamp_min(1e-6)` 后取 log 写回 `_scaling`。
- `n=2/3` 只用新批次内部邻居；若两个新点相距很远，尺度会很大但有限，属于质量/稳健性选择，不是本轮 `finite` 阻断项。
- 修复会改变 `n<4` 时的 `_scaling` 内容，因此这些路径的快照 digest 会变化。`n>=4` 原路径未改；诊断补丁不改变正常快照 digest。
- CPU mock `repro/test_extend_scaling_cpu.py` 直接调用 `extend_xyz`，但把 `.cuda()` 映射到 CPU、把 `distCUDA2` mock 掉；它验证分支选择、shape、finite 和 `n=4` 仍调用 `distCUDA2`，不是 GPU kernel 实测。

## 7. 诊断复核

`utils/render_snapshot.py:162-190`、`utils/tmr_boundary.py:925-1000`：

- 只在谓词失败后调用 `_tensor_failure_detail`；`validate_state` 原有 shape/device/grad/dtype/finite 条件没有放宽。原 `ValueError("invalid render tensor: " + name)` 文本和类型保持不变，诊断挂在 `error.diagnostic`；写文件异常被捕获，不覆盖原异常。
- 正常路径没有新增全量 GPU 同步或文件写入；额外成本只在失败分支。
- 输出包含字段、谓词、shape、dtype、device、requires_grad、finite/nonfinite 计数、NaN/+Inf/-Inf 计数、有限 min/max、最多 32 个 flat/多维索引、map_epoch、iteration、phase。
- 失败分支的 `(~finite_mask).nonzero(as_tuple=False)` 会先物化全部非有限索引再切片；对约 3 万×2 的 `_scaling` 可接受，但“输出最多 32 行”不等于“计算严格 O(32)”。
- payload 没有单独的 `operation`/`last_map_mutation_kind`；操作通过 `events.jsonl` 的相邻 `map_mutation` 事件连接，不重复写入。
- `snapshot_missing.failure_detail` 在外层 `capture` 异常路径添加；如果失败发生在 consumer 内部，内层 `except` 只设置 `failure`，不带 `failure_detail`。`_scaling` 的 `validate_state` 失败发生在 capture 入口，走外层，故本轮目标是覆盖的。
- `repro/diagnostic_output/` 下 JSON 均为 CPU synthetic 样例（`iteration=851`、`phase=exit`），不是旧 run 捕获；JSON 顶层与 `metadata` 已加 synthetic 标识，防止被误读为旧 run 证据。

## 8. 单次可执行验证入口（本轮未执行 GPU）

新增入口：`scripts/tm_scaling_validation.py`。它复用 `scripts/tm_budget_v2_runner.py` 与 `scripts/tm_budget_runner.py`，在运行时生成新包，不覆盖旧 `m2v_run`：

- 包：`output/s6/tmr_preflight/scaling_validation`（运行时生成）
- 臂：仅 `on_s0`，同 bag、seed 0
- 冻结输入：复制并校验 `output/s6/tmr_preflight/m2v/identity/identity_split.json` 与 `probe40.json`
- 预算：`ready + (140 - 0.130743) = ready + 139.869257 s`；120/140 仍为附加目标，150 s 仅硬退出上限
- 诊断目录：`output/s6/tmr_preflight/scaling_validation/runs/on_s0/diagnostics`（具体路径，无 `<run_dir>` 占位）
- 停止：仅当环境变量 `TMR_STOP_ON_SNAPSHOT_MISSING` 被设为匹配串时启用；默认未设置即 OFF。本入口对 train 子进程设置 `TMR_STOP_ON_SNAPSHOT_MISSING="invalid render tensor: _scaling"`，首次匹配的 `snapshot_missing` 会设置冻结/停止标志，训练循环在下一个 guard 退出；不 killall、不终止 publisher。publisher 环境不设置这些变量。代码接点：`utils/tmr_boundary.py:24-34`（选择器）、`:384-385`（默认 OFF）、`:480-501`（匹配后冻结/记录）、`:1010` 与 `:1024`（两处 `snapshot_missing` 后请求停止）；训练循环在 `train_slam.py:3367-3368` 与 pre-step guard `:4011`、`:4120` 读取 `stop_requested()`。

预算语义：139.869257 s 是 ready 之后的**优化截止**，不是整个进程的墙钟上限。初始化、ready 前启动、失败后的 terminal 记录与后终评/收尾都可能让进程总时长超过该值；不能用“进程总运行时间”代替共同截止判定。

实际命令（本轮只做 CPU 自检，不执行前两条）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py prepare
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py dry-run
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py run --execute
```

CPU 自检（已执行，无 GPU/ROS）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py selftest \
  --out /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/scaling_diagnostic/validation_selftest.json
```

自检覆盖：单臂命令生成、identity/probe 哈希、139.869257 s、`recv` 对齐、120/140 目标、具体诊断路径、train-only 环境变量、无占位符，以及停止选择器的匹配/非匹配/默认 OFF 行为。自检结果 `ok=true`，`gpu_ros_training_started=false`。

## 9. 交付、哈希与补丁

- 修订前副本：`output/s6/tmr_preflight/scaling_diagnostic/revision_before/`（本轮修订前的 docs、dirty 源码与交付脚本）。
- dirty baseline：`output/s6/tmr_preflight/scaling_diagnostic/before/`（SCALE-D 最初编辑前的三份源文件，保持不变）。
- 累计增量补丁：`output/s6/tmr_preflight/scaling_diagnostic/delivery/increment.patch`，从最初 baseline 生成；包含 extend 小批量修复、诊断、可选停止开关和新入口文件。
- 校验/应用：`delivery/check_apply.py` 使用临时目录与 `subprocess`（`cwd` 为项目根或临时根，绝对路径），先 `patch --dry-run`，再在临时树应用并逐字节对比当前工作树；`--apply` 才写入工作树。
- 哈希与清单：`delivery/increment.patch.sha256`、`delivery/delivery_manifest.json`。

补丁是相对 dirty baseline 的增量，不是相对 clean HEAD 的补丁；应用时必须先有该 baseline。

## 10. M3-P 影响（简短）

SCALE-D 的候选根因是**测量捕获路径**的小批量尺度缺陷，不是训练质量或遗忘机制。修好它能把 terminal/exit 测量从“不可用”恢复为“可判定”的必要前提；但它不改变本轮 probe 接受 6/40=15%、合法 first/exit pair 仅 5 个、覆盖 5/6、以及 deadline 跨写的既有事实。因此 N=5 单候选方案的可行性仍受**样本分母与覆盖**约束，不能把“中位次数达到阈值”当作候选有效的因果证明。

## 11. 最小下一步与判据

1. 审核并接受本修订、诊断与可选停止开关。
2. 若需要直接运行证据，按 `tm_scaling_diagnostic_prereg.md` 只跑一次**修复版 ON**；本轮不执行 GPU/ROS。
3. 判据不是“日志没有 ERROR”，而是：实际发生 N=1/2 小批次且其后快照 `_scaling` 有效，才支持对应分支修复；N=3 单列；无小批次则未覆盖，不是通过；若仍失败，按诊断 JSON 的真实谓词定位，不据 `+inf` 自动认定旧机制仍为因。`added=2` 继续出现是预期（修复不丢点），本身不是失败。
4. 只有在修复与新的 probe/预算协议另行审核后，才讨论新的 OFF/ON 两跑；不自动启动 M3、四跑或新的测量框架。
