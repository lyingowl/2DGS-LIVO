# TB-N1 report: LiDAR-normal vs identity birth rotation

Date: 2026-11-09 (runs 07:47–07:53 UTC)
Plan contract: `plan.md` §21 / N1-0 … N1-3
Experiment root: `output/stage_sota/tb_n1/`
Frozen source: `output/stage_sota/tb_n1/source/repo/` (497 files,
7,656,773 bytes at freeze; path/size/mode/mtime manifest only, no new hashes)

**Verdict (revised after Gemini review):** the CPU numeric gate **passed**
(A/C = 0.893107), and N/I each completed one scientific attempt with
500/1000/2000 plus endpoint snapshots. N is better at every evaluated node and
on both fixed sets: early mean full PSNR **+0.732 dB on fixed40** and
**+0.533 dB on T_early**, 3/3 early nodes positive, endpoint fixed40
**+0.084 dB**. The N1-2 numeric standard is therefore satisfied, but this is a
**single-seed candidate signal, not an overall PASS**. Two protocol deviations
block unconditional acceptance: (1) default compatibility is
**PARTIAL/DEVIATION pending user acceptance** because the per-point 0.1
normal-magnitude threshold and `(1,0,0,0)` fallback change A6 semantics;
(2) **4 zero-optimization launch failures > the 3 allowed = DEVIATION**, and
launcher-version iteration does not reset the count. No multi-seed,
geometry-proof, or production-default claim is made.

---

## 1. Protocol actually executed

- New copy from the TB-1 A6 source; the A8 real-entry/accepted-train accounting
  fixes were carried in. The A7-filter-specific part of A8 is present as
  `scene/gs_a8_entry.py` but is not called, because TB-1 keeps
  `--gs_a6_arm` with the source filter OFF.
- Only explicit experimental switch: `--gs_n1_birth_rotation
  lidar_normal|identity` (default `lidar_normal`), consumed only by
  `create_from_pcd`/`extend_xyz`. Scale, xyz, SH, opacity, sampling, dedup,
  admission, ROI and optimizer schedules follow the TB-1 command; runtime
  rotation learning is untouched.
- Order N → I, seed 1, source 140 s / ready 160 s / hard 170 s, stop margin
  0.5 s, one scientific attempt per arm. No third arm, probe, sweep, offline
  continuation, online render, or source edit during a run.
- The two 105-token train commands are token-identical after normalizing
  run/arm/output labels; `results/command_diff.json` residual is empty and
  `only_mode_differs=true`.
- **Not identical data flow:** the online sampler is unseeded. Bootstrap was
  N 533 points vs I 797; total birth candidates N 86,711 vs I 92,748; final
  N 303,846 vs I 309,849. These are runtime random differences, not proven
  switch-mediated; pure-rotation causal attribution is weakened. The correct
  wording is “same command/parameters”, not “identical data flow”.
- Snapshot trigger counts only unique `optimizer_completed` event ids; early
  snapshots are written once under the writer lock; endpoint uses the existing
  full checkpoint. No reviewer/web agent was dispatched; per the latest flow,
  Haiku review is followed by the Planner’s own Sonnet/Gemini brainstorming.

### 1.1 Freeze and A8 port

Diff vs TB-1 A6: `diff/vs_tb1_a6.patch` (only `scene/gaussian_model.py`,
`scene/__init__.py`, `train_slam.py`, plus new `gs_n1_birth_rotation.py`,
`gs_n1_snapshot.py`, `gs_a8_entry.py`). A8 port record:
`diff/a8_entry_ported.json`. Freeze files: `freeze/source_paths.json`,
`freeze/freeze.json`; post-freeze check found **0 changed** source files.
`CameraProvider` owns the accepted-train rows; the real append path records
them and logs broken rows; the terminal summary uses
`gs_a8_entry.a7_runtime_identity_checked`. The A8 file is byte-identical to
the accepted A8 file; its A7 filter helpers are unused. Launcher-only fixes
were re-frozen in `freeze/refreeze_after_launch_fixes.json` and
`freeze/refreeze_v3_environment.json`; no frozen `.py` changed.

