# OXF-FULL-B1-R3 — 源运行身份分离与启动门 CPU 验证报告

**Planner收口状态（2026-11-20 UTC）**：OXF-FULL-B1-R3 closed_limited / CPU_FIX_VERIFIED_REVIEW_MISSING。Coder1052s exit0、51/51 CPU替身检查；Architect工程限定ok，身份分离与bootstrap/READY接口已有CPU证据。正式独立审查缺失，不能记科学PASS。旧宿主入口尚未调用R3 builder/config/评测放行门，不是launch-ready；第二次运行未授权。 实际MCP Hydrogen Coder job_1795142517617_uob021 exit0；Reviewer job_1795143580315_43ppi2 exit0空稿，有限重试fgt9fx exit1资格EOF，无正式审查文件。无后台，本轮0CUDA/ROS，旧宿主1CUDA/315.487717s失败账本保留。 [Architect正式checkpoint](../arch/oxf_full_b1_r3_checkpoint.md)。文内51/51的PASS仅指Coder CPU checks；不代表独审通过。未创建`oxf_full_b1_r3_review.md`，不伪造审查意见。

- **实验 ID**：`OXF-FULL-B1-R3`（归属 `G7`，依据 [`oxf_full_b1_startup_intake.md`](oxf_full_b1_startup_intake.md) 与 [`oxf_full_b1_r3_landing.md`](../arch/oxf_full_b1_r3_landing.md)）
- **日期**：2026-11-20 UTC
- **执行边界**：**纯 CPU / 零 CUDA 初始化（`CUDA_VISIBLE_DEVICES=""`、`torch.cuda.is_initialized() == false`）**；未启动 ROS master / rosbag / GPU 训练；仅在独立 R3 工作副本与本轮诊断目录写入。根核心源码、冻结 `A6`、`integration/source/repo`、已审 `OXF-B1-CPU-FIX` 工作副本（[`oxf_full_b1`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)）、失败宿主目录 [`20261119T_oxf_full_b1_r1`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/) 与冻结 FIX replay（`20261119T_oxf_ram_fix`）均保持只读未改。
- **本轮交付物**：
  - 工作副本构建器与可维护补丁：[`build_b1_r3_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py) · [`oxf_b1_r3_workcopy.patch`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/oxf_b1_r3_workcopy.patch)
  - 严格配置校验与评测放行门：[`config_and_gate_r3.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py)
  - CPU 验证套件与机读证据：[`verify_b1_r3_cpu.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/verify_b1_r3_cpu.py) · [`b1_r3_cpu_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r3/b1_r3_cpu_summary.json)

---

## 1. 结论摘要

