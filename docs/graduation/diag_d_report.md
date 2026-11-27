# DIAG-D Diagnostic Report — Zero-Semantic Ego-Flow Residual, $\chi^2$ Uncertainty Calibration & CPU Latency

- **Experiment ID**: `DIAG-D` (Step Card `G15` in [goal_tree.md](../../research/goal_tree.md))
- **Pre-registration**: [diag_d_prereg.md](diag_d_prereg.md)
- **Architect Landing / Checkpoint**: [diag_d_landing.md](../arch/diag_d_landing.md) | [diag_d_checkpoint.md](../arch/diag_d_checkpoint.md)
- **Execution Timestamps**:
  - Fixture extraction: `extract_diag_d_fixtures.py` v2 (`/usr/bin/python3`, `wall = 3.778 s`, exit `0`)
  - 3-arm CPU benchmark: `2026-11-23T12:37:05Z` (`CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_d/run_diag_d.py`, `wall = 144.25 s`, exit `0`)
- **Artifacts**:
  - [extract_diag_d_fixtures.py](../../output/graduation/diag_d/extract_diag_d_fixtures.py), [extraction_manifest.json](../../output/graduation/diag_d/extraction_manifest.json)
  - [run_diag_d.py](../../output/graduation/diag_d/run_diag_d.py), [diag_d_results.json](../../output/graduation/diag_d/diag_d_results.json) (schema `diag-d-results-v1`)
  - [diag_d_arm_comparison.csv](../../output/graduation/diag_d/diag_d_arm_comparison.csv), [diag_d_frame_metrics.csv](../../output/graduation/diag_d/diag_d_frame_metrics.csv)

---

## 1. Executive Summary

`DIAG-D` tested whether purely geometric, **zero-semantic** self-motion compensation and analytic 2D Mahalanobis covariance testing ($D^2 = \mathbf r^\top \Sigma_r^{-1} \mathbf r$) on frozen M3DGR D02 (`320×240`) RGB + FAST-LIVO2 odometry + `/cloud_registered` LiDAR data separate moving regions from static background within the Track B CPU latency budget (`P95 <= 20 ms/frame`), under `0 GPU training, 0 ROS master, 0 core SLAM edits`. Five concrete conclusions emerged:

