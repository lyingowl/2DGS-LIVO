# Oxford user-entry global-8 run and causal replay handoff

Status: **global 8 O-1 CPU derivative completed once; O-2 causal-replay CPU conformance and scientific-evaluation CPU preparation completed; 2026-11-16 OXF-ENTRY CPU interface repair closed five Architect findings plus two guard refinements (group reaping, work-deadline semantics); 2026-11-17 O-2 was executed under the user-approved single compensation exception and produced real NVS/FPS/TLS numbers (see §10).**
This is not an independent PASS. The measured values are reported under one independent scientific review; the initial review requested CPU/ledger/report changes only, and §10.7 records the single combined CPU repair.

> **Correction notice (2026-11-17, post-initial-review).** §10.1/§10.3 now state
> the guard `169.93316556 s` separately from the coarse wrapper `171 s`, the R4
> completed count as 4435 (not the checkpoint iteration 4450), and the old phase
> as observed 75.849205 s with an unknown exact exit, charged conservatively at
> 170 s. The earlier 76 s "upper bound" and 260.237 s cumulative line are
> withdrawn. §10.4 adds the two explicit time-cut definitions; §10.6 removes the
> exclusive "not a bug artefact/pure algorithm ceiling" reading and adds the
> native-gauge units note. All 128 NVS values, the frame set, metrics and ROI are
> unchanged.

> **Correction notice (2026-11-17).** Section §6 items 1 and 7 describe the
> pre-run state and are superseded by §10: the unique O-2 training and its
> single evaluation have now actually run, and §10 carries the measured values.
> Everything else in §1–§5 (global 8, CPU preparation) is unchanged.

> **Correction notice (2026-11-16).** Five "interface ready" statements in the
> earlier version of this report were wrong and are withdrawn: the guard's
> READY-anchored hard limit, the CHW RGB extraction, the Sim3 camera rotation,
> the official-K render domain, and the eval log-directory assumption. See
> §0 for the repaired behaviour, the actual CPU commands and their logs. The
> global-8 run, the replay inventory and every unmeasured item are unchanged.

Times are real UTC. The original CPU-preparation clock was not reset. This is the scientific CPU repair/preparation stage after the missed 06:51:55–07:36:55 UTC window.

## 0. 2026-11-16 OXF-ENTRY CPU interface repair (Architect conformance items 1–5)

