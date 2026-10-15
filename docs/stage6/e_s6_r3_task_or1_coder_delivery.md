# E-S6-R3 T-OR-1 / T-OR-4 Coder 交付（2026-10-15）

依据 plan.md §12.8.21.5。本轮只做 **T-OR-1（门控代码 + 三项验收）** 与 **T-OR-4（复现材料归档）**；
T-OR-2（R0–R3 选修法，8 run）与 T-OR-3（acceptance 重测，2 run）待用户另行起跑。
`§12.8.21` 的预注册内容未作任何修改，臂定义与判据原样保留。

基线口径：git `39deb7164c605d7bd4205b38b7454abcb4ff5b22` + 当时工作树
（`train_slam.py` sha256 `f74e6208c58b5adc451536d6e1459487759a4fd440e9634d9ce99782e3429f89`、
`scene/gaussian_model.py` `42d1e39f2749937c15594f33d013f638afc20acfec24760270deee8efcf2ce15`、
`arguments/__init__.py` `46d94ea5912f13097c6d3f467267f8451177d6f5ec232f67aac0f2d580fb8c93`）。
基线 run 在改动**之前**采集。

---

## 1. 代码改动（默认行为不变）

| 位置 | 改动 |
|---|---|
| `scene/gaussian_model.py:30` | 新增 `build_prune_masks()`：把 opacity / screen / world 三类剪枝条件拆成三张独立掩膜，`union` 交给 `prune_points()`。模块级、设备无关，可在 CPU 上测 |
| `scene/gaussian_model.py:57` | 新增 `opacity_quantiles()`：p5/p50/p95 |
| `scene/gaussian_model.py:407` | `reset_opacity(value=0.01)`：0.01 上限改为参数，默认与硬编码时逐值相同 |
| `scene/gaussian_model.py:595/567` | `densify_and_clone` 返回新增点数；`densify_and_split` 返回 `(父点数, 子点数)`。仅被 `densify_and_prune` 调用，无外部调用方 |
| `scene/gaussian_model.py:612` | `densify_and_prune` 返回统计 dict（旧实现返回 None，两处调用方均未使用返回值） |
| `train_slam.py:4172` | `--opacity_reset_value`（默认 0.01） |
| `train_slam.py:4175` | `--size_prune_from_iter`（默认 **硬编码 3000**） |
| `train_slam.py:3391` | `iteration > opt.opacity_reset_interval` → `iteration > int(slam_args.size_prune_from_iter)` |
| `train_slam.py:3464-3479` | 重置调用传入 `--opacity_reset_value`，并记一行 `opacity_reset` 事件 |
| `train_slam.py:136/145/2503` | `prune_log.csv` 字段定义、行写入（首次写入建表头）、路径 |

**`--size_prune_from_iter` 默认值刻意不写成"跟随 `opacity_reset_interval`"**：R3 臂
（§12.8.21.4：`opacity_reset_interval` 设为大于总迭代数以关闭重置）若让尺寸剪枝时点跟着它走，
就会连尺寸剪枝一起关掉，违反 §12.8.21.4 公共前提"尺寸剪枝固定 iter > 3000，所有臂一致"。
默认 3000 与 `opacity_reset_interval` 默认值相等，所以默认参数下行为不变。

`--opacity_cull` 未新增，本来就是 `OptimizationParams` 字段（`arguments/__init__.py:88`），R1 臂直接用它。

改动量：`train_slam.py` +64/-14，`scene/gaussian_model.py` +94/-14（含新增函数）。
`arguments/__init__.py` 未改动。

## 2. `prune_log.csv` 字段

`iteration, kind, n_before, n_clone, n_split, n_split_parents, n_prune_opacity, n_prune_screen,
n_prune_world, n_prune_union, n_after, op_p5_before, op_p50_before, op_p95_before,
op_p5_after, op_p50_after, op_p95_after, opacity_cull, size_threshold, reset_value`

- `kind ∈ {densify_and_prune, opacity_reset}`；重置行的 `n_before == n_after`，剪枝计数留空。
- 三类计数**各自独立**（一个点同时满足多类时每类各记一次），`n_prune_union` 才是真正删除的点数，
  故恒有 `n_prune_opacity + n_prune_screen + n_prune_world >= n_prune_union`。
