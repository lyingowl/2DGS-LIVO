# DEPTH-D 独立复核：源时钟绑定修复与定点证据

日期：2026-10-21  
复核对象：`docs/stage6/tmr_preflight/tm_dynamic_depth_binding_diagnostic_report.md`（14984 B，SHA256 `1b2ac107…9dfb`）、`output/s6/tmr_preflight/dynamic_depth_diagnostic/` 当前产物、`scene/__init__.py` 当前工作树、新增 `scripts/test_dynamic_depth_binding.py`。  
边界：只读复核。未执行 GPU kernel、训练、ROS 重放，未修改实现/plan/旧 raw。仅做了 CPU 复算、`CUDA_VISIBLE_DEVICES=""` 的无设备负向复现，以及 `/tmp/opencode` 下的 patch 应用检查。  
说明：复核期间该任务产物在 21:33–21:38 有更新，本 review 以当前 `delivery_manifest.json`（21:38，20/20 条目 hash 自洽）为准，不针对旧版本。

## 0. 裁定

**代码修复：接受（限定）。** 根因链、生产接点、0.1 s 门限保留、时间语义分离、patch 基线均成立；本轮不需要新 GPU 才能接受这个已定位的接线错误修复。

**证据层面必须补正 1 项：** 报告 §6 / `evidence/provenance.md` 把新测试称为 CPU-only 且声明“未使用 GPU”，但该测试实际调用硬编码 `.cuda()` 的 `get_lidar_depth_with_metadata`。用 `CUDA_VISIBLE_DEVICES=""` 复跑会失败于 `ros_bridge.py:601`，因此当前 `cpu_test_new.log` 的 rc=0 **不可能来自无 GPU 运行**。这不改变代码裁定；补正方法见 §9-F1，不需要重跑训练或 ROS。

**不作为通过依据：** CPU 投影/门限通过只证明绑定接口可用，不等于真实 3D 动态候选/体素通过；报告对此的限定是正确的。M2V 实测不得回填。M3/N5 两臂必须共用同一修复并新建基线。

## 1. 根因核定：成立

### 1.1 代码链

当前源码与报告一致：

- `ros_bridge.py:324-325`：`time_alignment_mode=recv` 时 `chosen_ts = recv_ts`，`recv_ts = rospy.Time.now()`（`ros_bridge.py:297`）。
- `ros_bridge.py:455`：点云缓存条目 `ts = pc_msg.header.stamp.to_sec()`，按源时间入表。
- `ros_bridge.py:583`：`dt = abs(best['ts'] - query_ts)`；`ros_bridge.py:591-598`：`dt > max_dt` 即返回 `None, dt, best['ts']`。
- 修改前 `before/scene__init__.py:561,579`：`CameraProvider` 把 `kf['ts']`（recv 墙钟）直接作为 `query_ts`。

因此查询时钟与缓存时钟不同域，`dt` 等于墙钟与 bag 头的 epoch 差；0.1 s 门限对每帧失败。该链路与报告结论一致。

### 1.2 独立复算（不是照抄报告）

从两个 accepted attempt 的 `frame_identity_probe.jsonl` 逐行重算：

| 项 | 独立结果 | 报告 |
|---|---|---|
| ON 帧数 / bound=true | 356 / 0 | 一致 |
| OFF 帧数 / bound=true | 359 / 0 | 一致 |
| ON `lidar_depth_dt` min/max | 60113060.30287123 / 60113060.70290637 | 一致 |
| OFF `lidar_depth_dt` min/max | 60112900.043153524 / 60112901.045500994 | 一致 |
| ON `ts − header_ts` min/max | 60113060.32298899 / 60113060.808561325 | 一致 |

`on_s0/model/loss_log.csv` 独立重算：114 行；`lidar_valid_pixels`、`depth_detection_valid_pixels`、`dynamic_candidate_points`、`confirmed_dynamic_voxels`、`voxel_update_total`、`lidar_depth_loss` 全部 0；`lidar_depth_dt` 均值 60113060.5211213；`dynamic_mask_ratio` 0.4055859–0.5570052，均值 0.4856580。全部与报告一致。

帧 0：`header_ts=1732437229.8434126`，`recv_ts=ts=1792550290.1664016`，最近云 `1732437229.8635304`，旧 dt `60113060.30287123`，bound=false。与 `trace_frame0.json` 一致。

