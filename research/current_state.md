# 当前研究状态（Current State）

**更新时间**：2026-11-30 UTC（`SLAM-QUAL-R1` 交接复核）

四个最终臂已有输出。Oxford 两臂 TLS 已用原深度补算，Chamfer 均较 Phase A 退化；完整臂触发显存门。配置偏离预注册。独审接受负结果，已有限结案。[复核档案](experiments/closed/SLAM-QUAL-R1/meta.md)

## 项目阶段与核心裁定

- **正式场景治理（`Occlusion01` 作废 & `Varying-illu01` 排除）**：直接视觉面板审计确认 `STAGE2-M3DGR` 中 `M3DGR Occlusion01` (`occ_b0`, `occ_bd3`, `occ_bdg3`) 的真值图像为**近均匀纯青色镜头遮挡屏**（`mean_RGB=[52.8, 147.0, 173.9]`），**已于 `DEC-058` 正式作废（INVALIDATED）**，严禁作为有效 3D NVS 指标引用；同时排除剧烈光照变化的 `Varying-illu01`。有效评测严格限定于正常光照动态（`M3DGR Dynamic02`）与静态（`Oxford Spires keble_04`）。
- **`SLAM-POSE-R1`（`closed / REV-SLAM-POSE-R1 PASS`，`PR1-E1..PR1-E5`）**：在 `100.0 W / 1455.0 MHz` + `6144 MiB` 硬上限、零 YOLO/旧动态掩膜、零离线精修、零 `/media/` 依赖下完成 `6` 臂配对实机/因果回放验证（`seed=1`，`7` 次尝试原样留档，`6/6` 臂 `0` 泄漏、`0` OOM、`hard_stops=[]`）：
  - **动态 `D02`（4 臂，`140 s @ 1.0x`）**：`--cred_d2_raw_cadence` **闭环 `S2-E3`**（`q_mean` 4.11× `0.1259->0.5170`, `dyn_ratio 86.3%->38.3%`, 实时 `CRED-D3 P95=12.81–13.66 ms <= 20 ms`）；`d02_fix_b0` 修复灰雾崩塌（`LPIPS 0.5599`, `outside_box 16.8920 dB`, `22.0 iter/s`, `954 MiB`）；**`d02_fix_bdg_pose`**（`24.2 iter/s`, `842 MiB`, `Δ_forget 1.8756 dB [-23.3%]`, `N=177,902<=183,206`）在零语义先验下**肉眼可见地消除前景行走人影鬼影**（`rep_11_fixed_11.png`）；`TrajectoryBridge` + ROS `/slam_2dgs/{odom,path}` 测得 `ATE 0.1288–0.1300 m`（`D02_GT.tum`），单次出生期 `PoseRefiner` 安全拒收稀疏视角（`0/84`, `1/78`）。
  - **静态 `Oxford keble_04`（2 臂，`360 s @ 1.0x`, `--white_background`）**：消除阴天天空黑洞（`near_black 0.002%–0.005%`），官方 NVS-128 **`all128 +4.490 dB`**（`17.4053 dB`）/**`out105 +5.003 dB`**（`17.5216 dB`），同域 `raw_virtual_rgb`（`bgr->rgb`）达 **`20.3887 dB`**（`oxf_fix_b0`）与 **`20.4729 (in) / 19.7430 (all) dB`**（`oxf_fix_bdg_pose`）；`oxf_fix_bdg_pose` **彻底消除离窗遗忘（`+2.5080 -> -0.2026 dB`）**并达 **`PoseRefiner 247/248 (99.60%)`**（`loss -17.2%`, `CRED P95=14.63 ms`, `4,380 MiB`, `ATE 0.0366->0.0381 m` [`mean -2.2%`, `med -6.1%`], `RPE trans 2.3762->2.3700 m`）；本轮 `tls_360s: not_run`（Phase A TLS 冻结于 `DEC-056`）。
- **Phase D 原始传感器盘点（`/home/zcyf/dataset_search`，均 `not_measured`）**：`M2DGR`（`door_01.bag 5.7 GiB`, `street_01.bag 5.9 GiB`, `walk_01.bag.partial 6.9 GiB` 未完成 + GT/calib）与 `UrbanNav`（`Medium-Urban-1.bag 30 GiB` + `Deep`/`Harsh` + GT），待 FAST-LIVO2 前端回放。
- **目标与代码健康状态**：单 seed 试点不关闭多 seed / Track B / 定位目标，**`G4` / `G8` / `G10` / `G14` / `G15` / `G16` / `G17` 如实维持 `open`**。[`code_metrics.py`](tools/code_metrics.py) 实证 **`train_slam.py=7516 / training()=3060 <= 3072 (-12 净缩)`**、`flags=271 (+15 default-OFF)`、`ros_bridge=1325`/`replay_bridge=967`/`gaussian_renderer=286`/冻结 `A6` `0` 改动、`scene/__init__=2229`、`scene/gaussian_model=1523 [_merge=158]`、`utils=51`、`scripts=391`。

## In flight（运行中任务）

- `SLAM-POSE-R2`，06:46:30 UTC 启动，单一 45 分钟总预算；状态与退出码保存在 `output/graduation/slam_pose_r2/batch.jsonl`，宿主机单元 `slam-pose-r2-20261130.service`。
- **宿主机 GPU 锁状态提示**：台式机 RTX 3060 若仍保持 `100.00 W / 1455 MHz` 仿真锁，用户可在交接后按需恢复默认：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`（如已恢复默认则无需操作）。

## `SLAM-POSE-R1` 6 臂实机汇总（`seed=1`, `100.0 W / 1455.0 MHz` + `6144 MiB`）

| Arm | Scene (`dur`) | Main NVS PSNR (dB) | Secondary / LPIPS | $\Delta_{\mathrm{forget}}$ mean (dB) | `ATE trans` raw→ref `rmse / mean` (m) | `RPE trans` (m) / `Pose acc` | `CRED` P95 (ms) / `q_mean` | `torch_res` / `nvsmi` (MiB) | Leaks |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `d02_fix_b0` | `D02` (`140s`) | `15.9435` (`fixed40`) | `out 16.8920` / `0.5599` | `2.4445` | `0.1288 / 0.1173` | `1.2193` / `off` | `off` | `954 / 2,082` | `0` |
| `d02_fix_pose_b0` | `D02` (`140s`) | `15.6571` (`fixed40`) | `out 16.6149` / `0.5753` | `2.8868` | `0.1288 / 0.1175` | `1.2063` / `0/84` | `off` | `994 / 2,118` | `0` |
| `d02_fix_bdg` | `D02` (`140s`) | `15.7446` (`fixed40`) | `out 16.7147` / `0.5631` | `1.9460` | `0.1298 / 0.1180` | `1.4569` / `off` | `13.66` / `0.5170` | `1,002 / 2,178` | `0` |
| **`d02_fix_bdg_pose`** | `D02` (`140s`) | `15.4698` (`fixed40`) | `out 16.4617` / `0.5724` | **`1.8756`** | `0.1298→0.1300` (`0.1181`) | `1.4569` / `1/78` | **`12.81`** / `0.5170` | **`842 / 2,026`** | `0` |
| **`oxf_fix_b0`** | `Oxf` (`360s`) | **`20.3887`** (`raw_rgb`) | `off128 17.4053` (`+4.49`) | `+2.5080` | `0.0366 / 0.0350` | `2.3762` / `off` | `off` | `4,592 / 5,752` | `0` |
| **`oxf_fix_bdg_pose`** | `Oxf` (`360s`) | `19.7430` (**`in 20.4729`**) | `off128 16.5579` (`+4.15`) | **`-0.2026`** | `0.0366→0.0381` (**`0.0343`**) | **`2.3700`** / **`99.6%`** | `14.63` / `0.8801` | **`4,380 / 5,124`** | `0` |

- **证据链**：[SLAM-POSE-R1 报告](../docs/graduation/slam_pose_fix_report.md) · [REV-SLAM-POSE-R1](../docs/graduation/slam_pose_fix_review.md) · [Architect checkpoint](../docs/arch/slam_pose_fix_checkpoint.md) · [closed dossier](experiments/closed/SLAM-POSE-R1/meta.md) · [Track B SOP](../docs/graduation/track_b_capture_protocol.md)

本轮执行 [SLAM-POSE-R2 验证卡](../docs/graduation/slam_pose_r2_prereg.md)，总预算 45 分钟，用户批准由独立 Codex 审查。

## 已选候选 A

1. **已选 A（连续定位优化 `G10` + Oxford 补齐）**：修复 `eval_oxf_pose_r1.py` `_parse_fps` 列名 bug 并开启 `--run-tls`；室外测 `pose_refine_steps=4–5` 回收算力预算，室内动态测 `--pose_refine_mode window` 连续滑动窗口 BA（闭环 `PR1-E3`/`PR1-E4`）；
2. **暂缓 B（Track B 采集 `G13`/`G15` + Phase D 扩展 + Stage 3 多 seed）**：按 [track_b_capture_protocol.md](../docs/graduation/track_b_capture_protocol.md) 采集 `TB-S1..S6`、推进 `/home/zcyf/dataset_search`（`M2DGR` / `UrbanNav`）前端回放及 Stage 3 $2^3 \times 3$ 种子（`G4`/`G8`/`G14`–`G17`）。

## 历史引用依赖

五处 `output/s6` 外接原件不可见：既定 `/media/zcyf/新加卷` 归档路径当前缺失（含 D01 `derived_w1.bag` 等 Stage 2 派生输入），原软链接保留；不改 knownbroken/历史引用或外盘。恢复原挂载后复核可读性。

## 最新质量主口径

主口径为同一轨迹留出帧的全图 PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=`fixed40`、Oxford=`in23`。每个数据集取 3 个 seed 的主口径 PSNR 均值，≥22 dB 通过（DEC-014）。Oxford `out105` 单列泛化，`all128` 仅汇总参考，人物框外作辅助列。重构后新增三赛道受限基准、$\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 及同协议 $+1.0\text{ dB}$ 候选目标，详见 [`docs/metrics_protocol.md` §7](../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)（在线主结果严禁回放后追加离线训练）。
