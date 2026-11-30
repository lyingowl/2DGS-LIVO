# Track B Self-Collected Unknown-Dynamic Dataset Capture, Annotation & Benchmark SOP (`G13` / `G15`)

- **Document ID**: `SOP-TRACK-B-CAPTURE` (Phase C0 deliverable for [goal_tree.md](../../research/goal_tree.md) rows `G13` & `G15` / Module D — Innovation I)
- **Date (UTC)**: 2026-11-27
- **Status**: **`ACTIVE SOP — PRE-CAPTURE PROTOCOL`** (All Track B unseen-category metrics and self-collected dynamic GPU runs remain **`not_measured`** until hardware capture, annotation QA, and manifest freeze are executed.)
- **Upstream Contracts & Frozen Method Reference**:
  - Phase A Freeze Gate F1 ([DEC-056](../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)): **`CRED-D3` (`fast_dis`) = `PASS — FREEZE`** (`--cred_d2_mode fast_dis --cred_d2_soft_floor 0.25 --cred_d2_loss_weight --cred_d2_feed_sched_b`; idle CPU `P95 = 7.64–9.57 ms <= 10.0 ms`, live-SLAM concurrent `P95 = 16.15–17.41 ms <= 20.0 ms`).
  - Pre-registrations & literature gap audit: [cred_d2_prereg.md](cred_d2_prereg.md) · [cred_d3_report.md](cred_d3_report.md) · [baseline_comparability_20261125.md](../../research/evidence/literature/baseline_comparability_20261125.md) §3 · [metrics_protocol.md §7](../metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总) · [claim_ledger.md](../../research/claims/claim_ledger.md).

---

## 1. Purpose & Epistemic Boundary

Public multimodal datasets registered so far cannot close `G15` (class-agnostic dynamic credibility) on their own:
- **M3DGR (`Dynamic01` / `Dynamic02`)** contains primarily walking/standing pedestrians without official pixel-level dynamic masks or clean static-revisit background frames;
- **Oxford-Spires** uses a repetitive 64-beam mechanical LiDAR (Hesai QT64) and has **zero motion labels** (`A-12`, `G4`);
- **TUM RGB-D / Bonn RGB-D Dynamic** lack native LiDAR + synchronized LIVO IMU streams (usable only for visual/RGB-D mechanism cross-checks, never as a FAST-LIVO2 system substitute).

This SOP defines the mandatory end-to-end protocol for capturing, calibrating, annotating, freezing, and benchmarking **4–6 self-collected unseen-dynamic LIVO sequences (`300–500` pixel-annotated frames)** so `G13` and `G15` can be adjudicated without post-hoc scene selection or test leakage.

---

## 2. Sensor Suite, Time-Sync & Calibration Lock

### 2.1 Hardware & ROS Recording Topic Contract (FAST-LIVO2 Compatible)

All Track B bags MUST be recorded as ROS 1 `.bag` files with unified clock timestamps and non-dropping queues:

| Modality | Required Hardware Spec | Canonical ROS Topic | Message Type | Rate & Integrity Gate |
| --- | --- | --- | --- | --- |
| **Non-repetitive LiDAR** | **Livox MID-360** (360° H-FOV, non-repetitive scan) | `/livox/mid360/lidar` | `livox_ros_driver2/CustomMsg` | `10 Hz` (frame gap `< 150 ms`, `0` corrupt packets) |
| **IMU** | Built-in MID-360 6-axis IMU (or hardware-synced external IMU) | `/livox/mid360/imu` | `sensor_msgs/Imu` | **`200 Hz`** (`dt` jitter `< 15 ms`, monotonic stamps) |
| **RGB Camera** | Global-shutter or low-rolling-shutter RGB camera synced via PTP / hardware trigger / shared host monotonic clock | `/camera/color/image_raw` *(or `/compressed`)* | `sensor_msgs/Image` (`bgr8`) or `CompressedImage` | **`20–30 Hz`** (`|t_cam - t_lidar_end| <= 25 ms`, `0` frame-order inversions) |
| **Optional Depth / GT** | Aligned RGB-D depth (if D435i) and/or Vicon / static-map alignment pose | `/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/Image` (`16UC1`) | Optional diagnostic only; **never fed into Module D / 2DGS** unless explicitly registered |

