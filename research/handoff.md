# Handoff Note

**交接核对日期** 2026-12-02。最近实验结案为 `SEED-D02-R1`（最新闭环提交在 `a3625df` 之后；前一轮 `SLAM-POSE-R6` 结案提交为 `6695285`）。

## 从哪个分支接手

工作目录为 `/home/zcyf/Project/2d-gaussian-splatting`，研究分支为 `code-advice-priority-implementation`。开头交接的 `4f26521` 是 `980a914`、`SLAM-POSE-R6`（`6695285`）和 `SEED-D02-R1`（`a3625df` 之后）的祖先。核对时，本地和远端 main 都在 `335ad61`，是研究分支的祖先。每次换机器重新核对远端和本地 HEAD；在项目拥有者授权推送后，用同名研究分支交接即可。实验原始记录及模型保存在 Git 忽略的 `output/`，换机器复算还需同步相应数据。`submodules/simple-knn` 下的 `build/` 和 `simple_knn.egg-info/` 是本地构建产物，切勿暂存提交。

## 当前选择与待批计划

- 定位沿用 FAST-LIVO2 原始里程计。D02 旁路地图辅助定位 `SLAM-POSE-R6`（`--map_loc_sidecar`，已标为 `rejected`）全部 78/78 帧因已确认路标不足安全回退（0/78 接受），68 共同源时间戳 ATE RMSE 均为 12.670 cm，不晋级且不做闭环回写。[旁路定位报告](../docs/graduation/slam_pose_r6_report.md) · [复核](../docs/graduation/slam_pose_r6_review.md)
- 此前后端精修在 D02 同一批 76 个时间点上，原始位置误差 13.04 cm，图像加深度精修 15.71 cm，仅图像精修 17.03 cm。[定位对照](../docs/graduation/slam_pose_r4_report.md)
- 边缘加权保持关闭；最近相机距离对留出画质的解释有限，D02 的 47 个离窗帧都有回放，仍有 27 个最终画质下降。[边缘实验](../docs/graduation/edge_map_r1_report.md) · [视角与遗忘](../docs/graduation/view_audit_r1_report.md)
- 保留 2DGS 与 500 点写入门槛；`PointCloudProvider._sample_pointcloud` 随机种子已修复绑定 `slam_args.seed`。D02 更新时等待地图锁平均 14.15 ms，批量翻倍仅提速 2.98%。[计时](../docs/graduation/slam_timing_r1_report.md) · [批量对照](../docs/graduation/cloud_batch_r1_report.md)
- D02 三种子基准 `SEED-D02-R1` 已实测：`BDG`（等高斯上限）较 `B0` 将遗忘率 `Δ_forget` 从 `1.332 ± 0.334 dB` 压低至 `0.058 ± 0.083 dB`（`−1.275 ± 0.360 dB`）、零重放率 `8.38% → 0.72%`、更新率 `+6.71% ± 4.45%`（`22.91 → 24.44 iter/s`），但 `fixed40 PSNR` `16.573 vs 16.853 dB`（`−0.281 ± 0.155 dB`）。[三种子报告](../docs/graduation/seed_d02_r1_report.md) · [复核](../docs/graduation/seed_d02_r1_review.md)
- 下一轮待批准：`SEED-OXF-R1`（在 Oxford-Spires 上按同等 1× 在线协议完成 `seed=1,2,3` `B0` 对 `BDG` 三种子基准，核实 `G8` 跨数据集稳定性与 `G14–G16` 效果），待用户批准后立项。

## 可复制给新对话

> 请在 /home/zcyf/Project/2d-gaussian-splatting 的 code-advice-priority-implementation 分支接手。先核对当前路径、分支、HEAD 和工作区状态，确认包含 SEED-D02-R1 结案提交。阅读 AGENTS.md、research/handoff.md、research/current_state.md、plan.md 和 docs/graduation/seed_d02_r1_report.md。当前保留 2DGS、500 点写入门槛和 FAST-LIVO2 原始定位，默认关闭位姿精修、边缘加权和旁路定位。请向用户确认是否批准推进下一轮 SEED-OXF-R1（Oxford 三种子 B0 对 BDG 基准）后再动手。用简单中文汇报。