stderr 计数：`run_on_stderr.log` 28 条、`run_off_attempt3_stderr.log` 28 条（终选 OFF attempt 为 `attempt_20261021T023527Z`）；当前报告的“两臂成功 attempt 各 28 条”与 `m2v_zero_chain_summary.json` 的 `off_log` 指向一致。被废弃的 `attempt_20261021T023345Z` 失败且无帧，不应作为该计数来源。

### 1.3 不是空缓存 / 投影 / 外参

- 拒绝告警带 `closest dt=...`，说明最近云存在；dt 为有限值。
- 用 `real_bag_samples.npz` 在纯 CPU 上独立重算 `w2c = T_lidar_camera @ inv(T_world_lidar)` 与 z-buffer：

| 样本 | 源 dt (s) | 前向点 | 有效像素 | min/median/max (m) |
|---:|---:|---:|---:|---:|
| 0 s | 0.02011776 | 5031 | 1689 (2.1992%) | 1.2774708 / 6.4236689 / 11.3657751 |
| 60 s | 0.01006246 | 1169 | 381 (0.4961%) | 1.5178492 / 2.2338355 / 4.0080118 |
| 120 s | 0.02018523 | 4963 | 1395 (1.8164%) | 1.4987150 / 5.5851049 / 8.4368734 |

与报告 §2.3 逐位一致。故坐标/内参/外参不解释零链路，失败点在查询时间戳。

**结论：报告根因成立，且不是竞争/空缓存/投影错误。**

## 2. 修复接线核定：成立

### 2.1 真实生产接点已改

生产调用点只有一处：`CameraProvider._ingest_loop_impl` 的绑定块（`scene/__init__.py:599-607`）。当前代码：

- `lidar_query_ts = _lidar_query_ts(kf)`（`scene/__init__.py:599`）
- `get_lidar_depth_with_metadata(query_ts=lidar_query_ts, …)`（`:602`）
- `get_lidar_provenance(query_ts=lidar_query_ts, …)`（`:620`）

`grep` 全仓未见第二个生产调用点；`replay_bridge` 只复制已记录的 `lidar_query_ts`，不重新绑定。M2V 是在线 `ros_bridge`/`CameraProvider` 路径（probe 中有 `lidar_depth_dt` 即证明该块执行过），所以这不是“只改 helper、生产接点未动”。

`_keyframe_to_camera` 分别保留 `cam.ts`（调度时钟）、`cam.recv_ts`、`cam.header_ts`、`cam.lidar_query_ts`、`cam.lidar_cloud_ts`（`scene/__init__.py:181-192`），下游 `camera_history` 白名单也包含 `lidar_query_ts`。修复后日志可区分两种时钟。

### 2.2 recv 调度与 0.1 s 门限保留

- `kf['ts']` 未被改写；`CameraProvider` 的 stale 判定仍用 `kf_ts`（recv），见 `scene/__init__.py:550-560`。
- 绑定仍传 `max_dt=self._lidar_depth_max_dt`（`:607`）；M2V 配置 `lidar_depth_max_dt=0.1`，`train_slam.py:3824` 的候选门限仍是 `lidar_depth_dt <= lidar_depth_max_dt`。没有扩大门限、没有倒填 stamp。
- `dynamic_depth_abs_threshold=0.3`、`dynamic_mask_quantile=0.7`、`dynamic_mask_fuse=and`、`dynamic_mask_from_depth/residual=true`、`use_lidar_depth_loss=true` 均未在 patch 中改动。

### 2.3 源 stamp 缺失语义：基本诚实，但有可读性缺口

`_lidar_query_ts`（`scene/__init__.py:100-124`）在 `header_ts` 缺失/非正/非有限时回退 `kf['ts']`。回退后仍走同一个 0.1 s 门限：recv 查询对源时间缓存会被拒，`lidar_depth=None`，巨大 `lidar_depth_dt` 保留，不会伪造同步。因此“不把 recv 当物理同步证据”这一点成立。

两点非阻断观察：

1. 没有显式的 `source_clock_missing` 标志；只能从 `bound=false` + 巨大 dt 推断。当前下游没有把 `lidar_query_ts` 当作物理同步证据（仅日志/历史记录），所以可接受；建议注释或日志明示 fallback。
2. `float(kf.get('header_ts', float('nan')))` 若遇到 `header_ts=None` 会抛 `TypeError`，被绑定块的 `except` 捕获并令 `lidar_depth=None`（fail-safe，但会静默失去绑定）。当前 `ros_bridge` 始终写 float，M2V 不受影响；不建议本轮为此扩大 patch，未来接入可空字段时再加 try/except 即可。