- `n_split` 是子点数、`n_split_parents` 是被替换掉的父点数（`split` 内部会剪父点）；缺了父点数
  `n_before → n_after` 就对不上，所以额外记这一列。
- 恒等式 `n_after = n_before + n_clone + n_split − n_split_parents − n_prune_union`。
- `opacity_reset_interval` 默认 3000 时，iter 3000 那行是 `densify_and_prune`、紧随其后的 3000 行
  重置事件由 `kind=opacity_reset` 单列给出；§12.8.21.6 要的"重置前/重置后/首次剪枝后"三组分位数
  分别落在 `kind=opacity_reset` 的 `op_*_before`、同行的 `op_*_after`、以及 iter 3100 行的 `op_*_after`。

## 3. 三项验收

### #1 默认参数下 points 逐行相同 —— 通过（附测量限制）

命令（baseline 与 after 仅 `-m` 与代码不同）：

```bash
PYTHONPATH=/tmp/rostub python -u train_slam.py -s dummy -m output/s6/or_tor1_baseline \
  --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_ingest_every_n_iters 8 --iterations 200 --test_every 0 --loop_dedup --seed 0
```

结果：`loss_log.csv` 的 `iteration,points` 20 行**逐行完全相同**（全程 147529），
`view_name` 序列亦逐行相同。产物：`output/s6/or_tor1_baseline`、`or_tor1_after`。

**登记两条限制**：

1. **200 iter 这个门本身是空跑的**：`densify_from_iter=500`、`size_prune_from_iter=3000`，
   200 iter 内 `densify_and_prune` 与 `reset_opacity` 一次都不执行，`prune_log.csv` 根本不生成
   （已核实：改后 run 目录里没有该文件）。因此这条门验证不了被重构的剪枝路径，
   只验证了"新参数默认值不改变启动/训练主体"。剪枝路径的等价性由下面的 #2 承担。
2. `loss / total_loss / l1_loss / train_psnr / visible_points / residual_*` 这些列在 baseline 与 after
   之间**有差异**，但这是 GPU 非确定性，不是改动引入的。同码对照（`or_tor1_after2`，与 after
   完全相同的代码、相同 seed）给出同样 19 列差异、同量级：
   `loss` 最大绝对差 baseline-vs-after `1.189e-04`，after-vs-after2 `1.221e-04`；
   `points` 与 `view_name` 在三次 run 中全部相同。
   ⇒ 本轮的等价性证据必须靠 `points` 轨迹 + CPU 随机化掩膜等价测试，不能靠浮点 loss 逐位比对。

### #2 CPU 单测 —— 通过（并暴露一个真实缺陷）

`scripts/test_opacity_prune_counts.py`，7 项，沿用 `test_opacity_decay.py` 的 simple_knn stub 约定，
不需要 CUDA / ROS / 编译扩展：

```
[PASS] only opacity category fires: counts=(2, 0, 0, 2)
[PASS] overlapping point counted in each category and once in union: counts=(2, 1, 1, 2)
[PASS] screen/world disabled while max_screen_size is falsy: enabled -> (0, 2, 2, 2)
[PASS] strict > / < on all three thresholds: boundary counts=(0, 0, 0, 0)
[PASS] union mask == legacy logical_or chain (300 randomized cases): 0/300 differ
[PASS] pruned point set identical to legacy: set identical=True n_union=354
[PASS] opacity p5/p50/p95 ordering, empty map, reset cap visible
```

第 5、6 项把新 `build_prune_masks()` 的 union 与**原封不动照抄的旧表达式**
`(op < min).squeeze()` 链式 `torch.logical_or` 在 300 组随机输入（含 `max_screen_size` 取
`None / 0 / 20` 三态）下逐元素比对，并比对被选中点的索引序列 —— 这是 #1 在 200 iter 覆盖不到的
那段路径的等价性证明。首跑第 7 项 FAIL（`opacity_quantiles` 空点云分支返回 tuple、非空分支返回 list），
已改实现为统一 list，未放宽断言。

### #3 `slam_cfg.json` 记录三参数 —— 通过