## 最近一轮

SEED-D02-R1 D02 三种子（`seed=1,2,3`）`B0` 对 `BDG`（等高斯上限、500 点、原始 FAST-LIVO2 定位）已有限结案（PASS WITH ERRATA，GPU `1,155.793 s <= 1,560 s`）。BDG 遗忘率 `Δ_forget` `0.058 ± 0.083 vs 1.332 ± 0.334 dB`（配对 `−1.275 ± 0.360 dB`）、零重放率 `0.72% vs 8.38%`、更新率 `+6.71% ± 4.45%`（`24.44 vs 22.91 iter/s`），`fixed40 PSNR` `16.573 vs 16.853 dB`（配对 `−0.281 ± 0.155 dB`，距 `DEC-014` 22 dB 门限差 `−5.427 / −5.147 dB`），0 泄漏。无运行中实验。[报告](../docs/graduation/seed_d02_r1_report.md) · [复核](../docs/graduation/seed_d02_r1_review.md)

## 前轮 SLAM-POSE-R6

SLAM-POSE-R6 D02 地图辅助旁路定位已有限结案（ACCEPT NEGATIVE RESULT，GPU 441.436 s <= 1,080 s）。全部 78/78 帧安全回退（0/78 接受），68 共同帧 ATE RMSE 均 12.670 cm（未达 −5%），RPE 2.0 s（62 对）1.3600 m / 7.4901 deg，更新率 +7.60%，fixed40 平均 PSNR 16.642 vs 16.875 dB（−0.233 dB），0 泄漏/0 因果违例/0 回写。不晋级 `--map_loc_sidecar`，保留 FAST-LIVO2 原始定位与 500 点默认配置。无运行中实验。[报告](../docs/graduation/slam_pose_r6_report.md) · [复核](../docs/graduation/slam_pose_r6_review.md)

## 前轮 CLOUD-BATCH-R1

CLOUD-BATCH-R1 D02 1,000 点组少写入 20.8%，有效更新率仅 +2.98%，全图 +0.096 dB，未达到晋级条件。默认保留 500 点。 无运行中实验。[报告](../docs/graduation/cloud_batch_r1_report.md)

## 前轮 SLAM-TIMING-R1

SLAM-TIMING-R1 D02 在线更新计时通过：3,368 / 3,300 次有效更新，计时组差 −2.02%，共享地图锁请求到取得平均 14.15 ms。 无运行中实验。后续已完成批量对照。[报告](../docs/graduation/slam_timing_r1_report.md)

## 前轮 VIEW-AUDIT-R1

VIEW-AUDIT-R1 完成 CPU 诊断和独立复核。下一项建议为 D02 在线计时对照，已完成。当前无运行中实验。[报告](../docs/graduation/view_audit_r1_report.md)

## 前轮 EDGE-MAP-R1

EDGE-MAP-R1 已有限结案。关闭后端精修时可信边缘加权达到单种子预注册条件，目前仅保留实验候选。[报告](../docs/graduation/edge_map_r1_report.md)

## 前轮 R5

R5 重评关闭精修的地图，复用两组已存结果。同一 40 帧上，关闭精修画质最好。[报告](../docs/graduation/slam_pose_r5_report.md)

## 前轮 R4

`SLAM-POSE-R4` 成功完成并通过独审，显卡无运行中任务。D02 前端原始位姿优于含深度及仅图像的重复精修。下一轮建议评估地图质量。[R4 结果](../docs/graduation/slam_pose_r4_report.md)

## R3 深度修复

`SLAM-POSE-R3` 已完成并通过结果独审，运行结束。代码修复消除了非有限损失，但在同一在线预算下定位更差、建图吞吐下降，继续保持后端重复精修默认关闭。[结果与结论](../docs/graduation/slam_pose_r3_report.md)

## R2 位姿对照

`SLAM-POSE-R2` 已停止，GPU 无计算任务。D02 成对结果已核验；Oxford 在第一个臂收尾时超时，退出码 124，检查点保留在原目录。历史两次训练的配置存在差异，Oxford 的步数选择仍需受控配对。硬截止与单种子限制见[本轮报告](../docs/graduation/slam_pose_r2_report.md)。