1. **Dual-branch `/aft_mapped_to_init` sawtooth discovery**: Raw FAST-LIVO2 `/aft_mapped_to_init` messages (`2,891` total) interleave paired `<= 25 ms` updates per ~100 ms cycle, producing positional second-difference jitter `d2 = 16.7852 mm`, inflating median static flow residual (`1.7039 px`), crippling `Arm3a` `AUROC_global` (`0.6429`), and raising nominal $\chi^2_{2,0.95}$ static FPR to **`36.31%` (`0.3631`)**. De-sawtoothing to the coherent `dt > 25 ms` first-branch stream (`1,446` msgs) drops `d2` by `-71.6%` to **`4.7729 mm`**, halves `Arm2` median static residual to **`0.7280 px`** (`sparse_lidar`) / **`0.8696 px`** (`dense_voronoi_full`) vs uncompensated flow **`1.4487 / 1.7346 px`**, and cuts nominal static FPR to **`12.51%`** (`sparse`).
2. **Ego-motion compensation clearly improves dynamic separability over raw baselines**: Under `sparse_lidar` (`385,754` pixels), `AUROC_global / AUROC_within_dyn42` rises from **`0.6134 / 0.5998`** (`Arm1a_RawPhotoL1`) and **`0.6413 / 0.6542`** (`Arm1b_UncompFlowL2`) to **`0.6915 / 0.7167`** (`Arm2_EgoFlowResL2`) and **`0.6917 / 0.7167`** (`Arm3a_MahalanobisChi2_Prior`). Under `dense_voronoi_full` (`6,374,465` pixels), `Arm3b_MahalanobisChi2_DistAware` reaches **`0.6980 / 0.7344`** (`oracle_best_f1_within_dyn42 = 0.5118`, `Arm2` `0.5122`).
3. **Rectangular YOLO box slack & stationary pedestrians bound proxy metrics**: Inside `42` boxed frames, several YOLO detections enclose stationary pedestrians (e.g., `uid=99, 195, 308, 314, 316` with median inside-box flow residual `0.04–0.63 px`, `0%` $\chi^2_{95}$ recall) plus background wall/floor gaps inside rectangular boxes (`A-02` failure mode in [claim_ledger.md](../../research/claims/claim_ledger.md)). On actively moving pedestrians (`uid=128, 133, 137, 146, 246, 255`), `Arm3a` at $\chi^2_{2,0.95} = 5.9915$ achieves **`60.12%–87.65%` inside-box pixel recall** (`median D^2 = 10.15–31.18`) against low background FPR (`1.61%–6.10%` across `uid=133, 137, 146, 246, 255`, including `dt >= 80 ms` frames `uid=137, 146, 255`; high-pan outlier `uid=128` reaches `85.08%` background FPR).
4. **Why nominal $\chi^2_{2, 0.95}$ FPR sits at `12.51%` (`stat42`) vs `9.31%` (`dyn_outbox`) & complementarity with `Arm2b`**: Median $D^2$ on `stat42` (`0.5266` sparse, `0.7422` dense) is actually conservative below theoretical $\chi^2_2$ median ($1.3863$), but `dt_prev_ms` is bimodal (`20–31 ms` normal vs **`60–91 ms` skipped-RGB frames** during fast camera pans), generating heavy P95 tails (`stat42 P95 D^2 = 35.67` sparse). Because a single global `stat42` quantile cutoff is dragged upward by those `60–91 ms` bursts, `Arm2b_WarpPhotoL1` outperforms flow magnitude at the empirical `stat42 FPR=5%` tail cutoff (`recall = 19.86%, f1_global = 0.2262, f1_dyn42 = 0.2595` vs `10.68% / 0.1510 / 0.1797`), demonstrating direct feature complementarity.
5. **CPU runtime meets Track B `P95 <= 20 ms` under `fast_preset`**: Full `primary_default_threads` (`winsize=15, iters=3`, `16` threads) runs at `mean = 25.05 ms`, `P50 = 26.06 ms`, `P95 = 27.35 ms` (`primary_single_thread`: `P50 = 20.89 ms, P95 = 25.82 ms`). Switching Farneback to **`winsize=11, iterations=2` (`fast_preset`) achieves `mean = 18.31 ms, P50 = 18.01 ms, P90 = 18.94 ms, P95 = 19.20 ms`** (`<= 20 ms` PASS), costing only `-0.011` AUROC (`0.6811` sparse, `0.6864` dense).

---

## 2. Frozen Dataset Denominator Closure & Fixture Extraction

### 2.1 Frame & Pixel Denominators (`extraction_manifest.json`)

- `detections.jsonl` (`160` total lines) contains **`84` admitted detection keyframes** (`42 ready` with `box_count > 0` + `42 ready_empty` with `box_count == 0`) plus `76` `dyn-v1-detection-wait-v1` (`train_wait`, `frame_uid = null`) records.
- Every admitted keyframe (`84/84`) matched its `/rgb_img[k]` frame in `derived_dynamic02.bag` within `<= 5 us` and passed exact `uint8` RGB MD5 verification (`84/84` exact matches), paired with immediate predecessor `/rgb_img[k-1]` (`dt_prev_ms`: min `10.0863`, median `30.2363`, max `90.6664 ms`).
- Pose chain followed [calibration.json](../../output/stage_sota/dyn_v1/input/calibration.json) / [ros_bridge.py](../../ros_bridge.py) `imu_fastlivo` exactly: `w2c = T_cl @ inv(T_il) @ inv(T_wi)` at `320×240` (`fx=303.89886474609, fy=303.917633066405, cx=164.39886474609, cy=122.76660919189`).
- LiDAR world clouds (`/cloud_registered`, causal window `[-300 ms, +15 ms]`, sensitivity `[-110 ms, +15 ms]`) z-buffered to camera $t$:
  - **`sparse_lidar`** (`[-300 ms, +15 ms]`, `0.2 < D_t < 20.0 m`, `Z' > 0.1 m`): per-frame valid pixels `[1,274, 4,743.0, 7,934]`; total pixels **`385,754`** = `175,665` (`stat42`) + `171,157` (`dyn42_outbox`) + `38,932` (`dyn42_inbox`).
  - **`dense_voronoi_full`** (OpenCV `distanceTransformWithLabels` nearest-LiDAR Voronoi fill across `320×240` intersecting valid `t-1` reprojection): total pixels **`6,374,465`** = `3,175,058` (`stat42`) + `2,444,608` (`dyn42_outbox`) + `754,799` (`dyn42_inbox`).
  - **Strict semantic isolation**: No bounding box enters any detector arm (`Arm1a..Arm3b`); `box_masks` / `box_counts` are read exclusively inside post-hoc `evaluate_*` code.

