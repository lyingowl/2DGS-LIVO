# T-S6-R3-Q1-R 返工交付（2026-10-08）

**性质**：`plan.md §12.8.15` 的五项返工任务交付。**不改判 H6、不重开阶段 6、不解锁阶段 7、
不入 `paper_evidence.md`。** 代码与 run 均在本轮完成；**Q1 正式验收仍为「未通过」**，
本节只关闭 §12.8.14 判定的返工项，不宣布通过。

---

## 摘要

| 任务 | 结论 |
|---|---|
| T-Q1R-0 | 4 次 replay run 在 `--replay_holdout_cloud_mode=exclude` 下完成。**human 臂隔离代价小**（142/2689 云，5.3%）；**mdet 臂隔离代价严重**（2299/2689 云，85.5%）——如实登记，未回退 |
| T-Q1R-1 | 覆盖率 313/427（73.3%）、308/421（73.2%）。缺口为**连续块**，机制 = **iter1000 评测停顿（40.1 s）导致的窗口淘汰**，**非摄入突发** |
| T-Q1R-2 | 坐标链补全 `T_imu_lidar`（**5.11 cm**，与 review 的「约 5.1 cm」一致）；`pairing_ok` 恒等式替换为真实集合差 |
| T-Q1R-3 | 固定分母后 r=15 recall **71.46% → 5.80%**（与 reviewer 独立复算一致）；像素描述更正；uid 325、`depth_map_dur` 偏差登记；验证器扩展 |
| T-Q1R-4 | 开销统一登记为**超预算**（Δiter_ms +2.6925/+2.2095 ms；run002 ΔFPS +0.60） |

---

## T-Q1R-0：启用 holdout 隔离并重跑 replay

**发现（Planner 已核实，本轮修正）**：`--replay_holdout_cloud_mode=exclude` 原实现依赖
`get_test_cameras()`；但 human 臂用 `--test_every 0`（W-1 calibration 帧需进入训练），
测试相机为空 → `exclude` 是**静默空操作**，泄漏未关闭。

**修复**：`train_slam.py` 增加等价隔离回退——当测试相机为空时，以 **prequential 实际评分的
帧**（`--prequential_mask_dir` 的 uid 集合 → keyframe `header_ts`）作为 holdout 时间集。
smoke 验证：`n_heldout=21`（human）/ `488`（mdet）。

**run 规格**：`output/s6/r3q0_ctl001/replay` 增量 replay，`--iterations 5000`，
seed 0/1，`--replay_holdout_cloud_mode exclude --replay_holdout_cloud_margin_sec 0.2`。

| 臂 | run id | 隔离模式 | 云（前→后） | 排除点数 | 保留比 |
|---|---|---|---|---|---|
| human s0/s1 | `r3q1r_human_s{0,1}_iso` | exclude | 2689 → **2547** | 469 483 | **94.7%** |
| mdet s0/s1 | `r3q1r_mdet_s{0,1}_iso` | exclude | 2689 → **390** | 7 568 686 | **14.5%** |

### 隔离代价（§12.8.15 要求如实登记，未回退）

- **human 臂**：仅排除 142 个云（5.3%）、469 K 点（5.6%）。代价小，建图不受影响。
- **mdet 臂**：排除 **2299 个云（85.5%）**、7.57 M 点。原因是 M-detector 掩膜覆盖
  全部 488 帧，几乎所有云都与其评分帧同时刻。**isolated 后仅剩 390 云 / 1.24 M 点**，
  建图显著退化。**这是真实的隔离代价，不是错误**，未回退到 `none`。

### 三列结果（隔离后）

| 臂 | seed | PSNR_full | PSNR_static | PSNR_dynamic | n |
|---|---|---|---|---|---|
| human | 0 | 16.29 | 18.32 | 11.91 | 21 |
| human | 1 | 16.13 | 18.12 | 12.25 | 21 |
| mdet | 0 | 15.53 | 16.10 | 14.13 | 427 |
| mdet | 1 | 15.46 | 16.10 | 12.54 | 427 |

