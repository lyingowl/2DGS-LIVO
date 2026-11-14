# TB-N2 report: paired seed replication of the birth-rotation ablation

Date: 2026-11-09 (online runs 12:30–12:42 UTC)
Contract: `plan.md` §22, AUDIT-07 approved
Experiment root: `output/stage_sota/tb_n2/`
Status: **N2-1/N2-2 executed; final Gemini review pending with Planner**
Verdict: **`direction_repeat_support_3_of_3_fixed40`** — the fixed40 early
direction repeats in all three seeds, but the endpoint is not uniformly
positive and no statistical-significance or production-default claim is made.

---

## 1. What was reused and what changed

The new source tree
`output/stage_sota/tb_n2/source/repo/` is a byte-identical copy of the reviewed
TB-N1 frozen source:

- 497 files, 7,656,773 bytes, path/size/mode/mtime freeze only (no new hashes);
- `freeze/source_diff_vs_tb_n1.txt` is empty; `freeze/source_identity_check.json`
  reports `identical=true`;
- `freeze/freeze_check.json` reports 0 changed / 0 missing / 0 added after the
  CPU gate and after all four online arms.
- `results/n1_source_untouched_check.json` reports the reviewed N1 source
  unchanged against its own freeze manifest (0 changed / 0 missing).

Therefore the N1 scientific implementation is reused unchanged: per-point
`norm > 0.1`, invalid-normal `(1,0,0,0)` fallback, light-snapshot writer, A8
real-entry accounting, sampler, admission, ROI, loss and optimizer schedules.
TB-1 production defaults are untouched.

Seed 1 is **not retrained or re-rendered**. The reviewed TB-N1
`results/eval/summary.json`, `results/eval/per_image.csv`, service ledger and
T_early set are consumed directly. The only new code is the TB-N2 launcher and
post-processing wrappers, with N2 paths/seeds and the four-run order. The three
known N1 launcher fixes were inherited and verified, not re-invented:

1. absolute `--calib_yaml`;
2. `r3_manifest.json` + `release_plan.json` pre-seeded before train;
3. `/use_sim_time=false` pinned in the sequence preflight.

No source behavior was changed during the round. No new algorithm, GPU probe,
parameter sweep, offline continuation, extra seed or extra arm was run.

## 2. CPU fixed-point gate

- `scripts/test_tb_n2_cpu.py`: **13/13 passed**
  (`cpu/test_results.json`, `cpu/test_tb_n2_cpu.log`).
- Real first-140 s bag through the production sampler:
  bootstrap C/V/A/F = 546/490/490/56 (A/C 0.897436); extend =
  6,665,712/5,953,193/5,953,193/712,519; total A/C = **0.893107**;
  C = A + F in every stage; NaN 10, zero 712,565, mixed clouds 2,750.
- Gate rule `A/C >= 0.5`, C > 0, CPU tests passed → **PASS**
  (`cpu/gate_decision.json`). This is the same numeric result as N1 because the
  source and sampler are identical.

## 3. Online runs, commands and exits

Order fixed by contract: **I2 → N2 → N3 → I3**. Each arm is one scientific
attempt, source 140 s / ready 160 s / hard 170 s, stop margin 0.5 s.

| arm | seed | mode | attempt / run | publisher rc | train rc | guard rc | wall s |
|---|---:|---|---|---:|---:|---:|---:|
| I2 | 2 | identity | `runs/I2/attempts/attempt_n2_i2_1/n2_i2` | 0 | 0 | 0 | 171.356 |
| N2 | 2 | lidar_normal | `runs/N2/attempts/attempt_n2_n2_1/n2_n2` | 0 | 0 | 0 | 171.505 |
| N3 | 3 | lidar_normal | `runs/N3/attempts/attempt_n2_n3_1/n2_n3` | 0 | 0 | 0 | 171.606 |
| I3 | 3 | identity | `runs/I3/attempts/attempt_n2_i3_1/n2_i3` | 0 | 0 | 0 | 171.753 |

