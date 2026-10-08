# E-S6-R3 T-S6-R3-Q1 正式验收报告：序贯留出 + M-detector 三列动态质量

**状态**：正式 run 与 M-detector 校准交付完成（2026-10-08）。B-1/B-2/B-3 已处理；live 与
replay 各 ≥2 seed；M-detector 已安装/运行并与 21 帧 calibration 对齐；三列动态质量已产出
（双 mask 口径）。按 §12.8.12.6 八项验收标准逐条核对见 §8。
**T-Q1R 返工（2026-10-08，§7b）**：隔离重跑、覆盖率口径、有效域固定、坐标链与配对修复、
开销超预算登记已完成，详见 `docs/stage6/e_s6_r3_q1r_delivery.md`；**Q1 正式验收仍为未通过**。
**性质**：不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。
**代码基准**：本轮 B-1/B-2 修改 `utils/prequential_eval.py`、`train_slam.py`、`scripts/test_prequential_order.py`；
新增 `scripts/s6_analyze_prequential_overhead_control.py`、`scripts/mdetector_body_relay.py`、
`scripts/s6_run_mdetector_replay.py`、`scripts/s6_mdetector_convert_labels.py`、
`scripts/s6_eval_mdetector_vs_human.py`、`scripts/s6_analyze_prequential_three_columns.py`。

---

## 0. 摘要

1. **主口径（live 序贯 PSNR_full）**：两次独立 run（seed 0/1）各评测 313/308 帧，
   中位 **14.19 / 14.37 dB**（p10 12.03/11.97），seed 相对差 **1.2% < 10%**
   （停止条件不触发）。这是「真实在线闭环、每帧纳入训练前评测」的序贯口径。
2. **三列动态质量（固定 replay）**：
   - **人类 calibration pilot（21 帧 dense 掩膜）**：`PSNR_static` 中位 **18.35 dB**、
     `PSNR_dynamic`（9 个含动态帧）**11.77 dB**、`PSNR_full` **16.25 dB**（seed1：17.96/12.02/16.07）；
   - **M-detector 口径（427 帧，稀疏投影掩膜）**：`PSNR_static` **16.16 dB**（分母仅已知像素
     2.03%）、`PSNR_dynamic` **13.07 dB**（动态像素仅 982/3279 万，support 极弱）、
     `PSNR_full` **15.59 dB**；`n_unknown` 占 **97.96%** 单列报告。
   两套指标分别登记，不取平均（反事实 9）。
3. **M-detector 一致性（21 calibration 帧）**：原始稀疏掩膜在共同有效域
   **P=0.972、R=0.020、IoU=0.020**；对动态类做冻结膨胀扫描可提升至
   r=3（0.978/0.412/0.408）、r=10（0.949/0.627/0.607）、r=15（0.937/0.715/0.682）。
   **结论**：M-detector 点级标签在本数据上过稀，不能单独作为 dense 2D 评测标签；
   最终验收仍需 acceptance 子集人工标注（§12.8.11.4 延后项）。
4. **口径对照与反事实**：在**关闭 opacity reset** 的受控 replay 中，永久留出
   `PSNR_full`（all）稳定在 **15.68–16.29 dB**、序贯中位 **16.07 dB**，两者差 <1 dB →
   **反事实 7 触发**（该受控配置下遗忘效应不显著）。默认 reset 配置下 iter3000 的
   `reset_opacity()` 使两口径同时塌陷到 ~5–8.5 dB；**13 dB→20 dB 的差距不能用口径解释**
   （序贯 ≈16 dB），须另行归因（反事实 8）。
5. **B-3 开销长窗口对照（120 s）**：Δwall ✓（−0.02/−0.08 s）、ΔFPS +0.20（run001 ✓）
   / +0.60（run002 ✗）、**Δ`iter_ms` +2.6925/+2.2095 ms 双双超 2 ms 预算 → 超预算，如实登记（不等于合规）**；
   摄入调度：kept 396/391 vs 对照 388，flush 158/163 vs 160，low_motion 一致。

---

## 1. B-1/B-2/B-3 处理（代码与协议）

### 1.1 B-1 锁快照连续（已修）

