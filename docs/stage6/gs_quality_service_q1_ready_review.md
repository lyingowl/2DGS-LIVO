# GS-Q1-R2 独立复核：CUDA 预检成功，唯一 attempt 在 ready 前因预算守卫失败

**关闭更新（2026-10-30）：失败事实可采信，CPU 兼容修复关闭；正式质量仍缺失，160s 未实测。** 修复见 `output/s6/gs_quality_service_q1_ready/revision1/fix.patch`（sha256 已核对），真实 CPU prepare 的 R3 manifest `deadline_offset_sec=160.0 / wall_budget_sec=160.0`，legacy 无显式字段路径仍 150；生产 `bind_r4_ready`、`train_slam` 启动守卫均调用 `expected_r3_wall_budget_sec`，CPU 证据见 `revision1/cpu_evidence/`。本关闭不授权新运行，原记录保留不改。

日期：2026-10-30。复核对象：`plan.md` §12.8.37、`docs/stage6/gs_quality_service_q1_ready_report.md`、`output/s6/gs_quality_service_q1_ready/`。只读 CPU 核对；未运行 GPU 预检、训练、ROS 或 bag；未改 `plan.md`、原始数据、算法、参数或 Coder 报告。证据：`docs/stage6/gs_quality_service_q1_ready_review_evidence/budget_trace.md`。

## 0. 结论

| 项 | 结论 |
|---|---|
| CUDA 预检 | **通过**。`gs_env` 解释器，`torch 2.7.1+cu118`，`cuda:0` 张量创建与同步 rc=0，仅一次 |
| 训练 attempt | **1 次，失败停止**。`attempt_20261030T024149Z` 在 `ready` 前因 `train_slam.py:3421` 退出，无重试 |
| 质量 | **N/A，不通过**。无 checkpoint、无 40 图、无最差 5 图 |
| 服务两项 | **N/A**。无 `ready`，无有效窗口 |
| 160 s 绑定 | 配置层正确（140 输入 / 160 训练 / 170 硬退出），**运行未验证** |
| 根因 | manifest 的 `wall_budget_sec=170` 与旧 150 硬断言不一致 |

本轮失败记录可采信。质量通过未取得，不能据此判质量有效或无效。

## 1. 预检

`preflight/preflight.log`：`02:41:08Z`，解释器 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，ROS noetic 已 source，`is_available True`，`tensor_device cuda:0`，`return_code=0`。训练命令的 `PYTHON` 取同一路径（`scripts/tm_budget_runner.py:58-60`），因此预检与训练为同一解释器与环境。

## 2. 失败事实

- train 在 `train_slam.py:3416` 的 CUDA 张量创建成功后，于 `3421` 抛出 `ValueError: R4 requires R3 wall_budget_sec=150; refusing incompatible budget`。
- `run.exit=1`，`train_rc=1`，`publisher_rc=-15`，起止 `02:41:48Z → 02:41:54Z`。
- 无 `ready`，无优化步，无 checkpoint，无 fixed-40，无服务读数，`bag_provenance.jsonl` 0 行。
- 失败后未重试、未补臂、未杀其他 GPU 进程；`pgrep` 无残留 train/publisher/rosbag。

## 3. 160 绑定核对

| 字段 | 值 | 状态 |
|---|---|---|
| 输入目标 `target_progress_sec` | 140.0（release plan、manifest、checkpoint 一致） | 正确 |
| 训练截止 `deadline_offset_sec` | 160.0（release plan、manifest 顶层、publisher argv） | 正确 |
| 停止裕量 C | 159.5（沿用，stop gate 不变） | 正确 |
| 硬退出 `hard_limit_sec` | 170.0（release plan） | 正确，≥160 |
| R3 manifest `wall_budget_sec` | **170.0** | **不一致**：由 `scripts/tm_n5_runner.py:146` 取 `base.HARD_LIMIT_SEC`，而本轮入口把它设为 170 |

真实读取接点：
- `utils/tmr_boundary.py:1097-1098`：ready 后 `now-ready >= wall_budget_sec` 冻结。若 wall=150，会在 ready+150 停止，早于 D=160，因此 150 不能用于 160 运行。wall=170 或 160 在公共截止分支（1080-1096）之后，不会早于 D 触发。
- `train_slam.py:4256-4275`：`deadline_offset_sec=160` 与 `hard_limit=170` 按 release plan 正确绑定。

结论：**160 绑定在 release plan 层正确**。运行层未验证，因为未到 `ready`。

## 4. 旧 150 合同与冲突

- 旧 GS-Q1 `attempt_20261029T140705Z` 的 manifest：`wall_budget_sec=150.0`，无 `deadline_offset_sec` 键（已核对）。
- 旧 150 的意义是 R4 的 ready 后硬更新上限（`bind_r4_ready` 的 `wall_budget_semantics` 文本）。
- 冲突来源：`train_slam.py:3420-3421` 与 `utils/tmr_boundary.py:1110` 两处都硬编码 150，未区分“无显式截止”（旧）与“显式 160”（本轮）。

## 5. 最小 CPU 修法（建议，未应用）

保留旧默认 150；仅当 manifest 含显式 `deadline_offset_sec` 时，期望 wall 等于该显式截止。

1. `scripts/tm_n5_runner.py:146`：`wall_budget_sec=(float(deadline_offset_sec) if deadline_offset_sec is not None else base.HARD_LIMIT_SEC)`。旧路径无显式截止，仍为 150。
2. `utils/tmr_boundary.py:1110`：`expected = float(self.manifest['config'].get('deadline_offset_sec', 150.))`，不等则抛错。
3. `train_slam.py:3420-3421`：同样以 `r3_config.get('deadline_offset_sec', 150.)` 为期望值。两处守卫都保留，不删除断言。
4. `scripts/test_tmr_r4.py:400-406`：保留 150 与 140 拒绝；新增显式 160 接受、170 拒绝。
5. 在新的隔离目录做 CPU prepare，不回写 `attempt_20261030T024149Z`，不手改其 manifest。

不推荐的做法：删除断言、只把 170 写入 manifest 而不改守卫、在 attempt 内手改 manifest、把 150 改为 170 作为默认。

说明：草案未经运行验证；上述修法不改变 140 输入、11190 条、40 清单、D5/清理关闭、N0/window32/reset cap0.1/AUX skip 的任何设置。`startup` 等待上限从 150 变为 160（ready 前多 10 s），不影响 D。

## 6. 后续边界

- 修法后的新运行需要 Planner 另行规划并获得授权；按计划“失败停止无重试”，本次不得直接重跑。
- 新运行须重新做同环境 CUDA 预检；本复核未做任何 GPU 探测。
- 本次没有 160 s 的质量或服务数据，不能评价增加 20 s 预算的收益。

## 7. 审查结论

- 失败事实：**可采信**。
- 根因定位（wall 170 与守卫 150 不一致）：**正确**。
- 160 绑定：**配置层正确，运行未验证**。
- 质量与两项服务：**N/A，不通过**。
- 旧 150 合同：可保留为默认，修法须以显式截止为唯一扩展条件。