1. **身份接口分离已仅在独立 R3 工作副本落地（0 新 CLI flag、0 `training()` 净增行）**：在 [`utils/causal_replay.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/utils/causal_replay.py) 为 `CausalReplayBridge.__init__` 增加可选参数 `source_bag_run_id=None`，仅在 `_provenance()` 写入 `'bag_run_id'`；`run_id`、READY marker `run_id` 与 R4 `FlowLedger` occurrence ID 均保持为本次训练运行自身标识。省略 `source_bag_run_id` 时继续回退到 `self.run_id or None`（与旧默认语义等价）；显式提供空/空白/`null` 值时严格 fail-closed（抛出 `CausalReplayError`，既不回退 `run_id`，也不向 R3 传 `None` 绕过 `tmr_boundary.py:242`）。[`train_slam.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/train_slam.py) 通过 `resolve_release_plan_source_bag_run_id(_release_plan, r3_probe)` 将 `release_plan['source_bag_run_id']` 传入 `CausalReplayBridge`，且拒绝空的显式字段与任何 R3 `mapping.bag_run_id` 放宽/不一致。
2. **真实 FIX 前缀 → R3 → 双 Provider → 真实 READY 门禁全部闭合（`51 / 51` CPU checks `PASS`）**：
   - 在真实 10,468 事件 FIX replay（1× 实速）及连续子集上，验证真实 `recv_ts` 首两事件顺序为 `Event 0 = keyframe`（`cam0:1710256665.278851035`, `order=1`, `recv_ts=1795055008.1252341`）→ `Event 1 = cloud`（`color_source_uid=cam0:1710256665.328850535`, `order=0`, `recv_ts=1795055008.1319637`）。
   - 分离身份（`run_id='20261119T_oxf_full_b1_r3'`、`source_bag_run_id='20261119T_oxf_ram_fix'`、`r3.mapping.bag_run_id='20261119T_oxf_ram_fix'`）下，R3 放行前缀两项输入，两真实 provider 完成点云 bootstrap 与首帧入窗后才触发 `mark_ready()`，写入 `ready_runtime.json`（`run_id='20261119T_oxf_full_b1_r3'`、`prefix_released_events=2`、`first_remaining_progress_sec=0.04999947547912598`、`bootstrap_timeout=False`），随后恢复释放并绑定 R3/R4 共同截止期限。
   - **重要边界声明**：CPU 测试中对 `rospy`、`plyfile`、`simple_knn._C`、`torch.Tensor.cuda` 与 `_DummyGaussians` 使用了明确标记的 CPU 替身；它们仅用于验证桥接/R3/Provider 路由与门禁逻辑，**不代表真实 GPU CUDA 锁、光栅化或 480 s 宿主墙钟结果**。
3. **深度告警只读对照结论**：[`20261119T_oxf_full_b1_r1/train_console.log`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/train_console.log) 中的 `[CameraProvider] lidar_depth bind failed: 'CausalReplayBridge' object has no attribute 'get_lidar_depth_with_metadata'` 与历史基线 [`20261117T_oxf_entry_compensation1/train_console.log`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/train_console.log) 完全一致（历史运行共出现 `32` 次相同告警，[`loss_log.csv`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/model/loss_log.csv) 全部 `444` 行均记录 `lidar_valid_pixels=0`、`lidar_depth_loss=0.0`、`aux_depth_policy='skip'`、`aux_depth_other_skip_total=0`）。`--aux_depth_unknown_policy skip` 在 `cam.lidar_depth is None` 时返回 `action='use', status='no_aux_depth'`，保持 RGB 模态训练；本轮未修改深度路径，未静默改变模态。
4. **后续 GPU 授权**：即使本 CPU 验证全通过，**也不授权第二次宿主 GPU 训练**；如需再跑，须另批新鲜 run 与完整 `480 + 180 s` 单次宿主额度。

---

## 2. 独立 R3 工作副本最小改动与真实 Diff

