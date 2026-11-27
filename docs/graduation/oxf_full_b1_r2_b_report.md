# OXF-FULL-B1-R2 — 交件 B 报告（评测端到端、>128 几何与 180s Guard/Watchdog CPU 核验）

2026-11-19 UTC · 角色：Coder · 范围：仅交件 B（纯 CPU、`CUDA_VISIBLE_DEVICES=''`，未改交件 A 逻辑，未启动训练、ROS 回放或 git 提交）。

## 1. 真实阻断与非 CPU 边界（先列事实，不虚报）

1. **未触 GPU / CUDA 实测边界**：本次全量在 `CUDA_VISIBLE_DEVICES=''` 下执行（起止 `torch.cuda.is_initialized() == False`）。[oxford_eval_run.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_run.py) 的真实 `diff_surfel_rasterization` CUDA 渲染、LPIPS、`torch.load` GPU 张量与 180 s 真实 GPU 耗时可行性**尚未在 GPU 上实测**（CPU 端到端 dry-run 通过临时桩替换 CUDA 张量/渲染器/Event 以驱动真实 `oxford_eval_run.py::main`）。
2. **训练期真实运行时账本未产生**：真实 480 s / 419 s 训练、真实 CUDA 锁与运行时 `r4/events.jsonl` 仍留待已批训练实际运行产生与核验。
3. **360 s TLS 与工作副本尚未物化到 live 目录**：`output/cross_dataset/oxford_spires/geometry_b1_360s/`（`reference_trajectory_360s.npy`、`tls_roi_360s_voxel002.npy`、`tls_prepare_360s.json`）及 `runs/20261119T_oxf_full_b1_r1/` 目前在盘上尚未生成（需在授权准备时运行 [prepare_b1_r1.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py) / [b1_tls_prepare.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/b1_tls_prepare.py)；本轮为保持未运行态干净，E2 dry-run 在临时目录构造 360 s GT ROI 与抽样 TLS 子集进行核验）。
4. **CPU 代码与评测闭环结论**：`CPU_PASS`（`40/40` 项 CPU 核验通过），R1/R2 landing 所列交件 B 的 CPU 代码与反例门已补齐。

## 2. 交件 B 代码改动

1. **[oxford_eval_run.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_run.py)**（严格 opt-in 接线，旧默认调用不变）：
   - 接入此前仅声明未使用的 `--expected-roi-kind`、`--expected-admitted-schema` 与 `--allow-over-128`：
     - 开启 `--allow-over-128` 时强制要求 `admitted.schema == 'oxford-b1-gradient-roster-v1'`、`gradient_attribution_closed is True`、`status == 'ready'` 及 B1 验证通过的 `references`，拒绝在旧 `oxford-o2-admitted-train-v1` 或未闭合名册上绕过 128 上限；
     - 未开启 `--allow-over-128` 时保持原有 `>128` 拒收与 `budget_cap: 128`；
     - 对 `admitted` 逐项校对 `uid`/`source_uid` 唯一性、排除 official `in`/`out`、核验 `admitted_exported == len(admitted['entries'])` 无静默截断，并保持官方 NVS 128（in23/out105）不变；
     - 修复 `references['online_to_tls']` 或 `colmap_to_online` 为 `None`（配准阻断）时写 `summary.json` 的空指针崩溃。
2. **[oxford_eval_geometry.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_geometry.py)**（opt-in `>128`、逐项核验、ROI 分离与 `not_measured`）：
   - 新增 opt-in 参数 `--allow-over-128`、`--expected-admitted-schema`、`--expected-roi-kind`（`140s_frozen` / `360s_full_window`）与 `--write-not-measured-on-blocked`；不带 `--allow-over-128` 时保持原 `>128` 阻断不变。
   - 新增 `_verify_roi_domain`：强制 `360s_full_window` 与 `140s_frozen` 的 `roi_ref` / `tls` 资产不得混用，核验数组维度、`rows` 与 `bbox_min`/`bbox_max`。
   - 对同一完整 roster 与 `depth_dir` 逐项核验：拒绝重复 `uid`、缺失 `kf_*.npz`、额外未登记 `kf_*.npz`、NPZ 内 `uid`/`source_time`/`image_md5`/宽高/完整 `3x3 K`/`4x4 T_wc` 不一致。
   - GT/配准/ROI/TLS 阻断或空 TLS 时，默认 fail-closed 退出；传入 `--write-not-measured-on-blocked` 时写 `status: 'not_measured'`、`metrics: None`（不出全窗 F1）。
