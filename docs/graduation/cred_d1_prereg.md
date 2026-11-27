# CRED-D1 — Approved Pure-CPU Pre-registration

- **Experiment ID**: `CRED-D1` (Phase 2 Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Module D / Innovation I)
- **Architect Landing**: [cred_d1_landing.md](../arch/cred_d1_landing.md)
- **Date (UTC)**: 2026-11-24
- **Resource & Isolation Contract**: Standalone module `utils/cred_dynamic.py` (`<= 150` lines/fn, `0` `torch`/CUDA/ROS imports) + pure-CPU unit suite `scripts/cred_d1_test.py` + pure-CPU 5-arm benchmark on frozen `d02_eval_pairs.npz` (`<= 15 min`, `CUDA_VISIBLE_DEVICES=""`, **0 GPU, 0 ROS master, 0 core SLAM code changes**).

---

## 1. Research Questions (Grounded in `DIAG-D`)

1. **Mathematical & statistical calibration**: Does `utils/cred_dynamic.py` satisfy exact $J_d = \partial \mathbf f_s / \partial D$ matching central finite differences (`< 1e-4`), nominal $\chi^2_2$ empirical FPR (`~0.05` at $\tau = 5.9915$ under Gaussian residuals), causal dual-branch `/aft_mapped_to_init` de-sawtoothing (`dt <= 25 ms` filtering), adaptive $\Sigma_r(\Delta t, \Delta\theta)$ monotonicity, and §4.2 soft-posterior risk consistency bound $|\mathbb{E}[\hat q\ell] - \mathbb{E}[S\ell]| \le M \mathbb{E}|\hat q - q|$?
2. **Adaptive noise & multimodal photometric complementarity (zero semantic inputs)**: Under frozen pre-registered physics defaults on `output/graduation/diag_d/d02_eval_pairs.npz` (`84` keyframes, `320×240`), does adding `dt_prev`- and angular-rate-scaled flow noise ($\sigma_f(\Delta t, \Delta\theta)$), ego-warped photometric L1 fusion (`Arm2b` complementarity), and causal ego-warped 3-state temporal log-odds filtering reduce static false-positive tail inflation (`stat42` $\chi^2_{95}$ FPR `0.1251` sparse / `0.1679` dense in `DIAG-D`) while improving global and dynamic-frame separability (`AUROC`, `F1`, `Rec@FPR5`) over `C1_DiagD_MahalanobisPrior` without touching any YOLO semantic box?
3. **Real-time CPU budget (`Track B <= 20 ms P95`)**: Under `fast_preset` (`winsize=11, iterations=2`), does the full spatiotemporal pipeline (`C5_FastPreset_TemporalCred`: grayscale + Sobel + Farneback + Voronoi + ego-flow/$J_d$ + adaptive $D^2$ + warp-photo + temporal log-odds + 3-state emission) keep per-frame CPU latency **`P95 <= 20.0 ms`**?

---

## 2. Frozen Dataset & Strict Semantic Isolation

- **Input fixture (read-only)**: `output/graduation/diag_d/d02_eval_pairs.npz` (`84` admitted M3DGR D02 keyframes: `42 ready` with pedestrian YOLO boxes + `42 ready_empty` zero-box static frames, matching MD5 and de-sawtoothed `w2c` poses verified in [diag_d_review.md](diag_d_review.md)).
- **Evaluation denominators**:
  - `sparse_lidar`: **`385,754`** pixels (`175,665` `stat42` + `171,157` `dyn42_outbox` + `38,932` `dyn42_inbox`).
  - `dense_voronoi_full`: **`6,374,465`** pixels (`3,175,058` `stat42` + `2,444,608` `dyn42_outbox` + `754,799` `dyn42_inbox`).
- **Strict isolation**: `box_masks` and `box_counts` enter ONLY post-hoc `evaluate_*` routines; `Arm C1..C5` run purely on `(imgs_curr, imgs_prev, depth_300ms, w2c_curr, w2c_prev, curr_ns, prev_ns, K)`. All detector hyperparameters are fixed pre-registration defaults (zero supervised grid search on D02 dynamic boxes).

---

## 3. Method Formulation (`utils/cred_dynamic.py`)

1. **Causal De-sawtooth Filter (`OdomDeSawtoothFilter`)**: Drops paired second-branch odometry messages arriving within `dt_ms <= 25.0 ms` of the last accepted pose (`DIAG-D` cut `d2` jitter `16.79 -> 4.77 mm`).
2. **Adaptive Flow Covariance**: Computes relative rotation angle $\Delta\theta = \arccos(\text{clip}((\mathrm{tr}(R_{\text{rel}})-1)/2, -1, 1))$ and time gap $\Delta t_{\text{ms}}$, inflating
   $$\sigma_f(\Delta t, \Delta\theta) = \sqrt{\sigma_{f0}^2 + \left(c_{\Delta t} \max\!\left(0, \frac{\Delta t}{\Delta t_{\text{nom}}} - 1\right)\right)^2 + \left(c_\omega \bar f \Delta\theta\right)^2}$$
   with defaults $\sigma_{f0}=1.0\text{ px}$, $\Delta t_{\text{nom}}=33.0\text{ ms}$, $c_{\Delta t}=0.8\text{ px}$, $c_\omega=0.22$, plus Voronoi distance noise $\sigma_d(d_{\text{vor}}) = \sqrt{\sigma_{d0}^2 + (0.02\,d_{\text{vor}})^2}$.
