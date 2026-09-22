# T-S6-7b render/other 细分计时诊断报告

**状态**：已完成（插桩 + 最小可行性测试 + 在线诊断 run + ①–④ 数据结论）。
**性质声明**（与 plan §12.6 同级）：纯诊断性任务，不重新判定 H6、不重开阶段 6 验收、
不解锁阶段 7、不设通过/失败阈值、不写入 `docs/paper_evidence.md`。阶段 6 维持
「已关闭（未通过）」，H6 未通过结论不因本轮工作改变。

**基准提交**：`bd5f47d`；**插桩/脚本/报告首批提交**：`a8adc3e`（+ `fe5c5c9` 补 hash）；
**在线 run 与分析结果提交**：`03b23c4`（本报告最终版、原始产物、分析脚本扩展同批）。

**诊断 run**：`rb_diag001`，2026-09-22 09:55–09:58，sim 时钟，Dynamic01.bag +
FAST-LIVO2 同机，固定窗口 `[T1, T1+60s]`（T1=1790042169.0096），窗口内 824 个训练
迭代、824 条 `[TIMING_SUB]`。
**原始产物**：`docs/stage6/s6_rb_diag001_raw_results/`（含 `train_stdout.log`、
`loss_log.csv`、`fps_log.csv`、`gpu_mem.csv`、`gpu_util.csv`、
`s6_render_breakdown.json` 及 provenance）。
**分析脚本**：`scripts/s6_analyze_render_breakdown.py --run rb_diag001 --compare-run iso_w1`。

---

## 1. 交付范围与状态

| 项目 | 内容 | 状态 |
| --- | --- | --- |
| 1 | `--enable_render_breakdown` argparse 参数（阻塞项） | ✅ 完成 |
| 2 | 删除死代码 `_breakdown_enabled()` | ✅ 完成 |
| 3 | `_SUB_SEGMENTS_BREAKDOWN` 对齐为 5 字段 | ✅ 完成 |
| 4 | `[gt]` 热路径 f-string → `%` 延迟求值 | ✅ 完成（位置差异见 §3.1） |
| 5 | `[depth]` 热路径 f-string → `%` 延迟求值 | ✅ 完成（位置差异见 §3.1） |
| 6 | `voxupdate` 子计时器 | ✅ 完成（不重复计 `mask`，见 §3.2） |
| 7 | `convjson` 子计时器 + `inc_sync()` | ✅ 完成（计数点精确化，见 §3.3） |
| 8 | `mask` 段内同步计数 | ✅ 完成 |
| — | 验证清单 1–7 | ✅ 全部通过（§4） |
| — | 单元级最小可行性测试 | ✅ 全部通过（§5.1） |
| — | 分析脚本 `scripts/s6_analyze_render_breakdown.py` | ✅ 完成（§5.2/§5.3） |
| — | 在线诊断 run（T-S6-7b 数据采集） | ✅ 完成（§6） |
| — | ①–④ 数据结论 | ✅ 完成（§7） |

T-S6-7a（门槛②依据补齐）与 T-S6-7c（路径 1 可行性判断）不在本次 §12.6.1 实施范围内，
本报告不覆盖。

---

## 2. 代码实施明细

所有新代码均受 `--enable_render_breakdown` 门控，默认路径行为不变；
`_SUB_SEGMENTS`（9 字段）未改动，已有 `_sub.add()` 锚点未移动。

1. **argparse**（`train_slam.py:3360`）：紧跟 `--verbose_slam_logs` 新增
   `--enable_render_breakdown`（`action='store_true'`, default False）。
2. **死代码**：删除未被调用的 `_breakdown_enabled()`（原 414–416 行）。
3. **元组对齐**：`_SUB_SEGMENTS_BREAKDOWN = ('sched', 'gtprep', 'voxupdate',
   'convjson', 'raster_gpu')`；新增 `_SUB_NON_ADDITIVE = ('raster_gpu',
   'voxupdate')`（嵌套计时不计入 `close()` 的加和，见 §3.4）。
4. **`[gt]`/`[depth]`/`[depth_source=multiframe]` 日志**：`loginfo_throttle`
   的 f-string 改为 `%` 惰性求值，消除 throttle 失效导致的逐迭代 eager 求值
   （`[depth]` 的 4 个 CUDA tensor 归约在发射时才同步）。