工作副本构建器 [`build_b1_r3_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py) 以 [`oxf_full_b1/build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 的输出为只读基础，仅修改 `utils/causal_replay.py` 与 `train_slam.py` 两处：

```diff
--- a/train_slam.py  (B1 CPU-FIX workcopy)
+++ b/train_slam.py  (B1-R3 workcopy)
@@ -4232,7 +4232,7 @@
         if causal_replay_dir:
-            from utils.causal_replay import CausalReplayBridge
+            from utils.causal_replay import CausalReplayBridge, resolve_release_plan_source_bag_run_id
...
@@ -4245,10 +4245,10 @@
                 pointcloud_queue=_causal_pc,
                 bootstrap_pause=True,
                 ready_path=(_causal_ready_path or None),
-                run_id=(None if _release_plan is None
-                        else _release_plan.get('run_id', '')),
-                source_first=(None if _release_plan is None
-                              else _release_plan.get('source_first')),
+                run_id=(None if _release_plan is None else _release_plan.get('run_id', '')),
+                source_bag_run_id=resolve_release_plan_source_bag_run_id(
+                    _release_plan, r3_probe),
+                source_first=(None if _release_plan is None else _release_plan.get('source_first')),
                 flow=r4_flow)
```

```diff
--- a/utils/causal_replay.py  (integration/source/repo)
+++ b/utils/causal_replay.py  (B1-R3 workcopy)
@@ -53,12 +53,39 @@
+def resolve_release_plan_source_bag_run_id(release_plan, r3_probe=None):
+    """Resolve provenance bag_run_id from release_plan without conflating run_id. ..."""
+    if release_plan is None or 'source_bag_run_id' not in release_plan:
+        return None
+    val = release_plan.get('source_bag_run_id')
+    if not isinstance(val, str) or not val.strip() or val != val.strip():
+        raise CausalReplayError('release_plan.source_bag_run_id must be a non-empty string when present')
+    if r3_probe is not None:
+        r3_bag_id = getattr(getattr(r3_probe, 'ledger', None), 'bag_run_id', None)
+        if not isinstance(r3_bag_id, str) or not r3_bag_id.strip():
+            raise CausalReplayError('R3 mapping.bag_run_id must be non-empty when source_bag_run_id is specified')
+        if val != r3_bag_id:
+            raise CausalReplayError('release_plan.source_bag_run_id %r != R3 mapping.bag_run_id %r' % (val, r3_bag_id))
+    return val
...
-                 source_first=None, flow=None):
+                 source_first=None, flow=None, source_bag_run_id=None):
...
         self.run_id = str(run_id or '')
+        if source_bag_run_id is None:
+            self.source_bag_run_id = self.run_id or None
+        else:
+            if (not isinstance(source_bag_run_id, str)
+                    or not source_bag_run_id.strip()
+                    or source_bag_run_id != source_bag_run_id.strip()):
+                raise CausalReplayError('source_bag_run_id must be a non-empty string without surrounding whitespace')
+            self.source_bag_run_id = source_bag_run_id
...
-            'bag_run_id': self.run_id or None,
+            'bag_run_id': self.source_bag_run_id,
```

完整 4 文件补丁见 [`oxf_b1_r3_workcopy.patch`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/oxf_b1_r3_workcopy.patch)（`23,083 bytes`）。

---

## 3. CPU 实测命令与正反例账本

### 3.1 执行命令

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --write && \
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --check

CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1_r3/verify_b1_r3_cpu.py
```

输出摘要：`ALL 51 CHECKS PASSED; cuda_initialized=False`，机读账本落盘 [`b1_r3_cpu_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r3/b1_r3_cpu_summary.json)。

### 3.2 正反例全量账本

