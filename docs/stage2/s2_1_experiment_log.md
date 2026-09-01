# S2.1 阶段 2 主实验记录：相机滑动窗口训练（方案 A，点云冻结）

日期：2026-08-31
角色：Coder / Implementer
对应计划：plan.md §8.2（S2.1，方案 A），§8.0.2 三项前置已核认，§8.1 方案裁定已完成。
机器可读汇总：`output/S2_1_sliding_window/summary_s2.json`。
git 基线：`860507d`（S2-preflight）+ 本轮新增提交（见文末）。

---

## 1. 固定协议（与 T5 完全一致，唯一变量为滑动窗口）

```bash
conda run -n gs_env python train_slam.py \
  -s dummy -m output/S2_1_sliding_window/<WIN>_seed<S> \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/record_run_v3/recordings/run_003 \
  --replay_start_keyframe <201|440> --replay_max_keyframes 32 \
  --replay_ingest_every_n_iters 34 \   # ← 唯一变量（T5 为 0）
  --img_width 320 --img_height 240 --seed <S> --iterations 1000 \
  --test_every 8 \
  --test_iterations 100 200 300 400 500 600 700 800 900 1000 \
  --save_iterations 500 1000 --checkpoint_iterations 1000
```

启动器：`scripts/s2_1_run_sliding_window.py`。

**`--replay_ingest_every_n_iters=34` 取值依据（§8.2 代码任务 1 要求说明）：**
- `ReplayCameraProvider.advance()` 每次调用摄入一个训练帧，但 held-out 帧（`test_every=8`
  命中的本地帧 7/15/23/31）在调用内联被转走，因此**摄入 32 个光标位置共需 29 次调用**
  （28 个训练帧 + 1 个收尾 held-out 帧）。
- 取 N=34：`29×34=986 ≤ 1000`，保证 iter 1000 评估时全部 4 个 held-out 相机已在测试集
  （held-out PSNR@1000 与 T5 的 4 帧口径完全可比）；全部 28 个训练帧在 iter `28×34=952`
  前进入窗口，窗口在 1000 步预算内完整滑过全部 32 帧。
- 若 N 过小（如 5）窗口在前 200 步就填满，退化为"先填满再静态"，无法度量进入节奏的影响；
  若 N 过大（如 50）窗口到 iter 1400 才填满，1000 步内永远见不到完整窗口。34 处于两者之间，
  让进入节奏覆盖整个训练预算。

**点云冻结确认（§8.2 代码任务 2）：** `ReplayPointCloudProvider` 无 `advance`/`_extend`，
训练全程仅 bootstrap 一次。`loss_log.csv` 的 points 列在 iter100/500 恒为 bootstrap 数
（W-C=64978、W-D=65095），iter600 起只因 densify/prune 增长（W-C s0：64978→65241→67280→80272）。
**无任何 extend 引发的点数跳变。** 断言已写入 `summary_s2.json.point_freeze_assertion`。

**per-run `point_freeze.ok` 记录缺口修复（2026-08-31 晚）：** 根因是 `parse_loss_log` 用
`points[i-1]` 按行号索引取点数，但 loss_log 是稀疏日志（行号 ≠ 迭代号，iter40–1000 每 10 步
一行，仅 97 行），导致 TEST_ITERS=100..1000 全部越界 → `points_at={}`、`ok=null`。修复：
按迭代列查找点数，并在 S2.1 runner 中用 `densify_merge_sec>0` 列逐行断言"点数变化只发生在
densify/prune 迭代"（任何非 densify 迭代的点数跳变即判定为可疑 extend）。已回填全部 6 个
`s2_run_metrics.json` 并重生成 `summary_s2.json`：**6/6 全为 `ok=True`，每 run 10 个点数的
机器可验证断言**（iter100–500 恒为 bootstrap 数，iter600/700/800/900/1000 仅随 densify 增长）。
此修复不影响训练数值，仅补齐记录工具。

---

## 2. 主结果：held-out PSNR@1000（4 帧，与 S1.1-R2 可比）