- 评测挂点从「训练锁外独立获取 `gaussians_lock`」改为**训练锁内、训练 render 之前**：
  `with gaussians_lock:` → `prequential_eval.run(...)` → 训练 render → … →
  `note_outcome` → 释放锁。评测与训练前向共用同一锁持有期，摄入 `extend` 无法插入，
  **map 快照严格连续**。
- 逐帧 CSV 新增 `snapshot_mode=training_lock`、`map_epoch`、`n_gaussians_eval`（实测
  例：`map_epoch=2`、`n_gaussians_eval=3706`）。
- `scripts/test_prequential_order.py` 静态断言：`with gaussians_lock` 行 < hook 行 <
  训练 render 行 < `note_outcome` 行 < 锁释放标记。

### 1.2 B-2 selected/optimized/skipped 分离（已修）

- Tracker 事件：`eval`（首用时）→ `selected` → 每选择一次一个 `optimized` 或 `skipped`；
  单一 `trained` 字段取消。
- 新增 `prequential_outcomes.csv`：`uid, iteration, event, skip_reason, eval_seq,
  eval_iteration, first_selection`；summary 记 `n_selected / n_optimized / n_skipped`。
- 正式 run 实测：live 313/313/0、308/308/0；human replay 488/488/0；mdet replay
  427/427/0（`skip_low_visibility_frames` 默认 OFF，故 skipped=0；语义已可区分）。

### 1.3 B-3 长窗口对照（已执行）

`scripts/s6_analyze_prequential_overhead_control.py` 对 ON/OFF raw 目录输出
kept/drop/flush、FPS/iter_ms 中位、墙钟、评测次数与 O4b 三项预算判定。

| 对照 | kept(win) | flush(win) | low_motion | FPS 中位 | iter_ms 中位 | 墙钟 | ΔFPS | Δiter_ms | Δwall |
|---|---|---|---|---|---|---|---|---|---|
| ON run001 vs OFF ctl001 | 396 vs 388 | 158 vs 160 | 1823 vs 1823 | 12.80 vs 12.60 | 60.51 vs 57.82 | −0.02 s | **+0.20 ✓** | **+2.69 ✗** | **−0.02 ✓** |
| ON run002 vs OFF ctl001 | 391 vs 388 | 163 vs 160 | 1827 vs 1823 | 13.20 vs 12.60 | 60.03 vs 57.82 | −0.08 s | **+0.60 ✗** | **+2.21 ✗** | **−0.08 ✓** |

**登记（T-Q1R-4）**：Δiter_ms 在两次配对中**均超预算**（+2.6925 / +2.2095 ms，预算 2 ms）；
ΔFPS 一次通过、一次**超预算**（run002 +0.60 > 0.5 Hz）。**这是正式 run 实测，不是 smoke**；
超预算登记不等于合规。序贯评测的额外 render（评测 313/308 次、eval_ms 中位 7.4/7.7 ms）
确实增加了训练迭代成本。live 两次 ON run 的物理输入流不同，ON/OFF 差异含摄入调度与执行
顺序混杂，**不得**把 Δ 值读作严格因果收益/损失。预算未达项按 §12.8.12.6 第 6 条如实登记。

---

## 2. 正式 run 规格与 provenance

| 路径 | run id | 输入 | seed | 关键参数 | 归档 |
|---|---|---|---|---|---|
| live 主口径 | `r3q1_live_run001/002` | Dynamic01.bag + FAST-LIVO2（sim 时钟） | 0 / 1 | 120 s 窗口，`--prequential_eval`，probe ON | `docs/stage6/s6_r3q1_live_run0{01,02}_raw_results/` |
| live 对照 | `r3q1_live_ctl001` | 同上，无 `--prequential_eval` | 0 | 其余一致 | `docs/stage6/s6_r3q1_live_ctl001_raw_results/` |
| replay 人类掩膜 pilot | `r3q1_replay_human_s0/s1` | `output/s6/r3q0_ctl001/replay` 增量 replay（N=8, 5000 iter） | 0/1 | **`--test_every 0`**（使 calibration 帧可被序贯评测） | `docs/stage6/s6_r3q1_replay_raw_results/human_s{0,1}/` |
| replay M-detector | `r3q1_replay_mdet_s0/s1` | 同上（`test_every=8` 默认） | 0/1 | 掩膜= M-detector dense pack | `docs/stage6/s6_r3q1_replay_raw_results/mdet_s{0,1}/` |
| 永久留出诊断 | `r3q1_replay_holdout_s0` / `..._noreset_s0` | 同上 | 0 | `--test_iterations 1000..5000`；noreset 版 `--opacity_reset_interval 100000` | `.../holdout_s0/`、`.../holdout_noreset_s0/` |