---

## 3. Primary 3-Arm Quantitative Comparison (`winsize=15, iters=3`)

### 3.1 `sparse_lidar` Denominator (`385,754` Exact Projected LiDAR Pixels)

| Arm (Zero Semantic Input) | `stat42` P50 / P95 | `dyn_in` P50 / P95 | AUROC Global | AUROC Within `dyn42` | Recall @ `stat42` FPR=5% | F1 Global / `dyn42` @ FPR=5% | Oracle Best F1 Global / `dyn42` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Arm1a_RawPhotoL1` (gray `\|I_t-I_{t-1}\|_1`) | `3.000 / 45.000` | `6.000 / 73.000` | `0.6134` | `0.5998` | `0.1081` | `0.1368 / 0.1596` | `0.2336 / 0.3414` |
| `Arm1b_UncompFlowL2` ($\|\mathbf f_o\|_2$, px) | `1.4487 / 7.3405` | `2.3696 / 8.9936` | `0.6413` | `0.6542` | `0.0837` | `0.1209 / 0.1444` | `0.2382 / 0.3746` |
| `Arm2_EgoFlowResL2` ($\|\mathbf f_o-\mathbf f_s\|_2$, px) | **`0.7280 / 6.0184`** | `1.5456 / 8.4008` | `0.6915` | **`0.7167`** | `0.1068` | `0.1512 / 0.1799` | `0.3213 / 0.4437` |
| `Arm2b_WarpPhotoL1` (ego-warp L1) | `1.6582 / 18.1912` | `4.3516 / 61.9346` | `0.6570` | `0.6355` | **`0.1986`** | **`0.2262 / 0.2595`** | `0.2734 / 0.3656` |
| `Arm3a_MahalanobisChi2_Prior` ($D^2$, $\sigma_f=1$) | `0.5266 / 35.6670` | `2.3651 / 69.4320` | **`0.6917`** | **`0.7167`** | `0.1068` | `0.1510 / 0.1797` | **`0.3217 / 0.4435`** |
| `Arm3b_MahalanobisChi2_DistAware` | `0.5266 / 35.6670` | `2.3651 / 69.4320` | **`0.6917`** | **`0.7167`** | `0.1068` | `0.1510 / 0.1797` | **`0.3217 / 0.4435`** |

### 3.2 `dense_voronoi_full` Denominator (`6,374,465` Full-Frame Interpolated Pixels)

| Arm (Zero Semantic Input) | `stat42` P50 / P95 | `dyn_in` P50 / P95 | AUROC Global | AUROC Within `dyn42` | Recall @ `stat42` FPR=5% | F1 Global / `dyn42` @ FPR=5% | Oracle Best F1 Global / `dyn42` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Arm1a_RawPhotoL1` | `3.000 / 48.000` | `6.000 / 68.000` | `0.6130` | `0.6064` | `0.0867` | `0.1179 / 0.1379` | `0.2613 / 0.4094` |
| `Arm1b_UncompFlowL2` | `1.7346 / 7.5996` | `2.6431 / 9.2075` | `0.6404` | `0.6717` | `0.0877` | `0.1283 / 0.1516` | `0.2647 / 0.4434` |
| `Arm2_EgoFlowResL2` | `0.8696 / 6.8597` | `1.8878 / 8.5354` | `0.6972` | `0.7339` | `0.0936` | `0.1371 / 0.1620` | `0.3428 / 0.5122` |
| `Arm2b_WarpPhotoL1` | `1.7295 / 18.1387` | `4.7734 / 56.1680` | `0.6738` | `0.6530` | **`0.1887`** | **`0.2305 / 0.2644`** | `0.3164 / 0.4371` |
| `Arm3a_MahalanobisChi2_Prior` | `0.7464 / 46.3568` | `3.5229 / 70.9332` | `0.6977` | `0.7343` | `0.0918` | `0.1346 / 0.1592` | `0.3435 / 0.5120` |
| `Arm3b_MahalanobisChi2_DistAware` | `0.7422 / 46.2030` | `3.5158 / 70.6620` | **`0.6980`** | **`0.7344`** | `0.0915` | `0.1342 / 0.1587` | **`0.3439 / 0.5118`** |