---

## 2. N1-0 CPU gate

The CPU gate reads the first 140 s of `output/s6_iso/derived_w1.bag` with the
ROS bag reader, parses the production `/cloud_registered` fields, calls the
same shared sampler (`scene/gs_n1_birth_rotation.sample_pointcloud`) and the
same `birth_quaternions` used by bootstrap/extend. TB-1 sampler defaults:
voxel 0.05 m, near/mid/far 1.0/0.6/0.3, gray 0.5/0.01. CPU sampling seed is 1;
the online provider is unseeded. No online dynamic-voxel/dedup/loss/optimizer
is simulated. Bag: 5,595 clouds, 311 tiny skipped, 5,284 used; bootstrap =
first sampled cloud.

| stage | C | V | A | F | A/C | V/C |
|---|---:|---:|---:|---:|---:|---:|
| bootstrap | 546 | 490 | 490 | 56 | 0.897436 | 0.897436 |
| extend | 6,665,712 | 5,953,193 | 5,953,193 | 712,519 | 0.893107 | 0.893107 |
| total | 6,666,258 | 5,953,683 | 5,953,683 | 712,575 | **0.893107** | **0.893107** |

Zero-normal sampled points 712,565; NaN 10; mixed clouds 2,750; F is the
zero/NaN fallback count; no valid normal hit the numerical safety fallback.
`C = A + F` in every stage. Gate decision: `A/C >= 0.5`, `C > 0`, all CPU
tests passed → **numeric PASS**; no second approval needed.
`cpu/test_results.json`: **13/13 passed** (`cpu/test_tb_n1_cpu.log`). Tests
cover default/invalid mode, unit quaternions/local Z, mixed valid/zero/NaN,
identity A=0/F=C, legacy parity, real bootstrap/extend entry, sampler
delegation/parity, unique 500/1000/2000 trigger, readable light snapshot
without optimizer, A8 resolver/identity helper, real `CameraProvider`
accepted-train row/ledger, and CLI defaults.

### 2.1 Default compatibility (PARTIAL / DEVIATION, pending user acceptance)

The implementation uses `MIN_NORMAL_NORM = 0.1` per point and falls back to
`(1,0,0,0)` for normals at or below that magnitude, zero, NaN or degenerate.
The TB-1/A6 default did not apply this per-point threshold/fallback: its
all-zero/missing-normal path produced `(0,0,0,1)`. **`(0,0,0,1)` is a legal
unit quaternion (180° about local z), not a singular quaternion.** Its third
column is still `(0,0,1)`, so the surfel normal is the same; only the in-plane
tangent axes are reversed. Whether that 180° in-plane spin is fully equivalent
for optimization/gradient paths is not proven here. The 0.1 threshold and
per-point fallback therefore **change A6 semantics**; record
**PARTIAL / DEVIATION pending user acceptance**. The CPU numeric gate remains
PASS; this is a compatibility deviation, not a numeric-gate failure.

---

## 3. N1-1 online runs

Both arms: publisher rc=0, train rc=0, guard rc=0; one scientific attempt
each, no optimized attempt restarted.

| arm | mode | attempt / run | wall s | completed | span s | events/s | final N | peak MiB |
|---|---|---|---:|---:|---:|---:|---:|---:|
| N | lidar_normal | `runs/N/attempts/attempt_n1_n_5/n1_n` | 171.682 | 4,233 | 158.581 | 26.693 | 303,846 | 788.1 |
| I | identity | `runs/I/attempts/attempt_n1_i_1/n1_i` | 171.891 | 4,222 | 158.685 | 26.606 | 309,849 | 801.1 |

