# 当前研究状态（Current State）

- **更新时间**：2026-12-10 UTC（[`DEC-063`](decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 冻结外部基线校准最终目标体系并启动路径 A：`OXF-GEOM-R1` `planned`，0 GPU、0 核心源码改动；本地提交 `1974cc2` 已推送 `origin/code-advice-priority-implementation`）
- **代码健康与实际落地状态**（[`code_metrics.py`](tools/code_metrics.py) 实测）：`train_slam.py=7544`、`training()=3059`、`flags=278`、`ros_bridge.py=1325`、`replay_bridge.py=967`、`scene/__init__.py=2317`、`scene/gaussian_model.py=1524 [_merge=158]`、`gaussian_renderer/__init__.py=286`、`utils=54`、`scripts=417`、`0` 个独立 `docs/arch/*_checkpoint.md`（自 2026-12-01 起）。
  - 自 `SEED-D02-R1` 之后的 **`23` 个实验提交（`5c89791..9197d27`，叠加 `1974cc2` 及后续文档提交均保持 `0` 源码变更）对核心 2DGS SLAM 改动为 `0` 行**；对 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/` 头文件与 `vio.cpp` 含 `0` 个 `front_*`/`zero_*` 符号（零语义改动均仅居 `scripts/front_*/` 补丁与隔离工作副本）。
  - `c1d2f07..HEAD` 仅在 [scene/\_\_init\_\_.py](../scene/__init__.py#L1273) 落地 `_sample_rng` 种子修复（**未同步**至冻结 Oxford 母仓）；而被否决的 `SLAM-POSE-R6` `--map_loc_sidecar` 仍遗留 **1,111 行**未清理死代码于主干（[utils/map_sidecar_loc.py](../utils/map_sidecar_loc.py) 等）。

## 最新已结案轮次与 `DEC-062` 纠偏摘要

1. **`SEED-OXF-R1`（`closed`, `Codex Round 4 PASS`, `100.00 W / 1455 MHz` + `6,144 MiB`）**：冻结 Oxford `keble_04`（`360 s @ 1.0x`, `--white_background --pose_refine_mode off`, `3 × 2 = 6` 臂 + `360 s` TLS，均 `exit=0`、`0` 泄漏）。`BDG` 通过等规模上限（`-8.0%`）、零重放降幅（`54.94% → 8.95%`）与静态可信度（`q_mean=0.8818`, `CRED P95=15.07 ms`），但在无动态且关闭位姿精修下全面弱于 `B0`：主口径 **`in23 16.8546` vs `16.9679 dB`**（均 `< DEC-014 22.0 dB`）、`all128 17.2883` vs `17.4667 dB`、`raw_virtual 20.3251` vs `21.0800 dB`、$\Delta_{\mathrm{forget}}$ `1.6015` vs `1.5442 dB`、`14.24` vs `15.03 < 20 iter/s`、`360 s` TLS `chamfer 0.5092` vs `0.4698 m`。[报告](../docs/graduation/seed_oxf_r1_report.md) · [复核](../docs/graduation/seed_oxf_r1_review.md)
2. **`BACKEND-ZERO-R1`（`closed`, `Codex Round 4 PASS WITH ERRATA`, 桌面 `170 W / 2100 MHz` `--no-hw-lock`）**：`D02` `{F0, F_zero} × {B0, BDG} × 3` 12 臂闭环（`12/12 exit=0`、`0` 泄漏）。`F_zero` 清除 `fixed_11`/`fixed_17` 前景鬼影并提升 `outside_box_psnr` `+0.142/+0.212 dB`，`F_zero+BDG` 压降 $\Delta_{\mathrm{forget}}$ 至 `-0.1400 dB`、零重放 `0.00%`（`23.95 iter/s`, `CRED P95 <= 14.43 ms`），但主口径 **`fixed40 PSNR 16.728–16.989 dB` 仍远低于 `DEC-014 22.0 dB`**（`F_zero+BDG` 较 `F_zero+B0` `-0.146 dB`）。**`DEC-062` 纠偏（`E2`/`P1`）**：不可作 Laptop-`100 W` 吞吐合规证据；对称时移扫描下 `F0` 最优为 `0.838–1.478 cm`（`dt=-0.125/-0.145 s`）vs `F_zero 0.596–0.665 cm`（推翻单边 `-87.7%/-89.4%` 口径）。[报告](../docs/graduation/backend_zero_r1_report.md) · [勘误](../docs/graduation/audit_reconcile_20261209_errata.md)
3. **`FRONT-ZERO-R2` / `FRONT-ZERO-R1` / `FRONT-BASE-R1`（`closed`，均仅隔离补丁）**：室内 `Dynamic01/02` 发现 ~`20 cm` 刚体杆臂，`Z1/R2_z1_fix/R2_gs_relaxed` 交叉杆臂 `0.596–0.601 cm`（仍高于 `B_lio 0.556/0.563 cm`），未去杆臂原始 ATE（`-3.35% / -2.43% / -0.55%`）未过 `-10%` 门限。**`DEC-062` 纠偏（`E1`/`P3`）**：`causal_2dgs_server.py` 存在 `opacity=0.40` 平局裁剪失效（`D03=121,441`, `Oxford=120,896 > 120k`）与 `normals=0` 水平盘面退化，且 `D03`/`Oxford` 缺少 `R2_z1_fix` 对照与 `ERRATA-R2-1` 未修，故 `D03 0.66%`（71.3% 零尾）与 `Oxford 0` 命中不能代表室外 2DGS 上限或先验零误剔。[勘误](../docs/graduation/audit_reconcile_20261209_errata.md) · [证据 JSON](evidence/audit_reconcile_20261209.json)
4. **2026-12-07 CPU 升级草案（已入库于 `1974cc2`，按路径 A 分步落地）**：已按 `E3` 纠偏（`raw_virtual` 存在 `1.0–1.5 px` 错位而非 `+0.5 px` 像素中心约定；`in23` 为主测试集不得作常规校准集消耗），并切回仓内 [verify_errata.py](../scripts/audit_reconcile_20261209/verify_errata.py)。[草案](../docs/graduation/next_round_upgrade_proposal_draft.md)
5. **目标节点状态与 `DEC-063` 冻结**：`G4` 维持 `negative/withdrawn`（旧语义线），`G5` 维持 `closed_limited`，**`G8`、`G10`、`G14`、`G15`、`G16`、`G17` 如实维持 `open`**；2026-12-10 用户批准冻结 [`final_experiment_targets_20261210.md`](../docs/graduation/final_experiment_targets_20261210.md) 为 **`DEC-063`**（替代 `DEC-014` 单一跨场景 `22 dB` 硬门，启用 `Candidate Min / Stretch + G0-1..G0-8`，Track B 保持 `conditional / not_measured`）并立项 **`OXF-GEOM-R1`**（`planned`：[落点](../docs/arch/oxf_geom_r1_landing.md) · [预注册](../docs/graduation/oxf_geom_r1_prereg.md)）。

## In flight（运行中任务）

- **In flight**: `none`（无运行中 `train_slam` / `replay_bridge` / `oxford_guard` / `roscore` 进程；`OXF-GEOM-R1` 当前处于 `planned` 待执行 Stage 0 纯 CPU 单测，前序最新已结案实验为 [`SEED-OXF-R1`](experiments/closed/SEED-OXF-R1/meta.md)）。
- **宿主机 GPU 锁提示**：若 RTX 3060 仍维持 `100.00 W / 1455 MHz` 仿真限频且不再跑笔记本约束实验，可按需恢复默认：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`。

## 历史引用依赖

五处 `output/s6` 外接原件不可见：既定 `/media/zcyf/新加卷` 归档路径当前缺失（含 D01 `derived_w1.bag` 等 Stage 2 派生输入），原软链接保留；不改 knownbroken/历史引用或外盘。恢复原挂载后复核可读性。

## 最新质量主口径（`DEC-063` 生效）

主口径保持同一轨迹留出帧的全图 PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01/D02=`fixed40`、Oxford=未校正 `official_v320 in23`。通过门槛已由 [`DEC-063`](decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 正式替代 `DEC-014` 跨场景单一 `22.0 dB` 线，详见 [`docs/graduation/final_experiment_targets_20261210.md`](../docs/graduation/final_experiment_targets_20261210.md) 与 [`docs/metrics_protocol.md` §8](../docs/metrics_protocol.md)（Oxford `out105` 单列泛化，`all128` 仅汇总参考，人物框外与 `raw_virtual` 仅作诊断列；在线主结果严禁回放后追加离线训练）。