5. **`voxupdate`**（`train_slam.py:2601-2612`）：以 `_ts_bd` 链包夹
   `with dynamic_voxel_lock:` 块；`mask` 原有锚点与 `_sub.add('mask', _ts)` 保持原位。
6. **`convjson`**（`train_slam.py:2738-2772`）：从收敛判定前到 JSON 写入后计时；
   8 处 `inc_sync()` 分布在真实同步点（§3.3）。
7. **`mask` 同步计数**（`train_slam.py:2566`）：`depth_detection_valid.sum().item()`
   之后补 `inc_sync()`。
8. **CSV 门控一致性**：`empty_csv_fields(breakdown=enable_render_breakdown)`
   （`train_slam.py:3060`），修复「启用 breakdown 但未开 verbose」时行字段缺失
   导致的列错位。

---

## 3. 与 §12.6.1 文本的差异登记（重要，供 Reviewer 核对）

### 3.1 项目 4/5 引用的代码片段在本 checkout 不存在

§12.6.1 项目 4 引用的 `[gt] rgb L1=... dssim=... static_ratio=...` 与项目 5 引用的
`[depth] valid_pixels=... residual_p50=...` 在本仓库任何版本中都不存在（已用
`grep "rgb L1\|valid_pixels=" train_slam.py` 确认零命中）。本 checkout 中语义对应的
热路径 throttle 日志为：

- `[gt]`（`train_slam.py:2412`）：`original_image` 的 shape/min/max/mean/dtype；
- `[depth]`（`train_slam.py:2465`）：`surf_depth`/`lidar_depth` 的 min/max/valid_ratio/
  occluded_ratio（含 4 个 CUDA 归约）；
- `[depth_source=multiframe]`（`train_slam.py:2495`）：coverage 的 `.item()`。

三处均按缺陷 B 的**同一根因**修复（f-string 在调用前求值 → `%` 惰性求值）。
`[densify]`（`train_slam.py:2800`）与 `[overlay]`（发布路径）不在逐迭代热路径上，
且不含 CUDA 归约，未改动以最小化 diff。

### 3.2 项目 6 未采用「重复 `mask` add」写法

§12.6.1 项目 6 的「修改后」片段在锁前新增了一次 `_sub.add('mask', _ts)`，同时在锁后
保留原 `_sub.add('mask', _ts)`。两次 add 共用同一 `_ts`，会让 `mask` 子计时器在
breakdown 模式下被重复累计（破坏 `other` 闭合）。按该节文字说明「原 `mask` 的
`_sub.add()` 保留原位…负责记录整个 mask 构建段」，实现只新增 `voxupdate` 包夹，
`mask` 仍只记一次。

### 3.3 项目 7 的 `inc_sync()` 计数点精确化

§12.6.1 把 3 个同步计数放在 `if convergence_status == 'pending':` 之外、把 JSON 的
3 个计数放在 `if convergence_status != 'pending' and not os.path.exists(...)` 之外。
实际执行语义是：判定分支只在 pending 期间运行（一旦 pass/fail 就不再执行），JSON
分支全 run 至多执行一次。为让 `sub_sync_count` 表示「实际发生的同步点」而非
「经过的代码行」，6 个 `inc_sync()` 分别放在两个真实分支内部。`grep -c "inc_sync()"`
仍为 8（验证清单第 6 条满足）。实测结果佐证：rb_diag001 的 `sub_sync_count` 中位为
2（gtprep 1 + mask 1），只有 1 个迭代为 8（首次 pending 判定 + JSON 写入）、1 个为 5、
1 个为 1，其余 130 行为 2——若按 §12.6.1 字面放在分支外，会把 132 个 fail 迭代也
各计 3 次不存在的 JSON 同步。

### 3.4 新增 `_SUB_NON_ADDITIVE`（类 docstring 已引用但符号缺失）

「已完成」的类 docstring 写明嵌套计时「non-additive: see `_SUB_NON_ADDITIVE` and
`IterSubProfile.close()`」，但该符号在基准提交中不存在，`close()` 把
`raster_gpu`/`voxupdate` 也计入加和，会让 `other` 系统性偏负
（偏负量 = 两个嵌套计时之和）。本次补上符号并在 `close()` 中排除，使
`other = of_render − (base 子计时 + sched/gtprep/convjson)`。实测 rb_diag001 的
`other` 最小值为 +1 ms、`n_negative=0`，闭合残差中位 1 ms（整数 ms 舍入量级），
证明修正生效。

### 3.5 项目 3 之外的列序缺陷（已修）