`commands/launch_sequence.json`: ok=true, 4/4 successful, **0
zero-optimization launch failures**, **0 scientific failures**, no retry, no
existing attempt restarted. The historical N1 4-launch-failure deviation
remains a closed AUDIT-07 fact and is not charged to this new round.

Command pairing (`results/command_diff_seed2.json`,
`command_diff_seed3.json`, `command_diff_cross_seed.json`): each pair is 105
tokens with zero normalized residual after removing run/arm/output paths; only
`--gs_n1_birth_rotation` differs within a seed. Across seeds only `--seed`
differs after the same normalization. This is command/parameter identity, not
identical online data flow (see §4).

## 4. Service, actual adoption and randomness

`results/service_summary.json`, `results/three_seed_service.csv`:

| seed | arm | events | events/s | final N | adoption A/C | bootstrap C | birth C | peak MiB |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | I | 4,222 | 26.606 | 309,849 | 0 | 797 | 92,748 | 801.1 |
| 1 | N | 4,233 | 26.693 | 303,846 | 0.8296 | 533 | 86,711 | 788.1 |
| 2 | I | 4,505 | 28.386 | 281,438 | 0 | 788 | 93,364 | 841.4 |
| 2 | N | 4,434 | 27.943 | 304,550 | 0.8281 | 798 | 86,495 | 802.9 |
| 3 | N | 4,481 | 28.238 | 270,481 | 0.8297 | 815 | 86,831 | 822.3 |
| 3 | I | 4,464 | 28.128 | 313,636 | 0 | 539 | 93,803 | 815.0 |

Rates are unique `optimizer_completed` / first-to-last completion span
(158.7 s for the new runs); they are 26.6–28.4/s, with no new rate gate. All
six accepted-train ledgers contain 82 unique MD5s, all `train`, with **0
fixed40 and 0 test hits** (`results/leakage_check.json`).

**Randomness disclosure:** `--seed` seeds torch/numpy/random and replay
substreams, but the production `PointCloudProvider._sample_pointcloud` keeps
the unseeded `numpy.random.default_rng()` behavior from N1. Bootstrap
C = 797/533, 788/798, 539/815 for I/N by seed; total birth candidates and final
point counts also differ. The paired comparison is therefore “same command and
parameters with the birth-rotation switch changed”, **not** “identical data
flow”. Adoption 0.828–0.830 only means the per-point `norm > 0.1` branch was
frequent; it does not prove normal accuracy.

## 5. Snapshots

Each new run wrote light snapshots at unique `optimizer_completed` 500/1000/2000
and one terminal checkpoint (`results/snapshot_timeline.json`,
`results/three_seed_snapshot.csv`). Snapshot save totals are 54.99–59.18 ms.

| run | 500 N | 1000 N | 2000 N | endpoint completed/raw/N | snapshot total ms |
|---|---:|---:|---:|---:|---:|
| I2 | 27,210 | 37,378 | 93,815 | 4,505 / 4,520 / 281,438 | 56.58 |
| N2 | 27,238 | 39,369 | 93,670 | 4,434 / 4,449 / 304,550 | 59.18 |
| N3 | 26,657 | 38,715 | 90,974 | 4,481 / 4,497 / 270,481 | 54.99 |
| I3 | 27,297 | 38,100 | 94,876 | 4,464 / 4,479 / 313,636 | 55.89 |

## 6. Evaluation protocol

- **fixed40** primary: 40 held-out RGB identities from
  `output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`, person-box
  background, frozen poses, never admitted to training.
- **T_early** auxiliary: identities admitted as train frames by both arms of
  that seed in `[0,35) s`, frozen once and evaluated at all four nodes. Sizes:
  seed1 22, seed2 22, seed3 21; cross-seed intersection 21, union 22. It is an
  in-sample fit readout, not held-out quality.
- Cameras: 5 identities per seed verified against the q4 manifest with max
  absolute `w2c` difference `4.44e-16`; all identities paired from the run's
  `pair_live` odometry, 0 missing.