| 组别 | 检查项 | 实测结果 | 关键实证 |
|---|---|---|---|
| **S0 独立副本与旧回归** | `workcopy --check` / `--assemble` / 子进程导入隔离 | `PASS` | `torch.cuda.is_initialized() == False`；`scene` / `causal_replay` / `tmr_boundary` 均解析在临时装配的 R3 workcopy 内 |
| **S0 OXF-GATE 回归** | `test_oxf_gate_continuity.py` + `test_legacy_equivalence.py`（注入 `OXF_GATE_WORKCOPY`） | `PASS` | `rc=0`、`FAILURES: none` |
| **S1 配置正例** | `validate_b1_r3_configs` 校验 `run_id='20261119T_oxf_full_b1_r3'` + `source_bag_run_id='20261119T_oxf_ram_fix'` + `r3.mapping.bag_run_id='20261119T_oxf_ram_fix'` | `PASS` | 核对磁盘 FIX replay：`10,468` 事件（`6,725` KF + `3,743` PC）、`source_first=1710256665.278851`、`kf0_recv_ts < pc0_recv_ts`、`expected_r3_wall_budget_sec == 419.0` |
| **S1 配置反例 (6 项)** | 缺 `source_bag_run_id` / 空或 `null` / 错 `source_bag_run_id` / 错 replay (`global8`) / 放宽 R3 (`null`/训练 ID) / 把 FIX ID 填入训练 `run_id` | `PASS`（全拒） | 全部抛出 `ConfigValidationError` |
| **S1 Python 接口正反例** | `resolve_release_plan_source_bag_run_id` 与 `CausalReplayBridge` 省略 vs 空串 vs 错 R3 | `PASS` | 省略字段保持 `bag_run_id == run_id`；显式空/`null` 或 R3 `bag_run_id=None`/不匹配抛出 `CausalReplayError` |
| **S2 旧失败复现** | `run_id='20261119T_oxf_full_b1_r1'`、`source_bag_run_id=None` + R3 期待 `20261119T_oxf_ram_fix` | `PASS` | 队列清空且 `_pause_consumed` 置位，但 `pc_prov.is_initialized()=False`、`cam_prov.has_cameras()=False`；`inputs.sqlite3` 记 `rgb`/`cloud` 均 `unknown / bag run id mismatch`；R4 记 `cloud_outcome: unknown_provenance`；无 `ready_runtime.json`，触发 `measurement_stopped` |
| **S3 正例 1× 实速 FIX** | 原版 `FIX_REPLAY`（`10,468` 事件，`speed=1.0`）→ R3 → 双 Provider → 全门 → `mark_ready()` | `PASS` | `bridge._events[0]` 为 `keyframes/000000.npz`（`order=1`），`_events[1]` 为 `pointclouds/000000.npz`（`order=0`）；bootstrap + 首相机均成立后写 `ready_runtime.json`（`run_id='20261119T_oxf_full_b1_r3'`、`prefix_released_events=2`、`bootstrap_timeout=False`），`READY` 后继续释放事件 |
| **S3 正例前缀子集收口** | 连续 22 条 FIX 事件 → R3/R4 `bind_common_deadline` → 排空 | `PASS` | `consumed_before_target={'rgb': 1, 'cloud': 1}`、`first_remaining_progress_sec=0.04999947547912598`、`released=22/22`、`test_cameras=0`、`history_test=0` |
| **S3 队列空不足反例** | (A) 仅相机入窗、无点云 bootstrap (`bootstrap_timeout_sec=0.25`)；(B) 点云 bootstrap、首相机为 held-out `test` | `PASS` | 虽队列均为空，(A) `bootstrap_timeout=1` 无 READY；(B) `cam_prov.has_cameras()=False`、`wait_for_first_frame=False` 无 READY |
| **S4 错源 ID / test / unknown** | (1) `source_bag_run_id='wrong_bag_run_id'`；(2) `in23`/`out105`/`cam1:` 进回放；(3) 直连双 Provider 旁路（`max_keyframe_age_sec=0.0`） | `PASS` | 错源 ID 零入窗/零 history/零 A3 cache/无 READY；回放拒收 `in`/`out`/`unknown`；直连旁路 `CameraProvider` `bypass_rejected=4`、`PointCloudProvider` `skipped_oxford_gate=4`、`bootstraps=0` |
| **S5 exit 0 不放行评测** | `check_train_run_ready_for_eval` 校验真实失败目录 [`20261119T_oxf_full_b1_r1`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/) 及 5 个合成单因素反例 + 1 个完整正例 | `PASS` | 真实 `B1-R1` 虽 `guard.exit_code=0` 且 `watchdog=clean`，仍因 `missing_ready_runtime`、`guard_ready_wall_missing`、`r3_measurement_stopped`、`missing_recoverable_checkpoint`、`missing_or_empty_r4_events_jsonl` 被拒；仅缺 READY / `bootstrap_timeout=True` / 仅 `measurement_stopped` / 仅缺 `.pth` / 仅未闭合 R4 均被逐一拒绝；完整正例放行 |
| **S6 深度边界只读核对** | `CausalReplayBridge` 深度接口与 `oxf_entry_compensation1` 历史日志对照 | `PASS` | `CausalReplayBridge` 无 `get_lidar_depth_with_metadata`；`cam.lidar_depth=None`；`_aux_training_gate(..., policy='skip')` 返回 `action='use', status='no_aux_depth'`；历史 `compensation1` 有 `32` 次同告警、444/444 行 `lidar_valid_pixels=0`、`lidar_depth_loss=0.0`、`aux_depth_other_skip_total=0` |

