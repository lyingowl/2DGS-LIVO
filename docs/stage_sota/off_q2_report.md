# OFF-Q2 report: single capacity control (400k → 800k) at fixed40

Date: 2026-11-10 (GPU run 03:14:37–03:30:33 UTC; evaluation 03:30:36–03:31:08 UTC; comparison 03:31:09 UTC)
Contract: `plan.md` §24, AUDIT09 approval (the user prompt takes precedence over Doc Editor synchronization)
Experiment root: `output/stage_sota/off_q2/`
Status: **single arm completed; four-node fixed-protocol evaluation completed; Q2-vs-Q1 comparison completed; post-run verification 18/18; Gemini independent review completed (`docs/stage_sota/off_q2_review.md`); report/derived-text errata applied; offline internal reference hard-sealed per user instruction; no OFF-Q3**

Verdict: **`capacity_increase_not_supported_negative_result`** — raising the cap from 400k to 800k did **not** improve the fixed OFF-Q1 protocol. Fixed40 full-frame mean PSNR fell by **1.231 dB** (19.4415 → 18.2108), background PSNR fell by **1.388 dB**, and strict background SSIM fell by **0.0345**. The 21 dB absolute target remains unmet (shortfall **2.789 dB**). The visual check shows no detail recovery: Q2 is softer on 28/40 fixed40 frames (mean Laplacian-variance ratio Q2/Q1 = 0.750), and the few sharper frames are not higher quality. This is a negative single-seed result under this fixed protocol; it does not prove that 400k is globally optimal or that capacity is irrelevant in other settings. Q1 and Q2 share seed 1, data order and the first logged cameras. The cap change alters the post-densification point count, gradient routing and prune/reset trajectory; these are **post-treatment mediating dynamics, not external confounders**. Under this fixed protocol the capacity intervention shows a negative result. The internal mediator decomposition is unknown, and run-to-run randomness was not tested; neither limitation overturns the observed single-arm negative result.

---

## 1. Contract, scope and guard

- One scientific attempt only, seed 1, from scratch; 30,000 effective optimizer updates; hard wall stop 2 h; snapshots at 5k/10k/20k/30k; necessary evaluation limited to the same four-node fixed protocol; no test-based best selection.
- No GPU smoke test, no sweep, no reduced-cap or reduced-resolution rerun, no Q1 rerun, no data rebuild, no bag re-scan, no production entry-point or root-source change.
- The only launch was PID 53968. The guard records `attempt=1`, `attempts_started=1`, `rerun=false`, `train_exit_code=0`, `eval_exit_code=0`, `compare_exit_code=0`, `state=completed` (`runs/off_q2_seed1/guard/launch.json`).
- Real wall times: training **955.45 s** (guard-observed 960.20 s, 15.92 min), evaluation **31.94 s** (internal 30.16 s), comparison **1.43 s**. The 2 h training and 30 min evaluation limits were not approached.
- No OOM, no NaN, no non-finite parameter, no hard stop, no `failure.json`, no `eval_failure.json`. The only console warning is the inherited harmless non-writable-NumPy-array warning when constructing the uint8 image tensor.
- The guard is re-entrant: a live training PID is detected and not duplicated; a stale attempt without an exit code is not silently rerun.

## 2. Reused OFF-Q1 artifacts

The prepared inputs were reused by path; the bag was not opened and Q1 was not rerun.

| item | value / path |
|---|---|
| train identities | **2,429** (source time `[0,140)`, valid RGB/pose) |
| fixed40 evaluation identities | **40** held-out identities |
| fit40 fitting diagnostic | **40** uniformly sampled train identities |
| LiDAR union | 17,131,055 raw → **451,286** after 0.05 m voxel dedup → **200,000** seed1 representatives |
| N1 birth rotation | `lidar_normal`; adoption **85.48%** (A=170,960, F=29,040, C=200,000, nan=0) |
| epochs | 30,000 / 2,429 = **12.35** (budget statistic, not proof of underfitting) |
| Q2 train manifest | symlink → `output/stage_sota/off_q1/inputs/train_manifest.json` |
| Q2 fixed40/fit40 manifests | symlinks → `output/stage_sota/off_q1/inputs/fixed40_manifest.json`, `fit40_manifest.json` |
| Q2 train images | symlink → `output/stage_sota/off_q1/inputs/train_images/` |
| Q2 LiDAR seed | symlink → `output/stage_sota/off_q1/inputs/lidar_union.npz` |
| Q2 stats / exclusions | symlinks → `prepare_stats.json`, `excluded_identities.json` |
| Q1 run/eval baselines | `output/stage_sota/off_q1/runs/off_q1_seed1/`, `output/stage_sota/off_q1/eval/` |

The first eight logged training cameras are identical to Q1: `739, 272, 2171, 1950, 1983, 2069, 1470, 1641`. The CPU gate independently recomputed the seed-1 epoch order from 2,429 identities and matched Q1's first logged iterations.

## 3. Single-key config diff and source reuse

The frozen config is a copy of the Q1 config with **one key changed**:

```diff
--- off_q1/inputs/frozen_config.json
+++ off_q2/inputs/frozen_config.json
@@ -32,7 +32,7 @@
   "opacity_reset_interval": 3000,
   "opacity_reset_value": 0.1,
   "percent_dense": 0.01,
-  "point_cap": 400000,
+  "point_cap": 800000,
```

All other keys are equal, including reset 0.10, cull 0.05, loss weights, normal-loss activation, all learning rates, SH schedule, densification schedule, snapshots, seed, 30k terminal iteration and 2,429 train count. The Q2 config file intentionally retains the inherited Q1 schema/creation metadata so that the config diff stays exactly one key; the Q2 run's own start time is in `config_used.json`.

The Q2 source is a copy of the Q1 frozen source. A byte comparison of **504 non-cache files** found exactly two changed files:

| file | readable diff | nature of change |
|---|---|---|
| `scripts/off_q1_train.py` | `output/stage_sota/off_q2/source/cap_wiring.diff` | capacity guard 400000 → 800000; hash metadata replaced by readable config/source records (OFF-Q2 forbids new hashes); schema/docstring labels Q2 |
| `utils/rgb_metrics.py` | `output/stage_sota/off_q2/source/hash_discipline.diff` | removes the new `mask_hash` computation from evaluation metadata; PSNR/SSE math and all metric values are unchanged |

All scientific modules other than the single cap-guard line in the train entry are byte-identical to Q1: `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`, `utils/loss_utils.py`, `scene/gs_n1_birth_rotation.py`, `scripts/off_q1_densify.py`, `scripts/off_q1_eval.py`, `scripts/off_q1_ros_stub.py`, `scene/cameras.py`, `utils/camera_utils.py`.

Source was made read-only after a readable path/size/mtime freeze record (`source/freeze_record.json`). After training/evaluation, all 504 files still had the recorded sizes and mtimes; no source changed during the run. No new source/config hash was computed.

## 4. CPU gate, capacity boundary, and VRAM estimate

`cpu_gate/cpu_gate.json`: **7/7 checks passed**.

| check | result |
|---|---|
| `config_single_key_diff` | only `point_cap` changed: 400000 → 800000 |
| `reused_inputs` | all non-config inputs are symlinks to Q1; 2,429/40/40 counts; 451,286 → 200,000 LiDAR seed equality |
| `source_reuse` | 504 files byte-compared; exactly the two readable diffs above |
| `epoch_sequence_reused` | seed-1 order deterministic; first logged Q1 cameras reproduced |
| `capacity_boundary_800k` | 400k-vs-800k truncation, exact 800k boundary, split two-cost parity, one-slot overflow, determinism all pass |
| `no_hash_in_executed_path` | no hashing call in the executed OFF-Q2 path; `rgb_metrics` made hash-free; `gaussian_model` diagnostic checksum branch is not executed (`optimizer.step()` direct, `_r3_map_lock` unset) |
| `vram_estimate_informational` | Q1 peak → naive linear projection and current free memory recorded; no GPU allocation |

Capacity-boundary evidence:

- Same candidate set with `existing=399,100` and 1,000 clone candidates: the old 400k cap selects 900 clones and ends at **400,000** (100 omitted); the 800k cap selects all 1,000 and ends at **400,100** (no cap hit).
- Exact 800k split boundary: `existing=799,900` + 100 split candidates, capacity 100 → 50 split parents (cost 100) → **800,000**, zero unused capacity.
- One-slot overflow: `existing=799,999` + 10 clones, capacity 1 → one clone selected, nine omitted, final **800,000**.
- Split parity: capacity 99 admits 49 parents (98 points), leaving one unused slot; it never selects 49.5 parents.
- Small capacity cases (7/13/100), tie priority and repeated allocation remain deterministic.

VRAM estimate and observed use:

| item | value |
|---|---:|
| Q1 torch peak allocated / reserved | 730.9 / 1,239.4 MB |
| naive linear projection to 800k (overhead-inclusive) | **1,470.9 / 2,494.3 MB** |
| GPU at Q2 launch | 6,144 MiB total, 905 MiB used, **5,009 MiB free** |
| actual Q2 torch peak allocated / reserved | **1,344.1 / 2,269.1 MB** |
| `nvidia-smi` monitor peak (includes desktop) | **2,752 MiB**; mean 2,506 MiB; peak GPU util 98% |
| OOM | none |

The linear projection is a resource note, not a guarantee; the actual tensor peak came in below the naive linear number because the Q1 peak contains fixed overhead.

## 5. Training result

`runs/off_q2_seed1/train_summary.json`; raw logs `train_log.jsonl`, `cap_events.jsonl`, `reset_events.jsonl`.