- Metric protocol is identical to A6/N1: clamp RGB to [0,1], per-image
  all-element RGB MSE → PSNR, set mean; full/background PSNR; full SSIM and
  strict background SSIM. Δ = N − I on identical image identities.
- Seed2/3 evaluation: `results/eval_seed23/` (984 per-image rows). Seed1 is
  reused from the reviewed N1 file. Combined per-image evidence:
  `results/three_seed_per_image.csv` (1,480 rows; 40 fixed40 and 22/22/21
  T_early identities per seed).
- `results/independent_recompute_check.json` recomputes every node/set delta
  from the per-image rows and finds max absolute error 0 against the summaries.

## 7. Per-seed fixed40 results (primary)

Δ = N − I, dB; early mean = mean of nodes 500/1000/2000.

| seed | early mean full | early mean bg | early strict SSIM | early nodes + | endpoint full | endpoint bg | endpoint strict SSIM |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | +0.7322 | +0.8019 | +0.0369 | 3/3 | +0.0837 | +0.1399 | +0.0046 |
| 2 | +0.9666 | +1.0832 | +0.0449 | 3/3 | +0.2882 | +0.4340 | +0.0176 |
| 3 | +0.7160 | +0.7868 | +0.0352 | 3/3 | **−0.1819** | **−0.2177** | **−0.0180** |

Per-seed fixed40 full-PSNR Δ at each node (dB):

| seed | 500 | 1000 | 2000 | endpoint |
|---:|---:|---:|---:|---:|
| 1 | +1.234 | +0.858 | +0.105 | +0.084 |
| 2 | +1.540 | +1.234 | +0.127 | +0.288 |
| 3 | +1.131 | +0.871 | +0.146 | −0.182 |

Per-node three-seed mean ± sample SD (n=3), full PSNR:
500 **+1.301 ± 0.213**, 1000 **+0.987 ± 0.213**, 2000 **+0.126 ± 0.021**,
endpoint **+0.063 ± 0.236**. Early mean **+0.805 ± 0.140 dB** (background
+0.891 ± 0.167; strict SSIM +0.0390 ± 0.0052).

The fixed40 early direction is positive in **3/3 seeds** (3/3 nodes positive
in each seed). The endpoint pooled mean is non-negative, but seed 3 reverses
(−0.182 dB); the pooled +0.063 ± 0.236 dB is not an endpoint-robustness claim.

## 8. T_early auxiliary results

| seed | early mean full | early mean bg | early strict SSIM | early nodes + | endpoint full | endpoint bg | endpoint strict SSIM |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | +0.5325 | +0.6606 | +0.0221 | 3/3 | +0.1416 | +0.1488 | +0.0104 |
| 2 | +0.8318 | +0.8695 | +0.0287 | 3/3 | +0.5439 | +0.8172 | +0.0472 |
| 3 | +0.3650 | +0.4411 | +0.0104 | 2/3 | **−0.8396** | **−0.9244** | **−0.0444** |

Three-seed per-node full PSNR: 500 **+1.225 ± 0.249**, 1000 **+0.442 ± 0.226**,
2000 **+0.063 ± 0.268**, endpoint **−0.051 ± 0.712**. Early mean
**+0.576 ± 0.236 dB**; endpoint **−0.051 ± 0.712 dB**. On the 21-identity
cross-seed intersection the early means are +0.516 / +0.828 / +0.365 dB for
seeds 1/2/3, so the seed3 T_early early mean is positive but smaller, with only
2/3 early nodes positive; its endpoint reverses. T_early does not support an
endpoint gain.

Per-seed T_early full-PSNR Δ at each node (dB):

| seed | 500 | 1000 | 2000 | endpoint |
|---:|---:|---:|---:|---:|
| 1 | +1.155 | +0.314 | +0.129 | +0.142 |
| 2 | +1.501 | +0.703 | +0.291 | +0.544 |
| 3 | +1.018 | +0.310 | −0.233 | −0.840 |

## 9. Verdict and boundaries