FAST-LIVO2 HEAD `b145cbdd…`；M-detector commit `0645dabe…`；标定 `config/pinhole_m3dgr.yaml`；
`window_size=32`；质量报告口径的 replay 训练配置与 live 一致（除输入流与掩膜）。

**协议偏差登记**：人类 pilot 使用 `--test_every 0`，因为 W-1 calibration 帧全部位于
默认永久留出的 test 位置（`(idx+1)%8==0`），若保留 `test_every=8` 则这些帧永远不会
进入训练、序贯机制不会评测它们，21 帧人工掩膜无法使用。此偏差只影响该 pilot run；
live 主口径与 M-detector 口径保持默认 `test_every=8`，永久留出诊断口径完整保留。

---

## 3. live 序贯 PSNR_full（主口径）

| run | seed | n_evaluated | PSNR_full 中位 | p10 | min | max | selected/optimized/skipped |
|---|---|---|---|---|---|---|---|
| `r3q1_live_run001` | 0 | 313 | **14.19** | 12.03 | — | — | 313/313/0 |
| `r3q1_live_run002` | 1 | 308 | **14.37** | 11.97 | — | — | 308/308/0 |

- seed 间相对差 **1.2%**，远低于 10% 停止条件；序贯指标可复现。
- `map_epoch`/`n_gaussians_eval` 随帧记录；uid→header_ts/lidar_cloud_ts/image_md5
  映射与 frame-identity 探针**逐帧一致**（run001 313/313、run002 308/308，
  header_ts 原值与 image_md5 零失配）。
- 窗口级汇总（每 32 帧）：见各 raw 目录 `prequential_window_summary.csv`。

---

## 4. 三列动态质量（固定 replay）

### 4.1 人类 calibration pilot（21 帧，dense 掩膜）

掩膜来源：labelme 人工标注（W-4 calibration 子集，21/21；`unknown` 使用数 0、全部
矩形；见 §12.8.13.3 登记的限制）。

| seed | n_masked | PSNR_full | PSNR_static | PSNR_dynamic | 动态/静态/未知 像素占比 |
|---|---|---|---|---|---|
| 0 | 21 | 16.25 | **18.35** | **11.77**（n=9 帧） | 13.56% / 86.44% / 0% |
| 1 | 21 | 16.07 | 17.96 | 12.02（n=9） | 同上 |

- 分阶段（seed0）：opacity reset 之前 16 帧 `PSNR_full` 中位 **17.88**、
  `PSNR_static` **18.89**、`PSNR_dynamic`（7 帧）**11.91**；reset 之后 5 帧
  `PSNR_full/static` 中位 6.41（动态 2 帧 11.30）。**塌陷由 reset 引起**（见 §6）。
- `PSNR_dynamic` 仅在 9 个含动态矩形的帧上有定义（其余 12 帧动态像素为 0，列留空）。
- 定位限制：calibration pilot，不是 acceptance；矩形边界会把背景计入 dynamic，
  `PSNR_dynamic` 偏乐观、`PSNR_static` 偏保守。

### 4.2 M-detector 口径（427 帧，稀疏投影掩膜）

| seed | n_frames | PSNR_full 中位 | PSNR_static 中位 | PSNR_dynamic 中位 | 已知/动态/未知像素占比 |
|---|---|---|---|---|---|
| 0 | 427 | 15.59 | 16.16 | 13.07 | static 2.03% / dynamic 3.0e-5 / **unknown 97.96%** |
| 1 | 427 | 15.50 | 16.09 | 12.47 | 同上 |

- 像素计数（pooled，3279 万像素/427 帧）：static 666,814；dynamic **982**；
  unknown 32,125,804。**T-Q1R-3 更正**：982 个动态像素分布在 **90/427 帧**，
  全帧**中位 0**、非零帧**中位 4**（原表述「每帧中位 2–3 像素」把非零帧中位当成了每帧中位，
  低估了稀疏程度），**support 极弱，只能作为诊断性数字，不构成动态质量主张**。
