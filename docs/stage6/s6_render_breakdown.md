# T-S6-7b render/other 细分计时诊断报告

**状态**：插桩与最小可行性测试已交付；**在线诊断采集被主机 GPU 故障阻塞**（2026-09-22）。
本报告为 `docs/stage6/s6_render_breakdown.md` 的当前版本，待 GPU 恢复并完成 `rb_diag001`
全量 run 后补齐 §7 的 ①–④ 数据与最终结论。

**性质声明**（与 plan §12.6 同级）：纯诊断性任务，不重新判定 H6、不重开阶段 6 验收、
不解锁阶段 7、不设通过/失败阈值、不写入 `docs/paper_evidence.md`。阶段 6 维持
「已关闭（未通过）」，H6 未通过结论不因本轮工作改变。

**基准提交**：`bd5f47d`；**本批交付提交**：`a8adc3e`（代码、脚本、本报告与 GPU 故障证据同批提交）。

---

## 1. 交付范围与状态

plan §12.6.1 的实施清单共 8 项 + 7 条验证清单。当前状态：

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
| — | 在线诊断 run（T-S6-7b 数据采集） | ⛔ 被 GPU 故障阻塞（§6） |
| — | ①–④ 数据结论 | ⏸ 待 run 完成后补齐（§8） |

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
仍为 8（验证清单第 6 条满足）。

### 3.4 新增 `_SUB_NON_ADDITIVE`（类 docstring 已引用但符号缺失）

「已完成」的类 docstring 写明嵌套计时「non-additive: see `_SUB_NON_ADDITIVE` and
`IterSubProfile.close()`」，但该符号在基准提交中不存在，`close()` 把
`raster_gpu`/`voxupdate` 也计入加和，会让 `other` 系统性偏负
（偏负量 = 两个嵌套计时之和）。本次补上符号并在 `close()` 中排除，使
`other = of_render − (base 子计时 + sched/gtprep/convjson)`，与 docstring 的
「restoring non-negative other」一致。

### 3.5 项目 3 之外的列序缺陷（已修）

「已完成」的 CSV 表头顺序为 `… sub_depthloss_sec, sub_other_sec, sub_sched_sec, …,
sub_sync_count, voxel_*`，而 `csv_fields()`/`empty_csv_fields()` 生成的行字典顺序为
`… sub_depthloss_sec, sub_sched_sec, …, sub_other_sec, sub_sync_count`。由于
`train_slam.py:3065` 每行用 `DictWriter(fieldnames=list(loss_row.keys()))` 重建
writer，行序即写入序，列名与表头会整体错位。已把两个方法改为与表头一致的顺序
（`_SUB_SEGMENTS → sub_other_sec → breakdown → sub_sync_count`），并用 CSV 往返
断言验证（§5.1 第 7 条）。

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
| — | `python -m py_compile train_slam.py scripts/s6_run_online.py` | 通过 |

---

## 5. 最小可行性测试

### 5.1 单元级（`/tmp/opencode/test_breakdown.py`，`ALL BREAKDOWN UNIT CHECKS PASS`）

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
`[TIMING_SUB]` 与 5 行 breakdown `loss_log.csv`，脚本正确输出：
`breakdown_available=True`、各子项 median/p90/share、`other=23ms`、
`raster host=9ms / gpu=7ms / host_overhead=2ms`、`sync_count median=8`、
`loss_log breakdown_columns=True`，且闭合残差为 0。

### 5.3 既有数据兼容性（无 breakdown 的 legacy run）

对 `iso_w1`（`fe67a54` 产物，无 breakdown 字段）运行脚本：
`breakdown_available=False`，仍输出 9 个基础子计时与 `other`，
`other median=26ms / p90=53ms`，与 T-S6-6 已登记的「other 中位 25–26.5 ms」一致。
同时复现缺陷 A 的痕迹：`unpack median=7ms`（旧实现与 `raster` 共用锚点），
说明本轮 defect A 修正后该值应回落到亚毫秒量级——这正是新 run 要验证的点之一。