| metric | OFF-Q1 | OFF-Q2 |
|---|---:|---:|
| iterations requested / completed | 30,000 / 30,000 | 30,000 / **30,000** |
| effective optimizer updates | 30,000 | **30,000** |
| completed | true | **true** |
| hard-stop hit | false | **false** |
| training wall | 799.81 s | **955.45 s** (+155.64 s, +19.46%) |
| initial points | 200,000 | 200,000 |
| final points | 397,512 (99.38% of 400k) | **797,469** (99.68% of 800k) |
| max observed points | 398,231 | **797,576** |
| densify events | 146 | 146 |
| cap-hit events | **109** (first 2,000; last 15,000) | **11** (first 12,100; last 15,000) |
| omitted clone candidates | 2,045,851 | **158,087** |
| omitted split parents (inserted-point equivalent) | 530,498 (≈1,060,996) | **26,360 (52,720)** |
| capacity-unused total | 2,521,372 | **35,240,615** |
| prune totals opacity / world / union | 1,047,864 / 2,033 / 1,049,862 | **1,730,493 / 1,369 / 1,731,829** |
| screen prunes | 0 | 0 |
| resets | 9 (3000…27000), value 0.10 | **9 (3000…27000), value 0.10** |
| reset immediate `created_cull_lt_005` | 0 on all 9 | **0 on all 9** |
| last-1000 mean loss | 0.12434 | **0.13682** |
| N1 final adoption | 85.48% | 85.48% |

Point-count trajectory at the fixed nodes:

| node | Q1 n | Q2 n |
|---:|---:|---:|
| 5k | 396,798 | **560,344** |
| 10k | 397,167 | **527,224** |
| 20k | 397,512 | **797,469** |
| 30k | 397,512 | **797,469** |

The 10k point-count dip (560,344 → 527,224) is an **observation**; its possible association with the 9000-step reset recovery is an **unverified hypothesis**, not a confirmed reset-recovery effect. This run has no no-reset or altered-reset counterfactual, so the dip is not attributed to reset recovery as a verified mechanism. It is not a selection rule. The node timing relative to resets is the same as Q1 (5k is 2k after 3000; 10k is 1k after 9000; 20k is 2k after 18000; 30k is 3k after 27000).

### 5.1 Cap truncation

The 800k cap **was still binding late**: 11 cap-hit densify events between 12,100 and 15,000. At 12,100 the pre-insert count was 784,080, capacity 15,920, candidate cost 18,119; the event inserted to 800,000 and then opacity-pruned to 534,852. The 400k cap bound much earlier and far more often (109 hits from 2,000; 2.05M omitted clones and 530k omitted split parents).

Crucially, the 5k and 10k nodes are **before the first 800k cap hit** (12,100), yet Q2 is already worse there (see §7). This does not identify **800k cap truncation** as the explanation for those early nodes: the 800k cap did not bind there, so the early difference reflects the larger admitted candidate set and the changed post-densification trajectory relative to the 400k-capped Q1. The internal decomposition of that early difference is not identified here.

### 5.2 Prune and reset events

Q2 recorded 9 resets at 3000…27000 with `reset_value=0.10`; every row reports `created_cull_lt_005=0`. The first post-reset densify at 3100 is the largest transient:

| 3100 event | OFF-Q1 | OFF-Q2 |
|---|---:|---:|
| n before | 396,141 | 523,720 |
| n after insertion | 400,000 (cap) | 542,993 |
| opacity pruned | **96,011** | **157,080** |
| world pruned | 563 | 517 |
| union pruned | 96,543 | 157,569 |
| n after | 302,888 | 382,401 |
| cap hit at 3100 | yes | no |
| p5 before / after | 0.01185 / 0.06725 | 0.00967 / 0.06471 |
| p50 before / after | 0.12598 / 0.25222 | 0.10402 / 0.25685 |

The Q2 3100 opacity prune is larger in absolute and relative terms (30.0% of 523,720 vs 24.2% of 396,141). Whether those points were useful geometry, and whether this transient contributed to the final softness, is **not established** by this run; it is a recorded transient-pruning fact and a hypothesis for later work. The reset schedule, value and immediate no-inversion property are unchanged from Q1.

## 6. Evaluation protocol

`scripts/off_q1_eval.py` (byte-identical to Q1) loaded each Q2 PLY into the frozen `GaussianModel` and rendered with the frozen renderer, black background, `scaling_modifier=1`, expected-depth setting. All nodes use the same fixed40 cameras/K and the same 40 fit40 identities; Person16 and the remaining 24 reuse the same fixed40 renders.

- fixed40: 40 held-out identities, authoritative frozen ATS w2c and K; GT from the frozen evaluation images.
- background: `NOT(frozen A2 person mask)`; Person16 is the fixed ordinal list `[1,3,8,9,10,14,15,16,21,22,23,28,29,33,34,35]`; remaining 24 are fixed40 images without a detected person.
- legacy SSIM: A2/A3 centre-only background operator; strict SSIM: background eroded 5 px so every 11×11 window lies outside the person domain.
- fit40: the frozen 40 uniformly sampled train identities; fitting diagnostic only.
- Outputs: 320 per-image rows (4 nodes × 80), 1,280 PNGs, `per_image.csv`, `summary.json`, `node_table.csv`, `group_table.csv`, and Q2-vs-Q1 comparison files.
- Evaluation wall **31.94 s** (internal 30.16 s), inside the 30-minute limit. No test selection, no extra render beyond fixed40+fit40.

