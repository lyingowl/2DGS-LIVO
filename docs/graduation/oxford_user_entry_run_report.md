# Oxford user-entry global-8 run and causal replay handoff

Status: **global 8 O-1 CPU derivative completed once; O-2 causal-replay CPU conformance and scientific-evaluation CPU preparation completed; no training/CUDA/video replay executed.**
This is not an independent PASS and not a scientific result. It stops for Architect/Planner review.

Times are real UTC. The original CPU-preparation clock was not reset. This is the scientific CPU repair/preparation stage after the missed 06:51:55–07:36:55 UTC window.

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
  `integration/tools/oxford_guard.py --hard-sec 170`.
  The guard anchors the hard limit to the runtime READY marker, not to process
  launch; `timeout 180` is not used. The 160 s optimization deadline is still
  the R3/R4/common deadline; 170 s is the process-group and shutdown guard.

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
| `tests/r3_contract_test.py` | `FAILURES: none` | `o2_cpu_r3_contract_test.log` |
| `tests/guard_test.py` | `FAILURES: none` | `o2_cpu_guard_test.log` |
| `tests/geometry_cpu_test.py` | `FAILURES: none` | `o2_cpu_geometry_cpu_test.log` |
| `tests/eval_cpu_test.py` | `FAILURES: none` | `o2_cpu_eval_cpu_test.log` |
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

`guard_test.py` proved the anchor semantics: with READY at 0.8 s and
`--hard-sec 1.2`, the child was terminated at 2.13 s (READY+1.2), not 1.2 s
after launch; eval mode without READY terminated at launch+1.0 s; a missing
READY hit the separate startup guard.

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
- per-frame official processed PINHOLE K (`fl_x/fl_y/cx/cy`, 1000x534);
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

- render all 128 official cam0 frames at their own per-frame K and the
  train-only official-NVS→online gauge transform;
- write per-image PSNR (`metric_record`, full image, clamp [0,1]),
  **strict** SSIM (11x11 Gaussian, no padding, only fully-in-image windows),
  LPIPS-VGG (cached weights);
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

CPU checks of the same code (`eval_cpu_test.py`) cover the manifest, Pose/K
round-trip, preflight gates, strict SSIM identity/shift, PSNR identity (120 dB),
Sim3 placement, contact sheet and the dry-run reference gates. The CUDA path
itself is **not** executed.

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
# 1. One unique TB1-static seed1 training, source target 140, real READY+160,
#    hard process-group limit READY+170.  No rerun on CUDA failure.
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
- No `plan.md`, `progress.md`, `docs/arch/`, `review.md`, audit or history file
  was modified by this stage. Only this graduation run report, the root
  necessary replay/eval modules, the integration copy/tests/tools/governance,
  and the O-2 CPU outputs were changed.

## 9. Handoff

The O-2 CPU preparation is complete enough for Architect review: the R3/R4/
identity/governance path is real, READY/watermark are provider-consumption
facts, the replay layer is bounded and lazy, the live drop/LatestK4 semantics
are exercised on CPU, and the independent 128-image/TLS evaluation entry plus
its CPU checks exist. Training and evaluation remain unexecuted; the source 140
target is projected to be partial under the accepted 1x recorded-wall contract
and must be reported as actual, not rounded up. Stop for Architect/Planner.