## 之前轮次

`SLAM-QUAL-R1` 已独审结案。参数偏离、Oxford 显存超限和 TLS 几何退化的证据见[档案](experiments/closed/SLAM-QUAL-R1/meta.md)。

1. **`SLAM-POSE-R1` 已完成并获独立只读审查 `REV-SLAM-POSE-R1: PASS`**（零阻塞勘误，附 `PR1-E1..PR1-E5`）：
   - **正式场景治理**：`M3DGR Occlusion01` (`occ_b0/bd3/bdg3`) 已于 `DEC-058` **正式作废（INVALIDATED）**（真值为纯青色镜头遮挡屏，严禁引用），并排除剧烈光照变化的 `Varying-illu01`。有效评测严格限定于正常光照 `D02` 与 `Oxford keble_04`。
   - **代码健康与门禁**：`train_slam.py=7516`、**`training()=3060 <= 3072 (-12` 净缩)**、`flags=271 (+15` `[SLAM-POSE-R1, experimental]` 默认关闭)、`ros_bridge=1325`/`replay_bridge=967`/`gaussian_renderer=286`/冻结 `A6` `0` 改动、`scene/__init__=2229`、`scene/gaussian_model=1523 [_merge=158]`、`utils=51`、`scripts=391`；AST `<= 139 <= 150`；纯 CPU 门禁 `5/5 + 4/4 + 4/4` PASS；6/6 最终臂 `0` 泄漏、`0` OOM、`hard_stops=[]`、`100.0 W / 1455.0 MHz`，7 次尝试原样留档。
   - **`D02`（4 臂，`140 s`）**：`--cred_d2_raw_cadence` 闭环 `S2-E3`（`q_mean` 4.11× `0.1259->0.5170`, `CRED P95 <= 13.66 ms`）；`d02_fix_b0` 修复灰雾崩塌（`LPIPS 0.5599`, `outside_box 16.892 dB`, `22.0 iter/s`）；`d02_fix_bdg_pose`（`24.2 iter/s`, `842 MiB`, `Δ_forget -23.3%`）在零语义先验下**视觉消除前景行走人影鬼影**；`TrajectoryBridge` 实测 `ATE 0.1288–0.1300 m`（`pose acc 0%/1.28%` 安全拒收稀疏视角）。
   - **`Oxford keble_04`（2 臂，`360 s`, `--white_background`）**：官方 NVS-128 跃升 **`+4.49 dB`**（`17.4053 dB`）/ **`+5.00 dB`**（`out105`），同域 `raw_virtual_rgb 20.3887 / 20.4729 (in) dB`；`oxf_fix_bdg_pose` 消除遗忘（`+2.5080 -> -0.2026 dB`）并达 `PoseRefiner 247/248 (99.60%)`（`ATE mean -2.2% / med -6.1% / RPE trans -6.2 mm`, `RMSE 0.0366->0.0381 m`, `tls_360s: not_run`）。
   - **目标与 Phase D 盘点**：`/home/zcyf/dataset_search`（`M2DGR` / `UrbanNav`）已完成盘点（`not_measured`）；**`G4 / G8 / G10 / G14 / G15 / G16 / G17` 如实维持 `open`**。
2. **产物路径、运行状态与 GPU 恢复提醒**：
   - **In flight**: `none`（GPU 0 空闲、`0` 残留 `roscore`/`train_slam.py`）。
   - **产物与档案**：`output/graduation/slam_pose_r1/`；[closed SLAM-POSE-R1](experiments/closed/SLAM-POSE-R1/meta.md) · [report](../docs/graduation/slam_pose_fix_report.md) · [review `REV-SLAM-POSE-R1`](../docs/graduation/slam_pose_fix_review.md) · [checkpoint](../docs/arch/slam_pose_fix_checkpoint.md) · [Track B SOP](../docs/graduation/track_b_capture_protocol.md)。
   - **GPU 锁提醒**：用户可于本轮交接后恢复台式机 RTX 3060 出厂功耗/频率（若尚未恢复）：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
