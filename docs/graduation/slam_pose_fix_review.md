# Independent Scientific & Code-Health Review: `SLAM-POSE-R1` (`REV-SLAM-POSE-R1`)

- **Review ID**: `REV-SLAM-POSE-R1`
- **Target Round**: `SLAM-POSE-R1` (Online Differentiable SE(3) Pose Refinement, Localization Bridge & Oxford/M3DGR Pipeline Fix — Goals `G10`, `G12`, `G13`, `G14`, `G15`, `G16`)
- **Reviewer**: Independent `@verifier` (strict read-only audit per [protocol.md](../../research/protocol.md); zero edits to authors' code, configs, reports, checkpoints, raw outputs, or global ledgers)
- **Review Date (UTC)**: 2026-11-29
- **Artifacts Audited**:
  - Pre-registration: [slam_pose_fix_prereg.md](./slam_pose_fix_prereg.md)
  - Architect Landing & Close Checkpoint: [slam_pose_fix_landing.md](../arch/slam_pose_fix_landing.md) · [slam_pose_fix_checkpoint.md](../arch/slam_pose_fix_checkpoint.md)
  - Experiment Report & Closed Dossier: [slam_pose_fix_report.md](./slam_pose_fix_report.md) · [SLAM-POSE-R1/meta.md](../../research/experiments/closed/SLAM-POSE-R1/meta.md)
  - Core Hooks, Modules & Harness: `utils/{pose_refiner,traj_bridge,traj_eval,slam_health}.py`, `scene/{cameras.py,gaussian_model.py,__init__.py}`, `train_slam.py`, `scripts/slam_pose_r1/{run_slam_pose_r1,eval_oxf_pose_r1,build_oxf_pose_workcopy}.py`, `scripts/stage2_m3dgr/eval_stage2_m3dgr.py`, `scripts/{slam_pose_bridge_test,slam_pose_r1_test}.py`
  - Raw On-Disk Outputs: `output/graduation/slam_pose_r1/{d02_fix_b0,d02_fix_pose_b0,d02_fix_bdg,d02_fix_bdg_pose,oxf_fix_b0,oxf_fix_bdg_pose}` plus all `7` preserved attempt directories (`d02_fix_b0_attempt1..4`, `oxf_fix_b0_attempt1..3`)
- **Formal Review Verdict**: **`PASS`** *(with 5 documented non-blocking errata / `DEC-058` follow-up notes `PR1-E1..PR1-E5`; zero blocking report errors — cleared for immediate `DEC-058` closure)*

---

## 1. Executive Summary

All `6` valid paired arms (`4` live-ROS M3DGR `Dynamic02` + `2` causal-replay Oxford Spires `keble_04`) and all `7` preserved failed/superseded attempts were independently verified directly from raw checkpoints (`terminal_*.pth`), raw TUM trajectories (`model/trajectory_{raw_odom,refined}.tum`), raw lifecycle & R4 logs (`model/frame_lifecycle.csv`, `r4/events.jsonl`, `governance/leak_watchdog_status.json`), per-keyframe `cred_d2_log.csv`, `model/fps_log.csv`, `model/{pose_refine_summary,slam_health_summary}.json`, `gpu_telemetry_summary.json`, and first-hand visual inspection of rendered GT/Render/Diff panels.

- **100% Primary Metric, Localization & Safety Integrity**:
  - Every `SLAM-POSE-R1` metric, independent rigid SE(3) Umeyama `ATE`/`RPE` recomputation (`utils/traj_eval.py` against `D02_GT.tum` and Oxford `gt-tum.txt`), equal-`N` cap (`d02_fix_bdg = 177,952 <= 183,206`; `d02_fix_bdg_pose = 177,902 <= 183,206`), hardware-lock state (`external_hw_lock 100.0 W`, `median=max=1455.0 MHz`, `torch_reserved <= 4,592 <= 4,608 MiB`, `nvsmi_peak <= 5,752 <= 6,144 MiB`), and live `CRED-D3` latency (`12.81–14.63 ms <= 20.0 ms`, `0` waivers) matches [slam_pose_fix_report.md](./slam_pose_fix_report.md) verbatim.
  - **Independent Zero-Leak Audit**: Scanning raw `model/frame_lifecycle.csv` (`78–84` train frames/arm) and raw `r4/events.jsonl` (`3,593–3,932` `optimizer_completed` events/arm) vs all `350` `D02` test identities confirmed **`0` leaks across all 4 `D02` arms**; both `Oxford` arms confirmed `leak_watchdog_status.json` `status="clean"`, `leaks_detected=0`, and `r4_cloud_erratum=None`.
- **First-Hand Visual Panel Verification (`PASS`)**:
  - **`D02` (`rep_11_fixed_11.png`)**: Directly inspected `d02_fix_b0` vs `d02_fix_bdg_pose`: `d02_fix_b0` eliminates solid gray-fog collapse (resolving indoor netting, pink bucket, operator, and floor quadrotors; `LPIPS 0.6000 -> 0.5599`) while baking a vertical green/blue ghost of the walking pedestrian; `d02_fix_bdg_pose` visibly **suppresses that walking-pedestrian ghost** under strict zero semantic prior, exposing the static white wall and shelf behind the walker.
  - **`Oxford` (`panel_in_cam0_1710256876.026369737.png`)**: Directly inspected `oxf_fix_b0` and `oxf_fix_bdg_pose`: crisp Gothic brick facades, arched windows, courtyard lawn, true RGB color match against `raw_virtual` (`bgr_to_rgb=True`, `20.3887 / 20.4729 dB in`), and pure white overcast sky with zero black holes (`near_black_mean = 0.0022%–0.0049%`), driving **`+4.49 dB`** (`all128`) / **`+5.00 dB`** (`out105`) gains on official NVS-128.
- **Zero Code-Health Regression**: `train_slam.py::training()` **shrank `3072 -> 3060` lines** (`-12` net, `<= 3072`), `15/15` new CLI flags are tagged `[SLAM-POSE-R1, experimental]` and default OFF, `ros_bridge.py` (`1325`), `replay_bridge.py` (`967`), `gaussian_renderer/__init__.py` (`286`), and frozen `A6` repo have `0` delta, AST `max_fn_len <= 139 <= 150`, and all pure-CPU gates + `check_links.py` pass cleanly.

---

## 2. Independent Code-Health, AST, CPU Gate & Link Audit

| Check | Requirement (`slam_pose_fix_landing.md` / `code_health.md`) | Independently Verified Result | Status |
|---|---|---|---|
| `python3 research/tools/code_metrics.py` | `training() <= 3072`, `ros_bridge`/`replay_bridge`/frozen `A6` `0` delta | `train_slam.py=7516`, **`training()=3060`** (`-12` net), `flags=271` (`+15`), `ros_bridge=1325`, `replay_bridge=967`, `scene/__init__=2229`, `scene/gaussian_model=1523` (`_merge=158`), `gaussian_renderer=286`, `utils=51`, `scripts=391` | **PASS** |
| CLI Flag Tags & Defaults | `15/15` tagged `[SLAM-POSE-R1, experimental]`, default OFF | All `15` verified in `train_slam.py` (`tag_ok=True`, defaults `False`/`'off'`/`0` or gated behind mode flags) | **PASS** |
| AST & Dependency Hygiene | `max_fn_len <= 150`; `traj_eval.py` pure NumPy/SciPy | `pose_refiner=136`, `traj_bridge=46`, `traj_eval=70` (`imports=['__future__','math','numpy','typing']`), `slam_health=64`, `run_slam_pose_r1=125`, `eval_oxf_pose_r1=110`, `eval_stage2_m3dgr=139`, `slam_pose_r1_test=68`, `slam_pose_bridge_test=112` | **PASS** |
| Pure-CPU Verification Suites | `CUDA_VISIBLE_DEVICES=""` PASS | `scripts/slam_pose_r1_test.py`: **`4/4 PASS`** (`6/6` arms + Oxford workcopy + `6,725` Oxford KFs indexed); `scripts/slam_pose_bridge_test.py`: **`5/5 PASS`** (`se3_exp` grad `3.74e-10`, pose recovery `0.576 mm`, `w2c_to_world_body` `3.72e-15 m`, `evo` `D02` ATE parity `2.16e-15 m`) | **PASS** |
| Link Integrity (`check_links.py`) | `0` new broken links beyond 5 pre-existing `/media/zcyf/新加卷` archive refs | Verified clean (`new_broken=5` — only the 5 pre-existing unmounted `output/s6/...` archive links) | **PASS** |

---

## 3. Independently Recomputed 6-Arm Verification Tables

### 3.1 Dynamic Indoor — M3DGR `Dynamic02` (`4` Paired Arms, `140 s @ 1.0x`, `D02_GT.tum`)

| Arm | `N_pth` (`cap`) / `it` | Ind. Leaks (`fl` / `r4`) | `fixed40` PSNR (med) / SSIM / LPIPS | `outside` / `strict_bg` / `inside` | $\Delta_{\mathrm{forget}}$ mean (`n`) / `iter/s` med | `torch_res` / `nvsmi` (MiB) | `ATE trans` raw → ref `rmse / mean / max` (m, `matches`) | `RPE trans` / `rot` | `Pose` acc (`med/P95 ms`) & `CRED P95` / `q_timed` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`d02_fix_b0`** | `183,206` (`—`) / `3,605` | `0` (`84` / `3,593`) | `15.9435` (`16.0372`) / `0.5023` / `0.5599` | `16.8920` / `0.4973` / `12.1021` | `2.4445` (`52`) / `22.0` | `954 / 2,082` | `0.1288 / 0.1173 / 0.2591` (`83/84`) | `1.2193 / 5.773` | `off` |
| **`d02_fix_pose_b0`** | `218,087` (`—`) / `3,685` | `0` (`84` / `3,673`) | `15.6571` (`15.7766`) / `0.4907` / `0.5753` | `16.6149` / `0.4846` / `11.9295` | `2.8868` (`52`) / `22.1` | `994 / 2,118` | `0.1288 / 0.1175 / 0.2590` (`83/84`) | `1.2063 / 5.975` | `0/84` (`9.72 / 17.30 ms`) |
| **`d02_fix_bdg`** | `177,952` (`<=183,206`) / `3,909` | `0` (`78` / `3,897`) | `15.7446` (`15.8766`) / `0.4956` / `0.5631` | `16.7147` / `0.4911` / `12.1022` | `1.9460` (`46`) / `24.2` | `1,002 / 2,178` | `0.1298 / 0.1180 / 0.2455` (`78/78`) | `1.4569 / 6.147` | `CRED 13.66 ms` / `q=0.5170` (`dt_med=402.7 ms`) |
| **`d02_fix_bdg_pose`** | `177,902` (`<=183,206`) / `3,946` | `0` (`78` / `3,932`) | `15.4698` (`15.3316`) / `0.4842` / `0.5724` | `16.4617` / `0.4813` / `11.8189` | `1.8756` (`46`) / `24.2` | `842 / 2,026` | `0.1298 → 0.1300` (`mean 0.1180→0.1181`, `78/78`) | `1.4569 / 6.147` | `1/78` (`8.96/12.91 ms`), `CRED 12.81 ms` / `q=0.5170` |

### 3.2 Static Outdoor — Oxford Spires `keble_04` (`2` Paired Arms, `360 s @ 1.0x`, `gt-tum.txt`)

| Arm | `N_pth` / `it` (`guard rc/s`, `wd`) | `raw_virtual_rgb` (`bgr→rgb`) `in / out / all` (`nb`) | Official NVS-128 (`white_bg`) `in / out / all` (SSIM/LPIPS) | $\Delta_{\mathrm{forget}}$ mean / P90 (`n=216`) | `fps_log` med/P10 & `torch_res/nvsmi` (MiB) | `ATE trans` raw → ref `rmse / mean / med / max` (m, `248/248`) | `RPE trans` / `rot` (`n=244`) | `Pose` acc (`mean/med ms`, `Δt/ΔR`, `loss`) & `CRED` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`oxf_fix_b0`** | `550,435` / `5,079` (`0 / 465.8 s`, `clean/0`) | `20.3637 / 20.3942 /` **`20.3887`** (`0.0022%`) | `16.8747 / 17.5216 /` **`17.4053`** (`0.6173/0.5333`) | `+2.5080 / +5.4622` | `7.40/5.80` & `4,592 / 5,752` | `0.0366 / 0.0350 / 0.0349 / 0.0729` | `2.3762 / 6.688` | `off` |
| **`oxf_fix_bdg_pose`** | `550,435` / `4,714` (`0 / 465.6 s`, `clean/0`) | **`20.4729`** `/ 19.5816 / 19.7430` (`0.0049%`) | `16.1942 / 16.6376 / 16.5579` (`0.5277/0.5676`) | **`-0.2026 / +2.0646`** | `6.80/5.80` & `4,380 / 5,124` | `0.0366→0.0381` / **`0.0350→0.0343`** / **`0.0349→0.0327`** / `0.0729→0.0821` | **`2.3700`** `/ 6.689` | **`247/248 (99.6%)`** (`268.7/261.6 ms`, `28.1 mm/0.511°`, `-17.2%`), `CRED P95=14.63 ms`, `q_timed=0.8801`, `dt_med=50.0 ms` |

- **Preserved Failed/Superseded Attempts (`7/7` verified present on disk)**: `d02_fix_b0_attempt1_missing_handshake_run_id`, `d02_fix_b0_attempt2_cameras_lock_deadlock`, `d02_fix_b0_attempt3_opacity_reset_regressed`, `d02_fix_b0_attempt4_dens150_n342k`, `oxf_fix_b0_attempt1_syspath`, `oxf_fix_b0_attempt2_latest_queue_none`, `oxf_fix_b0_attempt3_missing_a5_latest` — all accurately documented in [slam_pose_fix_report.md](./slam_pose_fix_report.md) §4.

---

## 4. Non-Blocking Errata & `DEC-058` Follow-Up Notes (`PR1-E1..PR1-E5`)

1. **`PR1-E1` (`oxf_fix_bdg_pose` `cred_d2_log.csv` `n=243` vs `n=247` Denominator)**: [slam_pose_fix_report.md](./slam_pose_fix_report.md) §3.1 cites `q_mean = 0.8820, dyn_ratio = 4.19%` over `n=247` (`frames_processed - 1` bootstrap, which includes `4` empty-depth fallback rows with `total_ms==0, q_mean=1.0`), whereas strictly timed `total_ms > 0` (`n=243`) yields `q_mean = 0.8801, dyn_ratio = 4.26%` (all `n=248`: `q_mean = 0.8825`). Difference is `< 0.002` — harmless once denominator is explicit.
2. **`PR1-E2` (Minor Reference-Column Typo in Report §2.1 L55)**: For Stage 2 reference `d02_bdg3`, [slam_pose_fix_report.md](./slam_pose_fix_report.md) §2.1 L55 lists `fixed40 PSNR med / pooled = 15.69 / 15.48` (actual raw `stage2_m3dgr/d02_bdg3` was `15.6006 / 15.4315`; primary mean `15.7155` and all `4` `SLAM-POSE-R1` arms are 100% exact).
3. **`PR1-E3` (Prereg Deviation, `tls_360s: not_run`, and `eval_oxf_pose_r1.py` FPS Column Bug)**: Both the coordinator-approved `D02` schedule reversion (`#136`/`#138`, restoring `densification_interval=280`, `opacity_reset_interval=4800`, `lambda_dist=0.0` after preserved pilot attempts 3 & 4) and `oxf_fix_*` `tls_360s = null (not_run)` are transparently disclosed. Before the next Oxford sweep, fix `eval_oxf_pose_r1.py`'s `_parse_fps` to read `"fps"` (not `"iter_per_sec"`, which yielded `throughput.status = "empty"` in `oxf_pose_r1_summary.json`) and re-enable `--run-tls`.
4. **`PR1-E4` (`PoseRefiner` Compute Cost on `550k` Outdoor Surfels & Single-Shot Indoor Rejection)**: At `N = 550,435` surfels, `10` steps of `PoseRefiner` averaged `268.7 ms/call` (`~66.6 s` over `248` KFs, trimming `oxf_fix_bdg_pose` from `5,079 -> 4,714` iters and trading `+1.5 mm` `ATE RMSE` for `-2.2%/-6.1%` mean/median `ATE` and `-6.2 mm` `RPE trans`). On indoor dynamic `D02`, single-shot birth refinement safely rejected `84/84` (`pose_b0`) and `77/78` (`bdg_pose`). Follow-up: test `pose_refine_steps = 4–5` outdoors and `--pose_refine_mode window` continuous BA indoors.
5. **`PR1-E5` (Oxford `oxf_fix_b0` VRAM Headroom)**: `oxf_fix_b0` stayed within the `4,608 MiB` (`4.5 GiB`) reserved cap by `16 MiB` (`4,592 MiB`, `nvsmi_peak = 5,752 <= 6,144 MiB`), whereas `oxf_fix_bdg_pose` reduced peaks to `4,380 MiB` (`-212 MiB`) / `5,124 MiB` (`-628 MiB`).

---

## 5. Epistemic Boundary Audit & Closure Recommendation

- **Scene Governance (`PASS`)**: Formal invalidation of `M3DGR Occlusion01` (pure-cyan lens occlusion) and exclusion of `Varying-illu01` are cleanly documented and enforced.
- **Open Goals Preserved Truthfully (`PASS`)**: Single-seed (`seed = 1`) `SLAM-POSE-R1` truthfully keeps **`G4`**, **`G8`**, **`G14`**, **`G15`** (Track B unseen categories), **`G16`**, and **`G17`** ($2^3 \times 3$ seeds) **`open`**, and frames **`G10`** accurately (end-to-end localization bridge & `PoseRefiner` audited operational; consistent ATE RMSE reduction via continuous BA remains follow-up).
- **Closure Decision**: **Zero blocking report errors — ready for immediate `DEC-058` global ledger closure** (recording `PR1-E1..PR1-E5` and archiving the dossier under `closed/SLAM-POSE-R1/meta.md`).