Rate is unique `optimizer_completed` / first-to-last completion span; trigger
rate agrees. Both are below the A6 28.03/s and historical 28–30 target; N1-2
defines no new rate gate, but this is a service caveat. Snapshot writes cost
58–62 ms total. Service: cloud recv/enqueue 5,595/5,532 both; Latest-K4
selected/superseded N 2,459/3,073, I 2,429/3,103; match N 2,433/2,459 =
98.94%, I 2,406/2,429 = 99.05%. Accepted train: **82/82 unique MD5 both**,
all `train`, 0 test, 0 fixed40 (`model/gs_n1_train_identities.csv`).

### 3.1 Actual birth adoption

| arm | stage | C | V | A | F | A/C | V/C |
|---|---|---:|---:|---:|---:|---:|---:|
| N | bootstrap | 533 | 479 | 479 | 54 | 0.8987 | 0.8987 |
| N | extend | 86,178 | 71,459 | 71,459 | 14,719 | 0.8292 | 0.8292 |
| N | total | 86,711 | 71,938 | 71,938 | 14,773 | **0.829629** | 0.829629 |
| I | bootstrap | 797 | 750 | 0 | 797 | 0 | 0.9410 |
| I | extend | 91,951 | 77,112 | 0 | 91,951 | 0 | 0.8386 |
| I | total | 92,748 | 77,862 | 0 | 92,748 | **0** | 0.839501 |

Actual post-sampling/dedup birth candidates, not the CPU pre-scan. CPU A/C
0.893 vs N runtime 0.830 reflects pre- vs post-dedup, fixed vs unseeded
sampling, and runtime filtering; both are well above 0.5. I’s A=0 is the
intended mode; V/C 0.8395 shows the LiDAR signal was present. High adoption
means only that normals above 0.1 are frequent; it does **not** prove normal
accuracy or a reliable geometric prior.

### 3.2 Snapshot nodes

Raw `source_progress_sec` is the selected training camera’s provenance and can
be an older replay frame, so it is not a run watermark. Run progress below is
from `results/snapshot_timeline.json` (latest R4 `bag_progress_sec` at/before
the snapshot monotonic time).

| arm | node | completed | raw iter | run progress s | selected cam s | wall s | N | save ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| N | 500 | 500 | 500 | 16.835 | 3.632 | 16.775 | 27,074 | 9.8 |
| N | 1000 | 1000 | 1002 | 33.909 | 27.832 | 33.797 | 39,531 | 14.9 |
| N | 2000 | 2000 | 2006 | 70.022 | 10.002 | 69.930 | 93,943 | 33.5 |
| N | endpoint | 4,233 | 4,248 | 139.929 | — | 163.744 | 303,846 | — |
| I | 500 | 500 | 500 | 16.734 | 16.704 | 16.642 | 27,624 | 11.3 |
| I | 1000 | 1000 | 1002 | 33.909 | 26.333 | 33.792 | 38,202 | 15.0 |
| I | 2000 | 2000 | 2006 | 70.233 | 10.002 | 70.146 | 95,305 | 35.7 |
| I | endpoint | 4,222 | 4,237 | 139.929 | — | 163.745 | 309,849 | — |

Snapshot overhead: N 58.20 ms (max 33.55), I 62.07 ms (max 35.72). Endpoints:
`.../N/.../terminal_checkpoint/terminal_004248.pth`,
`.../I/.../terminal_checkpoint/terminal_004237.pth`.

### 3.3 Launch failures: DEVIATION (4 > 3)

Four zero-optimization launch failures, all before any optimizer step; none
counted as a scientific attempt (`commands/launch_failures.json`):

| attempt | launcher | guard rc / wall | root cause |
|---|---|---:|---|
| N 1 | v1 | 1 / 62.165 s | relative `--calib_yaml` from `cwd=run_dir` |
| N 2 | v1 | 1 / 62.151 s | same, before launcher fix |
| N 3 | v1 | 1 / 62.158 s | `r3_manifest`/`release_plan` not pre-seeded |
| N 4 | v2 | no guard exit; train rc=1 | `/use_sim_time` not explicitly false |

