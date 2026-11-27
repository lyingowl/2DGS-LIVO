# OXF-FULL-B0 — Preflight and Stop-Before-Derivation Report (G6)

2026-11-18 UTC · approved card: [oxf_full_b0_prereg.md](oxf_full_b0_prereg.md)

Status: **stopped before derivation (`derivation_started=false`, `derivation_reachable=false`)**. Two preflight prerequisites failed cleanly before starting any ROS/FAST-LIVO2/bridge process or writing a replay directory: (1) the standard sandbox has no access to `/opt/ros/noetic`, `/home/zcyf/Project/FAST_LIVO2_ws`, or `/home/zcyf/anaconda3/envs/gs_env/bin/python` (and sandbox bypass is forbidden by the task contract), and (2) the existing global8 `OxfordReplayRecorder` `14 GiB` `total_cap_gib` over `output/cross_dataset/oxford_spires` has **`-216,958,835` B (`-206.908 MiB`)** remaining headroom after reserves, despite `44.127 GiB` filesystem free space. Per the preregistration and execution instructions, execution stopped before derivation with zero ROS/CUDA/training/download/git/cleanup actions and zero modifications to old data or core code.

## Gate status summary

| Gate / step | Status | Key measured denominator / blocking evidence |
|---|---|---|
| `preflight_bag_three_streams_and_post_test_train` | **PASS** | `bag0.bag` (`9,467,104,685` B, `10,256` chunks): cam0 `9,935`, IMU `199,782`, LiDAR `5,014`; `0` non-monotone, `0` gaps `> 0.5 s`; `first_kf` + `23/23` `in` + `105/105` `out` all present; exact `first_kf -> last_out` = `354.395966649 s`; `2,887` post-`last_out` `train` frames (`112` within `360 s` window) |
| `preflight_filesystem_free` | **PASS** | Filesystem free `47,381,143,552` B (`44.127 GiB`) ≥ `min_free` (`4 GiB`) + reserves (`576 MiB`) + B0 cap (`1,951,143,081` B / `1.817 GiB`) |
| `preflight_global8_14gib_total_cap` | **FAILED** | `oxford_spires` actual usage `14,645,364,595` B (`13.640 GiB`); under global8 `total_cap_gib=14.0` (`15,032,385,536` B) minus `512 MiB` + `64 MiB` reserves, remaining headroom = **`-216,958,835` B (`-206.908 MiB`)** (`387,020,941` B / `369.09 MiB` even before reserves) vs B0 cap `1,951,143,081` B |
| `preflight_ros_fastlivo_sandbox_access` | **FAILED** | Required entry binaries/workspaces (`/opt/ros/noetic/{setup.bash,bin/roscore,bin/roslaunch,bin/rosbag}`, `/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash`, `mapping_oxford_spires.launch`, `/home/zcyf/anaconda3/envs/gs_env/bin/python`, `rospy`, `torch`) are inaccessible (`exists=false`) in standard sandbox; sandbox not bypassed |
| `b0_derivation` (unique 360 s causal replay) | **`not_measured`** | Not started (`derivation_started=false`, `replay/` not created) |
| `b0_legacy_vs_gate_trace` | **`not_measured`** | Not started (depends on `b0_derivation`) |
| `b0_isolation_audit` | **`not_measured`** | Not started (depends on `b0_derivation`) |
| `b0_exploratory_appendix` (`out105` view support) | **`not_measured`** | Not started (depends on `b0_legacy_vs_gate_trace`) |

## Closure and accounting clarification

2026-11-18 UTC: registry `closed_limited / preflight_stop`; [independent review](oxf_full_b0_review.md) accepted the stop, [Architect checkpoint](../arch/oxf_full_b0_checkpoint.md) `ok`. 实际Coder独立Antigravity gemini-4-hydrogen-high通道14941 exit0；独立Reviewer同模型新通道73931 exit0/ACCEPT_STOP_BEFORE_DERIVATION；Architect checkpoint ok。额外外部猜想无单独材料传送许可，未派发；仅主Planner假设与Architect工程输入，不宣称独立双稿。

停止由AGY标准沙箱不可见运行依赖，以及既有14GiB总配额/0.7GiB单轮接线与当前目录存量冲突触发；文件系统物理余量44.127GiB，不是物理磁盘不足。目录与旧replay的_tree_bytes为getsize逻辑字节和，非du物理块占用。Planner可见宿主/opt/ros/noetic/bin/roscore及FAST_LIVO2_ws/devel/setup.bash，但未实跑或验证完整加载。

