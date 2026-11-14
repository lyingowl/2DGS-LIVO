# GS-A8 CPU 审查证据（只读 CPU）

对应审查：`docs/stage_sota/gs_a8_cpu_review.md`（首版 2026-11-08；修订版定点复核 2026-11-08，见 review §9）。

## 内容

| 文件 | 说明 |
|---|---|
| `recompute_a8_review.py` | 独立复算：直接读 A7/A6 原始 `r4/events.sqlite3`、`model/frame_lifecycle_events.csv`、`history_replay_log.csv`、`pair_live.jsonl`、fixed40 manifest，不 import Coder 的生成器，不以 `results/*.csv` 为输入 |
| `recompute_a8_review.json` / `.log` | 上述脚本输出（含 A8-0 的 AST + **真实 __init__ 构造**检查） |
| `check_write_path_isolation.py` / `.json` / `.log` | **修订版新增**：从 `train_slam.py` 源码原文抽出 7124–7190 行真实写出块，编译执行，验证单字段故障只写 `train_admitted_error` 而不丢整段摘要 |
| `probe_provider_a7_state.py` / `.log` | **首版** A/B 探针（`__new__` 构造），保留为 F1 失败证据；不再代表当前代码状态 |

## 复现

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
source /opt/ros/noetic/setup.bash
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
$PY docs/stage_sota/gs_a8_cpu_review_evidence/recompute_a8_review.py
$PY docs/stage_sota/gs_a8_cpu_review_evidence/check_write_path_isolation.py
```

两脚本均只用真实构造或源码抽块执行，不启动 ROS 节点、不导入 CUDA、不写任何运行目录。

## 修订版关键结论（与 review §9 一致）

- **F1 通过**：`_init_a7_train_state` 由 `CameraProvider.__init__`（第 364 行）与
  `PointCloudProvider.__init__`（第 1402 行）共用；真实构造后摘要为空而非抛错。
- **写出路径隔离 5/5**：故障 provider 下 `gs_a5`/`gs_a7` 摘要照常落盘，
  `train_admitted=null` + `train_admitted_error="AttributeError: ..."`，其余字段完好。
- **F2/F3 通过**：改名 derived-table consistency（70/70）；fixture 真实构造、
  `manual_a7_state_seeding=false`。
- **F4 通过**：三估算量与两种末更时钟并列；邻域末更中位经我独立复现
  （±2 s：59.93/3.86 s stop、63.60/8.05 s run-end）。
- **审查侧更正**：每身份均值 0.343 **不得**替换邻域总比 0.7574 使 conjunction 通过；
  连续稀释证据保留，形式化 conjunction 仍失败。
- **无回归**：首版 14 项为 18 项子集；A7 contract 20/20 仅计时差异；
  `PointCloudProvider` 仍独占 `a7_batch_summary`/`_a7_batches`；A8-0b/0c 数值未变。