---

## 4. 深度边界对照（只读核查，未改模态）

1. **告警位置**：[`scene/__init__.py#L867-L957`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/scene/__init__.py#L867-L957) 在 `self._bridge is not None` 时调用 `self._bridge.get_lidar_depth_with_metadata(...)`；而 `CausalReplayBridge` 仅负责异步队列回放，不提供该方法。异常被第 `953-957` 行捕获：记 `lidar_bind_error`，限频打印 `[CameraProvider] lidar_depth bind failed: 'CausalReplayBridge' object has no attribute 'get_lidar_depth_with_metadata'`，并将 `cam.lidar_depth = None`、`cam.lidar_input_provenance = None`。
2. **与原基线对照**：历史运行 [`20261117T_oxf_entry_compensation1`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/train_console.log) 同样使用 `CausalReplayBridge` 与 `--aux_depth_unknown_policy skip`，日志出现 `32` 次完全相同的 `lidar_depth bind failed` 告警；其 `model/loss_log.csv` 全部 `444` 行均记录 `lidar_valid_pixels=0`、`lidar_depth_loss=0.0`、`aux_depth_policy='skip'`、`aux_depth_unknown_drop_total=0`、`aux_depth_future_skip_total=0`、`aux_depth_other_skip_total=0`。
3. **`--aux_depth_unknown_policy skip` 实际生效点**：在 [`train_slam.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/train_slam.py) `_aux_depth_call_decision` 中，仅当 `getattr(cam, 'lidar_depth', None) is not None` 且 `probe is not None` 时才调用 `probe.ledger.classify('cloud', ...)` 判定跳过；当 `cam.lidar_depth is None` 时直接返回 `status='no_aux_depth'`、`action='use'`（RGB 正常训练）。因此该告警与历史 `compensation1` 行为完全一致，本轮未做任何模态或深度路径改动。

---

## 5. Architect Checkpoint（本轮收口）

- **root 基线实测（`python research/tools/code_metrics.py`，未变动）**：
  - `train_slam.py`: `lines=7339`, `flags=241`, `longest=[(3109, 'training'), (372, 'training_report')]`
  - `scene/__init__.py`: `lines=2201`, `flags=0`, `longest=[(404, '_ingest_loop_impl'), (143, '__init__')]`
  - `ros_bridge.py`: `lines=1319` · `replay_bridge.py`: `lines=967` · `scene/gaussian_model.py`: `lines=1285` · `gaussian_renderer/__init__.py`: `lines=286`
  - `scripts/`: `entries=379, tests=92, runners=19` · `utils modules`: `40`
- **独立副本指标对比（已审 `B1` CPU-FIX 工作副本 → 本轮 `B1-R3` 工作副本）**：
  - `train_slam.py`: `8254 → 8254`（`+0` 行），`flags: 257 → 257`（`+0`），`training(): 3953 → 3953`（`+0` 行，无需 waiver）
  - `scene/__init__.py`: `3160 → 3160`（`+0` 行），`_ingest_loop_impl`: `477 → 477`（`+0` 行）
  - `utils/causal_replay.py`（vs `integration/source/repo`）：`533 → 569`（`+36` 行；最长函数 `_load=93`, `mark_ready=69` 未增长）
- **new flags**：无（Python 接口 `source_bag_run_id` + 辅助函数 `resolve_release_plan_source_bag_run_id`，`0` 新 CLI flag）。
- **dead/duplicated code**：无；工作副本构建与配置/门禁校验集中在独立目录 [`cross_dataset/oxford_spires/oxf_full_b1_r3/`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py)。
- **verdict**：`ok`（CPU-only 验证闭环；**不授权**任何 GPU 训练——未来如启动宿主训练，须由 Planner/用户另批新鲜 run 与完整 `480+180 s` 单次额度，且实际运行必须采用本轮 R3 工作副本与 [`config_and_gate_r3.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py) 的配置/评测放行门）。
