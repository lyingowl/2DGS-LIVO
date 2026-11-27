# OXF-B1-CPU-FIX Architect 落点（CPU 定点核验与工作副本旁路闭合）

- **日期 / 状态**：2026-11-19 UTC · 事前 Architect landing（零 GPU / 零 ROS 录制 / 主仓库核心源码零修改）
- **基线（`python3 research/tools/code_metrics.py`）**：root `train_slam.py` `7339` 行 / `training()` `3109` 行 / `241` flags；`ros_bridge.py` `1319` 行；`replay_bridge.py` `967` 行；`scene/__init__.py` `2201` 行 / `_ingest_loop_impl` `404` 行；`scripts/` `379` entries；`utils` `40` modules。

## 1. 只读基线保护（严禁改动）

- 冻结 `output/stage_sota/gs_a6/source/repo`：只读，严禁修改。
- 冻结 `output/cross_dataset/oxford_spires/integration/source/repo`：只读，严禁修改。
- 主仓库核心 SLAM 文件（`train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、`replay_bridge.py`）：零改动、零新增 CLI flag。
- 既有已结案 [`cross_dataset/oxford_spires/oxf_gate/`](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_gate/build_workcopy.py) 源码、工作副本与 `28+24+15` 回归套件：保持原样不变（`build_workcopy.py --check` 持续一致）。
- 冻结 `20261119T_oxf_ram_fix/replay/` 与所有历史运行目录：只读不改、不重录、不删减。

## 2. 接口修复落点（B1 隔离工作副本层，Strictly Opt-In / Default OFF）

为闭合 [`oxf_full_b1_review.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_full_b1_review.md) Gate 3 暴露的“直连绕过 `CausalReplayBridge` 时 `CameraProvider` 将 pose 合格 `test` 帧写入 `_test_cameras` / `_history('test')` 且 `PointCloudProvider` 内部无 Oxford 门控”两项缺口，在新建 [`cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py`](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 中，以只读 `oxf_gate.build_workcopy.build()` 输出为基础构造 **B1 可运行工作副本**，仅引入**零新 CLI flag**、严格受控于既有 `--oxf_gate_source_continuity` + `--oxford_split_manifest` 的 opt-in 防护（`default OFF`，未启用时与原版及 `OXF-GATE` 100% 等价）：

1. **`CameraProvider`（工作副本 `scene/__init__.py`）**：
   - 仅当 `self._oxf_gate is not None` 且 `self._oxford_split is not None`（即显式启用 `--oxf_gate_source_continuity` + `--oxford_split_manifest`）时，在 `_ingest_loop_impl` 局部身份解析后、`_a6_cache_observation` 和 `_append_accepted_camera` **之前**：任何 `split != 'train'`（包括绕过上游的 `official in`/`out` `test` 帧，以及 `unknown`）均立即拒收（`policy_reject` 原因 `'oxford_bypass_test_frame_rejected'` 或 `'identity_' + str(identity_reason)`，累计计数器 `self._oxf_gate.stats['bypass_rejected']`），**绝不**写入 `_a3_queue`、`_train_cameras`、`_test_cameras`、`_history` 或 `_replay_pool`。
2. **`PointCloudProvider`（工作副本 `scene/__init__.py` 与 `train_slam.py`）**：
   - 在 `PointCloudProvider.__init__` 增加默认 `None` 的构造参数 `oxford_split_index=None`（不改动任何现有调用方或 CLI）。当工作副本 `train_slam.py` 同时启用 `--oxf_gate_source_continuity` 与 `_oxford_split is not None` 时，向 `PointCloudProvider` 传入 `oxford_split_index=_oxford_split`（若工作副本 `training()` 增加该关键字参数传递，须控制在 `<= 1` 行且仅影响副本，轮末 checkpoint 如实核算）。
   - 在 `PointCloudProvider._process_cloud` 与 `_a4_classify_batch` 中、进入 `bootstrap` / `extend` / `pending` 提交**之前**，当 `self._oxford_split_index is not None` 时调用 `utils.oxford_source.cloud_source_gate(pc_data, split_index=self._oxford_split_index)`；拒收时发射 `cloud_outcome`（`reason='oxford_bypass_' + reason`）、递增 `self._stats['skipped_oxford_gate']` 并直接丢弃，**绝不**触发 `create_from_pcd`、`extend_xyz` 或 `_pending_pcd_list`。
3. **单入口结构锁静态校验**：
   - 同步静态核查工作副本 `train_slam.py` 在 `--causal_replay_dir` 开启时，`CameraProvider` 与 `PointCloudProvider` 的队列唯一来自 `CausalReplayBridge`，不存在绕过桥接器的暗门。

## 3. CPU 验证与预算产出范围

- 全部诊断与验证仅写 `cross_dataset/oxford_spires/oxf_full_b1/` 与 `output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/`。
- `CUDA_VISIBLE_DEVICES=""`，严禁启动 GPU 训练/评测或新建 B1-R1 实跑；B1-R1 候选配置与 `450 s` vs `480 s` 预算拆解仅作为待审草案交付 Planner。