All seven changes (the five original items plus the two guard refinements found
by the Architect's targeted rechecks) are in the eval/guard/governance thin
layer; the frozen A6
source, `training()`, the root providers and the global-8 record were not
modified. Every command below ran with
`/home/zcyf/anaconda3/envs/gs_env/bin/python` on CPU only: no CUDA context, no
GaussianModel, no ROS master, no bag playback, no frontend, no checkpoint.

| # | withdrawn claim | actual defect | repaired file | CPU evidence |
|---|---|---|---|---|
| 1 | "hard limit anchored to READY+170; startup 210 is separate" | launch→exit could be READY+170 plus startup and a 5 s post-deadline grace; no absolute launch cap | `integration/tools/oxford_guard.py`, `governance/train_causal.sh` | `tests/guard_test.py` → `oxf_entry_cpu_guard_test.log` |
| 2 | "PSNR/SSIM/LPIPS use the render" | `rets['render'][0]` took the first row of a CHW `(3,H,W)` image, dropping two channels; `metric_record` then rejected the shape | `cross_dataset/oxford_spires/oxford_eval_run.py` | `tests/eval_contract_cpu_test.py` → `oxf_entry_cpu_eval_contract_test.log` |
| 3 | "official Sim3 placed the camera" | `S[:3,:3]=sR` multiplied into the camera rotation, so the camera matrix was not rigid (fitted s≈10.496) | `oxford_eval_run.py` (`_pose_w2c`) | same contract test: SO(3), det=1, centre, direction, real `Camera` projection |
| 4 | "render at each frame's official processed K" | rendering at 1000×534 official K is not the training virtual320 contract | `oxford_eval_run.py` (`_virtual_entry`, `_resample_official_to_virtual`) | same contract test + updated `tests/eval_cpu_test.py` |
| 5 | "eval entry is runnable" | guard `open()`s `$OUT/eval_console.log` before any directory exists | `governance/eval_oxford.sh`, `oxford_guard.py` | `tests/eval_shell_test.py` → `oxf_entry_cpu_eval_shell_test.log` |
| 6 | "the private group is reaped at stop" | `_terminate` sent SIGKILL only while the leader was alive, so a leader that exited on SIGTERM could leave same-group children that ignored TERM; the normal `child_exit` branch never checked the group; `proc.wait(timeout=1.0)` could run past the hard deadline | `integration/tools/oxford_guard.py` (`_terminate`, `_cleanup_after_leader_exit`, `_settle_group`) | `tests/guard_test.py` → `oxf_entry_cpu_guard_test.log` (leader-exits/child-ignores, normal-exit orphan, late orphan, clean exit) |
| 7 | "the guard terminates at min(launch+hard, READY+work)" | `_binding_deadline` treated READY+160 as a TERM trigger; TERM+5 s KILL could cut provider stop / terminal sealing / `torch.save` right after the internal stopgate stopped optimisation | `integration/tools/oxford_guard.py` (`_binding_deadline`, work telemetry fields, `--work-sec` help), `governance/train_causal.sh` header | `tests/guard_test.py` → `oxf_entry_cpu_guard_test.log` (stopgate finalize beyond work deadline, no SIGTERM, artefact on disk, hard not widened) |

Exact behaviour after repair:

- **Guard (item 1).** `--hard-sec` is the absolute limit from the monotonic
  child launch (training 170 s, eval 180 s) and covers interpreter/CUDA start,
  READY waiting and group shutdown. `--work-sec` (training 160 s) is the real
  READY-relative **internal** optimization stopgate/watermark: R3/R4 stop
  optimization at READY+work and then finalise naturally (provider stop,
  terminal sealing, checkpoint save). The guard reports this work deadline as
  telemetry (`work_deadline_role=internal_stopgate_telemetry_only`) and does
  **not** send TERM/KILL at it; the only external stop triggers are the no-READY
  startup guard and the absolute launch hard limit. The work timer is never
  treated as process lifetime and is never extended to READY+hard.
  `--startup-sec` only narrows the launch cap before READY and is never added to
  it. `--grace-sec` is clipped by the launch hard deadline; when the hard limit
  binds the guard signals 0.2 s early so SIGTERM/SIGKILL and group reaping
  finish inside it. Termination and reaping are driven by the
  **private process-group liveness**, not by the leader: SIGTERM/SIGKILL and the
  bounded wait apply to the group even when the leader already exited, and a
  normal leader exit also cleans surviving same-group descendants before the
  guard reports done. Every wait is clipped by the hard deadline's remaining
  time (`proc.wait(timeout=1.0)` was removed). A stale READY marker written
  before launch is ignored. The status JSON records launch, real READY, both
  deadlines, the termination trigger, termination, leader exit, group exit, the
  group reap deadline, reap/cleanup state and an optional runtime
  `consumed_progress_max` watermark (`$RUN/model/tmr_r3/terminal/manifest.json`);
  a missing watermark is recorded as missing, never invented, and
  `group_reaped` is only true when the group is observed gone.
- **Guard test (item 1).** `guard_test.py` was rewritten because the previous
  test pinned the withdrawn READY+hard semantics. It now checks: READY at 0.5 s
  with hard 1.2 s terminates at launch+1.2 (not 2.0); the work deadline is
  telemetry only — the child stops optimisation at its own READY+0.6 s, spends
  0.5 s finalising and writing a checkpoint surrogate (well beyond the old 5 s
  grace proportion, still inside hard 2.5 s), exits 0 with the artefact on disk,
  no SIGTERM received, `termination_reason=null`, group clean, and
  `post_hard_overrun=0`; work telemetry later than the hard limit cannot extend
  it; eval without READY stops at launch+1.0; a never-arriving READY
  hits the no-READY startup guard; a pre-launch marker is counted stale and not
  used; a child that spawns a grandchild is killed and the whole private group
  is reaped (`group_reaped=true`, grandchild gone), with no post-hard grace.
  Four real process fixtures cover the group-reaping defect: (H) the leader
  exits on SIGTERM while a same-group descendant ignores TERM — the guard still
  SIGKILLs the group, records leader exit, group exit <= hard and
  `group_reaped=true`; (I) the leader exits 0 leaving a background same-group
  descendant — exit code 0 is preserved, `group_cleanup` is
  `leader_exited_with_live_group`, and the descendant is gone; (J) the same
  normal exit just before the hard deadline — the clipped grace still kills the
  descendant before hard with no post-hard overrun; (K) a clean normal exit with
  no survivors records `child_exit`, `group_cleanup=null`, `group_reaped=true`.
  All 54 checks pass (`FAILURES: none`).
- **RGB (item 2).** `_render_rgb` returns the full clamped CHW render tensor and
  raises if the shape is not `(3,H,W)`. The test drives a CPU stand-in that
  returns the real renderer dict (`render`, `rend_alpha`, `surf_depth`,
  `surf_normal`, …) from a real `Camera`, then feeds the same tensor to
  `metric_record` (identity 120 dB, n=230,400), strict SSIM (identity 1.0) and
  the LPIPS input contract. `rets['render'][0]` is proved to raise in both the
  extractor and `metric_record`.
- **Pose (item 3).** `_pose_w2c` computes `R_online=R_gauge R_camera`,
  `t_online=s R_gauge t_camera+t_gauge`, inverts to `w2c`, and refuses a
  non-orthonormal/non-unit-det rotation. The test uses s=10.4961 with non-trivial
  rotation/translation and checks SO(3), det=1, the real `Camera.camera_center`,
  the viewing direction, and that its projection matrix maps a known point to
  exactly `(183.5, 103.5)` on virtual320. The COLMAP gauge is still only a
  cross-check and is never applied to official NVS poses.
- **Virtual320 (item 4).** Rendering uses `320×240`, `fx=fy=160`,
  `cx=159.5`, `cy=119.5` (integer OpenCV pixel centres, equal to
  `projection.VIRT_K`). Each official processed `1000×534` image is resampled
  bilinearly through its own per-frame PINHOLE K onto the same virtual rays and
  valid domain; the actual manifest valid fraction is 1.0 and an out-of-domain
  pixel raises rather than silently falling back. The test covers the
  asymmetric principal point (cx≈496.0, cy≈275.9), full-domain validity,
  bilinear values, 320×240 CHW GT, and the K/size the renderer stand-in
  actually receives. No archived `+0.5` map, sensor K, test colour fit or
  official K is used for rendering.
- **Shell (item 5).** `eval_oxford.sh` creates `$OUT` before the guard opens
  its log (the guard also creates the log parent defensively). With explicit
  temporary `OXF_*` paths the test runs the real shell → real guard → CPU stub
  child from a non-existent nested output directory: exit 0, `eval_console.log`
  contains the child banner, `guard_status.json` is `child_exit/0` with
  `hard_sec=180`, the child receives `--out/--manifest/--warmup 5`, and a
  missing admitted list still exits 2 without creating anything. Default paths
  are unchanged when no `OXF_*` override is set.

Affected-test log files (all `FAILURES: none`) under
`output/cross_dataset/oxford_spires/integration/verification/`:
`oxf_entry_cpu_guard_test.log`, `oxf_entry_cpu_eval_contract_test.log`,
`oxf_entry_cpu_eval_shell_test.log`, `oxf_entry_cpu_eval_cpu_test.log`,
`oxf_entry_cpu_r3_contract_test.log`. `code_metrics.py` after the repair is
identical to the Architect baseline (`train_slam.py` 7,339 lines / 3,109-line
`training()` / 241 flags; `scene/__init__.py` 2,201), with no new root CLI flag
and no `training()` growth.

## 1. Global 8 O-1 actual run (unchanged)

- run dir: `output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8`
- private controller: one master, user launch, bridge consumer, bag playback
- bag: `output/cross_dataset/oxford_spires/assets/downloads/bag0.bag`
- `use_sim_time=false`, no `--clock`, no RViz
- wall: `08:25:07Z` → `08:27:58Z` (controller ledger)
- source elapsed: `140.09838485717773 s`
- result: `complete`, no fatal
- no ROS/frontend/bag/consumer process remained after cleanup

Actual counters:

| item | value |
|---|---:|
| image callbacks / image queue consumption | 2595 / 2595 |
| cloud callbacks / cloud queue consumption | 4058 / 1461 accepted |
| test images | 14 |
| unknown/non-coloured clouds (safe reject, no grey fallback) | 2596 |
| held-out colour clouds | 1 |
| metadata conflicts | 0 |
| pending expired / duplicate | 0 / 0 |
| replay keyframes / clouds | 2581 / 1461 |
| replay bytes / budget | 505,217,809 / 684,025,404 |
| replay write errors / incomplete | 0 / false |
| probe first 15 source seconds | `probe_ok=true`, 278 images, 165 clouds, audit invalid=0 |
| accepted identity audit | 275 keyframe + 164 cloud records at probe, all `train`; zero invalid |

`cloud_rejected_points=8,290,347` is the whole-cloud safe rejection of
no-colour/empty/heldout inputs; these never entered recording/learning. The
1461 accepted clouds had a real VIO colour UID. No grey fallback is used.

The original cloud NPZ `ts/header_ts` fields are publication epoch
(`~1794...`) while `oxford_reference_ns` is the actual state/source epoch
(`~1710...`). The original files were **not** rewritten. `replay_bridge.py`
normalizes cloud time from `oxford_reference_ns` when present; the emitter uses
source time for identity/watermark and keeps publication separate.

Completed inventory check (`eval/o2/replay_inventory_check.json`):

- 2582 keyframes + 1461 clouds = **4043** paths; 0 missing, 0 duplicate;
- 4043 events, all images `240x320x3`, all 1461 clouds have a positive source
  reference, 0 official-test records in the replay;
- source span `140.34837460517883 s`; recorded processing-wall span
  `162.70208024978638 s`;
- the manifest write order has **22 non-monotonic recv pairs**; sorting by
  `recv_ts` (ties keep manifest order) gives 0 backward pairs;
- `bridge_status.json` **2581** is the concurrent last-frame snapshot; the
  completed inventory is **2582**. The two numbers are reported at their own
  time points and are not mixed;
- strict cloud receive-entry monotonic: **unknown** (not stored). Only recorded
  processing-wall order is claimed.

## 2. O-2 conformance item 1: R3/R4/identity/governance and real READY

The future training command previously could not start: `--tmr_stop_gate`
requires both R3 and R4, but `--tmr_r3_manifest` was absent, and the release
plan lacked `first_remaining_progress_sec`.

Closed on CPU with real Oxford inputs, not D01 semantics:

- `governance/r3_manifest.json`: schema `tmr-r3b-manifest-v2`, target 140 s,
  `wall_budget_sec=160`, `deadline_offset_sec=160`, terminal snapshot on, empty
  frozen-40/cal21/hist60 sets, no detection cache, official cam0 split path, and
  a record-level `bag_record` mapping whose `bag_progress_sec` is the recorded
  **source-header/reference progress** (release wall is separate). No fixed-40
  or D01 identity is used.
- `governance/release_plan.json`: corrected `recorded_wall_span_sec` to
  `162.70208024978638`; the former 140.098 s is kept only as
  `global8_source_elapsed_sec`. `first_remaining_progress_sec` is `null` because
  a prepared value would be invalid.
- `governance/ready.json`: relabelled as a global-8 status snapshot, explicitly
  **not** a runtime READY and not bound to any deadline.
- `governance/stop_gate.json`: prepared definition only.
- `utils/causal_replay.py` (root and the experiment copy are identical) now has
  a real two-phase release:
  1. release the minimal bootstrap prefix until the first train keyframe and
     first train cloud are handed to the real bounded queues;
  2. wait until the real providers consume that prefix; freeze release;
  3. `mark_ready()` records the real READY wall/monotonic instant, derives
     `first_remaining_progress_sec` from the actually released prefix, writes an
     atomic `ready_runtime.json`, and only then resumes the remaining events at
     their original recorded wall intervals (1x, no compression).
- `train_slam.py` calls `mark_ready()` only after
  `PointCloudProvider.wait_for_init()` and `CameraProvider.wait_for_first_frame()`
  have both succeeded, then merges the runtime `first_remaining_progress_sec`
  into `_release_plan` before the R3/R4 PF1 binding. The R4 `ready()` call now
  takes that same real READY monotonic instant (`at_ns=_causal_ready_ns`), so
  the shared 160 s deadline and the 170 s guard are anchored to provider
  consumption, not to a later post-READY setup point. A bootstrap timeout or
  an empty prefix fails closed.
- `governance/train_causal.sh` now passes `--tmr_r3_manifest`,
  `--causal_ready_path`, `--pose_chain imu_fastlivo`, R3/R4/stop-gate/submit
  ledger/terminal checkpoint, and runs under
  `integration/tools/oxford_guard.py --hard-sec 170 --work-sec 160`.
  **Corrected 2026-11-16 (§0 item 1):** the earlier statement that the hard
  limit is anchored only to the runtime READY marker is withdrawn. 170 s is an
  absolute launch limit covering startup, READY wait and shutdown; the 160 s
  optimisation deadline is measured from the runtime READY marker; the guard
  stops at the earlier of the two. `timeout 180` is not used.

R3 contract CPU evidence (`integration/tests/r3_contract_test.py`):

- the real `BoundaryLedger` under the Oxford R3 manifest **admits** the emitted
  keyframe and cloud provenance (progress 0.0 at the prefix), not rejects it;
- a `bag_progress_sec=140.5` event is classified `future` and is not admitted;
- missing progress is `unknown`;
- `expected_r3_wall_budget_sec` is 160 s; target schedule `[140]` is valid;
- the command contains R3/READY/guard 170 and no launched `timeout 180`;
- the READY call occurs before the PF1 `first_remaining_progress_sec` read.

## 3. O-2 conformance item 2: bounded thin replay and live queue contract

`CausalReplayBridge` no longer loads all image/cloud arrays at startup:

- `_load()` reads only ordering/identity scalars and paths from each NPZ; no
  image, xyz, rgb or normal array is materialized;
- payload arrays are read only in `_build_data()` at event release time;
- the source files stay read-only; nothing is copied or recompressed;
- once READY is recorded, the remaining schedule is the recorded wall gap
  anchored at READY, at 1x; the bootstrap prefix is not replayed;
- keyframe queue overflow follows the live `SLAMDataBridge` contract: the new
  keyframe is dropped and counted (`keyframe_dropped_full`), never blocked or
  retried, so the recorded release time is not silently delayed;
- clouds keep the real `LatestCloudQueue` (Latest-K4): a new cloud is always
  accepted and the oldest pending cloud is explicitly superseded;
- test/unknown keyframes and cloud colour UIDs are skipped and counted before
  release; no grey fallback and no test payload is emitted.

This is a bounded thin layer, not a second provider and not a copy of the record.

## 4. O-2 conformance item 3: CPU evidence actually executed

All commands below were run with `/home/zcyf/anaconda3/envs/gs_env/bin/python`
on CPU only; logs are under
`output/cross_dataset/oxford_spires/integration/verification/`.
No ROS master, bag playback, frontend, GaussianModel, CUDA context or video
replay was started.

| test / command | result | evidence |
|---|---|---|
| `tests/causal_replay_test.py` | `FAILURES: none` | `o2_cpu_causal_replay_test.log` |
| `tests/causal_ready_test.py` | `FAILURES: none` | `o2_cpu_causal_ready_test.log` |
| `tests/r3_contract_test.py` | `FAILURES: none` (2026-11-16 rerun) | `oxf_entry_cpu_r3_contract_test.log` |
| `tests/guard_test.py` | `FAILURES: none` (rewritten 2026-11-16) | `oxf_entry_cpu_guard_test.log` |
| `tests/geometry_cpu_test.py` | `FAILURES: none` | `o2_cpu_geometry_cpu_test.log` |
| `tests/eval_cpu_test.py` | `FAILURES: none` (updated 2026-11-16) | `oxf_entry_cpu_eval_cpu_test.log` |
| `tests/eval_contract_cpu_test.py` | `FAILURES: none` (new 2026-11-16) | `oxf_entry_cpu_eval_contract_test.log` |
| `tests/eval_shell_test.py` | `FAILURES: none` (new 2026-11-16) | `oxf_entry_cpu_eval_shell_test.log` |
| `oxford_eval_prepare.py manifest/preflight/contact/dryrun` | 128 images; gates pass | `o2_prepare.log` |

`causal_ready_test.py` used a hard-linked subset of the **actual** global-8
record and the real `CameraProvider` plus the real `LatestCloudQueue`; the cloud
consumer mirrors `PointCloudProvider`'s `take_latest` loop because the real
`PointCloudProvider` requires CUDA and is verified only in the unique training.
It observed:

- after the minimal bootstrap prefix only one train keyframe and one cloud were
  released; the remaining events were not preloaded;
- before `mark_ready()` no runtime marker existed; after it the marker was
  `state=runtime-ready`, the prefix count matched the release, and
  `first_remaining_progress_sec` came from the actually released prefix;
- the remaining events were released by recorded wall gaps, not compressed
  (measured tail 0.361 s for a 0.347 s recorded gap);
- keyframe conservation: enqueued + dropped = all keyframe events;
- with a one-slot keyframe queue and no consumer, 3 keyframes were dropped and
  counted while the emitter still closed without blocking;
- a keyframe relabelled with an official test UID produced
  `no causal replay events` and no emission.

`guard_test.py` was rewritten on 2026-11-16 because the earlier version pinned
the withdrawn READY+hard semantics. It now proves the absolute launch cap:
READY at 0.5 s with `--hard-sec 1.2` terminates at launch+1.2, not READY+1.2;
the work deadline is telemetry only (the child stops optimisation at its own
READY+0.6 s, then finalises for 0.5 s and writes a checkpoint surrogate before
a clean exit with no guard signal); work telemetry later than the launch cap
cannot extend the cap; eval without READY terminates at launch+1.0; a
never-arriving READY hits the no-READY startup guard; a pre-launch stale marker
is ignored; and the private group is reaped inside the hard limit with no
post-deadline grace. After the Architect
found that leader exit could hide live same-group descendants, the same test
gained four real fixtures: the leader exits on SIGTERM while a descendant
ignores TERM (group is SIGKILLed, `group_reaped=true`, group exit <= hard); a
normal leader exit 0 leaves a background descendant (code 0 kept,
`group_cleanup=leader_exited_with_live_group`, descendant gone); the same
normal exit shortly before hard (descendant killed before hard, no overrun); and
a clean normal exit (no cleanup, `group_reaped=true`). After the work-deadline
semantics were corrected, the work case now asserts the opposite of the old
claim: no guard TERM at READY+160-equivalent, checkpoint artefact present,
`termination_reason=null`, `work_deadline_role=internal_stopgate_telemetry_only`.
Only this guard test was
re-run for these defects; the other four CPU logs were reused unchanged
and `code_metrics.py` was not re-run because the guard change does not touch
`train_slam.py`/`scene/__init__.py`. See §0 items 1 and 6.

## 5. O-2 conformance item 4: independent scientific evaluation CPU entry

New CPU-practical entry points (no CUDA executed here):

- `cross_dataset/oxford_spires/oxford_eval_prepare.py`
- `cross_dataset/oxford_spires/oxford_eval_run.py`
- `cross_dataset/oxford_spires/oxford_eval_geometry.py`
- governance commands `prepare_eval_after_training.sh`, `eval_oxford.sh`,
  `geometry_oxford.sh`

### 5.1 Official 128-image manifest

`eval/o2/manifest_official_cam0_128.json`:

- official cam0 **23 in + 105 out = 128**, unique and disjoint;
- per-frame official processed PINHOLE K (`fl_x/fl_y/cx/cy`, 1000x534); after
  §0 item 4 this K is used **only to resample the official GT** onto the
  training virtual320 rays, never to construct the render camera;
- COLMAP/nerfstudio OpenGL camera-to-world converted once with `gl_to_cv`;
  the OpenCV `w2c` is stored for evaluation only;
- no test image is used to infer K, colour, pose or a coordinate transform;
- images are the official processed `images_train_eval/...` files, not raw
  fisheye and not training virtual320.

### 5.2 Calibration / pixel-centre / nine-ray preflight

`eval/o2/preflight.json`, using the camera actually used by the global-8 bridge
(`config/pinhole_oxford_320x240.yaml`):

| gate | result |
|---|---:|
| analytic vs actual bridge remap, 9 rays | **2.87e-05 px** ≤ 0.5 |
| fisheye round-trip reprojection, 9 rays | **1.53e-05 px** ≤ 0.5 |
| official processed PINHOLE round-trip | **0 px** ≤ 0.5 |
| official nine rays in bounds, all 128 frames | **true** |
| actual bridge valid fraction | **1.0** |
| official per-frame K variants | 1 |

Important provenance finding, now recorded rather than hidden:

- the actual bridge used `cv2.fisheye.initUndistortRectifyMap` with the
  699-series source K/D from `pinhole_oxford_320x240.yaml` and **integer
  destination indices** (OpenCV convention);
- `projection.virtual_pixels()` uses `arange + 0.5`, and the archived
  `projection/virtual_to_fisheye_maps.npz` was generated from `sensor.yaml`
  with that grid. It differs from the actual bridge map by up to
  **3.221 px**; the `+0.5` formula differs by up to **2.186 px**; using
  `sensor.yaml` (fx 698.169, fy 698.515, cx 712.765, cy 560.575) instead of the
  actual bridge config differs by up to **2.342 px**.
- The evaluation entry therefore uses the actual bridge convention (integer
  destination pixel index, principal point still 159.5/119.5), not the archived
  npz. This is a documented calibration-provenance limitation for raw-domain
  comparisons; the official processed NVS domain keeps its own per-frame K and
  is not mapped with the raw fisheye K. The training virtual320 target K is
  unchanged.

### 5.3 Contact sheet for visual inspection

`eval/o2/contactsheet_raw_recorded_official.png` (1440x422) shows:

1. original raw fisheye 1440x1080 at `1710256664.928855`;
2. the actual recorded virtual320 keyframe at `1710256665.328851`
   (`cam0:1710256665.328850535`);
3. official processed PINHOLE cam0 1000x534 at `1710256664.928854835`.

The recorded keyframe is 0.400 s after the raw/official stamp; no official
processed frame exists at the recorded stamp. The caption records this rather
than hiding it. The visual difference also shows the unknown processed colour
chain: the raw/recorded panels are green-cast while the official processed panel
is colour-balanced. No colour transfer or test fitting is applied.

### 5.4 Actual admitted list and frozen references: prepared, not fabricated

- `oxford_eval_prepare.py admitted` reads the real
  `frame_identity_probe.jsonl` `event=frame, split=train` rows after the unique
  training, deduplicates by image MD5, excludes official in/out, joins
  read-only to the native replay for full `w2c`, K and source time, and enforces
  **≤128**. It refuses an empty list or >128.
- `oxford_eval_prepare.py fit` uses only admitted train cameras:
  - online world → TLS **rigid, scale exactly 1**, using `T_wi` body positions
    from the config `T_cl/T_il` chain, with camera-centre fit reported as a
    sensitivity;
  - official NVS gauge → online **similarity** (scale/rotation/translation)
    from train-only admitted matches against official NVS **train** frames;
  - COLMAP gauge → online **similarity** as an independent cross-check (not
    applied to official poses);
  - shared 25 m ROI reused only after proving `reference_trajectory_140s.npy`
    is a contiguous official-GT window and matches `tls_prepare.json`
    (3643 rows, 25 m, 0.02 m voxel).
  - It asserts that no official test identity is used for fitting.
  - The NVS entry requires `official_to_online_ready`; the TLS entry separately
    requires `online_to_tls_ready` and `roi_ready`. A GT/TLS, ROI or COLMAP
    cross-check failure is recorded as a blocked branch instead of being
    substituted into the other branch; the official-NVS fit itself must succeed
    before the independent render starts.
- `prepare_eval_after_training.sh` fails closed before any CUDA if the actual
  probe or terminal checkpoint is absent. Running it now exits **2** with
  `missing actual training admission probe` — the correct real blocker.

A CPU dry run on 128 recorded train keyframes (explicitly **not** an admitted
list, never used by evaluation) shows the physical chain is matchable:

| dry-run item | value |
|---|---:|
| online→TLS body rigid RMS | **0.0312 m** (median 0.0273, p90 0.0433) |
| camera-centre sensitivity RMS | 0.0394 m |
| GT matches / tolerance | 128 / 0.02 s |
| official-NVS→online scale | **10.4961** |
| official train matches / tolerance | 21 / 0.05 s |
| official rotation residual median / p90 | **0.437° / 1.767°** |
| COLMAP→online scale (cross-check) | **12.4465** |
| COLMAP matches / tolerance | 25 / 0.05 s |
| COLMAP rotation residual median / p90 | 0.532° / 1.771° |
| ROI | 3643 rows, 25 m, 0.02 m voxel, reused frozen asset |

No test identity was used to produce any of these numbers.

A direct dataset check also found that the official NVS poses are **not** in the
`transforms_colmap.json` gauge: the two pose sets differ by a dataset-level
Sim3 (scale ≈1.186; the raw orientation difference has median ≈42°) while
still mapping with sub-millimetre residual. Therefore the independent render uses the directly fitted
official-NVS→online transform; the COLMAP→online fit is retained only as an
independent cross-check and is **not** applied to official NVS cameras.

### 5.5 Independent evaluation process (<=180 s)

`oxford_eval_run.py` (one CUDA process, launched under the guard with
`--hard-sec 180`) is prepared to:

- render all 128 official cam0 frames on the training virtual320 grid
  (320×240, `K=(160,160,159.5,119.5)` integer pixel centres) after the rigid
  official-NVS→online gauge placement (corrected 2026-11-16, §0 items 3–4);
- resample each official processed image through its own per-frame PINHOLE K
  onto the same virtual rays and valid domain; the render camera never uses the
  official K;
- write per-image PSNR (`metric_record`, full 320×240 image, clamp [0,1], full
  CHW RGB), **strict** SSIM (11x11 Gaussian, no padding, only fully-in-image
  windows), LPIPS-VGG (cached weights);
- report per-split (in 23, out 105, all 128) mean/median/pooled PSNR;
- exclude 5 warmups and measure per-frame render-only time with CUDA events +
  sync; report `render_fps_events` and host-side `render_fps_host` separately
  from image load, D2H, metrics, PNG write and admitted export;
- export expected depth (`surf_depth`, depth_ratio 0), alpha, full K and `Twc`
  for every actually admitted training camera (≤128) as NPZ;
- refuse a dry-run admitted list, a non-ready reference fit, an official test
  UID in the admitted list, or >128 admitted cameras;
- record the unknown official photometric chain limitation and never call
  itself a PASS.

CPU checks of the same code (`eval_cpu_test.py` plus the 2026-11-16
`eval_contract_cpu_test.py`) cover the manifest, Pose/K round-trip, preflight
gates, strict SSIM identity/shift, PSNR identity (120 dB), rigid pose placement
under a non-unit Sim3, virtual320 resampling, full CHW RGB through the metric
inputs, contact sheet and the dry-run reference gates. The CUDA path itself is
**not** executed.

### 5.6 CPU TLS surface entry

`oxford_eval_geometry.py` uses the actual exported expected depth, not Gaussian
centres:

- stride 2, alpha ≥ 0.5, depth 0.3–60 m;
- integer pixel-centre rays `(u-cx)/fx, (v-cy)/fy`, `P_cam=depth*(x,y,1)`;
- `P_world = R_wc P_cam + t_wc` from exported `Twc`;
- online→TLS with the frozen scale-1 rigid transform;
- shared 25 m ROI, both clouds at 0.02 m voxel;
- `point_metrics` bidirectional mean and Chamfer in **metres, not squared**,
  precision/recall/F1 at 0.05 m and 0.10 m; empty-surface rule follows the
  frozen function.

`geometry_cpu_test.py` uses a synthetic 4x4 depth with known K/Twc and a
matching TLS point: the surviving point back-projects to the exact expected
coordinate and all metrics are zero, F1=1. The real 28.7M-point TLS evaluation
is not run before the unique training produces admitted depth.

## 6. Real blockers and limitations (not hidden, not converted to PASS)

1. **No training / CUDA / evaluation has run.** There is no admitted camera
   list, reference fit, checkpoint, NVS metric, FPS or TLS result yet. The
   prepared commands are future entries only.
2. **Expected partial source watermark under the accepted 1x contract.** The
   recorded wall span is 162.702 s for 140.348 s source (rate ≈0.8627 source
   s/wall s). With READY after the minimal prefix, source 140 requires about
   162.3 s of remaining wall, but the common deadline is READY+160 s. The
   projection is therefore **≈138.03 s source at READY+160** (≈96 admitted at
   0.7 Hz), not 140. This is a projection from the recorded spans, not an
   actual result. The run must report the actual partial watermark; the budget
   is not extended, the replay is not compressed, and `timeout 180` is not used
   as the hard 170.
3. **Strict cloud receive-entry monotonic is unknown.** Only recorded
   processing-wall order is claimed; the manifest has 22 backward recv pairs
   before sorting. This is not original packet order or front/back-end
   concurrency.
4. **Calibration provenance mismatch in the raw domain.** The actual bridge
   used the 699-series config K/D with OpenCV integer destination indices; the
   archived npz used `sensor.yaml` with a `+0.5` grid and differs by up to
   3.221 px. The official processed NVS domain is independent and keeps its own
   K, so this does not block NVS; it limits raw-domain/remap claims. The
   training virtual320 K is unchanged.
5. **Official processed photometric chain is unknown.** Raw/recorded and
   official processed colours visibly differ. PSNR/SSIM/LPIPS are comparable
   only within the official processed domain; no colour fitting on test. This
   does not block the independent TLS branch.
6. **Actual PointCloudProvider + CUDA ingestion** is not run on CPU; it is
   verified only in the unique training. The CPU test uses the real keyframe
   provider and the real Latest-K4 queue, with a consumer that mirrors
   `take_latest`.
7. **Reference transforms are prepared, not actual.** The dry-run numbers are
   from recorded train keyframes, not the real admitted list; the actual fit
   runs only after training.
8. **No independent review/PASS.** This report is Coder CPU evidence and a
   handoff, not an independent scientific verdict.

## 7. Future commands (exact; not executed)

All paths are in the run directory unless stated.

```bash
# 1. One unique TB1-static seed1 training, source target 140, READY+160 work
#    limit, absolute launch+170 process-group hard limit.  No rerun on CUDA
#    failure.
bash output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/governance/train_causal.sh

# 2. After training only: actual admitted cameras + train-only frozen
#    online->TLS (s=1), official-NVS->online (COLMAP as cross-check), ROI. CPU.
bash output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/governance/prepare_eval_after_training.sh

# 3. One independent CUDA evaluation process, hard cap 180 s.
bash output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/governance/eval_oxford.sh

# 4. CPU surface/TLS metrics from the actual admitted depth export.
bash output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/governance/geometry_oxford.sh
```

Budget: one training source140/ready160/hard170 plus one independent eval
<=180 s = at most 2 CUDA stages and <=350 s. A CUDA failure is not retried and
does not create a new arm. The actual admitted list is extracted only from the
real probe after training; the actual references are frozen before the
independent eval.

## 8. Storage and scope

- Oxford tree: **13.190746 GiB**; filesystem free: **6.067 GiB**; the 14 GiB
  total cap and 512 MiB checkpoint/eval reserve remain protected.
- New CPU/eval evidence under `eval/o2/` is 0.895 MB; no NPZ full copy was
  made, no old/user asset was cleaned, and no general hashing was performed.
- The frozen source `output/stage_sota/gs_a6/source/repo` was not modified.
- The post-acceptance guard group-reaping fix on 2026-11-16 touched only
  `integration/tools/oxford_guard.py`, `integration/tests/guard_test.py`, its
  `verification/oxf_entry_cpu_guard_test.log`, and this report; the
  work-deadline semantics correction additionally updated the comment header of
  `governance/train_causal.sh` (flags unchanged). The other four
  CPU test files/logs were not re-run or edited, and `code_metrics.py` was not
  re-run (guard-only change).
- 2026-11-16 interface repair touched only: `cross_dataset/oxford_spires/oxford_eval_run.py`, `output/.../integration/tools/oxford_guard.py`, `output/.../runs/20261113T_oxford_user_entry_global8/governance/{train_causal.sh,eval_oxford.sh}`, four CPU tests under `output/.../integration/tests/` (`guard_test.py` rewritten, `eval_cpu_test.py` updated, `eval_contract_cpu_test.py` and `eval_shell_test.py` new), their logs under `verification/`, the `code_metrics` after-run record, and this report. No root `train_slam.py`/provider/renderer edit and no new root CLI flag.
- No `plan.md`, `progress.md`, `docs/arch/`, `review.md`, audit or history file
  was modified by this stage. Only this graduation run report, the root
  necessary replay/eval modules, the integration copy/tests/tools/governance,
  and the O-2 CPU outputs were changed.

## 9. Handoff

The O-2 CPU preparation with the 2026-11-16 five-item interface repair, the
subsequent guard group-reaping fix, and the corrected work-deadline semantics is
ready for the Architect's targeted close: the guard has one absolute launch
deadline; READY+work is internal R3/R4 stopgate telemetry only (the guard does
not signal at it and never treats it as process lifetime), and both hard-limit
stops and normal leader exits are followed by process-group-level TERM/KILL/reap
clipped by the hard deadline, with leader exit, group exit and reap state
recorded separately (leader exit is never treated as group exit),
READY/watermark are provider-consumption facts, the eval path uses full CHW RGB
on the rigidly placed virtual320 domain, the official processed GT is resampled
through its own K, and the shell→guard→child entry starts from a fresh output
directory with the default paths unchanged. The replay layer is bounded and
lazy and the live drop/LatestK4 semantics are exercised on CPU. Training and
evaluation remain unexecuted; the source 140 target is projected to be partial
under the accepted 1x recorded-wall contract and must be reported as actual,
not rounded up. Stop for Architect/Planner; O-2 is not started by this stage.

## 10. 2026-11-17 O-2 execution: real training, evaluation and TLS results

This section is the actual execution record. §0–§5 are CPU preparation and
interface evidence and are not results. The measurements below are from the
one compensation attempt and the one evaluation that followed it; no value is
inferred, rounded up or borrowed from an earlier run.

### 10.1 Why a compensation existed (responsibility, not an algorithm result)

The first O-2 training was started under the original two-stage contract. The
main Planner cancelled the scientific Coder job `job_1794899616695_4sq61p`
(exit 143/cancelled) on stale startup-error output, which interrupted the
already-running GPU training before any evaluable checkpoint was found. This is
a Planner intervention, not an algorithm failure, not a guard failure and not a
safe CPU boundary; it is not counted as a negative algorithm result.

CPU inspection of the original RUN found no evaluable checkpoint: no model
directory, no `.pth`, no `.ply`, no terminal manifest, no evaluation outputs.
Per [DEC-008](../../research/decisions.md#dec-008-oxf-entry主planner误中断与一次补偿例外)
and the dated prereg addendum, the user explicitly approved one compensation
training (cumulative cap 430 s), which is the only reason a second training was
launched. The original RUN's console, guard status, R3/history and failure logs
were left untouched; the compensation lives in a separate attempt directory.

Post-hoc reconstruction of the interrupted phase is recorded as a conservative
charge only: guard `started_wall_sec=1794900480.480843`,
`ready_wall_sec=1794900486.9862566`, last normal console line
`1794900556.330048`, root R4 `optimizer_step_submitted=2145` / `skip=6` /
`optimizer_completed=2139`, 40 train cameras, emitter 1705/4043 events, MCP
`finished_at=2026-11-17T07:29:15.727Z`. The `75.849205 s` between guard start
and the last console line is **observed activity only**; the exact whole-process-
group exit instant is **unknown** (the guard stopped at `ready` with no final
exit fields), so the earlier "76 s strict upper bound" wording is withdrawn.
Cumulative accounting therefore charges the original 170 s hard cap, which is a
conservative bound, not a measured duration.

### 10.2 Three pre-CUDA shell failures and their real fix

All three failed before any CUDA context existed and therefore consumed no GPU
stage; they remain in the ledger.

1. `train_causal.sh` launch 1: `/opt/ros/noetic/etc/catkin/profile.d/1.ros_distro.sh: line 3: ROS_DISTRO: unbound variable` — the Noetic setup hooks are not `set -u` safe (`set -euo pipefail` at the top of the script).
2. `train_causal.sh` launch 2: `10.roslaunch.sh: line 3: ROS_MASTER_URI: unbound variable` — same root cause; exporting single variables by hand is not a fix.
3. `eval_oxford.sh` launch 1: `ModuleNotFoundError: No module named 'rospy'` from `scene/__init__.py` at 1.25 s — the eval shell never sourced the ROS environment.

Fix (minimal, CPU-verified, saved): both scripts suspend `nounset` only across
the external environment sourcing and restore `set -u` before any project
command:

```bash
set +u
source /opt/ros/noetic/setup.bash
...
set -u
```

The CPU chain check (no CUDA model constructed) reported
`ROS_DISTRO=noetic`, `ROS_MASTER_URI=http://localhost:11311`,
`python /home/zcyf/anaconda3/envs/gs_env/bin/python`,
`rospy /opt/ros/noetic/lib/python3/dist-packages/rospy/__init__.py`, all input
paths present, and for the eval fix a CPU import preflight that printed
`rospy ok`, `scene import ok`, `gaussian_renderer ok`,
`cuda_initialized False`. `OXF_SOURCE_ENV=skip` was not used. The failed eval
launch is preserved at
`attempts/20261117T_oxf_entry_compensation1/eval_o2/attempts/20261117T_precuda_env1/`.

### 10.3 The one compensation training

Command: `bash .../attempts/20261117T_oxf_entry_compensation1/governance/train_causal.sh`
(original A6 copy, original online providers/LatestK4/history/S1/SH3,
source filter and dynamic ROI OFF, seed 1, original replay directory referenced
by absolute path, no replay copy).

- Launched 2026-11-17T07:49:24Z; guard `elapsed=169.93316556 s` (launch→group exit), wrapper's coarse measurement is `171 s` and is kept separately, not substituted for the guard value.
- Guard: `ready=1794901771.902613`, work telemetry `1794901931.902615`, absolute hard `1794901935.547482`, `termination_reason=hard_limit_launch_plus_170s`, `exit_code=124`, `group_reaped=true`, `post_hard_overrun_sec=0`. The guard did not signal at the work deadline; it fired the absolute launch+170 limit.
- Terminal checkpoint: `terminal_checkpoint/terminal_004450.pth`, 299,594,138 bytes, iteration 4450, **423,142 Gaussians**, loads on CPU. Iteration 4450 is the checkpoint iteration, **not** a completed-optimizer count.
- Source watermark (`consumed_progress_max`) **137.69840550422668 s** against the 140 s target — **partial**, reported as measured, not compressed, extended or re-run. The last actually admitted training camera is `1710256791.027396`; the larger source watermark consumed by the run is `1710256803.077`. The real probe admitted 87 unique train cameras over the consumed window (fewer than the 0.7 Hz×137.7 s projection, so the actual count is used everywhere, not the projection).
- R4 ledger (recounted read-only from `r4/events.jsonl`): `optimizer_submit_request=4450`, `optimizer_step_submitted=optimizer_step_verified=optimizer_sync_completed=4449`, `skip=14`, `optimizer_submit_cancelled=1`, **`optimizer_completed=4435`** with `rgb_update_seq` contiguous 1..4435, first→last span **159.127112908 s**, effective rate **27.870800 events/s**. The old root `r4/events.sqlite3` gives submitted 2145 / skip 6 / completed 2139. In both runs every `optimizer_completed.participant_occurrence_ids` is `[None]`; per-step participant attribution is therefore **unknown/insufficient**, and no R4 conservation PASS is claimed.
- After the checkpoint was saved the process hit an auxiliary telemetry defect, `utils/tmr_flow.py:522 flow_integrity: TypeError: unsupported operand type(s) for +: 'NoneType' and 'str'`; it is a post-checkpoint R4 telemetry bug, it did not invalidate the checkpoint, and fixing it could not justify another GPU run. The hard-limit stop (exit 124) is the guard's cleanup after that crash. The collector was repaired afterwards on CPU only; the historical NULL attribution is not backfilled.

### 10.4 The one evaluation

Command with the attempt overrides:

```bash
OXF_RUN=.../attempts/20261117T_oxf_entry_compensation1 \
OXF_O2=.../attempts/.../eval_prep OXF_OUT=.../attempts/.../eval_o2 \
OXF_CHECKPOINT=.../attempts/.../terminal_checkpoint \
bash output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/governance/eval_oxford.sh
```

- Inputs frozen before the run in `eval_prep/eval_input_freeze.json` (paths, sizes, mtimes; no hashes computed).
- Guard `state=child_exit`, `termination_reason=null`, `exit_code=0`, elapsed **13.237 s** (limit 180 s), `group_reaped=true`, `post_hard_overrun_sec=0`.
- Domain: virtual320 (320×240, fx=fy=160, cx=159.5, cy=119.5 integer pixel centres); each official processed image bilinearly resampled through its own per-frame PINHOLE K onto the same rays; valid fraction 1.0; strict 11×11 SSIM without padding; 5 warmup frames excluded.
- Coverage: all **128** official UIDs — `in` n=23, `out` n=105. No frame was dropped for bad quality and alpha was not used to reject RGB pixels.
- Time stratification (two explicit cut definitions, not mixed): relative to the consumed source watermark `1710256803.077` (=137.6984055 s), **15 of the 23 `in` frames** are inside the consumed window and 8 are later; relative to the last *actually admitted* training camera `1710256791.027396` the split is **13 / 10**. All **105 `out` frames** are later than both cuts (`1710256877.826`..`1710257019.725`, i.e. 212.448..354.346 s in source progress).
- These later frames are **out-of-time-window evaluations**. They are not a statement that the map has no spatial overlap with them, that they were never seen, or that time-lateness is the main cause of the score; spatial overlap/coverage is still unmeasured. The complete 128-frame values, frame set, metrics and ROI are unchanged.

| set | n | PSNR mean (dB) | PSNR median | PSNR pooled | strict SSIM mean | LPIPS (VGG) mean |
|---|---|---|---|---|---|---|
| in | 23 | 12.495 | 11.455 | 11.101 | 0.4919 | 0.5543 |
| out | 105 | 8.854 | 7.823 | 8.028 | 0.2393 | 0.6420 |
| all | 128 | 9.508 | 8.244 | 8.443 | 0.2847 | 0.6262 |

- Render FPS (render-only CUDA events, each frame synchronised, warmups excluded): **177.64**; host-synchronised **175.36**. Separated phases: D2H 27.2 ms, metrics 2.59 s, image load/camera 1.90 s, admitted export 0.71 s, total process 10.08 s.
- Admitted depth export: **87** actual training cameras (≤128, from the real probe, test UIDs excluded), each `expected depth + alpha + full K + Twc + source_time + uid`; no Gaussian centres were used as a surface.

### 10.5 CPU TLS geometry

Command `bash .../attempts/.../governance/geometry_oxford.sh`, CPU only,
**61 s** (limit 1 h).

- Expected-depth surface, alpha ≥ 0.5, depth 0.3–60 m, stride 2, 0.02 m voxel, common 25 m train-reference ROI; recon 1,598,382 points → 1,583,113 inside the ROI → 1,565,845 after 0.02 m voxelisation; TLS 28,718,341 points; per-camera kept fraction 0.821–0.9996.
- Accuracy (recon→TLS) **0.3798 m** mean (median 0.0836, p95 2.081); completeness (TLS→recon) **1.5388 m** mean (median 0.2487, p95 8.528); Chamfer **(accuracy+completeness)/2 = 0.9593 m**, in metres, not squared.
- Precision/Recall/F1: @0.05 m 0.3244 / 0.1033 / **0.1567**; @0.10 m 0.5618 / 0.2635 / **0.3587**. `empty=false`, denominators and point counts are in `geometry_metrics.json`.

### 10.6 Honest reading and limits

- The measured NVS values are 9.5 dB mean / 0.285 strict SSIM / 0.626 LPIPS over 128 frames, with `in` better than `out`. These are restricted readings of a 137.7 s partial, single-seed online run with a cross-domain colour chain: training used raw fisheye→virtual320 keyframes while evaluation uses official processed images, and the later frames lie outside the consumed source window (§10.4). The visual comparison (`eval_o2/comparisons/`) shows the same mismatch. This is **not** SOTA, not a multi-seed result, not a normal-training PASS and not evidence about dynamic scenes; no claim is made that the level is inherent to the algorithm or that it is independent of the run's known limitations.
- The earlier Planner interruption is not the cause of this quality level and must not be reported as one; the measured run is the only scientific sample that exists.
- Unknown/unmeasured: spatial overlap between the trained map and the `in`/`out` frames, official processed photometric chain (PSNR/SSIM/LPIPS are comparable only inside that domain), strict cloud receive-entry monotonicity, front/back-end concurrent speed, normals (the eval exported depth/alpha, not normal maps), localization/ATE, per-step R4 participant attribution (all `[None]` in this run), and multi-seed stability.
- Budget: 3 touched-CUDA stages (old partial + compensation train + eval). Reported separately: observed reference `75.849205 + 169.933166 + 13.237155 =` **259.019525 s**; conservative `170 + 169.933166 + 13.237155 =` **353.170320 s ≤ 430 s**. The old exact whole-group exit is unknown and no precise total is claimed; the eval guard was set to 180 s and used 13.237155 s. The old 350 s/two-phase contract is not retroactively declared satisfied.
- Storage: Oxford tree 13.627 GiB (< 14 GiB cap), free 8.672 GiB (> 4 GiB), 512 MiB reserve untouched; the attempt directory is 427 MB; no old or unique asset was deleted and no map cap or image downscale was applied.
- Unit metadata: `eval_prep/references.json` keeps its historical `bbox_extent_m` label but that field is **not** metres for `official_match` (`3.515×5.355×5.633`) or `colmap_match`; those are unscaled/axis-aligned extents in the official-NVS/COLMAP arbitrary gauge. Only `gt_match` (`66.051×59.981×6.349`, 87 online-body points) was metric. The future code path now writes `bbox_extent` + explicit `bbox_extent_units`; no fit value, threshold or this run's measurement changed. Explanation: [oxf_entry_units_correction.md](oxf_entry_units_correction.md).
- Artifacts: `attempts/20261117T_oxf_entry_compensation1/phase_ledger.json` (all phases, pre-CUDA failures, corrected budget; pre-review original kept at `pre_review/phase_ledger_before_review_repair.json`), `derived/r4_ledger_recount.{py,json}`, `derived/r4_recount_hash_correction.md`, `derived/review_repair_followup.json`, `derived/units_metadata_correction.json`, `eval_o2/summary.json`, `eval_o2/per_image.{csv,jsonl}`, `eval_o2/renders/`, `eval_o2/admitted_depth/`, `eval_o2/geometry/geometry_metrics.json`, `eval_o2/comparisons/gt_render_absdiff_4frames.png` and `eval_o2/comparisons/alpha_depth_3admitted.png`.
- This remains Coder execution evidence. It is handed to one independent scientific review; it is not an independent PASS.

### 10.7 2026-11-17 CPU-only review repair (no new CUDA)

The independent Go Gemini4 Argon initial review requested CPU/ledger/report
changes only. No training, evaluation, frontend, ROS node, bag playback or GPU
smoke was started; no NVS/FPS/TLS value was recomputed or changed.

- **Collector attribution fix.** Root `utils/tmr_flow.py` and the A6
  experimental copy were both repaired at their real traceback path.
  `row_occurrences()` now filters missing IDs instead of returning `[None]`, so
  `flow_integrity` no longer concatenates `None + str`. Rows without a concrete
  ID are counted in `attribution.missing_occurrence_id` (`optimizer_completed`
  count 4435, `first_event_id=31`, `last_event_id=45239`) and reported as
  `per_event_attribution=unknown`; they are never merged into one entity,
  zero-filled or turned into a pass. The 4435 known completions and the old
  root 2139 remain visible; historical NULLs are not backfilled. Valid string-ID
  fixtures match the pre-repair module exactly on status, errors, unknown list,
  per-occurrence dispositions and conservation residual.
- **Forward producer fix (A6 only).** `CausalReplayBridge` accepts the existing
  optional `flow=`. An occurrence is created only at a future actual replay
  release, tagged domain `replay`, with the release time and the Oxford source
  UID/time; the recorded stage is `rgb_replayed`/`cloud_replayed`, never a live
  `rgb_received` or ATS `synced`. A full keyframe/cloud queue closes the
  occurrence with `drop_full`; latest-queue eviction is a closed terminal only
  for replay-domain occurrences. The A6 caller passes its already-created
  `r4_flow`; no CLI flag was added, root `training()` stayed at 3109 lines, and
  the A6 copy gained exactly one keyword line inside its existing
  `CausalReplayBridge` construction (A6-limited waiver, `training()` 3951→3952);
  `flow=None` keeps the old contract. The root tree has no corresponding replay
  bridge entry, so no root caller was invented.
- **Ledger/report corrections.** `phase_ledger.json` now separates guard
  `169.93316556 s` from the coarse wrapper `171 s`, records 4435 (not 4450) as
  the completed count, withdraws the 76 s "upper bound", and reports observed
  reference 259.019525 s vs conservative 353.170320 s ≤ 430 s. The pre-review
  original is byte-preserved under `pre_review/`.
- **Units metadata.** `_degeneracy` now labels native-gauge vs metre extents
  explicitly and no longer emits `bbox_extent_m`; all Sim3/R/t/fit numbers and
  the frozen `references.json` are untouched.
- **Targeted CPU tests actually run.** `flow_attribution_test.py` 5/5 (real
  read-only events fixture, 4435 preserved, unknown attribution, valid-ID
  equivalence, replay-domain and supersede contracts); `replay_flow_producer_test.py`
  29/29 checks (`CausalReplayBridge`→`CameraProvider`→ledger: no occurrence
  before release, non-empty flow ID and matching source UID after release,
  full-queue drop, latest supersede, legacy no-flow); `eval_units_metadata_test.py`
  7/7; existing `scripts/test_tmr_r4.py` 12/12 service tests pass, and its
  `ProductionTests` class passes **9/9** after the follow-up fixture restoration
  described below.
- **Follow-up fixture restoration.** The local `scripts/audit_geom_gate/rostub`
  `std_msgs` stub lacked `String`, and the same test entry used `Counter`
  without importing it. Both were test-fixture-only defects: a minimal
  `String(data='')` contract was added (no package installed, no production
  try/except fallback) and `Counter` was added to the existing collections
  import. `ProductionTests` was run alone with `CUDA_VISIBLE_DEVICES=` empty:
  9/9 OK, `torch.cuda.is_available()=False`, `torch.cuda.is_initialized()=False`,
  device count 0; no real CUDA model or probe was created. No criterion or
  production path changed.
- **Evidence hash policy.** A prior `derived/r4_ledger_recount.py` revision
  computed one-time SHA-256 of `r4/events.jsonl` and the old root
  `r4/events.sqlite3`; that non-required path has been disabled. The earlier
  result is preserved unchanged at
  `derived/history/r4_ledger_recount_with_sha256_20261117T104249Z.json`. The
  current `derived/r4_ledger_recount.json` records only path/size/mtime and a
  read-only open; no original was re-hashed and no digest is used as an
  acceptance gate. The existing `image_md5` identity contract is unchanged.
  Explanation: `derived/r4_recount_hash_correction.md`.
- **Boundary.** A future CPU producer pass does not repair this run's historical
  NULL attribution; the run remains reported (checkpoint, then telemetry
  `TypeError`, then hard termination), not a normal success and not PASS.