另：`offset` 模式保留 `header+time_offset_sec` 的旧语义；由于点云缓存不应用 offset，`time_offset_sec≠0` 时仍是“源时钟+用户修正 vs 源时钟”的混合语义。报告 §9 已把它列为未验证项，本轮不要求解决。

## 3. CPU 定点证据核定：内容成立，标签不成立

### 3.1 真正在 CPU 上成立的证据

- 我用纯 CPU 重算了 `real_bag_samples.npz` 的投影，结果与 `real_bag_projection.json` 完全一致（见 §1.3）。
- `scripts/test_depth_projection.py` 我用当前 Python 直接复跑：`depth z-buffer CPU tests passed`，覆盖同像素近点胜出、空点云全 `inf`、dtype/device 保持。该测试只提取 `_zbuffer_min_depth`/`project_lidar_to_depth`，是真正的 CPU 纯函数测试。
- 新增测试的源时钟选择（recv→header、header/offset 保持、缺 header 回退）和 AND mask 逻辑本身是纯 CPU 可验证的。

### 3.2 新测试的投影分支实际依赖 `.cuda()`

`scripts/test_dynamic_depth_binding.py` 的 `test_time_gate_and_projection` 加载并直接调用 `ros_bridge.get_lidar_depth_with_metadata`；该函数在有效匹配路径硬编码：

```python
points_t = torch.from_numpy(points_np).float().cuda()   # ros_bridge.py:601
pose_t   = torch.from_numpy(pose.astype(np.float32)).cuda()
K_t      = torch.from_numpy(K).float().cuda()
```

测试没有 shim、没有设备参数。`evidence/provenance.md` 记录的运行命令是 `gs_env/bin/python scripts/test_dynamic_depth_binding.py`；`gs_env` 中 `torch.cuda.is_available()==True`（我仅查询了可用性，未执行 kernel）。用无设备环境复现：

```text
CUDA_VISIBLE_DEVICES="" gs_env/bin/python scripts/test_dynamic_depth_binding.py
→ RuntimeError: No CUDA GPUs are available
  at ros_bridge.py:601 in get_lidar_depth_with_metadata
```

因此当前 `cpu_test_new.log` 的 rc=0 与“未使用 GPU”的声明不能同时成立：要么那次运行使用了 GPU 的微小 tensor 投影，要么存在未记录在测试/命令中的 shim。报告 §6 与 §1 的“CPU-only / 没有运行 GPU”表述不准确。

### 3.3 逻辑本身仍然正确

我在纯 CPU 上把 `.cuda()` 置为 identity 后复跑同一测试：4 行输出全过（source-clock / time-gate+projection / AND-fuse / total）。结合 §3.1 的独立 CPU 投影复算，测试所检查的**函数逻辑**成立；问题只在“这次 rc=0 是否为 CPU 运行”的证据标签，不是生产修复的功能缺陷。

## 4. AND 退化到 residual：真实逻辑与 mask 比例

`train_slam.py:3771-3779` 先生成 residual mask；`train_slam.py:3784-3810` 只有在

```python
dynamic_mask_from_depth and lidar_depth is not None \
and lidar_depth_dt <= lidar_depth_max_dt and iteration >= dynamic_detect_from_iter
```

时才构造 `depth_dynamic_mask` 并执行 `&`；否则 `dynamic_mask` 保持 residual-only，`dynamic_mask_ratio` 保持 `train_slam.py:3779` 的值（深度分支的 `:3807` 不执行）。M2V 中该条件因 `lidar_depth=None` 恒假，故 AND 未执行。

决定性证据：`depth_detection_valid_pixels=0` 意味着即便分支执行，`depth_dynamic_mask` 也为全 False，AND 必为 0；而实测 mask 为 0.4056–0.5570。故 48.6% 只能是 residual-only mask，不是 AND 结果。

对 48.6% 的解释方向正确：0.7 分位在膨胀前选约 30%（并列时略少），再经 5×5 膨胀扩张到约 0.49。CPU 测试验证了“无膨胀≈0.30”和“深度全无效时 AND=0”，但没有用真实 residual 图分解出 0.4857 中膨胀贡献的精确份额。建议措辞保持“分位+膨胀后的空间扩张”，不要把 48.6% 说成可精确归因的测量值；这不影响“分支被跳过”的核心结论。