- **Camera Exposure & Focus Lock**: Lock focus and white balance across all scenes. Lock exposure on Scenes `TB-S1..S4` and `TB-S6`; on Scene `TB-S5` (strong illumination change), explicitly record whether auto-exposure is ON or OFF in the sequence metadata JSON.
- **FAST-LIVO2 Dry-Run Admission Check**: Before accepting any recorded bag into the Track B pool, run `rosbag info` and a single FAST-LIVO2 frontend pass (`--save_odom` / `/aft_mapped_to_init`, `/cloud_registered`, `/rgb_img`) verifying:
  1. Zero frontend divergence or NaN poses across the full bag;
  2. Monotonic timestamps and documented `/aft_mapped_to_init` inter-message timing (so `--cred_d2_odom_desawtooth` can be empirically audited on live ROS ATS streams rather than `0/0` under offline replay).

### 2.2 `320×240` Calibration Lock (`K`, `D`, `T_lidar_camera`, `T_lidar_imu`)

1. **Intrinsic Calibration (`K_0`, `D`)**: Calibrate at native capture resolution (e.g., `640×480` or `1280×720`) with a rigid checkerboard (`>= 25` views covering center + all 4 corners), requiring mean reprojection RMSE **`<= 0.50 px`**.
2. **Exact `320×240` Scaling Lock**: Derive the frozen `320×240` pinhole intrinsics $(f_x, f_y, c_x, c_y)$ using the exact resize convention used by `train_slam.py` / `FAST-LIVO2` (preserving full non-centered principal point $(c_x, c_y)$ — matching M3DGR's `scale: 0.5` verified in `external_online_readiness.md` §5). Store in `config/track_b_pinhole_320x240.yaml`.
3. **Extrinsic Calibration (`T_lidar_camera`, `T_lidar_imu`)**: Estimate rigid `R_cl, P_cl` (LiDAR-to-camera) and `extrinsic_R, extrinsic_T` (LiDAR-to-IMU) using static high-contrast 3D edges (doorframes/pillars) and validate by projecting a static Livox scan onto `320×240` RGB: visual edge alignment error must be **`<= 2.0 px`** across center and peripheral quadrants.
4. **Pre-Freeze Lock**: Calibration YAML SHA-256 MUST be frozen inside `track_b_manifest.json`; recalibrating per sequence after seeing test metrics is strictly forbidden.

---

## 3. Required Unseen Dynamic Scenarios (`4–6` Scenes, `300–500` Annotated Frames)

Capture **6 distinct scenarios** (`45–90 s` each, walking/wheeled robot speed `0.3–1.0 m/s` with gentle yaw turns and revisit segments) yielding **`300–500` representative annotated keyframes** (`50–90` frames per dynamic scene, stratified across motion onset, mid-crossing, stop/pause, and disocclusion):

| Scene ID | Scenario Name | Dynamic Content & Motion Pattern | Primary Scientific Test | Target Annotated Frames | Split Assignment |
| --- | --- | --- | --- | ---: | --- |
| **`TB-S1`** | **Rolling Office Chair** | Non-human swivel office chair pushed/rolled across textured + plain-wall backdrop (operator outside FoV or occluded) | Unseen rigid furniture class (`macro-F1`, zero semantic prior) | `60–80` | Frozen `test` |
| **`TB-S2`** | **Pushed Cardboard Box / Utility Cart** | Large textured/plain cardboard box or wheeled cart pushed along corridor/lab floor (varying speed + floor shadow) | Unseen low-semantic boxy/wheeled class + cast-shadow robustness | `60–80` | Frozen `test` |
| **`TB-S3`** | **Waving Board / Carried Luggage** | Large planar whiteboard/foam board or rolling suitcase moved laterally and in depth across FoV | Planar occluder, depth-discontinuity edges & disocclusion | `60–80` | Frozen `test` |
| **`TB-S4`** | **Stop-and-Go / Stationary Pedestrian** | Single/two pedestrians with **paired phases** in one sequence: standing/seated completely still (`>= 10 s`) vs walking (`>= 15 s`) | Known-pedestrian moving `F1 >= 0.75` **AND** stationary-person FP reduction **`>= 30%`** vs `D1_SemanticRef` | `70–100` | Frozen `test` |
| **`TB-S5`** | **Strong Illumination Shift + Transient Occlusion** | Abrupt overhead light toggle / doorway sunlight change **combined with** transient moving cart/person crossing FoV | Photometric-residual false-positive stress test + occlusion recovery | `50–80` | `dev` (first half / dedicated clip) + frozen `test` |
| **`TB-S6`** | **Empty-Scene Static Revisit GT** | Same physical rooms/corridors as `TB-S1..S5` re-traversed on overlapping viewpoints with **zero moving objects** | **Clean static-background held-out NVS GT** for objective post-occlusion PSNR/SSIM/LPIPS & ghosting evaluation (`G15`/`G16`) | `40–80` clean static holdout frames | Frozen `test` NVS GT (never enters training) |

> **Why `TB-S6` is mandatory**: Evaluating static-map PSNR only on dynamic frames penalizes a *correct* static map for not rendering the foreground moving object. Capturing clean empty-scene revisit frames (`TB-S6`) aligned to the same world frame (via static-only FAST-LIVO2 / ICP registration verified `RMSE <= 2 cm`) supplies true unoccluded background GT for post-occlusion ghosting and held-out NVS checks.

---

## 4. Strict 3-Class Pixel Annotation Guidelines, QA & Immutable Freeze

### 4.1 Pixel Mask Schema (`320×240`, Single-Channel `uint8` PNG)

Every annotated evaluation frame produces a lossless `320×240` `uint8` PNG mask paired by exact `image_md5` + `source_time_ns`:

| Pixel Value | Class Name | Operational Definition | Role in Track B Metrics |
| :---: | --- | --- | --- |
| **`0`** | `static_background` | Rigid static architectural/scene structure (walls, floor, fixed desks, immovable fixtures) | **Negative** (static) for F1/FPR/AUROC |
| **`1`** | `moving` | Any object exhibiting physical 3D displacement across `[t - 0.15 s, t + 0.15 s]` (including unseen non-human objects, carried luggage, moving limbs/carts; tight silhouette boundary `<= 2 px` tolerance; exclude detached floor shadows) | **Positive** (dynamic) for Precision / Recall / F1 / AUROC |
| **`2`** | `movable-but-stationary` | Semantically movable objects (standing/seated pedestrian, parked chair/box/cart) that remain physically stationary over `[t - 0.50 s, t + 0.50 s]` | **Negative** (static) for overall Precision/FPR, **AND** isolated denominator for **Stationary-Pedestrian FP Rate** (`TB-S4`) |
| **`3`** | `occluded` | Newly disoccluded static background revealed within `0.5 s` after a `moving` foreground object departs, OR ambiguous `<= 2 px` motion-blur boundary where foreground/background cannot be cleanly separated | Excluded from primary binary boundary ambiguity (reported separately for occlusion-release & ghosting recovery diagnostics) |

- **Strict Labeling Rules**:
  1. Annotators inspect a `5`-frame temporal window (`[t-2, t-1, t, t+1, t+2]`) — never a single isolated image — before assigning `1 (moving)` vs `2 (movable-but-stationary)`.
  2. Class-agnostic metadata tags (`object_category`: `chair`, `box_cart`, `board_luggage`, `pedestrian_moving`, `pedestrian_stationary`, `illum_shift`) are stored in the frame manifest JSON so per-category F1 and **unseen-category `macro-F1`** (`mean(F1_chair, F1_box_cart, F1_board_luggage)`) are computed unambiguously.
  3. **Zero semantic-detector bootstrapping for GT**: Do NOT auto-label GT masks with YOLO (which would reintroduce bounding-box wall gaps and miss non-human classes). Interactive polygon/SAM-assisted human labeling is allowed **only** for offline GT creation with full human temporal verification, never inside the evaluated Module D runtime.

### 4.2 Annotation QA & Inter-Annotator Check

1. **Stratified Dual-Audit (`>= 15%` of frames, minimum `10` frames/scene)**: A second independent annotator (or blind re-annotation pass separated by `>= 48 h`) re-labels a stratified sample without viewing the first pass.
2. **QA Acceptance Gates**:
   - `moving` (`label=1`) mask agreement: **`mIoU >= 0.85`**;
   - `movable-but-stationary` (`label=2`) vs `moving` (`label=1`) temporal state agreement: **`>= 95%`** of object instances;
   - `static_background` (`label=0`) pixel agreement: **`>= 98%`**.
3. Disagreements below threshold are adjudicated and re-verified before freeze; write `qa_report.json` alongside the dataset.

### 4.3 Immutable SHA-256 Freeze Manifest & Strict `dev/test` Isolation

Before running any Track B benchmark arm:
1. Build `track_b_manifest.json` containing:
   - `dataset_version`, `created_utc`, `calib_yaml_sha256`;
   - Per-sequence record: `seq_id`, `split` (`"dev"` or `"test"`), `bag_relpath`, `bag_sha256`, `duration_sec`, `categories`, `exposure_mode`;
   - Per-frame record: `frame_uid`, `source_time_ns`, `image_md5`, `mask_relpath`, `mask_sha256`, `object_categories`, `has_stationary_pedestrian`, `is_static_revisit_gt`.
2. Compute and record the root **`manifest_sha256`** inside the Phase C preregistration (`docs/graduation/track_b_prereg.md` once opened) and git commit it **prior to evaluation**.
3. **Zero-Tuning Invariant**: Frozen `test` sequences (`TB-S1..S4`, `TB-S5-test`, `TB-S6`) MUST NEVER be used to tune optical-flow thresholds, covariance weights, or `tau_static` parameters. Any diagnostic check is restricted strictly to `dev` (or prior frozen D02).

---

## 5. Benchmark Execution Contract (`CRED-D3` Frozen Preset) & `G15` Pass Bars

### 5.1 Pinned Pure-CPU Runtime Environment & Raw-Pair Stride Note

- **Mandatory CPU Thread Pinning**:
  ```bash
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=""
  ```
  with `cv2.setNumThreads(1)` enforced inside `SlamCredibilityAdapter` (verified in `CRED-D2`/`CRED-D3` to prevent OpenCV/OpenBLAS 16-thread contention on `320×240`).
- **Frame-Pair Temporal Stride Contract (`DEC-056` `D3-E2` Lesson)**: Pair each evaluated frame at `t` with its **contiguous previous raw RGB frame** (`dt ≈ 33–50 ms` at `20–30 Hz`), matching real-time camera cadence rather than wide-baseline `0.7 Hz` (`1,428.6 ms`) keyframe gaps that artificially clamp `dt_prev_ms = 500 ms` and depress static `q_mean`. Record `dt_prev_ms` distribution in `cred_d2_log.csv` for every run.

### 5.2 Required Track B Evaluation Arms

| Arm ID | Configuration | Semantic Prior | Purpose |
| --- | --- | :---: | --- |
| **`D0_ClassAgnosticBase`** | Strongest class-agnostic baseline without 3-state temporal credibility fusion (e.g., `mode='adaptive_cov_only'` + pure warped photometric L1 baseline reported alongside) | `0.0` (None) | Class-agnostic baseline denominator for the **`>= +0.08`** macro-F1 margin gate |
| **`D1_SemanticRef`** *(reference only)* | Frozen pedestrian-only YOLO detector (midterm `semantic box` and `box ∩ residual` variants) | Pedestrian YOLO | Explicitly demonstrates (a) high FP on `movable-but-stationary` pedestrians (`TB-S4`) and (b) near-zero recall on unseen non-human classes (`TB-S1..S3`) |
| **`D2_CredD3_Fast`** *(primary frozen candidate, `DEC-056`)* | `SlamCredibilityAdapter(mode='fast_dis', pin_cv2_single_thread=True, semantic_prior_strength=0.0)` — half-resolution DIS (`dis_ultrafast@0.5`, verified idle CPU `P95 = 7.64–9.57 ms <= 10.0 ms`, live-SLAM `P95 = 16.15–17.41 ms`) | **`0.0` (Strict Zero)** | Primary candidate tested against ALL `G15` Track B pass bars |
| **`D3_CredD3_Full`** *(accuracy ablation)* | `SlamCredibilityAdapter(mode='full', pin_cv2_single_thread=True, semantic_prior_strength=0.0)` — full-res Farneback (`w=15, it=3`) | **`0.0` (Strict Zero)** | High-cost optical-flow accuracy vs latency ablation reference |

*(Optional auxiliary visual-only mechanism cross-check: `WildGS-SLAM` / Bonn RGB-D Dynamic may be reported in a separate labeled sub-table per [baseline_comparability_20261125.md](../../research/evidence/literature/baseline_comparability_20261125.md), never mixed into native LIVO Track B scores.)*

### 5.3 Exact `G15` Graduation Pass Criteria & Reporting Schema

| Metric (`G15` / [claim_ledger.md](../../research/claims/claim_ledger.md) §C) | Target Pass Bar | Sprint Target | Evaluation Subset & Denominator |
| --- | :---: | :---: | --- |
| **Unseen dynamic categories `macro-F1`** (`D2_CredD3_Fast`, `semantic=0.0`) | **`>= 0.60`** | `>= 0.70` | Unweighted mean of per-category pixel `F1` across unseen non-human categories (`TB-S1` chair, `TB-S2` box/cart, `TB-S3` board/luggage) |
| **Absolute margin over strongest class-agnostic baseline** | **`>= +0.08`** | `>= +0.12` | `macro-F1(D2_CredD3_Fast) - macro-F1(D0_ClassAgnosticBase)` on identical frozen `test` frames |
| **Known pedestrian moving `F1`** (`semantic=0.0`) | **`>= 0.75`** | `>= 0.80` | `TB-S4` moving-pedestrian frames (`label=1` vs `label in {0,2}`) |
| **Stationary-pedestrian FP pixel reduction** | **`>= 30%` reduction** | `>= 50%` | Relative drop in false-positive dynamic pixels on `label=2` (`movable-but-stationary` pedestrian pixels in `TB-S4`) vs `D1_SemanticRef` |
| **End-to-end CPU detection latency (`320×240`, pinned 1-thr)** | **`P95 <= 20.0 ms/frame`** | `<= 12.0 ms/frame` | Full per-frame `total_ms` across all Track B frames (`fast_dis` idle target `<= 10.0 ms/frame`) |

**Mandatory Companion Metrics (never omit)**:
- Per-category and macro **`Precision`, `Recall`, `F1`, `AUROC`, `Rec@FPR5`**;
- Illumination-shift false-positive rate on static pixels during `TB-S5` transitions;
- Full latency distribution (`mean / P50 / P90 / P95 / max` + `flow_ms`), LiDAR valid-depth coverage %, and `C_i` separation (`static` vs `dynamic` frames);
- When Track B bags are subsequently replayed in paired online 6 GB GPU SLAM (Phase C Track A cross-check), evaluate clean static holdout frames (`TB-S6`) with zero post-replay offline training (`in`-trajectory PSNR/SSIM/LPIPS and post-occlusion ghosting ratio).