3. **独立 180 s 受护评测入口**：
   - 新增 [eval_b1_r1.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py) 与 [eval_b1_r1.sh](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)：前置检查 `LEAK_STOP_ABORT.json` 不存在且 `leak_watchdog_status.json` 为 `clean`，再在单一 [oxford_guard.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/integration/tools/oxford_guard.py)（`--ready-path "" --hard-sec 180 --work-sec 0 --startup-sec 0 --grace-sec 5`）进程组内顺序执行 `b1-grad-roster` → `b1-fit (360s_full_window)` + `b1-fit (140s_frozen)` → `oxford_eval_run.py` → `oxford_eval_geometry.py (360s_full_window)` + `oxford_eval_geometry.py (140s_frozen)`，输出分列官方 NVS 128、全窗 360 s 几何与历史对照 140 s 几何的 `b1_eval_summary.json`。

## 3. CPU 验证结果（[verify_b1_r2_b_eval_e2e.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_eval_e2e.py)，`40/40` 通过）

- **E1（旧默认入口与三处 128 上限回归）**：`admitted_from_probe`（>128/缺匹配拒绝）、`oxford_eval_run.py`（未加 `--allow-over-128` 拒绝 150、通过 40 且 `budget_cap == 128`）、`oxford_eval_geometry.py`（未加 `--allow-over-128` 拒绝 150、通过 40）全部保持原语义。
- **E2（150 相机 `>128` 完整 CPU 端到端 dry-run，180 s guard 包裹）**：
  - 从真实 FIX replay 均匀抽样 150 帧构造闭环 R4 账本，实跑 `oxford_eval_prepare.py b1-grad-roster`（`unique=150`、`closed=True`）与 `b1-fit`（`360s_full_window` 与 `140s_frozen`：`online_to_tls` `scale=1.0`、`rms=0.0365 m`、`official_n=10`、`official_scale=10.498123`、`official_rot_med=0.574 deg`、`colmap n=21`）。
  - 在 `oxford_guard.py --hard-sec 180` 进程组内运行 `eval_b1_r1.py`（`eval_guard_status.json` 记录 `state='child_exit'`、`exit_code=0`、`group_reaped=True`、`hard_sec=180.0`）：官方 NVS 保持 `in=23 / out=105 / all=128`，深度导出 `150` 帧无截断，且 `geometry_360s`（`roi_kind='360s_full_window'`、`verified_cameras=150`、`status='measured'`）与 `geometry_140s`（`roi_kind='140s_frozen'`、`verified_cameras=150`、`status='measured'`）独立产果。
- **E3（几何与导出反例）**：缺 1 帧（149/150）、多出未登记 `kf_*.npz`、重复 UID、NPZ 内错 `uid`/错 `Twc`/错 `K`、`360s` 混用 `140s` ROI、`--expected-roi-kind` 不匹配、`--allow-over-128` 拒绝旧 `oxford-o2-admitted-train-v1` 均 fail-closed 报错；`online_to_tls` 阻断与空 TLS 在 `--write-not-measured-on-blocked` 下输出 `status='not_measured'`、`metrics=None`（不出 F1）。
- **E4（180 s Guard 进程组清理反例）**：leader 立即退出但残留 60 s 后台子进程时 `oxford_guard.py` 自动清理整组（`group_reaped=True`、`group_cleanup='leader_exited_with_live_group'`，子进程已死）；leader 与子进程均忽略 `SIGTERM` 时于 `hard_sec=1.2 s` 触发 `SIGKILL` 整组收割（`exit_code=124`、`group_reaped=True`、`post_hard_overrun_sec=0.0`）。
- **E5（Watchdog 泄漏止损与异常退出反例）**：[b1_leak_watchdog.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/b1_leak_watchdog.py) 在 `frame_identity_probe.jsonl` 与 `r4/events.sqlite3` 注入 held-out 身份后立即杀死子进程、写 `LEAK_STOP_ABORT.json` 并返回 `86`；非泄漏子进程异常退出码 `17` 原样透传且保持 `status='clean'`；存在 `LEAK_STOP_ABORT.json` 时 `eval_b1_r1.py` 与 `eval_b1_r1.sh` 均拒绝评测（`eval_b1_r1.sh` 返回 `86`）。

## 4. 文件清单与代码健康检查

- **修改（交件 B）**：
  - [cross_dataset/oxford_spires/oxford_eval_run.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_run.py)
  - [cross_dataset/oxford_spires/oxford_eval_geometry.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_geometry.py)
- **新增（交件 B）**：
  - [cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py)
  - [cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)
  - [cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_eval_e2e.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_eval_e2e.py)
  - [docs/graduation/oxf_full_b1_r2_b_report.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_full_b1_r2_b_report.md)
- **未改动**：核心文件（`train_slam.py` 7339 / `training` 3109 / 241 flags、`ros_bridge.py` 1319、`replay_bridge.py` 967、`scene/__init__.py` 2201）、`oxf_full_b1/workcopy`、`integration/source/repo`、`output/stage_sota/gs_a6/source/repo` 与 `20261119T_oxf_ram_fix/replay`。

## 5. CPU 复现命令

```bash
CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_eval_e2e.py

CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  research/tools/code_metrics.py

CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  research/tools/check_links.py
```