「已完成」的 CSV 表头顺序为 `… sub_depthloss_sec, sub_other_sec, sub_sched_sec, …,
sub_sync_count, voxel_*`，而 `csv_fields()`/`empty_csv_fields()` 生成的行字典顺序为
`… sub_depthloss_sec, sub_sched_sec, …, sub_other_sec, sub_sync_count`。由于
`train_slam.py:3065` 每行用 `DictWriter(fieldnames=list(loss_row.keys()))` 重建
writer，行序即写入序，列名与表头会整体错位。已把两个方法改为与表头一致的顺序
（`_SUB_SEGMENTS → sub_other_sec → breakdown → sub_sync_count`），并用 CSV 往返
断言验证（§5.1 第 7 条）。rb_diag001 的 loss_log.csv 已按正确列序落盘，分析脚本
按列名读取 breakdown 列全部命中。

### 3.6 验证清单第 1 条的实际命中数

`grep -c "enable_render_breakdown"` 为 **7**，低于 §12.6.1 预估的 8–10。差异来源：
删除死代码 `_breakdown_enabled()` 时，其注释里的第 8 处 `getattr(...)` 一并删除；
其余 7 处（门控读取、CSV 表头、`_sub` 初始化、`_ts_bd` 初始化、`raster_gpu` 门控、
`empty_csv_fields` 门控、argparse）全部在门控内。

---

## 4. 验证清单结果（§12.6.1 第三节）

| # | 命令 | 结果 |
| --- | --- | --- |
| 1 | `grep -n "enable_render_breakdown" train_slam.py \| wc -l` | 7（全部在门控内；见 §3.6） |
| 2 | `grep -A1 "enable_render_breakdown.*action.*store_true"` | 非空（argparse 存在） |
| 3 | `grep -n "_breakdown_enabled"` | 空 |
| 4 | `grep "_SUB_SEGMENTS_BREAKDOWN" \| head -1` | 恰好 5 字段 |
| 5 | `grep -n "loginfo_throttle.*f'"` | 空 |
| 6 | `grep -c "inc_sync()"` | 8 |
| 7 | `conda run -n gs_env python train_slam.py --help \| grep enable_render_breakdown` | 显示帮助文本 |
| — | `python -m py_compile train_slam.py scripts/s6_run_online.py scripts/s6_analyze_render_breakdown.py` | 通过 |

---

## 5. 最小可行性测试

### 5.1 单元级（`ALL BREAKDOWN UNIT CHECKS PASS`）

在 `gs_env`（torch 2.7.1+cu118）+ ROS noetic 环境下直接导入 `train_slam`：

1. `_SUB_SEGMENTS_BREAKDOWN` 为 5 字段、`_SUB_NON_ADDITIVE` 为
   `('raster_gpu','voxupdate')`；
2. 用 `training()` 的真实 `base_fields` 构造表头，`IterSubProfile(breakdown=True)`
   的 `csv_fields()` 行序与表头逐字段相等；
3. `close(30ms)` 排除嵌套计时：`other = 30 − (raster 10 + mask 5 + sched 1 +
   gtprep 3 + convjson 1.5) = 9.5ms`（`raster_gpu=8`、`voxupdate=2` 不计入）；
4. `empty_csv_fields(breakdown=True)` 行序同样与表头相等；
5. `breakdown=False` 时字段集合与基准完全一致（无 `sub_sched_sec`/`sub_sync_count`）；
6. CSV 往返读取：`sub_sched_sec=0.001`、`sub_raster_gpu_sec=0.008`、
   `sub_other_sec=0.0095`、`sub_sync_count=8` 全部落在正确列名上。

### 5.2 分析脚本合成数据测试（breakdown 路径）

构造 10 条含 `sched/gtprep/voxupdate/convjson/raster_gpu/sync=8` 的
`[TIMING_SUB]` 与 5 行 breakdown `loss_log.csv`，脚本正确输出
`breakdown_available=True`、各子项 median/p90/share、`other=23ms`、
`raster host=9ms / gpu=7ms / host_overhead=2ms`、`sync_count median=8`、
`loss_log breakdown_columns=True`，闭合残差为 0。

### 5.3 既有数据兼容性（无 breakdown 的 legacy run）