*Note on `stat42` FPR=1% (`at_stat42_fpr01`, `sparse_lidar`)*: `Arm1a` recall `0.0255` (`prec=0.2269`, `F1=0.0459`); `Arm1b` recall `0.0356` (`prec=0.4016`, `F1=0.0654`); `Arm2` recall `0.0356` (`prec=0.3834`, `F1=0.0652`); `Arm3a` recall `0.0379` (`prec=0.4003`, `F1=0.0692`); `Arm2b` recall `0.0823` (`prec=0.4166`, `F1=0.1374`). On `dense_voronoi_full` at `FPR=1%`: `Arm1a` recall `0.0187` (`F1=0.0343`), `Arm1b` `0.0309` (`F1=0.0571`), `Arm2` `0.0205` (`F1=0.0382`), `Arm3b` `0.0266` (`F1=0.0493`), `Arm2b` `0.0708` (`F1=0.1218`).

---

## 4. $\chi^2_{2, 1-\alpha}$ Calibration, Noise Sensitivity & Ablations

### 4.1 Theoretical $\chi^2_2$ Threshold Performance (`Arm3`, Prior `sigma_f=1.0, sigma_grad=2.0, sigma_d=0.15 m`)

| Denominator & Arm | Threshold | `fpr_stat42` | `fpr_dyn_outbox` | Global FPR | Recall | Precision Global / `dyn42` | F1 Global / `dyn42` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_lidar` `Arm3a` ($\alpha=0.05$) | `5.9915` | `0.1251` | `0.0931` | `0.1093` | `0.3582` | `0.2690 / 0.4669` | `0.3073 / 0.4054` |
| `sparse_lidar` `Arm3a` ($\alpha=0.01$) | `9.2103` | `0.1007` | `0.0627` | `0.0819` | `0.2977` | `0.2897 / 0.5191` | `0.2936 / 0.3784` |
| `dense_voronoi` `Arm3a` ($\alpha=0.05$) | `5.9915` | `0.1679` | `0.1079` | `0.1418` | `0.3974` | `0.2734 / 0.5320` | `0.3240 / 0.4550` |
| `dense_voronoi` `Arm3b` ($\alpha=0.05$) | `5.9915` | `0.1675` | `0.1076` | `0.1415` | `0.3969` | `0.2737 / 0.5325` | `0.3240 / 0.4548` |
| `dense_voronoi` `Arm3b` ($\alpha=0.01$) | `9.2103` | `0.1344` | `0.0759` | `0.1090` | `0.3200` | `0.2829 / 0.5655` | `0.3003 / 0.4087` |

### 4.2 Unsupervised `sigma_f` Sensitivity Sweep (`sigma_grad = 2.0, sigma_d = 0.15 m`)

| `sigma_f` (px) | Sparse AUROC Global / `dyn42` | Sparse $\chi^2_{95}$ `fpr_stat42` | Sparse $\chi^2_{95}$ `fpr_dyn_out` | Sparse $\chi^2_{95}$ Recall / F1 | Sparse $\chi^2_{99}$ `fpr_stat42` / Recall | Dense `Arm3b` AUROC Global | Dense $\chi^2_{95}$ `fpr_stat42` / Recall / F1 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.85` | `0.6917 / 0.7167` | `0.1450` | `0.1146` | `0.4099 / 0.3192` | `0.1186 / 0.3427` | `0.6983` | `0.1936 / 0.4621 / 0.3413` |
| `1.00` | `0.6917 / 0.7167` | `0.1251` | `0.0931` | `0.3582 / 0.3073` | `0.1007 / 0.2977` | `0.6980` | `0.1675 / 0.3969 / 0.3240` |
| `1.25` | `0.6916 / 0.7167` | `0.1002` | `0.0620` | `0.2954 / 0.2925` | `0.0832 / 0.2104` | `0.6978` | `0.1341 / 0.3181 / 0.2991` |
| `1.50` | `0.6916 / 0.7167` | `0.0853` | `0.0412` | `0.2255 / 0.2517` | `0.0725 / 0.1596` | `0.6976` | `0.1151 / 0.2451 / 0.2573` |

### 4.3 Frame-Level Root Cause of Static Tail & Window / Odometry Ablations