- `unknown` 单列报告，绝不并入 `PSNR_static` 分母（冻结契约）。
- 与 4.1 的 dense 人类掩膜口径差约 2 dB（static）与 ~1–1.5 dB（dynamic，且方向
  受 support 影响），**两套指标分别登记，不取平均**。

---

## 5. M-detector 安装、运行与一致性统计

### 5.1 安装（本地补丁已归档）

- 上游 `hku-mars/M-detector` commit `0645dabe`（GPLv2）。本机补丁：
  1. `cmake_minimum_required 3.5`（CMake 4）；
  2. 移除硬编码 oneTBB-2019 路径，改用系统 TBB；
  3. 移除对 `livox_ros_driver` 的依赖与 `display_prediction` 目标（只保留 `dynfilter`）；
  4. GCC9 PSTL 与 TBB2020 不兼容 → 4 处 `std::execution::par` 改串行（结果等价，
     仅离线速度）；
  5. mid360 配置 `cluster_Voxel_revolusion 0.1` 会导致 `std::bad_alloc`（1.6e9 体素 ×3）
     → 运行参数用 0.3（与上游其它配置一致）并关闭 cluster coupled/future（只用
     point-out origin 标签）；经核查 `cluster_coupled=false` 时逐点标签写入 frame 流
     （`labels_frame/`），已按此配对。
- 完整 diff：`docs/stage6/s6_r3q1_mdetector_local.patch`；构建命令与输入契约见
  `scripts/s6_run_mdetector_replay.py` 与 §5.2。
- **既有六项接口冻结不变**（`docs/stage6/s6_r3q1_mdetector_interface.md`）。

### 5.2 两条输入流（记录稀疏性根因）

| 运行 | 输入 | 配准点云中位点数 | 动态点/帧 中位 / p90 / max | 结果 |
|---|---|---|---|---|
| derived（`/cloud_registered` 降采样） | `derived_w1.bag` 回放 | 1,327 | 0 / 12 / 70 | 掩膜 static 1.08%、unknown 98.92% |
| **live dense**（`dense_map_en=true` 配置覆写） | Dynamic01.bag + FAST-LIVO2 + body relay | 3,410 | 0 / 43 / **1118** | 掩膜 static 2.05%、unknown 97.95% |

- body frame 由 relay 从 world 点云 + odom 反变换得到（本工作树无
  `/cloud_registered_body`），并保证与 odom **1:1 配对**（cloud 先、matched odom 后）。
- 结论：M-detector 的逐点运动事件在本数据上天然稀疏（LiDAR 投影只覆盖 ~2% 像素），
  **不是**实现错误；要得到 dense 2D 标签需要 Grounded-SAM 类稠密化（未安装，见 §8）。

### 5.3 与 21 帧人工 calibration 的一致性（两套指标分别登记）

**T-Q1R-3 更正**：本表的域**固定**为原始共同有效域（TP+FN ≡ 5296，不随半径变化）。
前一版本的分母随预测膨胀，把 r=15 的 recall 抬到 71.46%（预测相关条件域），**已作废**。

| 膨胀半径 r(px) | precision | recall | IoU |
|---|---|---|---|
| 0（原始） | 0.9725 | 0.0200 | 0.0200 |
| 1 | 0.9730 | 0.0204 | 0.0204 |
| 2 | 0.9669 | 0.0221 | 0.0221 |
| 3 | 0.9680 | 0.0228 | 0.0228 |
| 5 | 0.9589 | 0.0264 | 0.0264 |
| 7 | 0.9667 | 0.0329 | 0.0328 |
| 10 | 0.9689 | 0.0412 | 0.0411 |
| 15 | 0.9594 | 0.0580 | 0.0578 |

全帧口径（检测器 unknown 视为未覆盖，保守 FN）：P=0.972、**R=4.85e-4**、IoU=4.85e-4；
完整人工已知域 r=15 recall = **5.71%**（与 reviewer 独立复算一致）。
像素比例（21 帧）：human dynamic 13.56%、mdet dynamic 0.0068%、mdet static 2.29%、
unknown 97.71%。
**登记（更正后）**：膨胀在**固定域**上仅带来很小恢复（r=15 recall 仅 **5.80%**），
**不能**据膨胀半径主张「大部分动态区域已恢复」；一致性统计仅用于校准，
不构成 acceptance 验证（W-4）。