---

## 6. 在线诊断运行尝试与 GPU 故障（阻塞项）

按 plan 的采集方式（`scripts/s6_run_online.py`，sim 时钟，Dynamic01.bag，RTX 3060 Laptop），
为 T-S6-7b 增加了 `--render-breakdown` 透传（同时写 `run_notes['render_breakdown']`
与 `s6_run_meta.json`），并执行了两次 `--mode smoke` 预跑：

- **第一次（09:24）**：bag 播放后约 4 s，点云摄入线程首个 `.cuda()` 抛
  `CUDA error: CUDA-capable device(s) is/are busy or unavailable`；同一秒内核日志出现
  `NVRM: Xid (PCI:0000:01:00): 31 ... MMU Fault: ENGINE HOST2 HUBCLIENT_ESC`。
- **第二次（09:27）**：首次 CUDA 操作即 `RuntimeError: CUDA unknown error ...`，
  无新 Xid（GPU 已处于故障态）。
- 之后独立探针 `torch.zeros(1, device='cuda')` 同样失败，`nvidia-smi` 仍能枚举设备。

结论：这是主机/驱动层故障（535.230.02），不是 `train_slam.py` 或本轮插桩引入的问题
（失败点在训练循环启动之前，插桩代码尚未执行）。故障通道需要重载内核模块或重启才能
清除，当前会话无 `sudo`，须由用户执行。两次尝试的 `T1_epoch` 均为 `null`，没有任何
`[TIMING]`/`[TIMING_SUB]` 样本，**不构成 T-S6-7b 诊断数据**。

证据留档：`docs/stage6/s6_rb_smoke_raw_results/`（`gpu_fault_evidence.md`、
`train_stdout_head.txt`、`s6_run_meta.json`、`run_notes.md`；大体积日志已裁剪）。

---

## 7. 方法局限登记（含尚未能测定的部分）

1. **breakdown 自身 overhead 未测定**：`raster_gpu` 每次迭代引入 2 次
   `torch.cuda.synchronize()`，预期压低主循环 FPS。T-S6-5 已证明 verbose 日志本身
   开销可忽略，但 breakdown 的同步开销只能在 run 完成后与 iso_w1 基线对比登记。
2. **未使用 PyTorch Profiler / nsys / nvprof**：GPU 故障使一切 CUDA 工具不可用；
   按 §12.6 纪律如实登记为「本轮无法采集」，不臆造数据。`gpu_mem.csv` 仍只有
   runner 的 1 s `nvidia-smi` 采样，不能捕捉 ms 级波动。
3. **`other` 的归因仍是候选清单**：Python GIL / ROS 回调 / 队列锁 / 未计时的 torch
   内部开销四类中，本轮只能通过新增 `sched/gtprep/convjson/voxupdate` 把「已计时」
   部分剥离，剩余 `other` 仍无法逐项归因；`sub_sync_count` 只能给出同步点数量。
4. **单次 run、单机、单 bag**：与 T-S6-5/T-S6-6 同级，结论仅限本机本窗口。
5. **`raster_gpu` 只包夹 `render()` 调用**：测得的是 render 调用内的 GPU 执行时间，
   不含后续 `gt_image.cuda()` 上传与 `.item()` 同步（后者在 `gtprep`/各 loss 计时内）。

---

## 8. 待完成项（GPU 恢复后执行）

```bash
# 1) 全量诊断 run（sim 时钟，120 s 窗口，与 T-S6-5/6 同口径）
conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
    --run-id rb_diag001 --mode full --clock-mode sim \
    --verbose-logs --render-breakdown --no-rviz

# 2) 细分分析（T1+60 s 固定窗口）
conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_render_breakdown.py \
    --run rb_diag001 --out output/s6/s6_render_breakdown.json
```

产出后在本报告补齐：