Plan §22 rule: 3/3 fixed40 early means positive + pooled endpoint Δ ≥ 0 + no
consistent strict-SSIM degradation → “该在线协议下跨三次配对的方向重复支持”.

Registered result: **`direction_repeat_support_3_of_3_fixed40`**.

- 3/3 seeds have positive fixed40 early mean; each seed has 3/3 positive early
  nodes.
- Pooled fixed40 endpoint mean is +0.063 dB (≥0); no consistent strict-SSIM
  degradation across seeds (early strict is positive in 3/3; endpoint strict
  is negative only for seed 3).
- **Not claimed:** statistical significance (direction counts are descriptive),
  a uniformly positive endpoint, a T_early endpoint gain, geometric correctness,
  normal accuracy from adoption rate, multi-seed robustness of the absolute A6
  level, or production-default availability.
- Seed 3’s fixed40 endpoint (−0.182 dB) and T_early endpoint (−0.840 dB) are
  reported, not filtered. The correct summary is “early-direction repeat
  support, with a seed-3 endpoint caveat”, not “stable gain at all nodes”.
- The unseeded sampler differences in §4 weaken a pure-rotation causal claim;
  the claim is limited to this online protocol with commands/parameters fixed.

## 10. Visual evidence

Eight new contact sheets are in `results/figures/` (seed2/seed3 × fixed40
views 26/38 and two T_early views), with render/GT/diff/person-mask panels at
500/1000/2000/endpoint. Both arms remain visibly smeared at 500/1000 in these
views; 2000/endpoint are sharper. RGB smear and diff panels are image-space
observations only: they do not prove surfel-to-surface fit, normal recovery, or
that appearance gradients corrected geometry. Seed1 contact sheets remain the
reviewed N1 artifacts under `output/stage_sota/tb_n1/results/figures/`.

## 11. Deliverables and evidence map

- Report: `docs/stage_sota/tb_n2_report.md`.
- Root/contract: `output/stage_sota/tb_n2/README.md`, `PROGRESS.md`.
- Source/freeze: `source/repo/`, `freeze/freeze.json`,
  `freeze/source_identity_check.json`, `freeze/freeze_check.json`.
- CPU: `cpu/test_results.json`, `cpu/gate_decision.json`,
  `cpu/bag_140s_birth_rotation_stats.json`, logs.
- Commands/exits: `commands/launch_sequence.json`,
  `commands/environment_preflight.json`, `commands/preflight_*.json`,
  per-run `actual_commands.txt`, `commands.json`, `exit_codes.json`,
  `guard/exit.json`, `publisher.log`, `train.log`.
- Snapshots: per-run `n2_snapshots/optimizer_completed_{000500,001000,002000}.pth`,
  `n2_snapshots/snapshots.jsonl`, `terminal_checkpoint/terminal_*.pth`;
  timeline in `results/snapshot_timeline.json`.
- Evaluation: `results/eval_seed23/summary.json`, `per_image.csv`,
  `curves.csv`, `visual/`; `results/three_seed_summary.json`,
  `three_seed_per_image.csv`, `three_seed_service.csv`,
  `three_seed_snapshot.csv`, `three_seed_tables.md`,
  `report_tables.md`, `independent_recompute_check.json`,
  `leakage_check.json`, `final_validation.json`.
- Full no-hash index: `results/artifact_index.json` / `ARTIFACTS.md`
  (2,149 files, ~1.75 GB at freeze of this index).

## 12. Stop conditions and handoff

No contract stop condition was triggered: 0 zero-optimization launch failures
(limit 3), 0 scientific failures, no missing snapshot node, no leakage, no
switch failure, no command residual. No extra arm, retry, seed, hash, plan edit
or agent dispatch was made. Historical N1 deviations remain recorded in
`docs/stage_sota/tb_n1_report.md` and are unaffected.

Per the approved flow, this Coder does **not** dispatch the reviewer. The
Planner should now dispatch the independent Gemini review (and the separate
three-way hypotheses work). After that review, the normal-initialization line
is sealed; **no TB-N3**.