对 `iso_w1`（`fe67a54` 产物，无 breakdown 字段）运行脚本：
`breakdown_available=False`，仍输出 9 个基础子计时与 `other`，
`other median=26ms / p90=53ms`，与 T-S6-6 已登记的「other 中位 25–26.5 ms」一致；
并复现缺陷 A 的痕迹：`unpack median=7ms`（旧实现与 `raster` 共用锚点），
与 rb_diag001 修正后的 `unpack median=0ms` 形成对照（§7.4）。

---

## 6. 在线诊断 run 执行记录（含 GPU 故障与恢复）

### 6.1 第一次尝试（2026-09-22 09:24，失败：主机 GPU 故障）

bag 播放后约 4 s，点云摄入线程首个 `.cuda()` 抛
`CUDA error: CUDA-capable device(s) is/are busy or unavailable`；同一秒内核日志出现
`NVRM: Xid (PCI:0000:01:00): 31 ... MMU Fault: ENGINE HOST2 HUBCLIENT_ESC`。
第二次尝试（09:27）首次 CUDA 操作即 `RuntimeError: CUDA unknown error`，独立探针
`torch.zeros(1, device='cuda')` 同样失败——主机/驱动层故障（535.230.02），故障点在
训练循环启动之前，与插桩代码无关。证据留档：
`docs/stage6/s6_rb_smoke_raw_results/gpu_fault_evidence.md`（含两次尝试的
`T1_epoch=null`、无任何 `[TIMING]`/`[TIMING_SUB]` 样本，明确不作为诊断数据）。

### 6.2 恢复后的正式 run（09:55–09:58，成功）

用户重启清除 GPU 故障后，执行：

```bash
conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
    --run-id rb_diag001 --mode full --clock-mode sim \
    --verbose-logs --render-breakdown --no-rviz
```

- 运行编排、provenance、同窗监测均正常；`s6_run_meta.json` 记录
  `render_breakdown=true`、`verbose_logs=true`、`T1=1790042169.0096`。
- `[TIMING_SUB]` 窗口内 824 条，全部含 5 个 breakdown 子项与 `sync=N`；
  `loss_log.csv` 含 `sub_sched_sec`…`sub_raster_gpu_sec`/`sub_sync_count` 共 6 个新列。
- 未再出现 CUDA/Xid 错误。

---

## 7. 诊断结果（T-S6-7b ①–④）

固定窗口 `[T1, T1+60s]`，824 个迭代；所有数值来自
`scripts/s6_analyze_render_breakdown.py`，可从 `s6_rb_diag001_raw_results/` 独立复算。
`[TIMING_SUB]` 的毫秒值为整数舍入，亚毫秒项显示 0 ms，是本轮的时间分辨率下限。

### 7.1 ① render 段各子项的中位数/p90 与占 render 比例

render 段（`_t1-_t0`）中位 **44 ms**、p90 72 ms。子项：

| 子项 | 中位 (ms) | p90 (ms) | 占 render 中位 | 说明 |
| --- | --- | --- | --- | --- |
| **raster** | **7** | 9 | **15.9%** | 含 breakdown 模式的前后 `cuda.synchronize()` |
| **raster_gpu**（嵌套） | **7** | 9 | 15.9% | 纯 `render()` 调用的 GPU 执行时间 |
| unpack | 0 | 0 | 0% | defect A 修正后回落到亚毫秒 |
| lidarprep | 0 | 1 | 0% | K/深度 resize/门控 |
| mask | 2 | 4 | 4.5% | 残差/深度掩膜 + 体素候选 |
| rgbloss | 0（亚毫秒） | 0 | <1 ms | L1/robust 加权 |
| psnr | 0（亚毫秒） | 0 | <1 ms | |
| ssim | 0（亚毫秒） | 1 | <1 ms | |
| reg | 0（亚毫秒） | 0 | <1 ms | normal/dist 正则 |
| depthloss | 1 | 2 | 2.3% | LiDAR Huber |
| sched | 0 | 0 | 0% | lr/SH/视角采样 |
| gtprep | 0 | 0 | 0% | GT 上传 + 可见点归约 |
| voxupdate（嵌套） | 0 | 0 | 0% | 体素锁内更新 |
| convjson | 0 | 0 | 0% | 收敛判定 + JSON |
| **other（余项）** | **32** | **59** | **72.7%** | 未归因 host 侧时间 |

