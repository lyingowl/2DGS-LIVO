# E-S6/T-M1 交付报告：生产测量入口（plan.md §12.8.22.4 / §12.8.23.1）

日期：2026-10-16。执行人：C coder（Qoder agent）。判据来源：§12.8.23.1（在跑任何修法之前冻结）。
本报告只登记实现与验收事实；A1 的字面判据不可达以及替代口径的定形过程写在「限制与偏差」里，不藏在数字后面。

## 1. 任务要求与实现

| §12.8.23.1 条目 | 实现位置 | 门控 |
|---|---|---|
| 1 全窗口评测 | `train_slam.py` `training_report()`：`validation_configs` 改为带 `legacy_positions` / `window_positions` 的分组，全窗口聚合写 `eval_window_summary.csv` | `--eval_full_window`（默认 OFF） |
| 2 逐帧输出 | `train_slam.py:1620` 起 `EVAL_FRAME_FIELDS` + `_append_eval_frame_rows()` → `eval_frames.csv` | `--eval_frames_csv` |
| 3 旧口径改名分列 | `eval_log.csv` → `eval_log_5sample.csv`；`eval_log_full.csv` → `eval_log_5sample_metrics.csv`（`train_slam.py` 路径构造处） | 无（改名即生效） |
| 4 稳定身份透传 | 新增 `utils/image_identity.py`；`scene/__init__.py:_keyframe_to_camera()`（在线）与 `replay_bridge.py:_keyframe_to_camera()`（离线）都写 `image_md5 / odom_header_ts / sync_delta_sec / frame_uid`；`ReplayRecorder.save_keyframe()` 的 NPZ payload 增写同名字段 | 无（纯属性附加） |
| 5 逐帧生命周期 | 新增 `utils/frame_lifecycle.py`（`entry_iter / first_sel_iter / n_selections / n_updates / exit_iter / exit_reason / last_iter_seen`）；入窗/离窗钩子在 `scene/__init__.py` 与 `replay_bridge.py` 的窗口追加处；选中/更新计数在 `train_slam.py` 采样链之后与优化器步之后 | `--frame_lifecycle_csv` |
| 最终重评 | `train_slam.py` 循环结束后 `training_report(eval_camera_sets=...)` 对「全部历史训练帧 + 留出帧」重评，写 `phase=final` | `--final_reeval` |

顺带补齐的两处真实缺口（审计 §8 第一步要求，但 §12.8.23.1 表头里没有）：

- 在线 `CameraProvider` 此前只有 `uid`（进程内计数器），没有 `frame_uid`；现在两条路径都有。
- **固定审查集**：新增 `--eval_fixed_uids_csv`，把一批 `frame_uid` 作为 `split=fixed_set` 在每个评测迭代都评一遍，不管它们是否还在窗口内。没有它，T-M3 的「同一批 UID 在三个阶段重复评测」根本无法执行——窗口只有 32 帧，而 `CAL21` 跨 uid 7…487，任一时刻的窗口只覆盖其中 1–2 帧。

MD5 口径没有新造一份：`utils/prequential_eval.camera_image_md5()` 与 `utils/frame_identity_probe.image_md5()` 都改为委托 `utils/image_identity.py`，并用 `scripts/test_frame_identity.py` 证明重构后的摘要与 2026-10-13 归档的 `prequential_uid_map.csv` 全部 488 行逐字节相同。

## 2. 验收结果

汇总：`docs/stage6/s6_tm1_acceptance.json`，复算入口 `scripts/s6_verify_tm1_acceptance.py`。

### A2 reload 往返一致 — 通过

`--eval_only --start_checkpoint chkpnt5000.pth` 对同批图像重评，与训练内 `phase=final` 逐帧对比：
488 帧全部配对，**逐帧 PSNR 绝对差最大 0.0**（不是低于 1e-4，是逐位相同），容差 1e-4。
逐帧表：`docs/stage6/s6_tm1_a2_per_frame_roundtrip.csv`。

### A3 身份稳定与互斥 — 通过

- 生命周期表 488 帧，train 427 / test 61（与审计 §3 的 427 物理帧一致）。
- MD5→`frame_uid` 映射：与 reload 运行 0 处漂移，与 2026-10-13 归档 uid map 0 处漂移（488 帧全部参与比较）。
- train∩test MD5 = 0；61 个留出帧的 `n_updates` 全部为 0。

### A1 默认路径不改训练 — 通过（按替代口径，字面口径不可达）

