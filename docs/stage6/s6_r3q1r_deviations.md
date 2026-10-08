# T-S6-R3-Q1-R 协议偏差与更正登记（2026-10-08）

本文件登记 T-Q1R 返工中各任务要求的**配置偏差、数字更正与登记项**。
**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

## 1. 配置偏差（T-Q1R-3(d)）

| 项 | 冻结值 | 实际值 | 来源 | 处理 |
|---|---|---|---|---|
| M-detector `depth_map_dur` | **0.2**（`s6_r3q1_mdetector_interface.md:40`） | **0.4**（`mdetector_params_live_dense.yaml`） | 冻结接口文档 vs 实际运行参数 | 登记为偏差；实际运行版本冻结为 **v2**，接口文档须更新或新增版本号 |

**说明**：`depth_map_dur` 是 M-detector 深度图的时间窗；0.4 相对 0.2 使运动判定窗口更长。
该偏差**不影响**本轮的限定负结果（M-detector 标签过稀），但影响 M-detector 结果的可复现性，
故按 §0 要求登记，不得以「已运行」为由默认通过。

**同批参数（记录以备）**：`frame_dur=0.1`（与冻结一致）、`buffer_delay=0.1`（一致）、
`cluster_Voxel_revolusion=0.3`（本地补丁，见 `s6_r3q1_mdetector_local.patch`：上游 0.1 会
`std::bad_alloc`）。

## 2. M-detector 逐帧像素描述更正（T-Q1R-3(b)）

| 项 | 原报告 | 更正后 | 依据 |
|---|---|---|---|
| 动态像素分布 | 「每帧中位 2–3 像素」 | **982 个动态像素分布在 90/427 帧**；全帧中位 **0**，非零帧中位 **4** | 独立复算 `output/s6/r3q1_maskpack_dense/masks/kf*.png`（427 帧已评测子集） |

原表述把「非零帧的中位」当成了「每帧中位」，低估了支撑的稀疏程度（多数帧动态像素为 0）。

## 3. uid 325 缺失登记（T-Q1R-3(c)）

| run | uid | 现象 | 依据 |
|---|---|---|---|
| `r3q1_live_run002` | **325** | `lidar_cloud_ts = NaN`（深度绑定失败），且 `lidar_depth_bound = false`（未覆盖） | 扩展后的 `s6_verify_prequential_uid_map.py` 审计 |

- run001 无 lidar 时间戳缺失；run002 另有 uid 228/247 亦为 NaN（共 3 个）。
- **验证器已扩展**（T-Q1R-3(e)）：除 header/hash 外新增 `n_lidar_ts_missing_or_nan`、
  `lidar_ts_missing_uids`、`n_uncovered_depth_frames`、`uncovered_depth_uids` 四项审计。
- 结论：header/md5 映射**完整无失配**（run001 313/313、run002 308/308）；lidar 时间戳
  覆盖存在**个位数缺口**，已单列登记，不影响序贯 `PSNR_full` 口径（该口径不用 lidar 时间戳）。

## 4. 有效域更正（T-Q1R-3(a)）

膨胀扫描的分母原随预测扩大，导致 r=15 recall 报为 71.46%，属**条件域**虚高。

| 口径 | r=15 recall | 说明 |
|---|---|---|
| 旧（预测相关域） | 71.46% | **作废**——分母随膨胀扩大 |
| **新（固定原始域）** | **5.80%** | 固定分母 = 原始共同有效域（TP+FN ≡ 5296） |
| 完整人工已知域 | 5.71% | 与 reviewer 独立复算一致 |

**更正后 JSON**：`docs/stage6/s6_r3q1_mdetector_vs_human.json`（schema 2，
键 `dilation_sweep_fixed_denominator`）；旧键 `dilation_sweep_common_domain` 已移除。

## 5. 开销超预算登记（T-Q1R-4）

| 指标 | run001 | run002 | 预算 | 判定 |
|---|---|---|---|---|
| Δ`iter_ms` | **+2.6925 ms** | **+2.2095 ms** | < 2 ms | **两次均超预算** |
| ΔFPS | +0.20 Hz | **+0.60 Hz** | < 0.5 Hz | 一次通过、一次超预算 |
| Δ墙钟 | −0.02 s | −0.08 s | < 5 s | 两次通过 |

**这是正式 run 实测，不是 smoke**；**超预算登记不等于合规**。报告引用处已统一更新。