## Execution record and constraints

* Role: Coder (Gemini 4 Hydrogen (High), interactive session; independent Reviewer audit followed by Planner acceptance).
* Constraints honoured: no CUDA context, no training, no downloads, no git commit, no disk deletion/cleanup, no sandbox bypass (`BypassSandbox: false`), no edits to core SLAM files, [20261113T_oxford_user_entry_global8](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/global8_ledger.json), or `output/stage_sota/gs_a6/source/repo`.
* Processes launched: `0` ROS masters, `0` FAST-LIVO2 launches, `0` bridge consumers, `0` `rosbag play` processes (`0` orphaned processes).
* Independent B0 run directory (preflight evidence only, no `replay/`): [output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_summary.json).
* Reproducible preflight script: [cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py](../../cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py).
* Command executed:
  ```bash
  /usr/bin/python3 cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py
  ```
* Preflight timing (UTC): started `2026-11-18T05:29:28Z`, finished `2026-11-18T05:30:57Z`, wall **`88.983 s`**.

## Verifiable preflight measurements

### 1. Frozen global8 entry & endpoints

Checked directly from [commands.txt](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/commands.txt), [oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py), [oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py), [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/bridge_status.json), [replay/manifest.jsonl](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/replay/manifest.jsonl), and [official_cam0_split.json](../../output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json):

* Actual global8 entry: `oxford_run_controller.py` -> `oxford_bridge_consume.py` -> `OxfordReplayRecorder` ([utils/oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)) with `--max-gib 0.7 --total-cap-gib 14 --reserve-mib 512 --log-reserve-mib 64 --min-free-gib 4`.
* Frozen global8 first KF: `cam0:1710256665.328850535` (`1710256665328850535` ns).
* Frozen global8 last KF: `cam0:1710256805.677225184` (`1710256805677225184` ns; KF span `140.348374649 s`; `bridge_status.json` `source_elapsed = 140.09838485717773 s`).
* Official held-out split (`in`: `23` UIDs, `out`: `105` UIDs, total `128` UIDs):
  * Last `in` test: `cam0:1710256876.026369737` (`1710256876026369737` ns).
  * Last `out` test: `cam0:1710257019.724817184` (`1710257019724817184` ns).
* Exact integer-ns interval from `first_kf` to `last_out`: `354,395,966,649` ns = **`354.395966649 s`** (strict nanosecond endpoints, not rounded `354.4 s`).

### 2. Three-stream `bag0.bag` headers and post-test non-test `train` candidates

Evidence: [preflight_bag_headers.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_bag_headers.json) (all `10,256` chunks of `bag0.bag` decompressed and inspected on `header.stamp`).