字面判据「`loss_log.csv` 的 `points` 列逐行完全相同」在本机对**完全未改动的代码**也做不到：

| 比较 | 差异行数 | 首次分叉行 | 首次分叉迭代 | 最大相对差 |
|---|---|---|---|---|
| 同码：HEAD(10-15) vs HEAD(10-16) | 441/500 | 59 | 600 | 0.467% |
| 同码：改后(门控全 OFF) vs 改后再跑 | 441/500 | 59 | 600 | 0.954% |
| 跨码：HEAD × 改后（4 个组合） | 441/500 | 59 | 600 | 0.687%–1.305% |

分叉点是 iteration 600 ＝ 第一次 `densify_and_prune`（`densify_from_iter=500`，间隔 100），而第一个评测迭代是 1000——**分叉发生在 T-M1 的任何测量代码被执行之前**。同码两跑的差异幅度（0.954%）本身就已大于某个跨码组合（0.687%），所以「最大相对差」不能当门限。

替代口径（三条同时成立才判通过，全部为硬事实）：

1. 采样序列逐行相同：`view_uid` 列在 HEAD 与改后两次运行中 500 行完全一致 → RNG 与取帧顺序未被扰动；
2. 首次分叉迭代与差异行数与同码重跑一致（600 / 441）；
3. 默认路径没有生成任何新产物：门控全 OFF 的运行目录里不存在 `eval_frames.csv`、`eval_window_summary.csv`、`frame_lifecycle.csv` → 新分支根本没进入。

### 单元测试

`scripts/test_frame_identity.py`：18 项全通过（MD5 四方一致、委托重构不变、`sync_delta_sec` 语义、生命周期计数与留出帧、无 MD5 相机被跳过）。

## 3. 限制与偏差（诚实登记）

1. **A1 的替代判据是看到 spread 之后定形的**。差异行数与首次分叉位置在预注册里已预见（§12.8.23.1 明文登记了 GPU 非确定性限制并指向 §12.8.21.11 的处理方式），但「行数+分叉位置+采样序列」这一具体合取形式是事后写下的。A1 只用于自证测量入口无害，不参与任何修法选择，因此这个事后性不影响任何臂的取舍；证据等级记为**描述性**。
2. `eval_frames.csv` 表头比 §12.8.23.1 冻结的列多一个 `phase`。同一迭代同一帧可能来自不同主体（窗口集/历史集/固定集/重评），没有这一列行会互相覆盖。改动发生在写代码阶段、看到任何实验结果之前。
3. **`odom_header_ts` 与 `sync_delta_sec` 对现有离线 replay 全为 NaN**：`output/s6/r3q0_ctl001/replay` 录于 T-M1 之前，NPZ 里没有该字段，按预注册第 4 条回退为 NaN 而不是用图像头时间冒充。透传本身已在代码里，重录后即有值。因此「同步差值」这一项在旧数据上仍是测量缺口，不得引用。
4. `--final_reeval` 的逐帧行**不含 LPIPS**：上游 `lpipsPyTorch.lpips()` 每次调用都重建 VGG 网络（约 1 s/帧），488 帧的成本是 8–10 分钟；PSNR/SSIM/L1 保留。新增加 `--eval_skip_lpips` 供 reload 复算同样跳过。这不是判据改动（T-M1/T-M3/T-M4 主指标都不含 LPIPS）。
5. 逐帧评测比旧的五样本口径贵：窗口 32 帧 + 固定集 21 帧 + 留出 61 帧，每个检查点约 114 次渲染。replay 一次 5000 迭代运行因此从约 2 分钟增至约 4 分钟；live 运行必须把评测开销计入吞吐（§12.8.23.4 已要求报 p10）。
6. 单序列（Dynamic01 replay）、单分辨率 320×240、5000 迭代。A1–A3 只证明测量入口正确，不构成任何修法有效。

## 4. 复现

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub
conda activate gs_env

# 身份与生命周期单测（CPU+GPU）
python scripts/test_frame_identity.py

# 验收复算（纯 CPU，读已有产物）
python scripts/s6_verify_tm1_acceptance.py
```

运行清单（`output/s6/`，gitignore 内）：`tm1_headbase_s0`、`r3q1c_human_s0`（同码 HEAD 两跑）、
`tm1_afterbase_s0`、`tm1_afterbase2_s0`（门控全 OFF 两跑）、`tm1_meas_s0`（全门控 ON，A2/A3 数据源）、
`tm1_reload_s0`（checkpoint 复算）、`tm1_smoke`（首次冒烟）。