**与隔离前对照**（原报告 §4.1：human full 16.25/16.07、static 18.35/17.96、dynamic 11.77/12.02）：
**隔离前后差异 < 0.2 dB**。这本身是有信息的负结果——本数据上，全时段辅助初始化**并未**
显著抬高三列数字，泄漏不是这些数值的驱动力。mdet 臂因隔离代价大，其隔离后数字**不可**
与隔离前直接比较。

---

## T-Q1R-1：统一口径并补覆盖率

**机制（已对原始数据验证，非假设）**：缺失 uid 形成**连续块**（run001 为 201–206、
208–214 … 312–318，每块 7 帧 + 间隔 1 帧 = 恰为 test 位置）。这些块与
**iter1000 评测停顿**重合：`fps_log.csv` 显示 iteration 冻结在 999 达 **40.1 s**（fps=0.0），
期间摄入以正常速率（3.0 帧/s）继续。停顿期间摄入的帧在采样器抽到之前就已滑出 32 帧窗口。

**关键更正**：这是**停顿导致的窗口淘汰**，**不是**摄入突发——停顿区间摄入速率
（3.01 帧/s）反而略低于全序列均值（3.33 帧/s），且 `queue_depth` 中位/最大与全程一致（0/5）。

| run | 摄入帧 | train | 已评测 | 覆盖 | 缺口 | 停顿 |
|---|---|---|---|---|---|---|
| live run001 | 487 | 427 | 313 | **73.3%** | 114 | iter999, 40.1 s |
| live run002 | 481 | 421 | 308 | **73.2%** | 113 | 同型 |

**口径统一（写进产物）**：Q1 序贯评测触发于「**首次被随机选为训练视角**」，
**不是**「按到达顺序逐帧评测」。未被采样器抽到的帧不产生评测，这是设计而非缺陷；
**sampler 未改动**。

**产物**：`scripts/s6_analyze_prequential_coverage.py`、
`docs/stage6/s6_r3q1_coverage_run00{1,2}.json`（含 `missing_blocks`、`training_loop_stalls`、
`mechanism` 字段）。

---

## T-Q1R-2：修复 M-detector 坐标链与源身份配对

### 坐标链（含 ~5.1 cm IMU↔LiDAR 平移）

- **原**：relay 以 `/aft_mapped_to_init` 的 `R,t` 做 `p_body = Rᵀ(p_world − t)`，**遗漏**
  IMU↔LiDAR 平移；`mask_pack` 随后用 `T_lidar_camera` 直接投影该 body 点。
- **修复**：`mdetector_body_relay.py` 新增 `load_imu_lidar_extrinsic()`，从 FAST-LIVO2
  config（`extrin_calib.extrinsic_R/T`）读取；变换改为
  `p_body = R_imu_lidar @ (R_world_lidarᵀ (p_world − t_world_lidar)) + t_imu_lidar`。
- **平移量**：`t = [−0.011, −0.02329, 0.04412]`，`|t| = **0.0511 m**` —— 与 review 的
  「约 5.1 cm」一致。
- **新配置版本**：`config/pinhole_m3dgr_v2_imu.yaml`（原 `pinhole_m3dgr.yaml` 不动，
  避免破坏已记录的 calib SHA256）；`mask_pack` 新增
  `compose_body_to_camera()` 组链 `T_lidar_camera @ inv(T_imu_lidar)`，并在 meta 记录
  `has_imu_lidar_extrinsic` / `T_body_camera`。

### `pairing_ok` 恒等式 → 真实集合差

- **原**：`pairing_ok = (n_pairs + n_trailing_empty == min(len(clouds), len(labels)))` ——
  由构造恒真，不能证明配对。
- **修复**：`s6_mdetector_convert_labels.py` 按文件名 stem 建立**实际索引集合**，
  报告 `cloud_only_indices` / `label_only_indices` / `n_common_indices` /
  `identity_clean`，并只用**公共索引**配对。上游 5078 云 / 5077 标签的不一致由此可显式暴露。

**产物**：`scripts/mdetector_body_relay.py`（新增 `--fast-livo2-config` 必填参数与
`extrinsic_provenance.json` 归档）、`scripts/s6_mdetector_convert_labels.py`、
`scripts/s6_mdetector_mask_pack.py`（selftest 增加链式断言）、`config/pinhole_m3dgr_v2_imu.yaml`。

