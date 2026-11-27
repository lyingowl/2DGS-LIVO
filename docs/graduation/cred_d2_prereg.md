# CRED-D2 — Pre-registration: Class-Agnostic Dynamic Credibility Track B & Online SLAM Integration (Awaiting User Sign-Off)

- **Experiment ID**: `CRED-D2` (Phase 2 Integration Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Module D / Innovation I, Priority #2)
- **Architect Landing Note**: [cred_d2_landing.md](../arch/cred_d2_landing.md)
- **Dossier**: [CRED-D2/meta.md](../../research/experiments/closed/CRED-D2/meta.md)
- **Upstream Completed Rounds**: [cred_d1_prereg.md](cred_d1_prereg.md) · [cred_d1_report.md](cred_d1_report.md) · [cred_d1_checkpoint.md](../arch/cred_d1_checkpoint.md)
- **Date (UTC)**: 2026-11-26
- **Status / Authorization Gate (`protocol.md` §2a)**: **`planned` — AWAITING EXPLICIT USER CORE-EDIT & GPU AUTHORIZATION**. Pre-GPU preparation builds only pure-CPU [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) and [cred_d2_test.py](../../scripts/cred_d2_test.py) (`0` edits to core SLAM files, `0` GPU runs).

---

## 1. Goal & Hypotheses

- **Goal (`G15`)**: Validate Module D's class-agnostic spatiotemporal dynamic credibility estimator ([cred_dynamic.py](../../utils/cred_dynamic.py) wrapped by [cred_slam_adapter.py](../../utils/cred_slam_adapter.py)) across two strictly separated evaluation tracks:
  1. **Track B (Pure-CPU Class-Agnostic Dynamic Detection, zero target-class semantic prior)**: verify unseen non-pedestrian dynamic object detection, stationary-pedestrian false-positive suppression, and real-time CPU latency `P95 <= 20.0 ms` under pinned single-thread execution (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`, `cv2.setNumThreads(1)`).
  2. **Track A (Online 6 GB Laptop-Emulated GPU SLAM Mapping)**: verify whether wiring soft static posterior `q_hat` into photometric/depth loss weighting (`--cred_d2_loss_weight`) and scalar frame credibility `C_i` into Module B (`--cred_d2_feed_sched_b`) improves held-out static/dynamic NVS quality and reduces dynamic ghosting without violating online 6 GB VRAM or throughput budgets.
- **Hypotheses**:
  - **H-D2-B (Track B)**: Without any target-class semantic detector (`semantic_prior_strength = 0.0`), `fast_preset` (`winsize=11, iterations=2`, adaptive covariance + warped photometric L1 + causal 3-state log-odds) achieves unseen-category macro-F1 `>= 0.60` (sprint `>= 0.70`, `>= +0.08` over strongest class-agnostic baseline), known-pedestrian F1 `>= 0.75`, stationary-pedestrian FP pixel reduction **`>= 30%`** vs semantic-box/static-threshold baseline, and CPU latency **`P95 <= 20.0 ms/frame`** on `320×240`.
  - **H-D2-A (Track A)**: In online causal 1× ROS SLAM on Laptop-emulated RTX 3060 6 GB (`6144 MiB` cap), soft `q_hat` loss weighting + `/aft_mapped_to_init` de-sawtoothing reduces dynamic-region ghosting while preserving or improving held-out static PSNR (`drop <= 0.1 dB` on static/non-dynamic regions, positive paired gain on dynamic regions once dynamic bags are available) with median `iter/s >= 20` and peak VRAM `<= 3.0 GB`.

---

## 2. Strict Track Separation & Dataset Readiness Disclosure

Per [metrics_protocol.md §7](../metrics_protocol.md) and [goal_tree.md](../../research/goal_tree.md) (`G4`, `G13`, `G15`), **Track B and Track A are never conflated**, and dataset availability is recorded truthfully:

### 2.1 Track B — Class-Agnostic Dynamic Generalization (Pure CPU, Zero Target-Class Semantic Prior)
- **Frozen local D02 diagnostic fixture (available now)**: `output/graduation/diag_d/d02_eval_pairs.npz` (`84` M3DGR D02 keyframes, `320×240`). Used for `CRED-D2` CPU adapter regression & pinned 1-thread latency verification (`scripts/cred_d2_test.py`). Because its post-hoc boxes cover pedestrians only (including stationary pedestrians and box gaps), it **cannot** satisfy unseen-category macro-F1.
- **Self-collected unknown-category Track B sequences (currently `not_measured`)**: `4–6` unseen dynamic category sequences (e.g., rolling chairs, pushed boxes/carts, waving boards, moving luggage; `300–500` pixel-annotated evaluation frames) have **not yet been captured/mounted**. Until captured and frozen with an immutable manifest, **unseen-category macro-F1 and cross-category baseline margins remain strictly `not_measured`** (never extrapolated from pedestrian D02 or static Oxford-Spires).
- **Zero-semantic isolation invariant**: `semantic_prior_strength` MUST remain `0.0` across all Track B arms; post-hoc annotation masks enter evaluation scripts only.

### 2.2 Track A — Online 6 GB Laptop-Emulated GPU SLAM Integration (Awaiting User Sign-Off + Dynamic Bag Readiness)
- **D01 / D02 derived external bags (currently unavailable on local disk)**:
  - Derived M3DGR Dynamic01/Dynamic02 bags and frozen split manifests (`output/s6_iso/derived_w1.bag`, `output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`) reside on the **unmounted external archive `/media/zcyf/新加卷`** (verified unmounted on this host).
  - Raw `Dynamic01.bag` (`FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`) is also not present in the current host workspace path; therefore online dynamic Track A runs await **either** mounting `/media/zcyf/新加卷` **or** regenerating a manifest-pinned derived replay from the user's `Dynamic01.bag` / `Dynamic02.bag` archive.
- **Local Oxford-Spires replay (`360 s`, static-dominant)**: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` + `official_cam0_split.json` exist locally. Oxford has **no dynamic motion labels** (`goal_tree.md` `G4`: "Oxford has no motion labels -> cannot extend"), so any Oxford GPU run with `CRED-D2` ON serves strictly as a **static-scene non-regression & runtime-overhead sanity check** (verifying zero static degradation, `P95 <= 20 ms` CPU ingest budget, `iter/s >= 20`, VRAM `<= 3.0 GB`, `0` test leaks) — **never** as a dynamic-effectiveness claim.
- **No post-replay offline training**: Online main metrics are evaluated strictly at terminal replay time without extra post-bag refinement (`metrics_protocol.md` §7).

---

## 3. Experimental Arms (Pre-Registered)

### 3.1 Pre-GPU CPU Gate (Executed Now, 0 GPU, 0 Core Edits)
- `scripts/cred_d2_test.py`:
  1. `mode='off'` exact passthrough parity & `< 0.1 ms` call overhead;
  2. Synthetic keyframe + sparse LiDAR `(N, 3)` z-buffer sequence -> `q_hat` / `states` / `C_i` / `ForgettingAwareReplayPool` + `ThreeTierBudgetScheduler` handoff + empty/inf depth fallback;
  3. 4-thread concurrent `RLock` stress test;
  4. Real `320×240` D02 (`84` frames) pinned 1-thread CPU latency **`P95 <= 20.0 ms`**;
  5. AST check (`max_fn_len <= 150`, `0` torch/CUDA/ROS imports, `0` `CRED-D2` modifications in core SLAM files).

### 3.2 Track B Arms (Pure CPU, Zero Semantic Prior — Upon Unknown-Category Sequence Capture)
| Arm | Configuration | Purpose |
| --- | --- | --- |
| **`Arm D0_ClassAgnosticBase`** | `mode='adaptive_cov_only'` or residual/flow baseline (no temporal 3-state fusion) | Class-agnostic baseline denominator |
| **`Arm D1_SemanticRef`** *(reference only)* | Frozen pedestrian-only YOLO detector (if applicable) | Demonstrates stationary-pedestrian FP failure & unseen-category miss |
| **`Arm D2_CredD2_Fast`** | `SlamCredibilityAdapter(mode='fast_preset', pin_cv2_single_thread=True, semantic_prior_strength=0.0)` | Primary Module D Track B candidate (`P95 <= 20 ms`) |
| **`Arm D3_CredD2_Full`** | `SlamCredibilityAdapter(mode='full', pin_cv2_single_thread=True, semantic_prior_strength=0.0)` | High-accuracy ablation (`w=15, it=3`) |

### 3.3 Track A Paired GPU Arms (Upon User Core-Edit/GPU Sign-Off & Bag Readiness)
All Track A GPU runs execute under the Laptop RTX 3060 6 GB emulation profile (`6144 MiB` hard VRAM cap, identical seed/guard/workcopy, private loopback `roscore`):
| Arm | Flags (`[CRED-D2, experimental]`) | Purpose |
| --- | --- | --- |
| **`Arm A0 (cred_off)`** | `--cred_d2_mode off` | Exact baseline control (zero overhead, bit-identical to pre-wiring path) |
| **`Arm A1 (cred_loss)`** | `--cred_d2_mode fast_preset --cred_d2_odom_desawtooth --cred_d2_loss_weight --cred_d2_soft_floor 0.05` | Isolate Module D soft posterior loss weighting + odom de-sawtoothing |
| **`Arm A2 (cred_plus_b)`** *(optional after A1 + `SCHED-B2`)* | `A1` + `--cred_d2_feed_sched_b` + `SCHED-B2` flags | Measure `D + B` scalar `C_i` handoff synergy (bridges to `G17`) |

---

## 4. Metrics & Pass Criteria

### Track B Pass Criteria (`G15` — Class-Agnostic Dynamic Detection, Pure CPU)
1. **Unseen dynamic categories** (without target-class semantic prior): macro-F1 **`>= 0.60`** (sprint `>= 0.70`) AND **`>= +0.08`** over strongest class-agnostic baseline *(currently `not_measured` awaiting captured sequences)*.
2. **Known pedestrian category**: F1 **`>= 0.75`** (sprint `>= 0.80`) *(post-hoc D02 box proxy cannot substitute for pixel-accurate dynamic masks)*.
3. **Stationary-pedestrian FP reduction**: **`>= 30%`** fewer false-positive dynamic pixels on stationary pedestrians vs semantic-box baseline (`CRED-D1` diagnostic proxy already measured `0.00%–14.45%` on D02 stationary frames `uid=99, 195, 308, 314, 316`).
4. **CPU real-time latency**: pinned 1-thread `320×240` end-to-end **`P95 <= 20.0 ms/frame`** (verified locally on D02 in `scripts/cred_d2_test.py`).

### Track A Pass Criteria (Online 6 GB Laptop-Emulated GPU SLAM)
1. **Static non-regression**: On static regions (and Oxford static sanity run), held-out PSNR drop **`<= 0.10 dB`** vs paired `Arm A0` (`--cred_d2_mode off`).
2. **Dynamic mapping improvement** (once D01/D02 derived bags are mounted/regenerated, `>= 3` seeds for final claim per `G4`/`G17`): paired dynamic-region PSNR/SSIM diff `> 0` with CI excluding `0` and post-occlusion ghost reduction.
3. **Efficiency & isolation**: Median **`iter/s >= 20`** (`P10 >= 15`), peak VRAM **`<= 3.0 GB`** under `6144 MiB` Laptop cap, `0` held-out test-frame leakage (`b1_leak_watchdog == 0`), and `mode='off'` exact passthrough.

---

## 5. Resource Budget & Stop Rules

- **Pre-GPU CPU Prep Budget**: `<= 5 min` pure CPU (`CUDA_VISIBLE_DEVICES=""`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`), `0` core SLAM edits, `0` GPU.
- **Future Track A Pilot GPU Budget (awaiting user sign-off)**: `2 × <= 480 s` train + `2 × <= 180 s` NVS eval (`<= 25 min` total wall clock on Laptop-emulated 6 GB GPU).
- **Hard Stop Rules**:
  1. `mode='off'` passthrough fails parity or adds measurable overhead (`> 0.1 ms/call`) or mutates `cv2` thread count;
  2. Pinned 1-thread CPU `P95 > 20.0 ms/frame` on `320×240`;
  3. Any `torch`/CUDA/ROS import or function `> 150` lines in `utils/cred_slam_adapter.py`;
  4. Any test-frame leakage (`> 0` events) into `TemporalCredibilityMap` or training pool;
  5. During future GPU runs: peak VRAM `> 4.5 GB` / OOM or `Arm A1` median `iter/s` drops `> 15%` vs `Arm A0`.
- **Governance Rule (`protocol.md` §2a)**: **This pre-GPU round stops after delivering the landing note, preregistration, dossier (`planned`), pure-CPU adapter, and passing CPU test suite. Zero edits to core SLAM files and zero GPU runs occur until explicit user authorization.**