**DEVIATION:** the plan allows at most 3 cumulative zero-optimization launch
failures; 4 occurred. Launcher-version iteration **cannot** reset the count.
This is not a PASS and is not “may treat”; it is a protocol deviation. The
source was never changed and no optimized attempt was rerun; successful
attempts are N 5 and I 1 (both rc=0).

---

## 4. N1-2 fixed-set offline evaluation

**fixed40**: 40 held-out RGB identities from
`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json` (`fixed40`), A2/A3
person-box background, frozen poses; never admitted to training.
**T_early**: identities admitted as training frames by **both** arms with
source progress in `[0,35) s`, fixed once from terminal ledgers before any
snapshot evaluation; N/I each 22, intersection 22; all four nodes render the
same 22 frames, no visibility filtering. T_early is an **in-sample fit
readout**, not held-out quality. Only 5/22 are in the q4 camera manifest; the
other 17 were resolved from the bag index + pair_live ATS odometry,
`w2c = T_lidar_camera @ inv(T_world_lidar)`, matching the 5 q4 poses with max
abs difference `4.44e-16`; no frame dropped. See
`t_early_manifest_resolved.json` and `t_early_images/`.

### 4.1 Main table

PSNR: per-image all-element RGB MSE after clamp to [0,1], then set mean. Δ =
N − I on identical identities. The table reports full/background PSNR, full
SSIM, strict background SSIM and per-image full-PSNR wins.

| set | node | N full | I full | Δ full | N bg | I bg | Δ bg | N SSIM | I SSIM | Δ SSIM | N strict | I strict | Δ strict | wins |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fixed40 | 500 | 11.602 | 10.368 | **+1.234** | 12.039 | 10.798 | +1.242 | 0.3975 | 0.3361 | +0.0614 | 0.3971 | 0.3399 | +0.0572 | 39/40 |
| fixed40 | 1000 | 15.139 | 14.281 | **+0.858** | 16.015 | 15.032 | +0.983 | 0.5504 | 0.5002 | +0.0502 | 0.5531 | 0.5028 | +0.0503 | 34/40 |
| fixed40 | 2000 | 17.297 | 17.192 | **+0.105** | 18.230 | 18.049 | +0.181 | 0.5870 | 0.5847 | +0.0023 | 0.5875 | 0.5841 | +0.0033 | 23/40 |
| fixed40 | endpoint | 17.588 | 17.504 | **+0.084** | 18.784 | 18.644 | +0.140 | 0.5979 | 0.5937 | +0.0041 | 0.6021 | 0.5975 | +0.0046 | 25/40 |
| T_early | 500 | 14.511 | 13.356 | **+1.155** | 16.295 | 14.940 | +1.356 | 0.5259 | 0.4726 | +0.0533 | 0.5511 | 0.4942 | +0.0568 | 19/22 |
| T_early | 1000 | 19.050 | 18.736 | **+0.314** | 22.049 | 21.597 | +0.452 | 0.6738 | 0.6676 | +0.0062 | 0.7165 | 0.7104 | +0.0061 | 21/22 |
| T_early | 2000 | 18.357 | 18.228 | **+0.129** | 21.297 | 21.123 | +0.174 | 0.6523 | 0.6475 | +0.0048 | 0.6941 | 0.6908 | +0.0033 | 14/22 |
| T_early | endpoint | 18.181 | 18.040 | **+0.142** | 20.441 | 20.292 | +0.149 | 0.6349 | 0.6273 | +0.0076 | 0.6726 | 0.6622 | +0.0104 | 12/22 |