- ① render 段各子项（含 loss 各项/掩膜/门控/同步）的中位数、p90 与占 render 比例；
- ② `other` 余项的可能来源（对照 `sched/gtprep/voxupdate/convjson` 剥离量）；
- ③ `raster_gpu` 与 `raster` 主机侧 wall-clock 的对比（CPU-GPU 间隙）；
- ④ 是否存在可向量化/精简的热点，或瓶颈弥散在 rasterizer CUDA call / 架构开销；
- ⑤ breakdown overhead 对 FPS 的影响（与 iso_w1 14.50 Hz 基线对比）。

---

## 9. §8 固定模板执行反馈

```text
步骤编号与状态：
  T-S6-7b（plan §12.6.1 插桩实施）：代码与最小可行性测试完成；在线诊断采集被主机 GPU
  故障阻塞（无结论，非失败）。
假设（可证伪）：
  H1：render 段 39.5 ms 与 other 25–26.5 ms 可被 sched/gtprep/voxupdate/convjson/
  raster_gpu 与 sub_sync_count 进一步分解，并回答「是否有单一可优化热点」。
  可证伪点：若新子计时中无任一项达到可操作占比（如 >30%），则「存在明确热点」被证伪。
唯一变量与对照组：
  变量：--enable_render_breakdown（门控，默认关）。对照组：iso_w1（无 breakdown、
  无额外 sync 的 verbose run）与 run_diag001（无 breakdown 的 T-S6-5 run）。
输入数据及排除理由：
  计划输入：Dynamic01.bag + FAST-LIVO2 实时输入（与 T-S6-5/6 同源）。
  已排除：两次 smoke 尝试的日志（GPU 故障，T1=null，无 TIMING 样本）；合成数据仅用于
  脚本自测，不作为实验证据。
实施任务：
  代码：train_slam.py 8 项插桩 + 3 项缺陷修正；scripts/s6_run_online.py 增加
  --render-breakdown 透传；scripts/s6_analyze_render_breakdown.py 新增。
  实验：rb_diag001 全量 run（待 GPU 恢复）。
产物路径：
  train_slam.py；scripts/s6_run_online.py；scripts/s6_analyze_render_breakdown.py；
  docs/stage6/s6_render_breakdown.md；docs/stage6/s6_rb_smoke_raw_results/（故障证据）；
  （待）output/s6/rb_diag001/、docs/stage6/s6_rb_diag001_raw_results/、
  output/s6/s6_render_breakdown.json。
通过/失败/无结论门槛：
  本任务不设通过/失败门槛（诊断性）。当前状态：插桩验收（§4）通过；
  数据采集项「无结论/被阻塞」。
边界条件与预期失败模式：
  预期失败模式：breakdown 的 2 次同步使 FPS 明显下降（<10 Hz 时须登记为方法局限）；
  other 仍无单一热点；GPU 采样 1 s 粒度不足以解释 ms 级抖动。
实际结果：
  §4 验证清单 7/7 通过；§5 单元与脚本自测全部通过；§6 在线 run 两次尝试均因
  主机 Xid 31 GPU 故障中止，无诊断数据。
阶段性结论（含反证和残余疑点）：
  可确证：插桩实现正确（门控隔离、CSV 列序、闭合会计、同步计数），且修复了基准提交中
  的三处缺陷（嵌套计时污染 other、CSV 列错位、空行门控不一致）与缺陷 A/B。
  不能确证：render 段热点分布、other 的构成、breakdown overhead。
  残余疑点：Xid 31 是否与 FAST-LIVO2+2DGS 同机 CUDA 初始化竞争有关（本次两次尝试
  均在 bag 播放后数秒触发/复现），待 GPU 恢复后需先做一次不含 breakdown 的基线复跑
  以区分「环境故障」与「本轮插桩引入」。
下一步决策：
  用户重启/重载驱动后，按 §8 命令执行 rb_diag001；若基线复跑仍触发 Xid，则先排查
  驱动/硬件，再重试。完成后补齐 ①–④ 并交 review.md 复审。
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
| GPU 故障证据 | `docs/stage6/s6_rb_smoke_raw_results/gpu_fault_evidence.md` |
