# Architect Landing Note — `OXF-GEOM-R1`（`DEC-063` 路径 A）

- **实验编号**：`OXF-GEOM-R1`（关联 [`G5 / G8 / G14 / G16`](../../research/goal_tree.md) 与 [`DEC-063`](../../research/decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 路径 A `Phase 0 + P1`）
- **当前状态**：`planned`（仅架构落点设计与预注册，**当前尚未修改任何源码、未启动 GPU**）
- **核心问题定界**：
  - 在 `SEED-OXF-R1` 上，`BDG` 相对 `B0` 于 Oxford `360 s TLS` 退让 `+3.9 cm`（`chamfer 0.5092` vs `0.4698 m`），已准入相机渲染深度稳定偏浅 `7.4–12.7 cm`（[next_round_upgrade_proposal_draft.md](../graduation/next_round_upgrade_proposal_draft.md) §1.2）。
  - 两大直接代码原因是：① 回放桥 `CausalReplayBridge`（[utils/causal_replay.py](../../utils/causal_replay.py#L46)）未实现 `get_lidar_depth_with_metadata`，导致 `CameraProvider`（[scene/\_\_init\_\_.py](../../scene/__init__.py#L829-L893)）抛出异常并捕获回退，全全程 **`lidar_depth_loss = 0.0`**；② 默认 `--lambda_normal_from_iter = 7000`（[train_slam.py](../../train_slam.py#L5599-L5614)）高于 Oxford `360 s` 实测终态步数（`5,547` / `5,817`），导致 **`normal_loss = 0.0`**。

---

## 一、`code_health.md` 与零主干污染边界

| 文件 / 目录 | 允许状态 | 预算与具体约束 |
|---|---|---|
| `train_slam.py`（核心 `training()`） | **禁止修改** | 维持 `7,544` 行、`training() = 3,059` 行、`flags = 278`；Oxford 隔离工作副本 `workcopy/train_slam.py` 已在 L4442 设置 `camera_provider._bridge = bridge` |
| `scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py` | **主干禁止修改** | 维持 `2,317` / `1,524` / `1,325` / `967` 行；隔离工作副本仍沿用 `build_seed_oxf_workcopy.py` 的 `_sample_rng` 最小补丁 |
| 冻结母仓 `output/stage_sota/gs_a6/source/repo` | **严禁触碰** | 保持只读历史基准 |
| `utils/causal_replay.py`（& 工作副本叠加层） | **最小局部落点**（待阶段批准后编辑） | 仅新增默认关闭的 `enable_causal_depth_bind=False` 开关、有界因果点云缓存与 `get_lidar_depth_with_metadata(...)`，单函数 `<= 120` 行 |
| `scripts/oxf_geom_r1/` & `scripts/tests/test_causal_replay_depth.py` | **新增隔离脚本** | 构建工作副本、覆盖 `utils/causal_replay.py`、纯 CPU 单测、运行器、加强评测与分析汇总，单函数 `<= 120` 行 |

---

## 二、核心接口设计与严格因果规范

### 2.1 `CausalReplayBridge` 因果点云缓存与 `get_lidar_depth_with_metadata`

1. **严格仅在 `_release()` 写入已释放点云**（[utils/causal_replay.py](../../utils/causal_replay.py#L280-L299)）：
   - 在 `CausalReplayBridge.__init__` 新增 opt-in 参数 **`enable_causal_depth_bind: bool = False`**、**`causal_cloud_cache_maxlen: int = 64`** 与内部锁 `self._cloud_cache_lock = threading.Lock()`、有界双端队列 `self._released_cloud_cache = collections.deque(maxlen=max(1, int(causal_cloud_cache_maxlen)))`。
   - 仅当 `enable_causal_depth_bind=True` 且 `event['kind'] == 'pointcloud'` 时，在 `_release()` 将 `{'ts': float(data['ts']), 'xyz': np.asarray(data['xyz'], dtype=np.float32), 'recv_ts': float(data['recv_ts']), 'input_provenance': data.get('input_provenance')}` 压入 `_released_cloud_cache`。
   - **严禁预读 `self._events` 索引**：未到达触发时刻、尚未经过 `_release()` 释放的点云在物理上不可进入 `_released_cloud_cache`（即严格尊重已记录的因果发布时间线 `recv_ts`）。
2. **源时因果查询与单一原子快照绑定契约（消除两次查询竞态，匹配 [ros_bridge.py](../../ros_bridge.py#L1141-L1285) 与 [scene/\_\_init\_\_.py](../../scene/__init__.py#L824-L883)）**：
   - **消除两次查询竞态的关键接线（采纳 `SVC-D2 B3` 原子契约）**：在默认路径（`dynamic_order_binding=False`）下，`CameraProvider` 会先后分开调用 `get_lidar_depth_with_metadata`（第 849 行）与 `get_lidar_provenance`（第 879 行），并发释放线程可能在两调用间隙向缓存写入更近的点云从而导致“深度来自旧帧、溯源来自新帧”的错配竞态。因此工作副本 `workcopy/train_slam.py` 第 4436 行在启用 `--causal_replay_depth_bind` 时**必须同步将 `dynamic_order_binding=True` 传入 `CameraProvider`**（`bool(getattr(slam_args, 'dynamic_order_live', False) or getattr(slam_args, 'causal_replay_depth_bind', False))`），强制走 [scene/\_\_init\_\_.py](../../scene/__init__.py#L824-L847) 与 [第 871–876 行](../../scene/__init__.py#L871-L876) **单次原子 `return_binding=True` 路径**，确保深度、时间戳、证据与 `input_provenance` **严格来自同一次加锁点云快照**（不做第二次最近邻查询）。
   - **主实现方法 `get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W, max_dt=0.3, return_evidence=False, return_binding=False, return_cpu_points=False)`**（以及仅在非绑定回退路径下按 `(query_ts, cloud_ts)` 唯一记录或同步 `self._last_bound_snapshot` 校验的双重防御 `get_lidar_provenance`，默认要求走 `return_binding=True` 原子路径）：
   - **当 `enable_causal_depth_bind=False`**：`_release()` 不缓存点云；深度绑定保持禁用前等价状态（`SEED-OXF-R1` 历史行为位级零变化）。
   - **因果时间窗过滤**（在 `self._cloud_cache_lock` 内单次选中唯一快照并立即拷贝其 `ts / xyz / input_provenance` 引用，锁外完成投影）：
     - 仅考虑 `self._released_cloud_cache` 中满足 **`cloud_ts <= float(query_ts)`** 且 **`0.0 <= float(query_ts) - cloud_ts <= float(max_dt)`** 的已释放点云，取 `query_ts - cloud_ts` 最小者（即最近历史点云，`dt = float(query_ts) - cloud_ts`）。
     - 若无满足条件点云，返回 `(None, nearest_dt_or_None, nearest_ts_or_None, ...)`（与 `ros_bridge.py:1227-1233` 一致：`depth=None`），绝不越界取 `cloud_ts > query_ts` 的未来点云；注：`workcopy/train_slam.py:4419` 显式传入 `slam_args.lidar_depth_max_dt`（默认 `0.1`），因此 `OXF-GEOM-R1` 运行器必须显式传 `--lidar_depth_max_dt 0.3` 才能启用 `0.3 s` 因果窗。
   - **诚实因果边界声明**（遵循 `OX_REPLAY` 物理事实，[utils/causal_replay.py](../../utils/causal_replay.py#L7-L11)）：`OX_REPLAY` 未保存原始驱动进包单调序，故“因果性”以已释放事件调度器 `recv_ts` + `cloud_ts <= query_ts` 源时间边界共同保证。
3. **投影、近表 Z-buffer 与 `inf` 哨兵值完全对齐（关键安全约束）**：
   - 输入 `pose` 已是 `world -> camera`（由 [utils/causal_replay.py](../../utils/causal_replay.py#L222) 与 [scene/\_\_init\_\_.py](../../scene/__init__.py#L830) 确认，`points_cam = points_world @ R.T + t`）。
   - 仅保留 $z > 0.01\text{ m}$ 且投影整数像素 $(u, v) \in [0, W) \times [0, H)$ 的点，使用与 [ros_bridge.py](../../ros_bridge.py#L1269-L1280) 完全等价的最小深度 Z-buffer（最近表面胜出，支持 CUDA Tensor 及纯 CPU 单元测试回退），**严格返回形状 `(H, W)`（非 `(1, H, W)`），未命中像素填充 `float('inf')`（严禁填 `0.0`，否则 `_compute_lidar_depth_loss` [`lidar_depth < 1e6`] 会将未观测像素误当 `0 m` 深度监督！）**。
   - 返回元组与 `binding` 精确匹配 `scene/__init__.py:836-883` 与 `ros_bridge.py:1182-1215` 期望：`binding` 必须包含 `'schema': 'tmr-causal-cloud-binding-v1'`、`'cloud_ts'`、`'dt_sec'`、`'pair_source_ts'`、`'input_provenance': dict(best['input_provenance'])` 及扁平化 `'input_id'` / `'bag_run_id'` / `'bag_record_index'`；若 `return_evidence=True`，返回包含 `'source': 'causal_replay'` 与 `'source_ts': float(cloud_ts)` 的 dict；`return_cpu_points=True` 附加 `xyz`。

### 2.2 提前法向损失激活检查（零源码改动）

- 核对 [train_slam.py](../../train_slam.py#L5599-L5614) 确认：
  - `lambda_normal_from_iter` 由 `slam_args` 控制（默认 `7000`），且仅当 `exclude_dynamic_from_rgb_loss and dynamic_mask is not None` 时才会将 `normal_loss` 清零。
  - 在静态 `Oxford` 跑法下 `exclude_dynamic_from_rgb_loss = False`（`dynamic_mask = None`），因此直接传入命令行参数 **`--lambda_normal_from_iter 2500 --lambda_normal 0.05`** 即可在 `iteration > 2500` 后真实激活 `normal_loss`（无需修改 `train_slam.py`）。

### 2.3 工作副本隔离接入与 CLI 预算

- `scripts/oxf_geom_r1/build_oxf_geom_workcopy.py` 复用 `scripts/seed_oxf_r1/build_seed_oxf_workcopy.py` 组装隔离工作副本后：
  1. 用已通过测试的本仓新版 `utils/causal_replay.py` 覆盖 `workcopy/utils/causal_replay.py`（校验 SHA-256）；
  2. 为 `workcopy/train_slam.py` 的 `CausalReplayBridge(...)` 调用、CLI 解析与 `CameraProvider(..., dynamic_order_binding=...)`（第 4436 行）添加 **1 个默认关闭开关**：`--causal_replay_depth_bind`（help 须带 `[OXF-GEOM-R1, experimental]` 标签），仅在显式开启时向 `CausalReplayBridge` 传递 `enable_causal_depth_bind=True` 并启用 `dynamic_order_binding=True`（走 `return_binding=True` 单一原子快照路径，严禁两次分离查找）。
  3. **主干 CLI 预算**：`0` 个新核心主干 flag（`train_slam.py=7544`、`flags=278` 不变）。

---

## 三、GPU 启动前强制纯 CPU 单元测试门（`scripts/tests/test_causal_replay_depth.py`）

1. **`test_legacy_default_off_passthrough`**：`enable_causal_depth_bind=False` 下不缓存点云，返回与旧行为一致。
2. **`test_strict_causality_no_future_and_unreleased`**：① 未经过 `_release()` 的 `self._events` 点云不可查询（即使 `cloud_ts <= query_ts`）；② 已释放点云中若 `cloud_ts > query_ts` 严禁匹配；③ 精确命中 `0 <= query_ts - cloud_ts <= max_dt` 的最近历史点云，超出 `max_dt` 返回 `(None, ...)`。
3. **`test_zbuffer_nearest_surface_inf_sentinel_and_loss`**：构造同像素前后遮挡两空间点及固定 `world->camera` 外参，验证返回形状 `(H, W)`、最近深度 `z_min` 胜出、未命中像素为 `float('inf')`（**绝非 `0.0`**），并与 `_compute_lidar_depth_loss` 验证未命中像素不产生虚假零深度监督。
4. **`test_atomic_snapshot_binding_skip_policy_and_thread_safety`**：验证在 `dynamic_order_binding=True`（`return_binding=True` 单次调用）下，即使紧接着并发释放更近的新点云，同一相机的 `depth` 与 `binding['input_provenance']` 仍**严格绑定自同一个点云快照**并能通过 `--aux_depth_unknown_policy skip` 准入契约；并发读写 `_release` / 查询无竞态异常；校验工作副本 `workcopy/train_slam.py:4436` 接线及 `OXF-GEOM-R1` 运行器显式传递 `--lidar_depth_max_dt 0.3`、`OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`。

---

## 四、Architect 结论

- **`approve`（条件批准，待进入 Stage 0 实现）**：严禁跳过纯 CPU 单测直接跑 GPU；若扩展核心 `utils/causal_replay.py` 同步进主干 `code_metrics.py` 检查须保证最长函数 `<= 120` 行且 `train_slam.py` / `scene/` / `ros_bridge.py` 净增 `0` 行。