| 窗口 | S1.1-R2 静态均值 | S2.1 均值 | Δ 均值 | S2.1 seed 极差 | 判定 |
|---|---|---|---|---|---|
| W-C (kf201-232) | 20.235 | 20.101 | **−0.134 dB** | 0.319 dB | ≤0.5 可复现 |
| W-D (kf440-471) | 17.207 | 17.084 | **−0.123 dB** | 0.615 dB | 0.5–1.0 需归因 |

6/6 训练完成，无 OOM/NaN/中断。峰值显存 1399–1443 MiB（6 GB 卡内）。

- W-C：均值回退 **−0.13 dB**（门槛 ±1.0 dB，通过）；seed 极差 0.319 dB（≤0.5，稳定）。
- W-D：均值回退 **−0.12 dB**（门槛 ±1.0 dB，通过）；seed 极差 **0.615 dB**（从静态 0.221 dB 增大，
  落入 0.5–1.0 dB 归因区间，见 §4）。

---

## 3. 窗口进入/退出事件与摄取尖峰检测

### 3.1 事件记录（以 W-C seed0 为例，各 run 一致）

```
[ReplayCameraProvider][S2.1] iter=34   frame_000000 window=1     (帧进入)
[ReplayCameraProvider][S2.1] iter=68   frame_000001 window=2
...
[ReplayCameraProvider][S2.1] iter=272  test_holdout frame_000007 (本地帧7 → held-out kf208)
[ReplayCameraProvider][S2.1] iter=272  frame_000008 window=8
...
[ReplayCameraProvider][S2.1] iter=510  test_holdout frame_000015 (kf216)
[ReplayCameraProvider][S2.1] iter=748  test_holdout frame_000023 (kf224)
[ReplayCameraProvider][S2.1] iter=986  test_holdout frame_000031 (kf232)
```

每 run 共 32 个事件：28 个训练帧进入 + 4 个 held-out 转测试。

### 3.2 关键语义：held-out 测试集是渐进增长的（必须记录，§8.2 边界 1）

由于 held-out 帧在光标扫过时才进入测试集，`eval_log` 的 test 行从 **iter 300 起才有**
（1 个相机），随后 1→2→3→4：

| eval iter | 300 | 400 | 500 | 600 | 700 | 800 | 900 | 1000 |
|---|---|---|---|---|---|---|---|---|
| n_cameras | 1 | 1 | 1 | 2 | 2 | 3 | 3 | 4 |

**因此跨迭代的均值 PSNR 差值若同时改变测试相机集合，是组成性（compositional）假象，不是
模型真实变化。** 只有 held-out PSNR@1000（4 帧全在）与 S1.1-R2 的 4 帧口径直接可比。

### 3.3 尖峰判定（§8.2 假设：无无法归因的 iter 级突降 > 2 dB）

按"仅比较测试相机集合不变的相邻评估点"重算：

- **同集合、负向 > 2 dB 的突降：0 例。**
- 观测到的 > 2 dB 变化全部是：
  1. **同集合正向改善**（W-C iter300→500 在 frame208 上 +2.4~+3.3 dB）：早期收敛，非退化；
  2. **组成性下降**（如 W-D 500→600 的 −2.1~−3.8 dB 是 frame455 加入测试集，其 PSNR 低于
     frame447，属测试集构成变化，非模型退化）。

**结论：无无法归因的摄取尖峰。** densify 首轮（iter600，见 T6 归因）在 W-C 同集合段
（600→700）表现为 +0.4~+0.7 dB 微升，未造成 held-out 突降。

---

## 4. W-D seed 极差 0.615 dB 的归因（§8.2 实验任务 4）

- 现象：W-D 三 seed held-out PSNR@1000 = 16.746 / 17.145 / 17.361，极差 0.615 dB
  （S1.1-R2 静态为 0.221 dB）。
- **主因：frame_000447（首个 held-out 帧）的 seed 敏感性。** 该帧在 iter 272 就进入测试集，
  此时窗口只有 ~8 个训练帧，模型对该帧的拟合更依赖 seed 决定的 densify 时序与初始化；
  三 seed 的 frame447 PSNR = 19.36 / 20.12 / 21.23（极差 1.87 dB），而静态基线为
  20.59 / 20.37 / 20.36（极差 0.23 dB）。