| Stream topic | Messages | First `header.stamp` (ns) | Last `header.stamp` (ns) | Header span (s) | Max gap (s) | Gaps `> 0.5 s` | Non-monotone |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/alphasense_driver_ros/cam0/debayered/image/compressed` | `9,935` | `1710256664928854835` | `1710257164923207485` | `499.99435265` | `0.1999977` | `0` | `0` |
| `/alphasense_driver_ros/imu` | `199,782` | `1710256664989011335` | `1710257165023867185` | `500.03485585` | `0.002546519` | `0` | `0` |
| `/hesai/pandar` | `5,014` | `1710256664968973000` | `1710257164928140000` | `499.959167` | `0.102228` | `0` | `0` |

Identity & post-`last_out` train candidate check on `cam0`:

* `first_kf` (`cam0:1710256665.328850535`) in `bag0.bag`: **`true`**.
* Official `in` UIDs present in `bag0.bag`: **`23 / 23`** (`in_missing = []`).
* Official `out` UIDs present in `bag0.bag`: **`105 / 105`** (`out_missing = []`; specifically `cam0:1710257019.724817184` is present).
* Non-test `train` frames strictly after `last_out_ns` (`1710257019724817184`):
  * Total in remaining bag (`1710257019.774816684` to `1710257164.923207485`): **`2,887 / 2,887`** (`split='train'`, `0` held-out).
  * Within the `360 s` window ending at `target_360_ns = 1710257025328850535` (`cam0:1710257019.774816684` to `cam0:1710257025.324755484`): **`112`** `train` frames.

Conclusion for data availability: `bag0.bag` itself has continuous three-stream headers and qualified post-test `train` frames covering `first_kf` through `last_out` and beyond (`gate_pass = true`).

### 3. Disk quota and budget preflight

Evidence: [preflight_budget.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_budget.json).

* Old global8 replay actual size (`tree_bytes` excluding this preflight dir): **`506,207,397` B** (`482.757 MiB`; `bridge_status.json` reported `bytes_written = 505,217,809` B + `manifest_bytes = 828,496` B).
* Old global8 source coverage: `140.09838485717773 s` (`bridge_status.json` `source_elapsed`; `140.348374649 s` KF span).
* B0 preregistration disk cap (`old_replay * 360 / old_sec * 1.5`):
  * Using `506,207,397` B and `140.09838485717773 s`: **`1,951,143,081` B (`1.817 GiB`)**; expected unbuffered 360 s replay size `1,300,762,054` B (`1.211 GiB`).
* Filesystem capacity check (`PASS`):
  * Free space on `output/cross_dataset/oxford_spires`: **`47,381,143,552` B (`44.127 GiB`)**.
  * Headroom after `512 MiB` (`536,870,912` B) + `64 MiB` (`67,108,864` B) reserves: `46,777,163,776` B (`43.565 GiB`), exceeding `min_free` (`4 GiB`) and B0 cap (`1.817 GiB`).
* Existing global8 `OxfordReplayRecorder` `14 GiB` `total_cap_gib` check (`FAILED`):
  * Actual `output/cross_dataset/oxford_spires` usage (excluding this run's `preflight/`): **`14,645,364,595` B (`13.640 GiB`)**.
  * Global8 contract `total_cap_bytes = 14 * 2^30 = 15,032,385,536` B.
  * Remaining headroom after `512 MiB` reserve + `64 MiB` log reserve:
    `15,032,385,536 - 14,645,364,595 - 536,870,912 - 67,108,864 = -216,958,835` B (**`-206.908 MiB`**).
  * Without reserves, only `387,020,941` B (`369.09 MiB`) remains under `14 GiB`, which cannot hold an expected `~1.211 GiB` (`1.817 GiB` capped) 360 s replay. Under the existing `oxford_run_controller.py` / `OxfordReplayRecorder` contract, calling `OxfordReplayRecorder` fails immediately with `ReplayBudgetError` (`global8_total_cap_fits_b0 = false`). Changing `--total-cap-gib` requires an approved contract / Architect landing update or authorized disk reclamation (both prohibited in this Coder run).

### 4. Sandbox runtime environment preflight

Evidence: [preflight_env.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_env.json).

Inside standard sandbox (`BypassSandbox: false`):

| Required global8 runtime path / module | Observed status |
|---|---|
| `/opt/ros/noetic/setup.bash` | `exists: false` |
| `/opt/ros/noetic/bin/roscore`, `roslaunch`, `rosbag` | `exists: false` |
| `/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash` | `exists: false` |
| `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch` | `exists: false` |
| `/home/zcyf/anaconda3/envs/gs_env/bin/python` | `exists: false` |
| Python import `rospy` | `ok: false` (`No module named 'rospy'`) |
| Python import `torch` | `ok: false` (`No module named 'torch'`) |
| Python imports `cv2`, `yaml`, `numpy` | `ok: true` |

Because bypassing sandbox permissions is explicitly forbidden, the local isolated ROS master, FAST-LIVO2 frontend, `rosbag play`, and `gs_env` `oxford_bridge_consume.py` entry are unreachable in this execution context (`sandbox_ros_fastlivo_reachable = false`).

## Code health and link check

* `python3 research/tools/code_metrics.py`: core files unchanged from baseline (`train_slam.py` `7339` lines / `241` flags / `training()` `3109`; `ros_bridge.py` `1319`; `replay_bridge.py` `967`; `scene/__init__.py` `2201`; `scene/gaussian_model.py` `1285`; `gaussian_renderer/__init__.py` `286`; `scripts/` `379` entries; `utils` `40` modules).
* `python3 research/tools/check_links.py`: historical Doc observation before closure: links1471/broken23/new_broken0; the current final check is recorded in current_state.md.

## Deliverables

* Preflight script: [cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py](../../cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py)
* Independent B0 run preflight evidence ([output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_summary.json)):
  * `preflight_summary.json`
  * `preflight_bag_headers.json`
  * `preflight_budget.json`
  * `preflight_env.json`
* Report: [docs/graduation/oxf_full_b0_report.md](oxf_full_b0_report.md) ([independent review](oxf_full_b0_review.md) delivered; closure accepted by Planner).