结论：**mask 2 ms + depthloss 1 ms，其余 loss 项均 <1 ms（整数 ms 舍入下限），
loss/掩膜/门控合计约 3–4 ms（<9%）；rasterizer GPU 执行 7 ms（15.9%）；
render 段的 44 ms 中 32 ms（72.7%）落在未归因 `other`**。
`sub_sync_count` 稳态为 2（gtprep 的 `visibility_filter.sum().item()` + mask 的
`depth_detection_valid.sum().item()`），说明同步点数量本身不是主因。

### 7.2 ② `other` 余项的可能来源

证据：

1. **不是 GPU 计算**：`raster_gpu = raster = 7 ms`（host 侧 wall-clock 与 GPU 执行
   时间相等，主机开销中位 0 ms），GPU 利用率中位 **27%**（p90 39%，最大 46%）。
2. **不是特定系统事件**：以 `other ≥ p90(59ms)` 的 83 个迭代做 ±0.5 s 窗口事件富集，
   `pointcloud_extend` 0.976、`queue_full` 0.965、`low_motion_drop` 1.011、
   `empty_clear_cloud` 1.144、`pointcloud_sample` 1.112——全部接近 1，无显著富集。
3. **慢迭代的增量全部进 `other`**：`total ≥ p90` 的 86 个慢迭代中，`other` 中位
   64.5 ms（全体 32 ms），而 raster 仍为 7 ms、mask 2 ms、depthloss 1 ms、其余为 0。
4. **闭合关系**：`other` 中位 32 ms = render 44 ms −（已计时子项加和 ≈12 ms），
   最小 1 ms、无负值，不是计时器相互抢占造成的伪影。

据此，`other` 是**分布在未计时区间的 host 侧时间**，当前插桩存在两个明确的未计时
区间，按可能性排序：

- **锁等待 / GIL 竞争（最可能）**：`gaussians_lock` 的获取在 `sched` 计时之后、
  第一个子计时器之前，完全落在 `other` 内；窗口内在线 `[EXTEND]` 604 次（≈10 Hz），
  摄入线程持锁扩点时会阻塞训练线程。同时摄入/ROS/verbose 日志线程与训练线程争抢
  GIL（窗口内 verbose 日志量极大，`[PC_DEBUG]`/`[ODOM_RAW]`/`[POSE_DEBUG]` 等逐帧
  输出），这类开销天然弥散、与单一事件不相关——与富集≈1.0 和慢迭代增量全进
  `other` 的形态一致。
- **gtprep→lidarprep 的未计时区间**：第二次 `visibility_filter.sum().item()` 同步、
  `skip_low_visibility_frames` 逻辑、`[POINTS]`（未限频 `logwarn`）/`[gt]`/
  `[LIDAR_DEPTH]` 日志与相机 K 的 numpy 构造都在此区间内。
- **torch/loop 内部未计时开销**：`update_learning_rate`、`oneupSHdegree`、视角采样
  等纯 Python 片段（量级应较小）。

**残余疑点**：现有 5 个子计时器无法把上述三类拆开；若要继续路径 1，下一步应先加
`lock_wait`（`gaussians_lock` 获取前后）与 `postraster`（gtprep→lidarprep）两个
计时器，再做归因，而不是直接优化 loss/mask。

### 7.3 ③ GPU 利用率与 rasterizer call 的时间对比

| 指标 | 数值 |
| --- | --- |
| `raster_gpu`（`render()` 内 GPU 执行，sync 包夹）中位 | 7 ms |
| `raster`（host 侧 wall-clock）中位 | 7 ms |
| host 开销（`raster − raster_gpu`）中位 / p90 / max | 0 / 0 / 1 ms |
| GPU 利用率中位 / p90 / max（1 s 采样，127 样本） | 27% / 39% / 46% |
| 显存中位 / 峰值（249 样本） | 1089 / 1321 MiB |

即：**rasterizer call 没有 CPU-GPU 传输或入队间隙（host≈gpu），GPU 整体利用率仅约
1/4**。这与 T-S6-6 的「三臂 FPS 13.9–14.5 Hz、GPU 利用率 28–31%、未见明显租户差异」
一致：当前 14 Hz 主循环不是 GPU 计算打满，也不是 rasterizer 入队等待。

### 7.4 ④ 是否存在可向量化/精简的热点

- 已计时的 loss/掩膜/门控子项合计约 3–4 ms（<9%），**没有**任何一项满足
  T-S6-7c 预设的「占 render 段 >30% 且有已知向量化方案」条件；