```
or_tor1_baseline: opacity_reset_value=<MISSING>  size_prune_from_iter=<MISSING>  opacity_cull=0.05
or_tor1_after   : opacity_reset_value=0.01        size_prune_from_iter=3000        opacity_cull=0.05
```

两个新键与 `opacity_cull` 均落在顶层（`slam_cfg.json` 的 payload 就是 `vars(slam_args)`，
而 `--opacity_cull` 来自同一个 parser：`train_slam.py:3928 op = OptimizationParams(parser)`、
`:4397 slam_args=args`）。`optimization` 子字典未加 `opacity_cull`，避免同一数值两处落盘。

### 追加：新代码路径的运行时自测（200 iter 覆盖不到，故补跑）

默认参数只会让新增统计代码在 iter ≥ 500 才第一次执行，所以补两个跨过该点的短 run：

| run | 参数 | `prune_log.csv` | 关键读数 |
|---|---|---|---|
| A `output/s6/or_tor1_smoke_A` | 默认 + `--iterations 620` | 1 行 | `n_before 147529 → n_after 125602`，`n_split 19432/父 9716`，`n_prune_opacity 31643 = union`，`size_threshold` 空（iter 600 < 3000 不启用尺寸剪枝，正确） |
| B `output/s6/or_tor1_smoke_B` | `--iterations 620 --opacity_reset_interval 600 --size_prune_from_iter 500 --opacity_reset_value 0.1` | 2 行 | 剪枝行 `n_prune_world 6237`、分类和 37792 > union 37231（重叠计数生效）；重置行 `reset_value 0.1`、`op_p95_before 0.674 → op_p95_after 0.100`（R2 机制在日志里可见） |

两个 run 的恒等式 `n_after = n_before + n_clone + n_split − n_split_parents − n_prune_union` 均精确成立。
（B 用了非默认值，仅作管路与开关有效性验证，不作为等价性证据。）

## 4. T-OR-4 归档

`scripts/audit_geom_gate/`：`run_geom_gate.sh` + `rostub/`（8 个 .py）+ `README.md`。
从 `/tmp/run_geom_gate.sh`、`/tmp/rostub` **复制**，原件未动、未删；
`diff -r --exclude=__pycache__` 确认逐字节一致；`bash -n` 通过；用归档桩（而非 `/tmp`）跑通
`import ros_bridge` 与 `scripts/test_opacity_prune_counts.py`。环境版本、sha256、
以及"离线 replay 为什么也必须挂 rospy 桩"（`train_slam.py:72` 顶层导入早于
`_install_offline_rospy_fallbacks()` 的调用点 `:2016`，且 §12.8.21.10 冻结了"不改离线 ROS 导入顺序"）
写在同目录 README.md 里。

归档脚本相对原版的差异只有两处：`PYTHONPATH` 指向本目录 `rostub`；输出根目录改为
`OUT_ROOT`（默认仍 `output/rev_geom`），避免重跑覆盖当年产物。

## 5. 给 T-OR-2 的一条观察（不是结论）

smoke A/B 的 `op_p50_before` 都恰好是 `0.10000000149`。来源是
`scene/gaussian_model.py:255`：`create_from_pcd()` 把每个初始化点的不透明度硬编码为 **0.1**。
即 iter 600 时地图中约一半的点仍停在从未被优化过的初始值 0.1。
0.1 > `opacity_cull` 0.05 所以平时不会被剪；一旦被重置压到 ≤0.01，下个剪枝周期即整批删除
——与 §12.8.21.3 的机制假设方向一致。R0–R3 各臂的 `op_p50_*` 列建议直接看这一位的移动。
按 §12.8.21.3 要求，本轮未核对上游 2DGS/3DGS 的阈值取值，报告不写上游对比结论。

## 6. 未做 / 状态

- T-OR-2（R0/R1/R2/R3 × seed 0,1，8 run）与 T-OR-3（`r3q1c_human_s{0,1}`）**未执行**，等用户起跑。
  §12.8.21.7 判据所需的 `n_after/n_before`、恢复期点数轨迹、三类计数现在都已落在 `prune_log.csv`。
- 未 `git commit`（工作树有 116 个非本轮改动，是否入库由用户定）。
- `plan.md` §12.8.21.11 状态行未由 Coder 改写，留给 Planner/用户登记。