## 5. 共享到 ctl/N5 与基线影响：报告已覆盖

- 报告 §7 明确两臂配置同为 `recv`，必须共用修复后的 `scene/__init__.py`，不能只修一臂。
- 修复会恢复此前恒 0 的 `lidar_depth_loss`（`train_slam.py:3929-3948` 以 `lidar_depth is not None` 为前提；M2V 权重 0.1/0.05 已核对）并让 `dynamic_mask_from_depth` 真正有机会执行；因此 M3/N5 的训练输入和 ON 臂动态链路相对 M2V 改变，不能续用 M2V 绝对数值，需要新基线。报告已写明“M2V 是 pre-fix 输入接线，深度 loss 实际为 0，不能回填”。
- 发布侧第二时钟门（`train_slam.py:4252-4263`，源时间体素 vs `rospy.Time.now()`）确实存在，且不是本轮零链路的成因；报告不改它、要求在 GPU 确认前二选一（sim time 或源对源），判断正确。该门会让 `source_to_publish_latency_sec≈6×10^7`、`frontend_clock_safe=False`，所以“体素非空但发布为空”不能反推本修复失败。

## 6. Patch 与 dirty 基线核定：通过

- `before/scene__init__.py` SHA256 `eda74a0c…07cc`，当前 `scene/__init__.py` `1eb2a8b7…e7d5`，两者差即 `increment.patch`（`19fd83ce…`）。
- 在 `/tmp/opencode` 用 `before` 副本执行 `patch -p1`：`scene/__init__.py` 与 `scripts/test_dynamic_depth_binding.py` 均成功，结果 hash 与当前工作树**逐字节一致**。
- 对 `git show HEAD:scene/__init__.py` 应用同一 patch：hunk #4 失败（HEAD 与 dirty 基线的绑定块不同）。这说明 patch 明确基于本次 dirty 基线，而不是 HEAD；不会把历史脏改动回退成 HEAD 版本。
- Patch 只包含 3 个 `scene/__init__.py` hunk + 新增测试，没有碰 plan/review/raw/阈值/其他源文件。
- `delivery_manifest.json` 当前 20 个条目按文件重算 hash/bytes 全部一致；`source_after` 两文件 hash 与工作树一致。

## 7. SCALE-V 勘误抽查：已完成，raw 保留

仅抽查，不重审 SCALE-V 结论：

- `gpu_samples.csv` 147 行；独立重算最大 util = **65%**，样本 `1792587616.610090662`，`1719MiB,6144MiB`。
- `env.json` 已为 `peak_util_pct=65` 并带 `peak_util_sample_ts`/`correction` 说明。
- raw `gpu_samples.csv` SHA256 `38551078c7691e9195a31d8e08b9234034a15cae274ec19c672b2acfede1edd4`，与 `CORRECTION.md` 记录一致；`correction/before/` 保留了 report/env/warnings/manifest 的修改前副本。
- 未改 raw 日志、主结果或独立 review；65% 仍按 1 Hz 采样下界表述。该项无需再审。

## 8. 接受边界

- 接受的是“源时钟查询”这处代码错误修复，不是“动态体素已通过”。
- CPU 通过不能替代真实渲染 alpha/深度一致性、候选生成和体素确认；`confirmed_dynamic_voxels` 仍可能为 0，验收应看 `lidar_valid_pixels`、`depth_detection_valid_pixels`、`dynamic_candidate_points` 及时间字段。
- M2V 的 0 值、mask 比例和 loss 不得回填；M3/N5 需要同修复、同阈值、新基线。
- `lidar_query_ts == header_ts`、`recv_ts` 独立保留、`|lidar_query_ts − lidar_cloud_ts| ≤ 0.1` 应作为后续 GPU 单次确认的验收列；报告 §8 的单臂方案适合作为一次确认，不需要四跑。

## 9. 发现与最小修法

### F1（必须补正，证据层面）：新测试不是 CPU-only

**事实：** §6/provenance 声称 CPU-only、未用 GPU；但 `get_lidar_depth_with_metadata` 在有效匹配路径硬编码 `.cuda()`（`ros_bridge.py:601-604`），测试无 shim；`CUDA_VISIBLE_DEVICES=""` 复跑失败于该行。当前 rc=0 日志必然来自有 GPU 的环境（或未记录的 shim）。