The only evaluation-code change is the `mask_hash` metadata removal in `utils/rgb_metrics.py`; the PSNR/SSE/SSIM numbers are produced by the same equations as Q1.

## 7. Results

All PSNR values are per-image means in dB; deltas are Q2 − Q1 at the same node. Q1 is the reviewed OFF-Q1 arm, not a new render.

### 7.1 Four-node table

| node | Q1 n | Q2 n | Q1 full | Q2 full | Δfull | Q1 bg | Q2 bg | Δbg | Q1 legacy | Q2 legacy | Δlegacy | Q1 strict | Q2 strict | Δstrict | Q1 fit40 | Q2 fit40 | Δfit40 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5000 | 396798 | 560344 | 17.7877 | 16.8075 | -0.9802 | 18.5361 | 17.4595 | -1.0766 | 0.6243 | 0.5908 | -0.03345 | 0.6258 | 0.5923 | -0.03346 | 17.3559 | 16.4646 | -0.8913 |
| 10000 | 397167 | 527224 | 17.7391 | 16.4072 | -1.3319 | 18.4259 | 16.9324 | -1.4934 | 0.6220 | 0.5846 | -0.03737 | 0.6235 | 0.5862 | -0.03732 | 17.6802 | 16.6994 | -0.9809 |
| 20000 | 397512 | 797469 | 19.2043 | 17.9481 | -1.2562 | 20.1962 | 18.8112 | -1.3850 | 0.6647 | 0.6287 | -0.03594 | 0.6662 | 0.6305 | -0.03571 | 18.8902 | 18.3173 | -0.5728 |
| 30000 | 397512 | 797469 | 19.4415 | 18.2108 | -1.2307 | 20.3855 | 18.9980 | -1.3875 | 0.6695 | 0.6350 | -0.03456 | 0.6712 | 0.6367 | -0.03452 | 19.0316 | 18.6138 | -0.4177 |

Q2 is worse at **all four nodes** on every aggregate column. There is no node where the capacity change shows a same-direction gain. At 30k the pooled fixed40 values are **17.442 full / 18.292 background** for Q2, versus **18.634 / 19.874** for Q1.

### 7.2 30k paired fixed40 statistics

| metric | Q2 − Q1 |
|---|---:|
| full PSNR mean | **−1.2307 dB** |
| full PSNR median | −1.0366 dB |
| full paired SD | 1.6213 dB |
| full wins / losses / ties | **11 / 29 / 0** |
| full min / max | −4.0321 / +2.0867 dB |
| full p10 / p90 | −3.4305 / +0.6649 dB |
| background PSNR mean | **−1.3875 dB** |
| background wins / losses | **8 / 32** |
| strict background SSIM mean | **−0.03452** |
| strict wins / losses | **6 / 34** |
| full SSIM mean | −0.03101 |

Worst full-frame losses: ordinal **34 −4.0321 dB**, 2 −3.9967, 12 −3.8354, 37 −3.4752, 13 −3.4255, 7 −3.2977, 14 −3.0582, 38 −2.9129, 27 −2.8846, 22 −2.6567. Best: ordinal **35 +2.0867 dB**, 33 +1.4173, 16 +1.1914, 3 +0.7182, 5 +0.6589, 15 +0.2813, 30 +0.2538, 17 +0.1555, 29 +0.1236, 28 +0.0963.

The full per-image rows for all 4 nodes × 2 splits are in `eval/per_image_delta_vs_off_q1.csv`; the 40 fixed40 30k rows are also in `eval/fixed40_delta_vs_off_q1_30k.csv`.

#### 7.2.1 Complete fixed40 30k per-image table

`p16` marks the fixed Person16 ordinal list. All values are per-image means; `Δ` is Q2 − Q1.