3. **Multimodal Ego-Flow + Warped Photometric Static Likelihood**:
   - Flow static likelihood: $p_{\text{flow}} = \exp(-0.5 D^2)$ with $D^2 = \mathbf r^\top \Sigma_r^{-1} \mathbf r$.
   - Ego-warped photometric L1 likelihood: $e_{\text{photo}} = |I_t - \mathrm{warp}(I_{t-1}, \mathbf f_s)|_1$, normalized scale $s_p = \sigma_{\text{photo}} + k_g \|\nabla I_t\|_2$ ($\sigma_{\text{photo}}=10.0, k_g=40.0$), $p_{\text{photo}} = \exp(-0.5 (e_{\text{photo}} / s_p)^2)$ when inside warped FoV (neutral $0.5$ outside FoV).
   - Combined static observation probability: $\log p_{\text{obs}} = w_f \log p_{\text{flow}} + w_p \log p_{\text{photo}}$ (`w_flow=0.65, w_photo=0.35`, clipped to `[1e-4, 1 - 1e-4]`).
4. **Causal Ego-Warped 3-State Log-Odds Filter (`TemporalCredibilityMap`)**:
   - Propagates prior $L_{t-1}$ from `_prev_w2c` to current frame via `compute_ego_remap_coords` (`cv2.remap`, out-of-view reset to $0$), decaying exponentially with inter-keyframe gap $\lambda_{\text{eff}} = 0.65^{\max(1.0, \Delta t_{\text{kf,ms}} / \tau_{\text{ms}})}$ ($\tau_{\text{ms}} = 1500.0\text{ ms}$, giving $[0.345, 0.650]$ across D02's `1.462–3.701 s` keyframe gaps): $L_t = \mathrm{clip}(\lambda_{\text{eff}} L_{\text{warped}} + \log\frac{p_{\text{obs}}}{1 - p_{\text{obs}}}, -4, 4)$.
   - Soft static posterior $\hat q_t = \sigma(L_t) \in (0, 1)$; discrete 3-state map `STATE_STATIC` ($\hat q_t \ge 0.70$), `STATE_UNCERTAIN` ($0.30 < \hat q_t < 0.70$), `STATE_DYNAMIC` ($\hat q_t \le 0.30$); scalar frame credibility $C_i = \mathrm{mean}(\hat q_t[\text{valid}])$ for Module B (`SCHED`).

---

## 4. 5 Ablation Arms (Zero Semantic Prior)

1. **`C1_DiagD_MahalanobisPrior`**: Anchor (`sigma_f=1.0`, constant `sigma_d=0.15 m`, `w=15, it=3`).
2. **`C2_AdaptiveCov_Chi2`**: `C1` + `sigma_f(dt_ms, dtheta)` + Voronoi `sigma_d(d_vor)` (`w=15, it=3`).
3. **`C3_AdaptiveCov_Plus_WarpPhoto`**: `C2` + multimodal `w_flow/w_photo` fusion (`w=15, it=3`).
4. **`C4_TemporalCredibility_3State`**: `C3` + causal ego-warped log-odds temporal filter + 3-state map (`w=15, it=3`).
5. **`C5_FastPreset_TemporalCred`**: `C4` with `fast_preset` (`w=11, it=2`) + full per-frame CPU timing benchmark.

---

## 5. Stop Rules, Budget & Epistemic Boundary

- **Stop rules**: Abort if (i) `C1` diverges from `DIAG-D` `Arm3a` (`0.6917` sparse AUROC / `0.1251` `fpr_stat42`) by `> 1e-4` (runtime check allows `< 2e-4`; actual measured drift `<= 1.71e-5`), (ii) any function in `utils/cred_dynamic.py` exceeds `150` lines or imports `torch`/CUDA/ROS, (iii) any core SLAM file changes, or (iv) `C5_FastPreset_TemporalCred` P95 exceeds `20.0 ms/frame`.
- **CPU budget**: `<= 15 min` total wall clock (`0 GPU`).
- **Epistemic boundary**: `d02_eval_pairs.npz` evaluates against D02 pedestrian YOLO bounding boxes (which include stationary pedestrians and box background gaps). Unseen non-pedestrian dynamic object macro-F1 (boxes/chairs/carts) and real GPU online SLAM PSNR/SSIM/LPIPS remain **`not_measured`** until `CRED-D2` and self-collected Track B evaluation.