- `raster` 的 7 ms 是核心 rasterizer 的 GPU 执行时间（占 15.9%），即使完全消除，
  render 段也只能从 44 ms 降到 37 ms，不足以把 14 Hz 推近 30 FPS；
- 唯一 >30% 的项是未归因 host 侧 `other`（32 ms），它不是可向量化的计算热点，
  而是锁/GIL/未计时区间的架构性开销（见 §7.2）。

因此就本轮证据而言：**render/loss 的算法级向量化/精简没有可操作热点**；若继续
路径 1，应转向 host 侧（锁粒度、verbose 日志量、GIL 竞争）的测量与改造。

### 7.5 交叉校验：defect A 修正与 breakdown overhead

- **defect A**：同一固定窗口下，`iso_w1`（修正前）`unpack=7 ms`、`other=26 ms`；
  `rb_diag001`（修正后）`unpack=0 ms`、`other=32 ms`。`unpack` 少掉的 ~7 ms 正好
  回到 `other`，render 段中位 46→44 ms 基本守恒，说明旧 `unpack` 确实重复计量了
  raster 区间，修正后 `other` 才是真实的余项（T-S6-6 报告的 25–26.5 ms 应理解为
  被 defect A 低估后的值）。
- **breakdown overhead**：`rb_diag001`（breakdown 开）窗口 FPS 中位 **14.0**
  （p10 10.8，n=12）；`iso_w1`（breakdown 关）同窗中位 **13.9**（p10 11.0）。
  每迭代新增的 2 次 `torch.cuda.synchronize()` 未造成可测的吞吐损失（差异在
  窗口采样噪声内）。

---

## 8. 方法局限登记

1. **时间分辨率**：`[TIMING_SUB]` 以整数 ms 输出，亚毫秒子项显示为 0 ms；loss 各项
   只能给出「<1 ms」的上界，不能比较相对大小。
2. **未使用 PyTorch Profiler / nsys / nvprof**：主机 GPU 在本次采集前发生过
   Xid 31 故障，采集窗口内不再冒险引入 profiler；`gpu_util.csv` 仍是 1 s
   `nvidia-smi` 采样，不能捕捉 ms 级波动，也不能逐进程归因。
3. **`other` 未能拆分**：见 §7.2 残余疑点；`sub_sync_count` 只计数同步点，不含
   每次同步的等待时长。
4. **`raster_gpu` 语义**：只包夹 `render()` 调用，不含 `gt_image.cuda()` 上传与
   `.item()` 同步（后者计入 gtprep/各 loss 子项）。
5. **单次 run、单机、单 bag**：与 T-S6-5/T-S6-6 同级，结论仅限本机本窗口。
6. **breakdown 代码为条件编译**：全部新计时受 `--enable_render_breakdown` 门控
   （默认关），满足 plan §12.6「不得作为常驻代码合入」的要求。

---

## 9. §8 固定模板执行反馈