| ord | p16 | Q1 full | Q2 full | Δfull | Q1 bg | Q2 bg | Δbg | Δstrict |
|---:|:---:|---:|---:|---:|---:|---:|---:|---:|
| 00 |  | 20.6819 | 20.2246 | -0.4573 | 20.6819 | 20.2246 | -0.4573 | -0.02811 |
| 01 | Y | 18.7708 | 17.2268 | -1.5440 | 18.6996 | 17.0676 | -1.6320 | -0.04828 |
| 02 |  | 20.1714 | 16.1747 | -3.9967 | 20.1714 | 16.1747 | -3.9967 | -0.06551 |
| 03 | Y | 13.9874 | 14.7055 | +0.7182 | 21.6611 | 19.7515 | -1.9096 | -0.05654 |
| 04 |  | 23.6299 | 23.4232 | -0.2066 | 23.6299 | 23.4232 | -0.2066 | -0.01516 |
| 05 |  | 19.2328 | 19.8917 | +0.6589 | 19.2328 | 19.8917 | +0.6589 | +0.02115 |
| 06 |  | 21.5356 | 20.6744 | -0.8612 | 21.5356 | 20.6744 | -0.8612 | -0.02750 |
| 07 |  | 20.0178 | 16.7201 | -3.2977 | 20.0178 | 16.7201 | -3.2977 | -0.05625 |
| 08 | Y | 20.2675 | 18.8004 | -1.4671 | 20.6271 | 19.7446 | -0.8825 | -0.03800 |
| 09 | Y | 21.3215 | 18.8213 | -2.5002 | 21.5449 | 19.2638 | -2.2812 | -0.06669 |
| 10 | Y | 20.7089 | 19.9406 | -0.7683 | 22.2921 | 21.3271 | -0.9650 | -0.02290 |
| 11 |  | 21.6492 | 20.2326 | -1.4166 | 21.6492 | 20.2326 | -1.4166 | -0.02367 |
| 12 |  | 21.3825 | 17.5471 | -3.8354 | 21.3825 | 17.5471 | -3.8354 | -0.07147 |
| 13 |  | 20.9800 | 17.5545 | -3.4255 | 20.9800 | 17.5545 | -3.4255 | -0.07474 |
| 14 | Y | 16.9312 | 13.8730 | -3.0582 | 17.8964 | 14.5868 | -3.3096 | -0.03352 |
| 15 | Y | 16.2660 | 16.5473 | +0.2813 | 17.7169 | 18.4819 | +0.7650 | +0.03736 |
| 16 | Y | 17.4962 | 18.6876 | +1.1914 | 25.2597 | 25.1288 | -0.1309 | -0.00501 |
| 17 |  | 23.8652 | 24.0208 | +0.1555 | 23.8652 | 24.0208 | +0.1555 | -0.00126 |
| 18 |  | 22.2528 | 19.7173 | -2.5355 | 22.2528 | 19.7173 | -2.5355 | -0.06521 |
| 19 |  | 20.6511 | 20.7093 | +0.0583 | 20.6511 | 20.7093 | +0.0583 | -0.01096 |
| 20 |  | 19.3372 | 18.9041 | -0.4330 | 19.3372 | 18.9041 | -0.4330 | -0.00879 |
| 21 | Y | 17.3314 | 16.1193 | -1.2121 | 18.9900 | 16.6758 | -2.3142 | -0.10230 |
| 22 | Y | 17.2799 | 14.6232 | -2.6567 | 19.1047 | 14.9962 | -4.1086 | -0.12168 |
| 23 | Y | 17.4062 | 15.8535 | -1.5527 | 19.0083 | 17.1239 | -1.8844 | -0.07049 |
| 24 |  | 21.7863 | 19.6169 | -2.1695 | 21.7863 | 19.6169 | -2.1695 | -0.03949 |
| 25 |  | 18.1688 | 15.6711 | -2.4977 | 18.1688 | 15.6711 | -2.4977 | -0.04975 |
| 26 |  | 16.4313 | 16.2883 | -0.1430 | 16.4313 | 16.2883 | -0.1430 | +0.00649 |
| 27 |  | 18.7055 | 15.8209 | -2.8846 | 18.7055 | 15.8209 | -2.8846 | -0.07503 |
| 28 | Y | 13.5497 | 13.6461 | +0.0963 | 15.2810 | 15.1063 | -0.1747 | +0.00832 |
| 29 | Y | 20.2445 | 20.3681 | +0.1236 | 23.1778 | 23.5752 | +0.3974 | +0.00700 |
| 30 |  | 17.9731 | 18.2269 | +0.2538 | 17.9731 | 18.2269 | +0.2538 | +0.00498 |
| 31 |  | 22.0670 | 21.5910 | -0.4760 | 22.0670 | 21.5910 | -0.4760 | -0.02176 |
| 32 |  | 21.3525 | 19.6471 | -1.7053 | 21.3525 | 19.6471 | -1.7053 | -0.04295 |
| 33 | Y | 16.2785 | 17.6958 | +1.4173 | 21.7346 | 21.8878 | +0.1531 | -0.01238 |
| 34 | Y | 17.2057 | 13.1736 | -4.0321 | 19.1588 | 17.0090 | -2.1498 | -0.02719 |
| 35 | Y | 15.1415 | 17.2282 | +2.0867 | 15.7959 | 17.0720 | +1.2761 | -0.04410 |
| 36 |  | 25.9204 | 25.3640 | -0.5563 | 25.9204 | 25.3640 | -0.5563 | -0.01109 |
| 37 |  | 20.5189 | 17.0437 | -3.4752 | 20.5189 | 17.0437 | -3.4752 | -0.05497 |
| 38 |  | 20.6634 | 17.7505 | -2.9129 | 20.6634 | 17.7505 | -2.9129 | -0.05408 |
| 39 |  | 18.4982 | 18.3076 | -0.1907 | 18.4982 | 18.3076 | -0.1907 | -0.01942 |

### 7.3 Person16 / remaining24 / fit40 at 30k