- **Per-frame static outlier mechanism ([diag_d_frame_metrics.csv](../../output/graduation/diag_d/diag_d_frame_metrics.csv))**: Normal-cadence static frames (`dt_prev_ms <= 35 ms`) mostly maintain `fpr95_d2_bg_sp = 0.000–0.024`. Virtually all `fpr95 > 0.25` static spikes (`13` frames) occur at `dt_prev_ms = 60.4–90.7 ms` skipped-RGB intervals paired with large camera rotation or large predicted ego-flow (`12` frames have `|fo| = 3.87–7.34 px`, e.g., `idx=44`: `0.5106`, `idx=56`: `0.4332`, `idx=13`: `0.4280`, `idx=17`: `0.3924`, `idx=68`: `0.3781`; `idx=7` has `|fo| = 1.8348 px` alongside large predicted ego-flow `|fs| = 5.083 px`, `fpr95 = 0.9226`). Thus Phase 2 online $\Sigma_r$ should inflate angular/flow noise with `dt_prev` and camera angular speed (or skip large `dt_prev` pairs).
- **Ablation — Raw Dual-Branch Odometry (`raw_dual_branch_odom_sparse`)**: Without de-sawtoothing `/aft_mapped_to_init`, `Arm2` static median residual rises `0.7280 -> 1.7039 px`, `Arm2` `AUROC_within_dyn42` drops `0.7167 -> 0.6826` (`Arm3a` matches `0.6826`), `AUROC_global` drops `0.6915 -> 0.6429` (`Arm2`) / `0.6917 -> 0.6429` (`Arm3a`), and `Arm3a` `chi2_95` `fpr_stat42` jumps `0.1251 -> 0.3631`.
- **Sensitivity — Short `110 ms` LiDAR Window (`lidar_110ms_sparse`)**: Fewer valid pixels (`n_stat42_px = 87,429`, `n_dyn_inbox_px = 20,538`; per-frame `[463, 2,292.5, 4,550]`), `Arm2/Arm3a AUROC_global = 0.6948 / 0.6948` and `chi2_95` `fpr_stat42 = 0.1054` (even tighter static calibration than `300 ms`).

---

## 5. Per-Frame CPU Latency vs `P95 <= 20 ms` Target (`320×240`, 84 Frames)

| Configuration | `gray_grad` P50 / P95 | `flow` (Farneback) P50 / P95 | `depth_fill` (Voronoi) P50 / P95 | `ego_proj` P50 / P95 | `mahalanobis` P50 / P95 | **Total mean / P50 / P90 / P95 (ms)** | Track B `<= 20 ms` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `primary_default_threads` (`w=15, it=3`, `16` threads) | `0.19 / 0.20` | `16.49 / 16.67` | `3.23 / 3.50` | `4.21 / 5.30` | `1.86 / 2.02` | `25.05 / 26.06 / 26.86 / 27.35` | Miss (`+7.35 ms`) |
| `primary_single_thread` (`w=15, it=3`, `1` thread) | `0.19 / 0.21` | `14.51 / 14.59` | `3.05 / 3.14` | `1.41 / 5.04` | `1.69 / 1.78` | `21.86 / 20.89 / 22.41 / 25.82` | Miss (`+5.82 ms`) |
| `fast_preset_w11_it2_default_threads` (`w=11, it=2`) | `0.19 / 0.20` | `11.75 / 12.03` | `3.02 / 3.09` | `1.35 / 2.48` | `1.67 / 1.77` | **`18.31 / 18.01 / 18.94 / 19.20`** | **PASS (`19.20 <= 20`)** |

`fast_preset` maintains `sparse Arm2/Arm3a AUROC = 0.6810 / 0.6811` and `dense Arm3b AUROC = 0.6864` (only `~0.011` below `w=15, it=3`), confirming real-time CPU viability within Track B's 20 ms/frame P95 budget.

---

## 6. Gate Implications for `G15` / Ch.4 Design

1. **Required Phase 2 Online Guardrails Proven Here**: (i) De-sawtooth FAST-LIVO2 `/aft_mapped_to_init` dual-branch updates before finite-difference or SLERP ego-flow; (ii) add `dt_prev`- and angular-rate-scaled covariance to $\Sigma_r$ so skipped-frame pans do not violate nominal $\alpha$; (iii) pair ego-flow $D^2$ with ego-warped photometric L1 (`Arm2b`, highest `rec@fpr5 = 19.86%`) using the `fast_preset` (`P95 = 19.20 ms`) optical flow budget.
2. **Boundary on Unknown Dynamic Categories**: Because `derived_dynamic02.bag` contains only pedestrian YOLO boxes (which also include stationary pedestrians), cross-category unseen-object recall remains `not_measured` on offline M3DGR until self-collected multi-category data.