- 其余 held-out 帧 seed 差异小：frame455 17.08~17.48、frame463 15.63~16.84、frame471
  14.51~14.60。
- 归因证据：滑动窗口下"早期进入测试集的帧"在窗口尚小时对 seed 更敏感——这是
  **进入节奏与初始化/密化随机性交互**，不是滑动窗口本身破坏质量（均值只回退 −0.12 dB，
  且全部 6 次运行的 iter1000 与 iter900 相差仅 −0.19~+0.25 dB，窗口填满后曲线平稳）。
- 按 §8.2 门槛，0.5–1.0 dB 区间且可归因 → 标记"无结论边缘，归因明确"，由 Planner 裁定
  是否附条件通过。

---

## 5. 产物清单

```
output/S2_1_sliding_window/W-C_seed{0,1,2}/   eval_log.csv, loss_log.csv, slam_cfg.json,
                                              eval_ssim_lpips_iter{500,1000}.json,
                                              s2_run_metrics.json, point_cloud/...,
                                              chkpnt1000.pth, train.log（含 [S2.1] 事件）
output/S2_1_sliding_window/W-D_seed{0,1,2}/   （同上）
output/S2_1_sliding_window/summary_s2.json    # 汇总（含窗口事件、尖峰分析、点数冻结断言）
docs/stage2/s2_1_experiment_log.md            # 本文件
scripts/s2_1_run_sliding_window.py            # 启动器
```

---

## 6. 通过/失败/无结论门槛对照

| 门槛（§8.2） | 结果 |
|---|---|
| W-C 均值回退 ≤1.0 dB | 通过（−0.134 dB） |
| W-D 均值回退 ≤1.0 dB | 通过（−0.123 dB） |
| 无无法归因的 iter 级摄取尖峰（>2 dB） | 通过（无同集合负向 >2 dB 突降；>2 dB 变化均为组成性或正向收敛） |
| seed 极差 ≤0.5 dB | W-C 通过（0.319）；W-D 0.615 dB 落 0.5–1.0，已归因（frame447 早期进入的 seed 敏感性） |
| 点云冻结 | 通过（points 仅随 densify 变化，无 extend） |
| 显存 | 通过（峰值 1399–1443 MiB，6 GB 内） |

**阶段性结论（Coder 自评，最终由 Planner 裁定）：**
方案 A（相机滑窗、点云冻结）在固定协议下，两窗口 held-out PSNR@1000 均值回退均
≤0.15 dB（远低于 1.0 dB 门槛），无无法归因的摄取尖峰，点云冻结确认。W-D 的 seed 极差
增大（0.221→0.615 dB）已归因于首个 held-out 帧在窗口尚小阶段的高 seed 敏感性，非滑动
窗口系统性破坏。**建议判定：通过（附 W-D seed 极差归因说明）**。

**边界条件与残余疑点：**
1. 离线回放滑动窗口 = "渐进式窗口填满"，**无帧退出事件**（28 个训练帧 < 窗口 32）；
  结论范围限定为"离线回放、点云冻结、帧进入节奏"，**不得外推到"地图增量扩展"（S2.2/
  方案 B）或"在线 ROS"**。
2. iter100/200 无 test 行（held-out 尚未进入测试集），十点曲线从 iter300 起；跨迭代比较
  需按测试集合不变原则（§3.2）。
3. W-D 极差 0.615 dB 落在 0.5–1.0 区间，归因依赖 frame447 单帧；如需更强证据可补
  同窗口不同进入节奏（如 N=17 快速填满）对照，但属 S2.1 范围外可选实验。

**论文证据更新（Coder 标记，待 Planner 决定是否入账）：** 新增候选——"相机滑窗（点云
冻结）在 1000 步内 held-out PSNR@1000 相对静态基线回退 ≤0.15 dB，无摄取尖峰"；
范围须注明"离线回放、点云冻结"。