| group | Q1 full | Q2 full | Δfull | Q1 bg | Q2 bg | Δbg | Q1 strict | Q2 strict | Δstrict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fixed40 | 19.4415 | 18.2108 | -1.2307 | 20.3855 | 18.9980 | -1.3875 | 0.67121 | 0.63669 | -0.03452 |
| Person16 | 17.5117 | 16.7069 | -0.8048 | 19.8718 | 18.6749 | -1.1969 | 0.64390 | 0.60662 | -0.03727 |
| remaining24 | 20.7280 | 19.2134 | -1.5146 | 20.7280 | 19.2134 | -1.5146 | 0.68942 | 0.65673 | -0.03269 |
| fit40 | 19.0316 | 18.6138 | -0.4177 | 20.7210 | 19.8703 | -0.8508 | 0.67027 | 0.63688 | -0.03340 |

Person16 full-frame wins 7/16; remaining24 full-frame wins 4/24; fit40 full-frame wins 13/40. The 24-image group is a fixed descriptive subset, not a strict static ground truth. The fit40 diagnostic also falls, so the degradation is not limited to held-out frames.

### 7.4 Absolute 21 dB target

Q2 30k fixed40 full-frame mean is **18.2108 dB**; the 21 dB target is **FAIL**, shortfall **2.7892 dB**. Q1 was 19.4415 dB (shortfall 1.5585 dB). The capacity change moved the endpoint further from the absolute target, not closer.

### 7.5 Visual check

`eval/visual_sharpness_audit.json` computes grayscale Laplacian variance on the already-written 30k fixed40 render/GT PNGs (no new render, no new hash):

| statistic | OFF-Q1 | OFF-Q2 | GT |
|---|---:|---:|---:|
| mean Laplacian variance | 57.23 | **40.79** | 557.92 |
| median | 55.47 | **34.47** | 493.17 |
| Q2/Q1 mean ratio | — | **0.750** | — |
| Q2/GT mean ratio | — | **0.0793** | — |
| frames Q2 sharper than Q1 | — | **12/40** | — |
| frames Q2 closer to GT variance | — | **12/40** | — |

Q2 is therefore generally **softer** than Q1, not sharper. The four-row visual montage `eval/visual_montage_30k.png` shows:

- **ordinal 34 (worst full, −4.032 dB):** Q2 is visibly blurrier/ghosted; its Laplacian variance is actually higher than Q1 (20.3 vs 13.2), which is consistent with artifacts rather than recovered detail.
- **ordinal 06 (near-median, −0.861 dB):** Q2 is softer and loses structure present in Q1.
- **ordinal 35 (best full, +2.087 dB):** a local PSNR gain, but Q2 remains much softer than GT (Laplacian 10.7 vs Q1 65.7, GT 602.2); this is not a texture-recovery win.
- **ordinal 08 (Person16 representative, −1.467 dB):** Q2 loses person/background detail relative to Q1.

The visual direction is **not** "detail recovered"; it is "more points, generally softer, with a few local PSNR wins". Laplacian variance is only a proxy and can respond to noise, so it is reported together with PSNR/SSIM and the written render paths.

## 8. Comparison with reviewed OFF-Q1 and interpretation

- The 800k arm is a single-variable config change relative to the reviewed 400k Q1 arm: same source (except the two disclosed diffs), same 2,429 train identities, same 200k LiDAR seed, same N1 adoption, same seed-1 epoch sequence, same losses/LR/SH/densify/reset schedule, same evaluation identities and protocol.
- Under that fixed protocol, 800k is **worse at every node and every group**. This is a negative result, not the "middle or conflicting" case in §24.
- The 800k cap still bound late (11 hits, final 797,469), so this is not a fully unsaturated capacity test. A still-higher cap was not tried, per the plan's no-budget-extension rule. The fact that the cap still binds at 800k means "400k was the only limiter" cannot be established; the data only show that doubling it did not help in this configuration.
- At 5k/10k, before the first 800k cap hit, Q2 already has more points than Q1 (560k/527k vs 397k/397k) and lower PSNR. This is evidence against a simple "the 400k cap was suppressing quality" explanation for the early nodes; it is consistent with extra low-contribution points/over-densification, but that remains a hypothesis.
- The 3100 post-reset opacity prune is larger (157,080 vs 96,011), and Q2 carries more points through the same reset schedule. Whether this transient or the changed point composition caused the final softness is **not identified** by this run; point-level utility tracking or a reset/retention counterfactual would be needed.
- Q1 and Q2 share seed 1 and the first logged camera order. The cap change alters the post-densification point count, gradient routing and prune/reset trajectory; these are **post-treatment mediating dynamics, not external confounders**. Under this fixed protocol the capacity intervention shows a negative result; the total intervention comparison is therefore valid as a single-arm observation. The internal mediator decomposition (how much of the decline comes from the larger point set, changed gradient routing, the 3100 prune or the reset transient) is **not identified**. Run-to-run randomness was **not tested**; this limits quantitative attribution, must not be read as a claim that randomness has no effect, and does not overturn the observed negative result.
- The result does **not** support raising the offline cap to 800k. It also does not prove that 400k is globally optimal, that capacity is irrelevant in other datasets/configurations, or that a different reset/loss/exposure setting could not benefit from more points. Those are outside this single-arm contract.