```text
步骤编号与状态：
  T-S6-7b（plan §12.6.1 插桩实施 + §12.6 数据采集）：已完成。插桩验收 7/7 通过，
  在线诊断 run rb_diag001 成功采集 824 条 breakdown 样本，①–④ 均有数据结论。
假设（可证伪）：
  H1：render 段 39.5 ms 与 other 25–26.5 ms 可被 sched/gtprep/voxupdate/convjson/
  raster_gpu 与 sub_sync_count 进一步分解，并回答「是否有单一可优化热点」。
  可证伪点：若新子计时中无任一项达到可操作占比（如 >30%），则「存在明确热点」被证伪。
  实测：已计时子项最大为 raster 7 ms（15.9%），loss/掩膜合计 <9% → 「render/loss
  存在可向量化热点」被证伪；唯一 >30% 的是未归因 host 侧 other（32 ms，72.7%）。
唯一变量与对照组：
  变量：--enable_render_breakdown（门控，默认关）。对照组：iso_w1（无 breakdown、
  无额外 sync 的 verbose run，同窗口）与 T-S6-5 run_diag001（无 breakdown）。
输入数据及排除理由：
  计划输入：Dynamic01.bag + FAST-LIVO2 实时输入（与 T-S6-5/6 同源），sim 时钟，
  T1+60 s 固定窗口，824 迭代。
  已排除：两次 rb_smoke 尝试（GPU Xid 31 故障，T1=null，无 TIMING 样本）；
  合成数据仅用于脚本自测，不作为实验证据。
实施任务：
  代码：train_slam.py 8 项插桩 + 3 项缺陷修正；scripts/s6_run_online.py 增加
  --render-breakdown 透传；scripts/s6_analyze_render_breakdown.py 新增。
  实验：rb_diag001 全量 run（2026-09-22 09:55–09:58）。
产物路径：
  train_slam.py；scripts/s6_run_online.py；scripts/s6_analyze_render_breakdown.py；
  docs/stage6/s6_render_breakdown.md；docs/stage6/s6_rb_diag001_raw_results/
  （train_stdout.log/loss_log.csv/fps_log.csv/gpu_mem.csv/gpu_util.csv/
  s6_render_breakdown.json/provenance）；docs/stage6/s6_rb_smoke_raw_results/
  （GPU 故障证据）。
通过/失败/无结论门槛：
  本任务不设通过/失败门槛（诊断性）。插桩验收（§4）通过；数据采集完成，结论为
  描述性（§7）。
边界条件与预期失败模式：
  预期失败模式：breakdown 的 2 次同步使 FPS 明显下降（<10 Hz 须登记为方法局限）；
  other 仍无单一热点；GPU 采样 1 s 粒度不足以解释 ms 级抖动。
  实测：FPS 中位 14.0（对照 13.9），无同步开销；other 无事件富集；GPU 采样粒度
  局限已登记（§8.2）。
实际结果：
  ① render 44 ms 中：raster/raster_gpu 7 ms（15.9%）、mask 2 ms（4.5%）、
  depthloss 1 ms、loss 各项 <1 ms、其余 breakdown 子项 0 ms、other 32 ms（72.7%）；
  ② other 与 extend/queue_full/low_motion/clear_cloud/sample 事件富集 0.97–1.14，
  慢迭代增量全部进 other；来源指向 gaussians_lock 等待/GIL 竞争与两个未计时区间；
  ③ raster host=gpu=7 ms（无入队间隙），GPU 利用率中位 27%；
  ④ 无 >30% 的可向量化热点；唯一 >30% 的 other 属架构性 host 开销。
阶段性结论（含反证和残余疑点）：
  可确证：render/loss 的算法级热点假设被证伪；瓶颈在未归因 host 侧 other；
  defect A 与 breakdown overhead 均已量化。
  残余疑点：other 无法用现有 5 个子计时器拆分为锁等待/GIL/未计时区间三类，需补
  lock_wait 与 postraster 计时器才能归因；单 run 单机。
下一步决策：
  本轮诊断数据交还用户/Planner，供 T-S6-7c（路径 1 可行性判断）引用；若继续路径 1，
  建议先加 lock_wait/postraster 两个计时器做 host 侧归因，而非优化 loss/mask。
  阶段 6 状态与 H6 判定不因本轮改变。
论文证据更新：无（诊断性任务，按 §12.6 纪律不写入 docs/paper_evidence.md）。
```

---

## 10. 附录：关键文件与行号

| 内容 | 位置 |
| --- | --- |
| `_SUB_SEGMENTS_BREAKDOWN` / `_SUB_NON_ADDITIVE` | `train_slam.py:411-415` |
| `IterSubProfile`（`inc_sync`/`close`/`csv_fields`） | `train_slam.py:418-492` |
| `--enable_render_breakdown` | `train_slam.py:3360-3361` |
| `sched` 子计时器 | `train_slam.py:2322-2324` |
| `raster_gpu`（sync 包夹） | `train_slam.py:2342-2351` |
| `unpack` 独立锚点（defect A 修复） | `train_slam.py:2355-2370` |
| `gtprep` + 同步计数 | `train_slam.py:2372-2380` |
| `mask` 同步计数 | `train_slam.py:2566-2567` |
| `voxupdate` | `train_slam.py:2601-2612` |
| `convjson` + 6 个同步计数 | `train_slam.py:2738-2772` |
| CSV 表头门控 | `train_slam.py:2103-2107` |
| CSV 空行门控 | `train_slam.py:3060` |
| 分析脚本 | `scripts/s6_analyze_render_breakdown.py` |
| runner 透传 | `scripts/s6_run_online.py:306-311, 413-414` |
| 诊断原始产物 | `docs/stage6/s6_rb_diag001_raw_results/` |
| 分析 JSON（与 output/s6/ 同内容） | `docs/stage6/s6_rb_diag001_raw_results/s6_render_breakdown.json` |
| GPU 故障证据 | `docs/stage6/s6_rb_smoke_raw_results/gpu_fault_evidence.md` |