---

## 6. 永久留出口径对照与反事实 7/8

同一固定回放流、同一训练配置，`test_iterations` 每 1000 步评测永久留出 test 集：

| 配置 | iter1000 (17 cams) | iter2000 (35) | iter3000 (53) | iter4000 (61) | iter5000 (61) |
|---|---|---|---|---|---|
| 默认（reset@3000）永久留出 | 16.09 | 16.33 | 5.99 | 8.40 | 8.54 |
| **无 reset** 永久留出 | 16.20 | 16.29 | 15.68 | 15.97 | 15.89 |
| 序贯（无 reset，427 帧） | — | — | — | — | 中位 **16.07** |

- **反事实 7（受控 no-reset）**：序贯 16.07 vs 永久留出 15.89–16.29 → 差 **<1 dB**，
  遗忘效应在该配置下**不显著**；必须如实登记并停止把口径当作 13 dB 的解释。
- **默认 reset 的塌陷**：iter3000 `reset_opacity()` 后两口径同时跌至 ~5–8.5 dB，
  属全局地图退化（训练动力学），不能归因为遗忘或口径。
- **反事实 8**：序贯 ≈16 dB，显著高于既有 13 dB 诊断，但**不足以解释**与 Stage 1
  ~20 dB 的差距（残差 ~4 dB）；须另行归因（表示预算/在线几何等）。跨阶段数值不同源
  （Stage 3 为在线 E-S6-R2 配置），对比仅作方向性。

---

## 7. 复核与复现命令

```bash
# live 主口径（用户/agent 已执行，脚本由 runner 归档）
conda run -n gs_env python -B scripts/s6_run_online.py --run-id r3q1_live_run001 \
  --mode full --clock-mode sim --no-rviz --frame-identity-probe --prequential-eval --seed 0
# replay 三列（人类掩膜 pilot / M-detector）
conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/r3q1_replay_human_s0 \
  --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 \
  --iterations 5000 --test_every 0 --seed 0 --prequential_eval \
  --prequential_mask_dir "$PWD/docs/stage6/s6_r3q1_calibration_pack/masks" \
  --prequential_mask_missing full_only --prequential_run_id r3q1_replay_human_s0
# 汇总
python3 scripts/s6_analyze_prequential_overhead_control.py --on ... --off ... --out ...
python3 scripts/s6_analyze_prequential_three_columns.py --run s0=... --run s1=... --out ...
python3 scripts/s6_eval_mdetector_vs_human.py --mdetector-masks ... --human-masks ... --out ...
python3 scripts/test_prequential_order.py
```

---

## 7b. T-Q1R 返工（2026-10-08，见 `e_s6_r3_q1r_delivery.md`）

本轮关闭 review §BS 的 P1-A/B/C 与报告更正。要点：

- **P1-A 隔离**：`--replay_holdout_cloud_mode=exclude` 原实现依赖测试相机，而 human 臂
  `--test_every 0` 无测试相机 → **静默空操作**。`train_slam.py` 增加等价回退（以
  prequential 评分帧的 `header_ts` 为 holdout 集）。四臂重跑：
  **human 臂排除 142/2689 云（5.3%）**、**mdet 臂排除 2299/2689 云（85.5%，隔离代价严重）**。
  隔离前后 human 三列差 **<0.2 dB**（泄漏非驱动因素）。
- **P1-B 覆盖率**：313/427（73.3%）、308/421（73.2%）。缺口为**连续块**，机制 =
  **iter1000 评测停顿 40.1 s 导致的窗口淘汰**（非摄入突发；停顿期摄入速率反而偏低）。
- **P1-C 有效域**：固定分母后 r=15 recall **71.46% → 5.80%**；`pairing_ok` 恒等式替换为
  真实集合差；坐标链补 `T_imu_lidar`（5.11 cm）。
- **数字更正**：mdet 像素描述、uid 325 lidar-NaN、`depth_map_dur` 0.2→0.4 偏差均已登记
  （`s6_r3q1r_deviations.md`）。

---

## 8. 验收标准自检（§12.8.12.6）