Early-node means (500/1000/2000): fixed40 **+0.7322 dB** full, +0.8019 bg,
+0.0380 full SSIM, +0.0369 strict, 3/3 positive; T_early **+0.5325 dB** full,
+0.6606 bg, +0.0214 full SSIM, +0.0221 strict, 3/3 positive. Endpoint fixed40
+0.0837 dB full, +0.1399 bg, +0.0046 strict. The gain is largest at 500 and
narrows by 2000; per-image wins at 2000/endpoint are mixed (23/40, 25/40
fixed40; 14/22, 12/22 T_early), so endpoint is a mean-level non-decline, not a
per-image guarantee.

### 4.2 Decision and scope

The N1-2 numeric standard is satisfied: both sets’ early mean full PSNR > 0,
3/3 nodes positive, endpoint fixed40 not lower. This is a
**single-seed candidate signal**, `candidate_signal_with_protocol_deviations_not_overall_pass`,
**not an overall PASS**. It does not establish multi-seed robustness,
production availability, or a general quality improvement. Because sampling
is unseeded and bootstrap/total/final point counts differ, the pure-rotation
causal attribution is weakened; the correct claim is “with commands/parameters
held fixed in this run”, not “identical data flow”.

### 4.3 Visual and A6 absolute caveats

Contact sheets (`results/figures/contact_*.png`) show N visibly less smeared
at 500/1000 and close to I at 2000/endpoint. **RGB images only show image-space
smear; they do not prove surfel-to-surface fit, normal recovery, or that
appearance gradients corrected geometry.** The later convergence is an image
metric observation, not proof of geometric agreement. N’s endpoint fixed40
full PSNR is 17.588 dB vs A6 TB-1 17.862 dB (background 18.784 vs 19.068).
The cause of this relative A6 drop is **untested**; event-count differences,
the fallback change, snapshot overhead and run jitter are possible
contributors, not established causes. This absolute drift does not block the
N−I relative readout.

---

## 5. Commands, exits and evidence

Full commands (105 tokens) and machine-readable records:
`runs/N/attempts/attempt_n1_n_5/n1_n/` and
`runs/I/attempts/attempt_n1_i_1/n1_i/` (`actual_commands.txt`, `commands.json`,
`exit_codes.json`, `guard/exit.json`, `publisher.log`, `train.log`).
Normalized diff: `results/command_diff.json` (empty residual).

| arm | publisher rc | train rc | guard rc | wall s |
|---|---:|---:|---:|---:|
| N | 0 | 0 | 0 | 171.682 |
| I | 0 | 0 | 0 | 171.891 |

Evidence roots: `cpu/`; `results/` (`service_summary.json`,
`snapshot_timeline.json`, `t_early_manifest*.json`, `eval/summary.json`,
`eval/per_image.csv`, `eval/curves.csv`, `eval/visual/`, `figures/`,
`report_tables.md`, `tb_n1_summary.json`); `commands/` (`launch_failures.json`,
`launch_sequence.log`, `command_preflight.json`,
`environment_preflight.json`, `run_sequence_final.json`); `freeze/`.
Full no-hash index: `results/artifact_index.json` / `ARTIFACTS.md` (1,414
files, ~895 MB).

---

## 6. Open items for the next consumer

1. **Default compatibility:** 0.1 per-point threshold + `(1,0,0,0)` fallback
   changes A6 semantics; `(0,0,0,1)` is a legal 180° unit quaternion, not
   singular. PARTIAL/DEVIATION pending user acceptance.
2. **Budget:** 4 zero-optimization launches > 3 = **DEVIATION**; version
   iteration does not reset the count.
3. **N1-2:** numeric standard met → single-seed candidate signal, not overall
   pass; no multi-seed or production-default claim.
4. **Causality:** unseeded sampling and N 533/I 797 bootstrap, 86,711/92,748
   candidates, 303,846/309,849 final points weaken pure-rotation attribution;
   do not call the data flow identical.
5. **Visual:** RGB smear reduction is not proof of geometric fit or gradient
   correction; endpoint per-image wins are mixed.
6. **A6 absolute:** 17.588 vs 17.862 dB cause is untested; no causal assertion.