## 9. Verdict against §24 criteria

- **Full-frame gain target ≥ +0.5 dB over Q1: FAIL.** Q2 − Q1 = **−1.2307 dB**.
- **Background and strict SSIM same direction: FAIL.** Background **−1.3875 dB**; strict SSIM **−0.03452**.
- **Representative visual texture closer to GT: FAIL / not observed.** Q2 is generally softer (mean Laplacian ratio 0.750); 12/40 frames are sharper, but the best-PSNR frame is still much softer than GT and the worst-PSNR frame is sharper only through artifacts.
- **≤ +0.2 dB and no visible detail recovery: TRUE**, so the §24 "does not support this capacity adjustment" branch applies.
- **Absolute 21 dB: FAIL** (18.2108 dB; shortfall 2.7892 dB), listed separately as required.

Final label: **`capacity_increase_not_supported_negative_result`**. The correct summary is **"提高容量未带来质量收益；在本离线固定协议下为负结果"**, not a mixed or positive capacity claim.

## 10. Limitations and hard seal

- Single seed, one arm, fixed 30k budget, 40-image fixed40 and 40-image fit40, 320×240 offline protocol. No 640×480, external baseline, cross-sequence, original-author reproduction or multi-seed claim.
- The 800k cap still binds late; a higher cap is untested and is not authorized by this round. No 1.6M, no sweep, no reset/loss/exposure parameter search.
- The 3100 large prune, the changed point composition, and the softer high-frequency texture are recorded facts. Their contributions as internal mediators are hypotheses, not an orthogonal decomposition; run-to-run randomness was not tested.
- The offline internal reference is **hard-sealed after this report**. No OFF-Q3, no automatic reset/loss/exposure sweep, and no follow-on arm from this Coder. The next direction (external baseline such as GS-LIVM/3DGS, or cross-sequence such as Occlusion01/Varying-illu01) must be separately approved and scheduled by the Planner.
- The Coder did not modify `plan.md`, `plan_history*`, `paper_evidence`, root production defaults/source, or any Q1 artifact. No subagent was dispatched by the Coder. The independent review is recorded in `docs/stage_sota/off_q2_review.md`; this report applies the requested text errata but does not re-adjudicate the review.

## 11. Artifacts

| artifact | path |
|---|---|
| experiment root | `output/stage_sota/off_q2/` |
| report | `docs/stage_sota/off_q2_report.md` |
| training summary | `output/stage_sota/off_q2/runs/off_q2_seed1/train_summary.json` |
| training logs | `.../train_log.jsonl`, `.../cap_events.jsonl`, `.../reset_events.jsonl` |
| snapshots (PLY + full capture `.pth`) | `.../snapshots/iter_005000.*`, `010000`, `020000`, `030000` |
| run guard | `.../guard/launch.json`, `train_exit_code.txt`, `eval_exit_code.txt`, `compare_exit_code.txt`, `gpu_monitor.csv`, `gpu_launch.txt` |
| CPU gate | `output/stage_sota/off_q2/cpu_gate/cpu_gate.json` |
| config single-key diff | `output/stage_sota/off_q2/config_diff.patch` |
| source reuse record / diffs | `output/stage_sota/off_q2/source/reuse_record.json`, `cap_wiring.diff`, `hash_discipline.diff` |
| source freeze record | `output/stage_sota/off_q2/source/freeze_record.json` |
| evaluation summary | `output/stage_sota/off_q2/eval/summary.json` |
| per-image CSV (320 rows) | `output/stage_sota/off_q2/eval/per_image.csv` |
| node/group tables | `.../eval/node_table.csv`, `.../eval/group_table.csv` |
| Q2-vs-Q1 comparison | `.../eval/compare_off_q1.json`, `.../eval/per_image_delta_vs_off_q1.csv`, `.../eval/fixed40_delta_vs_off_q1_30k.csv` |
| visual sharpness / montage | `.../eval/visual_sharpness_audit.json`, `.../eval/visual_montage_30k.png` |
| renders | `.../eval/renders/node_005000/`, `node_010000/`, `node_020000/`, `node_030000/` (1,280 PNG) |
| curves | `.../eval/curves/train_curve.csv`, `train_curve.png` |
| post-run verification | `output/stage_sota/off_q2/report/verify.json` (18/18) |
| report evidence bundle | `output/stage_sota/off_q2/report/report_data.json` |

Reproduction commands (already executed; do not rerun this attempt):

```bash
cd output/stage_sota/off_q2
PYTHONDONTWRITEBYTECODE=1 /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q2_cpu_gate.py
setsid nohup env PYTHONDONTWRITEBYTECODE=1 \
  /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q2_guard.py \
  >> report/guard_console.log 2>&1 < /dev/null &
```

The guard itself runs:

```bash
cd output/stage_sota/off_q2/source/repo
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q1_train.py \
  --out-dir /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q2/runs/off_q2_seed1
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q1_eval.py \
  --run-dir /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q2/runs/off_q2_seed1 \
  --out-dir /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q2/eval
```