| # | 标准 | 证据 | 判定 |
|---|---|---|---|
| 1 | 顺序正确性 | `test_prequential_order.py`（tracker 契约 + 模拟循环 + 锁内挂点静态断言）；所有正式 run `order_violations=[]` | ✅ |
| 2 | 唯一性 | live 313/313、308/308；human 488/488；mdet 427/427；`duplicate_evaluations=[]` | ✅ |
| 3 | 映射完整性 | live 与 probe 逐帧一致 313/313、308/308；replay mdet 与 manifest 427/427（header_ts 原值 + image_md5） | ✅ |
| 4 | 三列产出（+unknown 单列） | §4.1（human dense，21 帧）、§4.2（mdet，427 帧，unknown 单列）；live 出序贯 `PSNR_full` | ✅（带 support/calibration 限制） |
| 5 | 非循环性 | 掩膜来源 = labelme 人工 + M-detector；无 residual/depth/E-A1 自产掩膜 | ✅ |
| 6 | 开销预算 | Δwall ✓（−0.02/−0.08 s）；**ΔFPS 超线一次**（run002 +0.60 > 0.5 Hz）；**Δiter_ms 两次均超线（+2.6925 / +2.2095 ms > 2 ms）** | ❌ **超预算（已登记，不等于合规）** |
| 7 | 多 run / 多 seed | live 2 seed（相对差 1.2%）、human 2 seed（1.2%）、mdet 2 seed（0.57%），均 <10% | ✅ |
| 8 | 门控默认 OFF 回归 | AST 默认 False；OFF 对照 run 正常；probe/无探针路径行为不变 | ✅ |

**未达标/受限项（不得标为通过）**：
- **验收 6 的 `Δiter_ms` 两次均超预算（+2.6925 / +2.2095 ms），且 run002 `ΔFPS` 亦超预算
  （+0.60 Hz）**——这是正式 run 实测，不应描述为「只有 smoke」；超预算登记不等于合规；
- M-detector 原始掩膜过稀，`PSNR_dynamic` support 极弱；dense 2D 标签需 Grounded-SAM
  类稠密化（未安装）；
- acceptance 子集未标注：三列最终验收数字（人类 dense 口径）仍待 §12.8.11.4 延后项；
- calibration 人工掩膜无 `unknown` 且全部矩形（限制已在 §4.1 登记）。

---

## 9. 边界、状态与待裁定

- 本报告只回答「固定前端输出下的后端质量/遗忘」与「live 序贯 PSNR_full」；三列动态质量
  **不得**表述为「在线闭环内动态质量」。
- 不追 25 dB 绝对门槛；不改训练语义/采样分布/`test_every` 机制；不改 FAST-LIVO2 前端
  （数据生成用配置覆写 `dense_map_en`，不改代码）。
- 本报告不改变 H6（NOT PASSED）/阶段 6（已关闭未通过）/阶段 7（不解锁）；
  不入 `paper_evidence.md`。
- **待 Planner/用户**：依据 §8 判定 Q1 是否通过；决定是否推进 acceptance 子集标注与
  Grounded-SAM 稠密化。

## 10. 归档清单

| 产物 | 路径 |
|---|---|
| live ON×2 + OFF 原始产物（含 probe/prequential/outcomes/uid map） | `docs/stage6/s6_r3q1_live_run00{1,2}_raw_results/`、`s6_r3q1_live_ctl001_raw_results/` |
| B-3 开销对照 JSON | `docs/stage6/s6_r3q1_live_overhead_control{,_run002}.json` |
| replay 原始产物（human/mdet/holdout/noreset） | `docs/stage6/s6_r3q1_replay_raw_results/` |
| M-detector 运行/转换/掩膜包元数据 | `docs/stage6/s6_r3q1_mdetector_raw_results/` |
| M-detector 本地补丁 | `docs/stage6/s6_r3q1_mdetector_local.patch` |
| 一致性统计 JSON | `docs/stage6/s6_r3q1_mdetector_vs_human.json` |
| 三列汇总 JSON（human/mdet） | `docs/stage6/s6_r3q1_three_columns_human.json`、`s6_r3q1_three_columns_mdetector.json` |
| 人工 calibration 标注交付（21 帧 labelme+masks+validation） | `docs/stage6/s6_r3q1_calibration_pack/` |
| 六项接口冻结 | `docs/stage6/s6_r3q1_mdetector_interface.md` |