**最小修法（不重跑训练/ROS，不改生产代码）：**

1. 在 `scripts/test_dynamic_depth_binding.py` 中，把有效匹配的三项投影断言改为直接调用纯函数：

   ```python
   depth = project_lidar_to_depth(
       torch.from_numpy(xyz), torch.from_numpy(pose),
       torch.from_numpy(K), H, W)
   ```

   `get_lidar_depth_with_metadata` 只保留 `dt > max_dt` 的拒绝断言（该路径在 `.cuda()` 之前返回）。或等价地，在测试内显式 shim `torch.Tensor.cuda = lambda self, *a, **k: self`，并在文件头注明“CPU-only harness”。
2. 用 `CUDA_VISIBLE_DEVICES="" gs_env/bin/python scripts/test_dynamic_depth_binding.py` 重录 `cpu_test_new.log`/`.rc`。
3. 更新测试 hash、`increment.patch`、`delivery_manifest.json`，并把 §6/provenance 的“CPU-only”改为与实际命令一致。

若不改测试，则必须把 §1/§6/provenance 改为“GPU tensor-only micro-check（无 rasterizer/训练/ROS）”，但这不满足本轮“CPU 检查”的验收口径，故推荐上面的 shim/纯函数方案。

### F2（非阻断，措辞）：48.6% 的分解

报告把 0.4857 解释为“0.7 分位 + 5×5 膨胀”。核心结论（AND 未执行、residual-only）已由 `depth_detection_valid_pixels=0` 与 mask 非零决定；但精确的膨胀贡献未测。建议把 §4 第 3 点写成“分位选择加膨胀后的空间扩张”，不要把 0.4857 当成可精确归因的数值。无需新增测试平台。

### F3（非阻断，可选加固）：`header_ts=None`

`_lidar_query_ts` 的 `float(kf.get('header_ts', …))` 对 `None` 会抛异常，虽被绑定块捕获并 fail-safe 为 `lidar_depth=None`，但会失去绑定。当前生产者不产生 `None`，可不在本轮改；未来接入可空 stamp 时用 try/except 视为“无 header”。

## 10. 结论

**限定接受。** 根因、修复接点、0.1 s 门限、recv 调度保留、缺失源 stamp 的诚实回退、AND→residual 逻辑、dirty 基线 patch、SCALE-V 勘误均经独立复算成立。唯一需要在报告中补正的是 §6 CPU-only 证据的可复现性/标签（F1）；补正后即可把该节作为 CPU 定点证据引用。无需新 GPU 才能接受本次代码修复；真实 3D 动态通过仍需一次单臂 GPU 确认，且不能用 CPU 结果替代。

---

### 附：本轮复核实际执行的检查

| 检查 | 方式 | 结果 |
|---|---|---|
| probe/loss 数值 | 逐行重算 accepted attempts 的 JSONL/CSV | 与报告一致 |
| 真实 bag 投影 | 纯 CPU 重算 `npz` + AST 提取 `project_lidar_to_depth` | 三帧逐位一致 |
| bag 身份 | `sha256sum` + `rosbag info` | `e2934eac…`，11718 条，146 s，云 5859/图 2929 |
| 新测试（CPU） | `torch.Tensor.cuda` 置 identity 后运行 | 4 行全过 |
| 新测试（无设备） | `CUDA_VISIBLE_DEVICES="" gs_env/bin/python …` | 失败于 `.cuda()`（证明非 CPU-only） |
| 既有投影测试 | 当前 Python 直接运行 | `depth z-buffer CPU tests passed` |
| patch 基线 | `before` 副本 `patch -p1` | 与工作树 byte-identical |
| patch 对 HEAD | `git show HEAD:scene/__init__.py` 上应用 | hunk #4 失败（非 HEAD 基线） |
| manifest | 重算 20 个条目 | 20/20 一致 |
| SCALE-V | 重算 `gpu_samples.csv`；查 raw hash | 65%，raw 未改 |

复核对象关键 hash：report `1b2ac107…9dfb`；`scene/__init__.py` `1eb2a8b7…e7d5`；`before` `eda74a0c…07cc`；test `e00a4c5b…9c37`；patch `19fd83ce…a4a1`；summary `2d545ece…92f0`；trace `35d3e891…9056`；projection `760df7c9…2495`；npz `78c08cf0…f2c9`；frame recheck `ef69d331…6cea`。