**selftest**：`python scripts/s6_mdetector_mask_pack.py --selftest` → OK（含新链式断言）。

---

## T-Q1R-3：重修有效域并更正报告

### 有效域固定（核心）

- **原缺陷**：膨胀半径 r 越大，预测域越大，进入「共同域」的像素越多 → 分母随预测膨胀。
  r=15 报 recall 71.46%，实为**预测相关条件域**上的值。
- **修复**：`s6_eval_mdetector_vs_human.py` 先在**原始掩膜**上固定 `fixed_domain`，
  每个半径的 tp/fp/fn 只在该固定像素集上统计。

| r | 旧（条件域） | **新（固定域）** |
|---|---|---|
| 0 | 0.020 | 0.020 |
| 3 | 0.412 | 0.023 |
| 10 | 0.627 | 0.041 |
| **15** | **0.715** | **0.058** |

- **分母恒定验证**：TP+FN ≡ **5296**（全部半径）。recall r=15 = **5.80%**，
  与 reviewer 独立复算的「固定原始域 5.80%」一致；完整人工域 = **5.71%**（同 reviewer）。
- 产物：`docs/stage6/s6_r3q1_mdetector_vs_human.json`（schema 2，
  键 `dilation_sweep_fixed_denominator`）。

### 其余更正（详见 `docs/stage6/s6_r3q1r_deviations.md`）

- **像素描述**：「每帧中位 2–3 像素」→ **982 个动态像素分布在 90/427 帧**，全帧中位 0、
  非零帧中位 4。
- **uid 325**：run002 中 `lidar_cloud_ts = NaN` 且 `lidar_depth_bound = false`，已登记。
- **`depth_map_dur`**：冻结 0.2、实际 **0.4**，登记为协议偏差（新配置版本 v2）。
- **验证器扩展**：`s6_verify_prequential_uid_map.py` 新增 lidar 时间戳与未覆盖帧审计
  （run001 完 0 缺口；run002 报 uid 325）。

---

## T-Q1R-4：开销超预算登记（仅文档）

| 指标 | run001 | run002 | 预算 | 判定 |
|---|---|---|---|---|
| Δ`iter_ms` | **+2.6925 ms** | **+2.2095 ms** | < 2 ms | **两次均超预算** |
| ΔFPS | +0.20 Hz | **+0.60 Hz** | < 0.5 Hz | 一次超预算 |
| Δ墙钟 | −0.02 s | −0.08 s | < 5 s | 通过 |

`docs/stage6/e_s6_r3_q1_report.md` 的 §0 摘要、§1.3、§8 表格已统一为「**超预算**」；
验收 6 判定由「⚠️ 超线已登记」改为「❌ **超预算（已登记，不等于合规）**」；
明确「这是正式 run 实测，不是 smoke」。

---

## 未关闭项（不得标为通过）

1. **Q1 正式验收仍未通过**——本轮只关闭返工项，判定权在 Planner/review；
2. **mdet 臂隔离代价严重**（保留 14.5% 云），其隔离后三列数字的支撑进一步削弱；
3. **M-detector 标签仍过稀**（固定域 r=15 recall 5.80%），不能作为 dense 2D 验收标签；
4. **acceptance 子集未标注**；
5. **遗忘归因未隔离**——反事实 7 仍不成立。

## 产物清单

| 产物 | 路径 |
|---|---|
| 隔离重跑原始产物 ×4 | `output/s6/r3q1r_{human,mdet}_s{0,1}_iso/` |
| 覆盖率分析 | `docs/stage6/s6_r3q1_coverage_run00{1,2}.json` |
| 有效域更正 JSON | `docs/stage6/s6_r3q1_mdetector_vs_human.json` |
| 偏差与更正登记 | `docs/stage6/s6_r3q1r_deviations.md` |
| 新配置版本 | `config/pinhole_m3dgr_v2_imu.yaml` |
| 脚本 | `scripts/s6_analyze_prequential_coverage.py`、`mdetector_body_relay.py`、`s6_mdetector_convert_labels.py`、`s6_mdetector_mask_pack.py`、`s6_eval_mdetector_vs_human.py`、`s6_verify_prequential_uid_map.py`、`train_slam.py` |