## 12. Hash and integrity discipline

**OFF-Q2 generated no new image, source or config hash.** This was a deliberate correction of the Q1 deviation, not an exemption claim:

- No image MD5/SHA-256 pass, no manifest/SHA-256 pass, no source/config freeze hash, no snapshot hash, no `mask_hash` computation. The evaluation rows retain the existing Q1 manifest `image_md5` as a join key; it is copied, not recomputed.
- Input provenance is recorded by **symlink/path identity** to the existing Q1 prepared inputs; the existing Q1 `prepare_stats.json` and freeze record are referenced by path for metadata only, and their hashes were not recomputed.
- Source reuse is recorded by a **byte comparison of 504 non-cache files**, two readable diffs, and a path/size/mtime freeze record. The source was read-only during the run; all 504 files kept the recorded sizes and mtimes.
- Config provenance is the **single-key diff** in `config_diff.patch`; all other config keys are equal to Q1.
- The Q1 historical hash additions remain disclosed in the Q1 report and were not re-run, deleted or rewritten. No "authorized" claim is made for any hash addition here.
- `scene/gaussian_model.py` retains a Q1 hashlib import inside an R3 diagnostic `optimizer_step` branch. The OFF-Q2 training calls `gaussians.optimizer.step()` directly and `_r3_map_lock` is not set, so that checksum branch is not executed. The copied source tree also retains the Q1 `off_q1_freeze.py` / `off_q1_cpu_gate.py` hashing utilities; those Q1 utilities were not executed. The executed OFF-Q2 path is hash-free; the only metric-hash code in the evaluation path was removed by `hash_discipline.diff`.

## 13. Post-run verification

`report/verify.json`: **18/18 checks passed**, including guard completion/one attempt, zero train/eval/compare exit codes, 30k completion/no hard stop, 800k cap, four snapshots with PLY+PTH, four eval nodes, 320 per-image rows, 1,280 PNGs, comparison/sharpness/montage presence, unchanged 504-file source freeze, only-cap config, and no new hash artifact.

**Handoff:** OFF-Q2 is a completed negative single-seed capacity control. The offline internal reference is hard-sealed; no OFF-Q3 and no automatic parameter follow-up. Any external-baseline, cross-sequence, higher-cap or multi-seed work needs a separate Planner-approved contract.

## 14. Post-review text correction log

Scope: **report/derived-text errata only**. No GPU run, no new test, no new hash, no scientific implementation change, no `plan.md`/history/paper_evidence change, no metric or raw-data rewrite. The negative result and the hard seal are unchanged. The independent review is `docs/stage_sota/off_q2_review.md`; this log applies the user-requested text corrections, not the review's stronger "direct causal confirmation / randomness has no effect" wording.

| location | correction |
|---|---|
| §0 header verdict | replaced "endpoints are not deterministic replicates / the delta is not a causal decomposition of capacity alone" with: cap-induced state/gradient/prune changes are **post-treatment mediators, not external confounders**; under this fixed protocol the capacity intervention **shows a negative result**; the internal mediator decomposition is **unknown**; run-to-run randomness was **not tested** and this is not a claim that randomness has no effect |
| §5 point-count paragraph | changed "the 10k dip is a prune/reset-recovery effect" to an **observation** plus an **unverified hypothesis**; explicitly notes the absence of a no-reset/altered-reset counterfactual |
| §5.1 early-node sentence | changed "cannot be attributed to 800k cap truncation" to a narrower statement: the run does **not identify 800k cap truncation** as the early-node explanation; the early difference reflects the larger admitted candidate set and changed post-densification trajectory, whose internal decomposition is not identified |
| §8 interpretation bullet | removed "not a deterministic repeat / not a formal causal estimate of capacity alone"; now states the post-densification changes are **post-treatment mediators, not confounders**, the single-arm intervention **shows a negative result**, the **internal mediator decomposition is not identified**, and **run-to-run randomness was not tested** |
| §10 limitations | changed "not proven causal mechanisms" to: the 3100 prune/point-composition/texture facts are **recorded facts**, their contributions as **internal mediators are hypotheses**, not an orthogonal decomposition; randomness untested |
| `eval/compare_off_q1.json` `limits[0]` | changed "not deterministic replicates" to: **run-to-run variability was not tested**; Q1/Q2 share seed/epoch sequence but the cap change alters the trajectory, so the endpoints are not a deterministic replicate pair |
| `eval/compare_off_q1.json` `limits[2]` | removed "causal attribution to capacity alone is not established because the trajectory and reset/prune transients differ"; now states the cap change is the single scientific intervention, the fixed-protocol **negative result is observed**, the **internal mediator decomposition is unknown**, and **run-to-run randomness was not tested** |

The numeric metrics, per-image CSV rows, raw logs, snapshots, CPU gate, source/config diffs, and `report/report_data.json` were **not** changed by this correction. The analysis generator `scripts/off_q2_compare.py` was intentionally not changed (no implementation change) and was not rerun; only the delivered `eval/compare_off_q1.json` text was corrected in place.
