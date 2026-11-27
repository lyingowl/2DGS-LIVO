# CRED-D1 Report — Module-D Spatiotemporal Credibility Implementation, Unit Invariants & 5-Arm Frozen CPU Benchmark

- **Experiment ID**: `CRED-D1` (Phase 2 Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Innovation I / Module D)
- **Pre-registration**: [cred_d1_prereg.md](cred_d1_prereg.md)
- **Architect Landing / Checkpoint**: [cred_d1_landing.md](../arch/cred_d1_landing.md) | [cred_d1_checkpoint.md](../arch/cred_d1_checkpoint.md)
- **Implementation**: [utils/cred_dynamic.py](../../utils/cred_dynamic.py) (`max_fn_len = 105 <= 150`, `0` `torch`/CUDA/ROS imports, `0` core SLAM edits)
- **Unit Suite**: [scripts/cred_d1_test.py](../../scripts/cred_d1_test.py) (`6/6` PASS)
- **Benchmark Script & Outputs**: [run_cred_d1_bench.py](../../output/graduation/cred_d1/run_cred_d1_bench.py) (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=""`, `cv2.setNumThreads(1)` timed, `wall = 14.987 s`, exit `0`):
  - [cred_d1_results.json](../../output/graduation/cred_d1/cred_d1_results.json) (schema `cred-d1-results-v1`)
  - [cred_d1_arm_comparison.csv](../../output/graduation/cred_d1/cred_d1_arm_comparison.csv)
  - [cred_d1_frame_metrics.csv](../../output/graduation/cred_d1/cred_d1_frame_metrics.csv)

---

## 1. Executive Summary

`CRED-D1` promoted `DIAG-D`'s validated physical findings into the standalone CPU Module D library [utils/cred_dynamic.py](../../utils/cred_dynamic.py) (`train_slam.py` `Δ lines = 0`, `Δ flags = 0`), passed all 6 unit/mathematical invariant tests, anchored bit-close (`< 1e-4`) to `DIAG-D` `Arm3a` on frozen M3DGR D02 (`84` frames, `320×240`), and evaluated 5 zero-semantic ablation arms (`C1..C5`):

1. **Exact `DIAG-D` anchor (`C1_DiagD_MahalanobisPrior`)**: Reproduces `sparse_lidar` `AUROC_global = 0.6917` (`diff = 6.9e-6`), `AUROC_within_dyn42 = 0.7167`, nominal $\chi^2_{2,0.95}$ `fpr_stat42 = 0.1251` (`diff = 1.71e-5` vs `diag_d_results.json`, plus `dense_voronoi_full` `0.6978` / `0.7343` / `0.1679`), clearing both the strict `<= 1e-4` preregistration tolerance and the `< 2e-4` runtime assert.
2. **Adaptive `dt_prev` + angular-rate covariance cuts static tail false alarms by `> 36%` (`C2`)**: Without touching any semantic box, `compute_adaptive_sigma_f` + Voronoi distance noise drops static $\chi^2_{95}$ FPR from **`0.1251 -> 0.0795` (`-36.44%` full precision sparse)** and **`0.1679 -> 0.1070` (`-36.29%` full precision dense)**, collapses `stat42` P95 $D^2$ from `35.66 -> 9.99` (sparse) / `46.35 -> 12.39` (dense), reduces high-pan outlier `uid=128` (`dt=80.53 ms`) background FPR from `0.8508 -> 0.1270` (**`-85.1%`**), raises `AUROC_global` **`0.6917 -> 0.7141`** (sparse) / **`0.6978 -> 0.7249`** (dense), and **nearly doubles `at_stat42_fpr05` recall** (`0.1068 -> 0.2112` sparse; `0.0918 -> 0.1894` dense).
3. **Ego-warped photometric complementarity & causal 3-state filter (`C3` & `C4`)**: Fusing `Arm2b` warped photometric L1 (`C3`) boosts sparse `AUROC_global = 0.7205` (`0.7312` dense) and `at_fpr05_recall = 0.2467` (`F1_global = 0.3077`). Adding causal ego-warped log-odds temporal accumulation (`C4`, warping from `_prev_w2c` with time-gap decay `0.65 ** max(1.0, dt_kf_ms / 1500.0)` over `[0.345, 0.650]`) reaches **`AUROC_global = 0.7231`**, **`at_fpr05_recall = 0.2771` (`2.59x` vs `C1`)**, **`at_fpr05_f1_global = 0.3311` (`2.19x` vs `C1`)**, nominal `STATE_DYNAMIC` `F1 = 0.3452 / 0.4347` (`stat42 FPR = 0.1043 < C1 0.1251`), and covers **`78.39%`** of static sparse pixels as `STATE_STATIC` (`57.27%` in `C1`). Note that on `d02_eval_pairs.npz`, keyframes sit **`1.462–3.701 s`** apart, so `C4` slightly dips on `within_dyn42` AUROC (`0.7291 -> 0.7152`) compared to single-frame `C3` across multi-second foreground displacement.
4. **Track B CPU latency target met with `4.56 ms` margin (`C5_FastPreset_TemporalCred`)**: Using `fast_preset` (`w=11, it=2`), SE(3) transpose inverse, 1D Voronoi indexing, and pinned single-thread OpenBLAS/OpenCV (`OMP=1, OPENBLAS=1, cv2=1`, eliminating 16-thread fork contention on `320×240`), end-to-end 3-state credibility estimation runs at **`mean = 14.01 ms`, `P50 = 13.71 ms`, `P90 = 15.18 ms`, `P95 = 15.44 ms/frame`** (`<= 20.0 ms` Track B target PASS), while maintaining `AUROC_global = 0.7131`, `at_fpr05_recall = 0.2630`, and scalar frame credibility $C_i$ (`stat42_mean = 0.7534` vs `dyn42_mean = 0.7055`) for Module B (`SCHED`).
5. **Epistemic boundary**: All predictions on `d02_eval_pairs.npz` are strictly zero-semantic and evaluated post-hoc against D02 pedestrian YOLO boxes (containing stationary pedestrians and rectangular background gaps). Cross-category unseen-object macro-F1 and online 2DGS GPU mapping PSNR/ghost reduction remain **`not_measured`** until self-collected Track B sequences and `CRED-D2`.

---

## 2. Unit & Invariant Test Results (`scripts/cred_d1_test.py`)

Command: `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/cred_d1_test.py` (exit `0`):

| Test Case | Verified Invariants | Observed Result |
| --- | --- | --- |
| `test_zero_cuda_ros_imports` | `utils/cred_dynamic.py` has 0 `torch`/CUDA/ROS imports; AST max fn length `<= 150` | PASS (`max_fn_len = 105`) |
| `test_odom_desawtooth_filter` | Causal `dt <= 25 ms` paired dual-branch filtering + thread lock + reset | PASS (`4 accepted, 4 rejected`) |
| `test_depth_jacobian_fd_and_chi2_calibration` | Analytic $J_d$ vs central FD (`eps=1e-2`) `< 1e-4`; 50k Gaussian MC `fpr95 ~ 0.05` & `E[p_flow] ~ 0.5` | PASS (`fd_err = 5.94e-05`, `fpr95 = 0.0493`) |
| `test_adaptive_covariance_monotonicity` | $\sigma_f(\Delta t, \Delta\theta)$ strictly constant `<= 33 ms`, monotonically increasing with `dt_ms` & `dtheta` | PASS (`1.000 -> 1.609 / 2.242 -> 2.572 px`) |
| `test_soft_posterior_risk_consistency_bound` | Exact §4.2 inequality $\|\mathbb E[\hat q\ell]-\mathbb E[q\ell]\|\le M\,\mathbb E\|\hat q-q\|$ (`10k` samples) | PASS (`0.00072 <= 0.15879`) |
| `test_three_state_temporal_filter_hysteresis_and_rlock` | Ego-warped log-odds `STATE_STATIC/DYNAMIC` separation, valid scalar $C_i \in (0,1)$, 4-thread `RLock` stress | PASS (`C1 = 0.489`) |

---

## 3. 5-Arm Zero-Semantic D02 Ablation Comparison (`84` Frames)

### 3.1 `sparse_lidar` Denominator (`385,754` Exact LiDAR Pixels: `175,665 stat42` + `171,157 dyn42_outbox` + `38,932 dyn42_inbox`)

| Arm (Zero Semantic Prior) | `stat42` `P50 / P95` | `auroc_global` | `auroc_dyn42` | `Rec@FPR5` | `F1_g / F1_d @FPR5` | `BestF1 g / d` | Nominal Op `fpr_s42 / fpr_do / Rec / F1_g / F1_d` | `stat42` `% STATIC` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `C1_DiagD_MahalanobisPrior` | `0.5265 / 35.6609` | `0.6917` | `0.7167` | `0.1068` | `0.1511 / 0.1798` | `0.3217 / 0.4435` | `0.1251 / 0.0930 / 0.3583 / 0.3073 / 0.4055` | `57.27%` |
| `C2_AdaptiveCov_Chi2` | `0.3163 / 9.9944` | `0.7141` | `0.7283` | `0.2112` | `0.2739 / 0.3209` | **`0.3516 / 0.4698`** | **`0.0795 / 0.0512`** `/ 0.2992 / 0.3177 / 0.3925` | `68.42%` |
| `C3_AdaptiveCov_Plus_WarpPhoto` | `0.1397 / 3.4392` | `0.7205` | **`0.7291`** | `0.2467` | `0.3077 / 0.3581` | `0.3502 / 0.4642` | `—` | `70.17%` |
| `C4_TemporalCredibility_3State` | `0.0501 / 0.9315` | **`0.7231`** | `0.7152` | **`0.2771`** | **`0.3311 / 0.3827`** | `0.3451 / 0.4380` | `0.1043 / 0.0955 /` **`0.3943 / 0.3452 / 0.4347`** | **`78.39%`** |
| `C5_FastPreset_TemporalCred` | `0.0555 / 0.9452` | `0.7131` | `0.7072` | `0.2630` | `0.3187 / 0.3691` | `0.3343 / 0.4293` | `0.1155 / 0.1013 / 0.3921 / 0.3325 / 0.4268` | `76.52%` |

### 3.2 `dense_voronoi_full` Denominator (`6,374,466` Voronoi-Filled Pixels: `3,175,058 stat42` + `2,444,608 dyn42_outbox` + `754,800 dyn42_inbox`)

| Arm (Zero Semantic Prior) | `stat42` `P50 / P95` | `auroc_global` | `auroc_dyn42` | `Rec@FPR5` | `F1_g / F1_d @FPR5` | `BestF1 g / d` | Nominal Op `fpr_s42 / fpr_do / Rec / F1_g / F1_d` | `stat42` `% STATIC` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `C1_DiagD_MahalanobisPrior` | `0.7464 / 46.3531` | `0.6978` | `0.7343` | `0.0918` | `0.1346 / 0.1592` | `0.3436 / 0.5120` | `0.1679 / 0.1079 / 0.3974 / 0.3240 / 0.4550` | `49.00%` |
| `C2_AdaptiveCov_Chi2` | `0.3986 / 12.3866` | `0.7249` | `0.7475` | `0.1894` | `0.2567 / 0.2994` | **`0.3665 / 0.5256`** | **`0.1070 / 0.0609`** `/ 0.3244 / 0.3290 / 0.4264` | `61.95%` |
| `C3_AdaptiveCov_Plus_WarpPhoto` | `0.1767 / 4.2082` | **`0.7312`** | **`0.7483`** | `0.2207` | `0.2901 / 0.3367` | `0.3655 / 0.5230` | `—` | `64.47%` |
| `C4_TemporalCredibility_3State` | `0.0692 / 0.9685` | `0.7190` | `0.7218` | **`0.2394`** | **`0.3066 / 0.3543`** | `0.3568 / 0.4836` | `0.1339 / 0.1052 /` **`0.4134 / 0.3568 / 0.4714`** | **`73.81%`** |
| `C5_FastPreset_TemporalCred` | `0.0771 / 0.9726` | `0.7084` | `0.7133` | `0.2346` | `0.3018 / 0.3490` | `0.3447 / 0.4746` | `0.1466 / 0.1122 / 0.4123 / 0.3447 / 0.4644` | `71.82%` |

*Note*: `densify_depth_voronoi` matches `run_diag_d.py` with `0` pixel diffs across all `84` frames; the net `+1` pixel inside `dense_voronoi_full` `dyn42_inbox` (`754,800` vs `754,799` in `cred_d1_prereg.md`) stems solely from `float32` vs `float64` ego-flow FoV boundary rounding (`-1` px at `x=319` on `uid=38`, `+2` px at `x=3` on `uid=55`), keeping all `C1` metrics identical within `<= 1.71e-5`. Scalar frame credibility $C_i$ under `C5_FastPreset_TemporalCred`: `stat42_mean = 0.7534`, `dyn42_mean = 0.7055`, `[0.1771, 0.9759]` (`C4`: `0.7681` vs `0.7125`).

### 3.3 Frame-Level Audit: Stationary vs Actively Moving Pedestrians (`sparse_lidar`)

- **Stationary pedestrians preserved (`uid = 99, 195, 308, 314, 316`)**: Where semantic detectors trigger false positives (`A-02` `46%` failure mode), `C5_FastPreset_TemporalCred` classifies `STATE_DYNAMIC` on only **`0.00%` (`uid=316`)**, **`0.36%` (`uid=314`)**, **`1.03%` (`uid=195`)**, **`1.33%` (`uid=99`)**, and **`14.45%` (`uid=308`)** of inside-box pixels (`frame_cred_c = 0.7626–0.9316`).
- **Actively moving pedestrians & pan-spike suppression (`uid = 128, 133, 137, 146, 246, 255`)**: On skipped-RGB pan outlier `uid=128` (`dt=80.53 ms`), `C2` adaptive covariance cuts background FPR **`0.8508 -> 0.1270` (`-85.1%`)** while keeping `uid=133, 137, 255, 128` inside-box `STATE_DYNAMIC` recall at **`66.3%–77.8%`** (`C5`) and `dt >= 70 ms` background `c5_dyn_bg_sp` at **`1.61%–4.27%`** (`uid=246` `70.759 ms`; `uid=137, 146, 255` `80.5–81.1 ms`).

---

## 4. Per-Frame CPU Latency Breakdown (`C5_FastPreset_TemporalCred`, `320×240`, `84` Frames)

Thread policy: `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `cv2.setNumThreads(1)` (pinned single-thread execution prevents OpenBLAS/OpenCV 16-thread contention on `320×240`, yielding `mean = 14.01 ms`, `P95 = 15.44 ms` in `cred_d1_results.json` and `mean = 13.72 ms`, `P95 = 15.16 ms` in `REV-CRED-D1`'s independent re-run; diagnostic unpinned 16-thread run `task-864` under load average `3.29` measured `P95 = 22.95 ms`):

| Stage (`utils/cred_dynamic.py`) | `mean` (ms) | `P50` (ms) | `P90` (ms) | `P95` (ms) | `max` (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gray_grad` | `0.15` | `0.14` | `0.15` | `0.22` | `0.34` |
| `flow` (Farneback `w=11, it=2`) | `8.87` | `8.68` | `9.65` | `10.02` | `14.63` |
| `depth_fill` (Voronoi 1D) | `1.46` | `1.46` | `1.59` | `1.65` | `1.69` |
| `ego_proj` (`float32` + SE3 inv) | `0.71` | `0.71` | `0.79` | `0.87` | `0.95` |
| `cred_fusion_temporal` | `2.82` | `2.80` | `3.27` | `3.37` | `3.72` |
| **Total End-to-End** | **`14.01`** | **`13.71`** | **`15.18`** | **`15.44`** | `20.27` |

Track B budget **`P95 <= 20.0 ms`**: **PASS (`15.44 ms <= 20.0 ms`, `4.56 ms` margin)**.

---

## 5. Next-Step Contract (`CRED-D2` Readiness)

`CRED-D1` clears all standalone Module-D accuracy, covariance-calibration, CPU speed, thread-safety, and zero-core-growth checks. Integration behind `[CRED-D2, experimental]` flags into `ros_bridge.py` / `train_slam.py` (`OdomDeSawtoothFilter` + `DynamicCredibilityEstimator` emitting per-frame masks & scalar $C_i$ for Module B) plus evaluation on unseen-category dynamic sequences (Track B) requires a separate Phase 2 GPU step card (`CRED-D2`) with user approval and pre-registration. Note for `CRED-D2`: pin `cv2.setNumThreads(1)` / single-thread OpenBLAS for the credibility worker thread so host training workers do not contend on `320×240` optical flow.
