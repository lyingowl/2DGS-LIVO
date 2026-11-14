# GS-A5 report (review-corrected): Latest-K4 consumption + consumption-time causal source filter

Date: 2026-11-06 (run window 07:02–07:18 UTC; archival correction 08:27 UTC)
Plan contract: `plan.md` §17 (A5-0 … A5-12)
Experiment root: `output/stage_sota/gs_a5/`
Independent review: `docs/stage_sota/gs_a5_review.md`
Audit evidence: `output/stage_sota/gs_a5/review/audit_conservation.json`,
`audit_lag_and_optimizer.json`, `audit_metrics.json`,
`visual_inspection.json`

> This is the corrected report. The first submission contained several
> factual/definitional errors (Q_fifo drop accounting, pre-dedup points
> labelled "added to map", raw iteration rate used as effective rate,
> terminal checkpoint conflated with an intermediate EXTEND snapshot, and a
> misread `decision_lag`). All corrections and the preserved initial errors
> are listed in §9.1.

**Overall verdict: GS-A5 main target is NOT met (FAIL).** The Latest-K4
mechanism did remove the ~18 s FIFO backlog and Q_latest did meet the primary
per-image quality contract (fixed-40 outside-person PSNR mean 19.059 dB), but
the run did not close the causal loop: observation-cache feed is incomplete,
processed-cloud matching is 51.1%/51.8% (target >85%), source lag is
0.52–0.53 s at the end (target <0.5 s) and 0.71–0.80 s max (target ≤0.2 s),
and terminal checkpoints are 327–378 k Gaussians (target 180–220 k).
F_latest's source filter does not pass its quality gate in this configuration
(Outside PSNR −0.043 dB, strict SSIM +0.0021 vs Q_latest). This does **not**
establish that the source-filter algorithm is invalid; the result is limited
to this broken-cache configuration.

---

## 1. Protocol actually executed

### 1.1 Frozen source and version identity

| Item | Actual |
|---|---|
| Base | A4 frozen source copy (not the dirty worktree) |
| A5 copy | `output/stage_sota/gs_a5/source/repo` |
| Freeze manifest | `prepare/source_manifest.json` |
| Files hashed | 487 |
| Manifest verify | `ok=true`, missing/changed/extra = 0 |
| Loaded modules (latest arms) | `model/gs_a5_loaded_modules.json`, 57/57 under frozen source |
| Source edits during/between arms | none |
| Runtime hot-patching | none detected |

### 1.2 Pre-run checks and their coverage limit

- **Bag timing** (`prepare/bag_timing_check.json`): 2929 RGB, 5859 cloud
  messages. Nearest RGB header for each cloud: 5858/5859 within 0.1 s,
  mean |dt| 2.08 ms, p90 10.06 ms. Bag record time is **not** callback
  arrival/ready; the JSON records this caveat.
- **CPU contract tests** (`prepare/contract_tests.json`, `.log`): 8/8 pass —
  latest eviction, atomic take, supersede callback identity,
  consumption-time causal matching (future/test/fixed-40 excluded, dt fail),
  A5 watermark fields, S1 truncated-axis `exp_avg` zeroing with
  `exp_avg_sq`/`step` untouched, guard refusal on optimization evidence,
  runner prepare contract for all three arms.
- **Coverage limit (corrected):** the 8 CPU tests do **not** cover the real
  `low_motion pose filter -> note_arrival` call chain. They must not be
  cited as a general "wiring passed" proof. The independent review identified
  this unimplemented feed path (`docs/stage_sota/gs_a5_review.md` §3.3).

### 1.3 Arms and fixed configuration

All arms: global seed **1**, 140 s source target / 160 s deadline / 170 s
hard budget, B11 frozen input paths, 0.7 Hz train admission
(`1.4285714286 s`), 32-frame replay window p=0.3, opacity reset and size
prune at 4800, S1 birth ≤0.150 m / step ≤0.250 m with truncated-axis
`exp_avg` zeroing, strict ROI photo>0.10-or-valid-geometry mask.

| Arm | Consumption | Densify interval | Batch | Source filter |
|---|---|---|---|---|
| Q_fifo | A4 oldest-K8 (bounded FIFO) | 160 | 8 | off |
| Q_latest | Latest-K4, atomic take, evict oldest pending | 220 | ≤4 | off (records match only) |
| F_latest | Latest-K4 | 220 | ≤4 | on, per-sub-cloud current-map depth/ROI |

Exact commands: `runs/<arm>/attempts/<attempt>/actual_commands.txt` and
`commands.json`. Prepare checks in `prepare.json` all passed.

### 1.4 Independent review

The independent review is **completed** at
`docs/stage_sota/gs_a5_review.md` (read-only CPU; no training/rendering).
Audit JSONs are under `output/stage_sota/gs_a5/review/`. This report adopts
the review's corrected conservation, throughput, terminal-object, decision-lag
and quality-verdict definitions. The initial machine summaries
(`results/a5_summary.json`, `results/targets.json`) are preserved unchanged as
the first submission; the corrected machine-readable version is
`results/review_corrected_summary.json`, with explicit field definitions.

---

## 2. Actual run outcomes

| Arm | Attempt | Guard | Wall | Completed iter | Terminal checkpoint | N | Effective events/s | Raw iter/s (comparison) |
|---|---|---|---|---|---|---|---|---|
| Q_fifo | `runs/Q_fifo/attempts/20261106T070247Z_a5_qf` | rc=0, ok | 177.9 s | 4121 | `terminal_004121.pth` | 378,452 | 25.836472 | 25.968870 |
| Q_latest | `runs/Q_latest/attempts/20261106T070745Z_a5_ql` | rc=0, ok | 176.7 s | 4366 | `terminal_004366.pth` | 327,844 | 27.393435 | 27.494239 |
| F_latest | `runs/F_latest/attempts/20261106T070904Z_a5_fl` | rc=0, ok | 176.7 s | 4399 | `terminal_004399.pth` | 327,638 | 27.601371 | 27.702175 |

- All three eval suites (`summary.json`, `per_image.csv`, all 552 PNGs)
  render from the terminal `terminal_*.pth` checkpoints above. N is the
  checkpoint Gaussian count.
- No retries, no restarts, no post-optimization reruns. Start failures: 0/3.
- Ready startup: 0.61 / 0.55 / 0.50 s.
- Guard lifecycle: `runs/<arm>/attempts/<attempt>/guard/exit.json`,
  `state.json`, `supervise.log`.

### 2.1 Effective throughput (corrected)

Contract: completed `optimizer_completed` events / first-to-last event
monotonic span, excluding skipped iterations.

| Arm | Completed events | Skipped | Raw iter difference | Event span (s) | Effective events/s | Target [27,30] |
|---|---|---|---|---|---|---|
| Q_fifo | 4098 | 22 | 4119 | 158.612985075 | 25.836472 | N/A (baseline exempt) |
| Q_latest | 4348 | 17 | 4364 | 158.724161661 | 27.393435 | PASS |
| F_latest | 4381 | 17 | 4397 | 158.724001176 | 27.601371 | PASS |

- Raw iteration difference/span (25.969/27.494/27.702 iter/s) is kept only
  for comparison; it counts skipped iterations and is **not** the effective
  completion-event rate.
- The [27,30] band applies only to the two latest arms. The previous
  Q_fifo baseline FAIL is withdrawn.

### 2.2 Terminal object vs intermediate EXTEND snapshot

- Q_latest's 271,298 and F_latest's 271,029 are **not** terminal maps and are
  **not** PLY files. They are in-memory Gaussian counts when point-cloud
  extending stopped (last `[EXTEND]` at iter ~3740 and ~3770). After EXTEND
  stopped, densification continued (~iter 3950 and ~4170 split/clone) and
  added ~56 k Gaussians, reaching the terminal checkpoints 327,844/327,638.
- Q_fifo's audited last-EXTEND count equals its terminal 378,452; the audit
  did not provide a distinct last-EXTEND iteration for Q_fifo.
- No terminal PLY exists on disk for any arm. No PLY was created for this
  archival correction; this round accepts the terminal checkpoint as the
  evaluation object (`ply_present=false`).
- All three runs finished below the 170 s hard limit and did not reach the
  reset/size-prune iteration 4800. That is an **observation**, not proof that
  the 180–220 k band was unreachable and not proof it is the sole cause. The
  initial report's "therefore not reachable" claim is withdrawn.

---

## 3. Conservation and queue accounting

### 3.1 Message conservation (corrected)

| Arm | recv | invalid | drop_full | enqueued | superseded | taken/deq | stop-gate drain | ledger rows | committed | ledger uncommitted | taken uncommitted |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Q_fifo | 5595 | 63 | **2014** | **3518** | 0 | 3518 | **171** | 3347 | 3334 | 13 | 184 |
| Q_latest | 5595 | 63 | 0 | 5532 | 3112 | 2420 | 0 | 5532 | 2409 | 3123 | 11 |
| F_latest | 5595 | 63 | 0 | 5532 | 3255 | 2277 | 0 | 5532 | 2267 | 3265 | 10 |

Identities:

- Q_fifo: `5595 = 63 invalid + 2014 drop_full + 3518 enqueued`;
  `3518 dequeued = 3347 ledger rows + 171 stop-gate drain`;
  `3518 taken = 3334 committed + 184 uncommitted` (184 = 13 ledger-uncommitted
  + 171 stop-gate drain).
- Q_latest: `5595 = 63 + 0 + 5532`; `5532 = 3112 superseded + 2420 taken`;
  `2420 = 2409 committed + 11 uncommitted`; ledger `5532 = 2409 + 3123`,
  where 3123 = 3112 superseded + 11 taken-uncommitted.
- F_latest: `5595 = 63 + 0 + 5532`; `5532 = 3255 + 2277`;
  `2277 = 2267 + 10`; ledger `5532 = 2267 + 3265`
  (3265 = 3255 superseded + 10 taken-uncommitted).

Definitions:

- `drop_full` is a physical bridge-queue rejection. Q_fifo has **2014**;
  the latest arms have 0. The initial "Q_fifo drop=0" statement was wrong.
- `ledger uncommitted` for latest arms includes all superseded rows; it is
  not the same as "taken but uncommitted".
- `taken uncommitted` = taken − committed.
- Q_fifo's FIFO backlog is not described as "2185 enqueued and unconsumed";
  that narrative is withdrawn. The actual losses are 2014 at enqueue and 171
  drained at stop gate.

**Zero-point "tiny" caveat (unchanged).** In Q_latest 124 of 2409 committed
rows are `reason=tiny` with `points_committed=0` (F: 124/2267; Q_fifo: 134).
These mark a successful batch commit that added no points.
`clouds_processed_no_commit` counts those zero-point rows plus
`loss_gate`/bootstrap pre-commit rows; it is a different definition from
`ledger committed`. Do not use "committed" as a synonym for "points added".

### 3.2 Point accounting (corrected)

| Arm | Points in | Sampled | After filter | Rejected | Offered to extend (per-cloud `points_committed`, pre-dedup) | Actual added by extend | Extend calls | Gaussians at last EXTEND | Terminal checkpoint N |
|---|---|---|---|---|---|---|---|---|---|
| Q_fifo | 9,928,947 | 4,067,539 | 4,067,539 | 0 | 4,050,289 | **91,677** | 431 | 378,452 | 378,452 |
| Q_latest | 16,348,362 | 2,881,461 | 2,881,461 | 0 | 2,866,944 | **84,153** | 615 | 271,298 | 327,844 |
| F_latest | 16,348,112 | 2,709,618 | 2,675,830 | 33,788 | 2,661,390 | **78,465** | 578 | 271,029 | 327,638 |

- The 4.05 M / 2.87 M / 2.66 M numbers are sums of the per-cloud
  `points_committed` field: candidates offered to `extend` **before** KD-tree
  dedup. They are not "added to map" and not the final N.
- `batch_points_committed` is a per-batch aggregate repeated on every cloud
  row. It must not be summed across rows; use per-cloud fields for totals.
- Actual extend additions are 91,677 / 84,153 / 78,465 (audit
  `audit_conservation.json`).
- Terminal N (378,452 / 327,844 / 327,638) is the cumulative map size after
  later densify/prune, not the sum of extend additions.
- F_latest: `sampled − after_filter = 33,788 = rejected` exactly.
  The `after_filter − offered-to-extend` remainder is 14,440 for F_latest,
  14,517 for Q_latest and 17,250 for Q_fifo; it is the zero-point/uncommitted
  remainder, not an unlogged drop.
- Q_fifo processed fewer clouds (3347 ledger rows) and physically dropped
  2014 at the full bridge queue; it did not supersede.

---

## 4. Timing: queue, commit, lag, first optimizer

### 4.1 Queue wait and arrival→commit

| Arm | Queue wait mean / p50 / p95 / max (ms) | Arrival→commit mean / p50 / p95 / max (ms) |
|---|---|---|
| Q_fifo | 18,571.7 / 21,949.8 / 30,500.8 / 31,269.3 | 18,817.1 / 22,181.0 / 30,799.0 / 31,644.5 |
| Q_latest | 127.8 / 130.0 / 186.4 / 457.4 | 284.2 / 277.1 / 412.4 / 635.5 |
| F_latest | 135.2 / 133.7 / 211.9 / 310.9 | 298.4 / 289.3 / 430.2 / 590.2 |

Latest-K4 removes ~18 s of FIFO queue backlog and cuts arrival→commit by
~18.5 s. This is the main mechanism win.

### 4.2 Source lag (`results/consumption.json`)

| Arm | Final (s) | Max (s) | p95 (s) | Bins ≤0.2 s |
|---|---|---|---|---|
| Q_fifo | 1.500 | 28.566 | 27.599 | 0.63% |
| Q_latest | 0.534 | 0.706 | 0.604 | 5.71% |
| F_latest | 0.523 | 0.795 | 0.606 | 3.57% |

- Target ≤0.2 s during the run: **FAIL** for both latest arms.
- Target final <0.5 s: **FAIL** narrowly (0.534 / 0.523).
- This is measured source lag. No "inherent 0.5 s processing floor" claim is
  made; the earlier text implying a proven floor is withdrawn.

### 4.3 Decision lag (definition corrected)

`decision_lag` is **not** wall-clock queue latency and **not** the maximum
arrived camera watermark. In code it is:

```text
d = matched nearest eligible cached observation source_ts - cloud source_ts
decision_lag = abs(d)
```

The matched observation comes from `observation_queue.nearest(cloud_ts,
decision_mono=now)`, i.e. the nearest *already-arrived* observation in the
2 s cache at decision time.

| Arm | Max decision lag (s) | Meaning |
|---|---|---|
| Q_latest | 1.934 | largest source-timestamp distance to the nearest cached observation |
| F_latest | 2.025 | same |

The initial report called this "late-run backlog/drain" and implied
wall-clock queue latency; that interpretation is **withdrawn**. Sparse cache
supply is a known defect (see §5.1), but without a counterfactual ablation it
cannot be asserted as the sole cause of all lag, dt_fail or visible ghosting.

### 4.4 Actual callback→ready

| Arm | Callback→ready mean / max (ms) |
|---|---|
| Q_latest | 13.17 / 105.35 |
| F_latest | 13.18 / 103.02 |

This is the real ROS-callback-to-metadata-ready interval from
`A3ObservationQueue`, not the bag record-time proxy.

### 4.5 First real optimizer completion

| Arm | Provenance | Iter | Elapsed | Committed clouds | Selected | Superseded | Pending / inflight |
|---|---|---|---|---|---|---|---|
| Q_latest | pre-implemented snapshot | 1 | 0.774 s | 22 | 28 | 1 | 4 / 2 |
| F_latest | pre-implemented snapshot | 1 | 0.775 s | 22 | 28 | 1 | 4 / 2 |
| Q_fifo | **reconstructed** from `r4/events.jsonl` + ledger commit times | 1 | — | 22 | — | — | — |

- Q_latest/F_latest: `model/gs_a5_first_optimizer_complete.json`.
- Q_fifo: the A5 snapshot writer is gated on latest-enabled, so the JSON is
  **missing**. The reconstruction uses the first `optimizer_completed`
  monotonic time and `commit_wall_mono_ns` in `model/gs_a4_clouds.csv`. The
  independent review verified that it yields the same 22 committed clouds and
  the same last source timestamp (1732437230.4468584 s) as the latest arms.
- Camera−cloud source gap: Q_fifo +11.09 s (camera ahead of committed map);
  Q_latest/F_latest −0.201 s (map committed slightly ahead of the last
  camera), showing the backlog is gone.
- First-update support (`results/first_update_<arm>.csv`): 82 / 80 / 82
  frames for Q_fifo / Q_latest / F_latest; frames with zero committed clouds
  at their first update: **0 / 0 / 0**; frames whose first committed cloud is
  within 0.2 s of the camera: **1/82, 17/80, 8/82**.

---

## 5. Consumption-time matching (A5-8)

### 5.1 What the 2 s observation cache actually saw

| Arm | Offered | Test-skipped | Admitted (non-test) | Final cache occupancy | Age-evicted |
|---|---|---|---|---|---|
| Q_latest | 1126 | 236 | 890 | 19 | 871 |
| F_latest | 1128 | 236 | 892 | 19 | 873 |

Correct count chain:

- `offered` = observations offered to `A3ObservationQueue` after the caller's
  pose filters.
- `admitted` = offered − test-skipped = **890/892**. This is the non-test
  observation count that entered the 2 s cache.
- `final cache occupancy` = 19 at run end; it is not the total admitted.
- `rate_limit 808` is a **train-admission-chain** rejection count. It is not
  a cache admission count and must not be subtracted from `offered`.
- `accepted 318` in the `pair_live` chain is also an admission-chain count,
  not "only 318 frames entered the cache". The initial review draft's
  phrasing "仅 318 进入缓存" is explicitly rejected; the cache admitted
  890/892.
- **Known implementation defect:** `note_arrival` is called after the
  low-motion pose filter, so **1654** valid non-test RGB frames were dropped
  before the cache feed. This is a clear deviation from the plan's
  "all arrived non-test/non-fixed-40 RGB" requirement. The cache supply is
  ~6.4 Hz, not the bag's 20 Hz.
- **Causal restraint:** no counterfactual run with a fixed feed exists. The
  low-motion omission is a known contributor, but it cannot be asserted as
  the sole explanation of all lag or visible ghosting.

### 5.2 Match denominators and rates

| Arm | Offered (processed) | Matched | dt fail | No obs | Matched / processed | Matched / all accepted |
|---|---|---|---|---|---|---|
| Q_fifo | — | — | — | — | N/A (no consumption matching) | N/A |
| Q_latest | 2420 | 1237 | 1157 | 26 | **51.1%** | 22.4% |
| F_latest | 2277 | 1179 | 1072 | 26 | **51.8%** | 21.3% |

- Target processed-cloud match >85%: **FAIL** (51.1% / 51.8%).
- `matched + dt_fail + no_obs = offered` exactly for both arms.
- Across all processed clouds with a nearest observation, `|dt|` p50 is
  90.5 ms and p95 is 875 ms; matched rows are by definition ≤100 ms, while
  the dt-fail tail is 0.1–1.4 s. This is consistent with sparse cache supply
  (including the 1654 low-motion omissions and 236 test exclusions), but the
  sparse-cache defect is not proven to be the sole cause.
- Q_fifo has no consumption-time A5 match fields (A4 path); its historical A4
  round match is not reused as the same metric.

---

## 6. F_latest source filter (A5-7)

Actual per-sub-cloud filter statistics
(`model/gs_a5_runtime_summary.json` → `provider.snapshot_filter`):

| Quantity | Value |
|---|---|
| Sub-clouds seen | 2153 |
| Matched to an observation | 1121 |
| dt fail / no obs | 1006 / 26 |
| Matched with no person box | 456 |
| Usable (rendered/filtered) | 665 |
| Bootstrap | 1 |
| ROI points | 69,610 |
| ROI points with valid depth | 65,806 |
| Points seen | 2,709,618 |
| Inside person boxes | 276,092 |
| Rejected by source filter | **33,788** |
| Rejected / inside | 12.2% |
| Rejected / all seen | 1.25% |
| Render calls / cache hits | 272 / 393 |
| Render time total | 6.71 s (24.7 ms/call) |

- The filter rejects only matched frames with a box and positive depth;
  no-box, no-depth, dt-fail and bootstrap clouds are retained and counted
  separately, as required.
- Filter coverage is partial: 1006 sub-clouds had `dt_fail`, 456 matched
  sub-clouds had no box, and the rejected 33,788 points are only 1.25% of all
  seen points. This is consistent with the run not forming a closed loop.
- Projection dumps: **6** (cap 8), first two sub-clouds, in
  `results/figures/source_filter_projections/`, indexed by
  `results/figures/source_filter_projections.json`.
- No GT RGB or GPU image is stored in the cache; only pose/K/metadata/boxes.
- **Do not generalize:** F_latest's failure to beat Q_latest in this
  broken-cache configuration is not evidence that the source-filter algorithm
  is invalid.

---

## 7. Quality (fixed 40 / last 98 / Person-16)

All metrics are per-image means. Pooled values are shown in parentheses and
are supplementary. "Legacy" and "strict" are two SSIM protocols on the
outside-person background; they are not interchangeable.

### 7.1 Fixed-40

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_fifo | 17.553 (16.954) | 18.741 (18.427) | 0.6016 | 0.6025 |
| Q_latest | 17.845 (17.204) | **19.059** (18.766) | 0.6104 | 0.6115 |
| F_latest | 17.808 (17.171) | 19.017 (18.732) | 0.6125 | 0.6135 |

### 7.2 Last-98 terminal train frames

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_fifo | 15.846 (15.228) | 18.285 (17.764) | 0.5713 | 0.5715 |
| Q_latest | 15.840 (15.224) | 18.532 (17.911) | 0.5739 | 0.5741 |
| F_latest | 15.846 (15.171) | 18.541 (17.907) | 0.5733 | 0.5736 |

### 7.3 Paired deltas (`results/paired_deltas.json`, audit `audit_metrics.json`)

| Pair / split | Metric | Mean Δ | Wins / losses | Within-run per-image SE |
|---|---|---|---|---|
| Q_latest − Q_fifo, fixed40 | Outside PSNR | **+0.3186 dB** | 26 / 14 | 0.1003 |
| Q_latest − Q_fifo, fixed40 | Strict SSIM | **+0.0090** | 24 / 16 | 0.0034 |
| Q_latest − Q_fifo, last98 | Outside PSNR | **+0.2468 dB** | 60 / 38 | 0.0759 |
| Q_latest − Q_fifo, last98 | Strict SSIM | +0.0026 | 56 / 42 | 0.0023 |
| F_latest − Q_latest, fixed40 | Outside PSNR | **−0.0425 dB** | 18 / 22 | 0.0523 |
| F_latest − Q_latest, fixed40 | Strict SSIM | **+0.0021** | 21 / 19 | 0.0020 |
| F_latest − Q_latest, last98 | Outside PSNR | +0.0096 dB | 53 / 45 | 0.0515 |
| F_latest − Q_latest, last98 | Strict SSIM | −0.0005 | 53 / 45 | 0.0013 |

The SE is the sample standard error of the per-image deltas **within this
single run/seed**. It measures across-image dispersion, not cross-run
stability, not algorithm significance.

### 7.4 Person-16 (frozen A2 identities, 16 fixed frames with person pixels)

| Arm | Outside PSNR | Person PSNR | Outside strict SSIM |
|---|---|---|---|
| Q_fifo | 18.709 | 12.741 | 0.5661 |
| Q_latest | 19.134 | 12.770 | 0.5783 |
| F_latest | 19.119 | 12.906 | 0.5817 |

- F−Q person PSNR +0.137 dB (8 wins / 8 losses, within-run SE 0.130).
- F−Q Person-16 outside PSNR −0.015 dB (aggregate).
- F−Q Person-16 outside strict SSIM +0.0034 (aggregate, not paired).
- **Interpretation limit:** high photometric error inside the person box
  cannot by itself establish a geometric ghost. The reverse claim — that the
  model is mainly "actively not fitting" the dynamic person — is also not
  proven. Keep only the directly observed statement: static background and
  visible ghosting show no consistent improvement in this configuration.
- Person-16 is the A2 detected-box subset, not complete dynamic GT.

### 7.5 Target interpretation (corrected)

- **Q_latest main contract:** fixed-40 outside-person PSNR per-image mean is
  **19.059 dB ≥ 19 dB → PASS**. The pooled value 18.766 dB is supplementary
  weighting information; it is **not** a separate failure gate. The initial
  report's "PASS mean / FAIL pooled" framing is withdrawn.
- **F_latest:** 19.017 dB per-image mean, below the 20 dB target → **FAIL**.
- **F−Q outside PSNR ≥ +0.2 dB:** −0.043 dB → **FAIL**.
- **F−Q strict SSIM ≥ +0.005:** +0.0021 → **FAIL**.
- F_latest does not pass its quality gate in this configuration. This is not
  a general claim that the source-filter algorithm is invalid.

### 7.6 Visual inspection (independent review completed)

The independent reviewer inspected `contact_fixed_a5.jpg`,
`contact_person16_a5.jpg` and all six source-filter projections; details are
in `output/stage_sota/gs_a5/review/visual_inspection.json` and
`docs/stage_sota/gs_a5_review.md` §6. Executor observations are consistent
with the review:

- **Blur / color speckle:** all three arms show heavy blur and dense color
  speckle on the floor, mesh netting and thin structures (tripod, shelving,
  cables). No arm is visually clean at the 140 s budget.
- **Static background / visible ghosting:** Q_latest and F_latest do not show
  a consistent visible improvement over each other. For ord_26 the background
  MAE is 29.57/29.08/29.50 (Q_fifo/Q_latest/F_latest) and sharpness variance
  135.6/137.5/138.8; for ord_28 background MAE is 21.52/21.41/21.52. These
  differences are small and not a consistent F win.
- **Person regions:** the person is visibly blurred/partially missing in
  several frames, and the F diff still shows a person-shaped residual. But
  the high person-box photometric error is **not** proof of a geometric
  ghost, nor proof of mainly active non-fitting. It is a dynamic-foreground
  residual that this static-map evaluation cannot by itself classify.
- **Source projection:** in `subcloud_uid14_20281c3f_mdt0.0000.jpg`, green
  points are kept and red points are rejected inside the blue person box, so
  the rejection path is genuinely active. Coverage was partial (see §6), so
  this does not establish a closed-loop purification gain.

---

## 8. Plan §17 item-by-item status

Legend: PASS / FAIL / PARTIAL / MISSING / N/A.

| Item | Status | Actual / evidence |
|---|---|---|
| A5-0 bag timing + caveat | PASS | `prepare/bag_timing_check.json` |
| A5-1 freeze, same version, no hot-fix | PASS | `prepare/source_manifest.json` (487, verify ok); 57/57 loaded modules under frozen source; 0 source edits |
| A5-2 Q_fifo formal baseline (K8, 160, S1, ROI, sourceF off) | PASS | `runs/Q_fifo/.../prepare.json`; run rc=0 |
| A5-3 Q_latest atomic latest-K4, supersede | PASS | queue stats `superseded=3112`, `latest_take_max=4`, `pending=inflight=0` |
| A5-4 latest entry never rejects newest | PASS | latest `dropped_queue_full=0`; superseded explicit; `accepted = superseded + taken`. (Q_fifo baseline separately had 2014 full-queue drops.) |
| A5-5 interval 220 + N/rate target | PARTIAL | interval 220; latest effective event rates 27.393/27.601 events/s PASS [27,30]; Q_fifo 25.836 exempt; terminal N 378,452/327,844/327,638 FAIL 180–220 k. Iter 4800 not reached is an observation, not an unreachability proof. |
| A5-6 consumption-time matching, no future/holdout leak | PARTIAL | causal matching implemented/tested; processed match 51.1/51.8% (target >85% FAIL); observation cache did not implement all-arrived feed |
| A5-7 F per-sub-cloud source filter | PASS (implemented) / FAIL (effect) | 665 usable sub-clouds, 33,788 points rejected, 6.71 s render; no quality gain in this config |
| A5-8 lag ≤0.2 s, end <0.5 s, match >85%, first-opt watermark | FAIL (lag/match), PASS (first-opt) | final 0.523–0.534 s, max 0.706–0.795 s; match 51.1/51.8%; first-opt 22 committed |
| A5-9 quality/coverage targets | PARTIAL/FAIL | Q_latest main contract 19.059 mean PASS (pooled 18.766 supplementary); F 19.017 FAIL 20 dB; F−Q targets FAIL; Person-16 no consistent improvement; SE is within-run |
| A5-10 assets + independent visual review | PASS | 552 PNGs per arm; contact sheets; 6 projections; independent review completed (`docs/stage_sota/gs_a5_review.md`, `review/visual_inspection.json`) |
| A5-11 CPU tests before runs | PARTIAL | 8/8 CPU tests pass, but they do not cover the `low_motion -> note_arrival` real call chain; no general wiring-pass claim |
| A5-12 budget/arm rotation | PASS | 3 arms only, 140/160/170 s, rc=0, no extra arm/probe/offline continuation |

**Overall: GS-A5 main target FAIL.** Latest-K4 queue mechanism PASS; Q_latest
main quality contract PASS (mean-per-image); match/lag/map-size targets FAIL;
full-observation-cache implementation FAIL; F_latest quality gate FAIL in this
configuration.

---

## 9. Missing evidence, deviations, and errata

### 9.1 Preserved initial-submission errors and corrections

| # | Initial statement (first submission) | Correction | Evidence |
|---|---|---|---|
| 1 | Q_fifo `drop_full=0`, `enqueued=5532`, `2185 unconsumed` | `5595 = 63 invalid + 2014 drop_full + 3518 enqueued`; `3518 deq = 3347 ledger + 171 stop-gate drain` | `review/audit_conservation.json` |
| 2 | "Added to map" 4,050,289 / 2,866,944 / 2,661,390 | Those are per-cloud `points_committed`, pre-dedup candidates offered to extend; actual extend additions 91,677 / 84,153 / 78,465; terminal N 378,452 / 327,844 / 327,638 | `review/audit_conservation.json` |
| 3 | Effective rate 25.969 / 27.494 / 27.702 iter/s | Effective completion-event rates 25.836472 / 27.393435 / 27.601371 events/s (4098/4348/4381 events over 158.612985075/158.724161661/158.724001176 s); raw rates only for comparison; Q_fifo exempt from [27,30] | `review/audit_lag_and_optimizer.json` |
| 4 | 271,298/271,029 treated as final or N-band unreachable claim | They are last-EXTEND in-memory snapshots (~iter 3740/3770); eval uses terminal_004121/004366/004399.pth (378,452/327,844/327,638); no PLY; iter 4800 not reached is only an observation | `review/audit_conservation.json`; review §5.3 |
| 5 | `decision_lag >1.9 s` called late-run backlog/drain wall-clock latency | `decision_lag = |matched nearest eligible cached observation source_ts − cloud source_ts|`; not wall-clock queue latency, not max arrived camera watermark | `review/audit_lag_and_optimizer.json` |
| 6 | 318 accepted-chain frames risked being read as cache admissions | Observation offered 1126/1128, test-skipped 236, admitted 890/892; `rate_limit 808` is admission-chain, not cache; low_motion 1654 dropped before `note_arrival` is the known unimplemented all-source observation defect | review §3.3–§4.3 |
| 7 | Q_latest mean PASS but pooled FAIL presented as a second gate | Mean-per-image 19.0593 dB is the primary contract PASS; pooled 18.7657 is supplementary only | `review/audit_metrics.json`; review §1–§2 |
| 8 | Person-box high error treated as geometric ghost / low PSNR attributed to active non-fitting | High person-box photometric error cannot alone prove geometric ghost, nor prove mainly active non-fitting; keep only observed no-consistent static-background/visible-ghost improvement; F current config does not pass; no algorithm-invalid generalization | review §2.3, §6 |
| 9 | 8/8 CPU tests cited as general wiring pass | 8/8 pass but do NOT cover the `low_motion -> note_arrival` real call chain; no general wiring-pass claim | review §3.3 |
| 10 | Independent reviewer visual pass pending | Independent review completed; results linked in §1.4/§7.6 and `review/visual_inspection.json` | `docs/stage_sota/gs_a5_review.md` |

### 9.2 Remaining missing evidence / gaps (not hot-fixed)

1. **Full observation cache is not implemented.** `note_arrival` sits after
   the low-motion pose filter; 1654 valid non-test RGB frames are dropped
   before the cache. This is a real implementation defect against the plan.
   No counterfactual run exists, so it is not asserted as the sole cause of
   all lag or ghosting.
2. **Q_fifo A5 runtime files are missing by writer design.** The
   `gs_a5_first_optimizer_complete.json`, `gs_a5_runtime_summary.json`,
   `gs_a5_observations.csv`, and `gs_a5_loaded_modules.json` writers are
   gated on `_a5_latest_enabled`. Q_fifo has the A4 ledger,
   `runtime_source_sha.json`, and a **reconstructed** first-optimizer
   watermark; the review verified the reconstruction. Recorded as missing,
   not hot-fixed.
3. **No terminal PLY.** Eval uses terminal `*.pth` checkpoints; intermediate
   EXTEND counts are not PLYs. No new PLY was created for this archival
   correction.
4. **Zero-point tiny commits.** 124 latest-arm rows are `committed=true` with
   zero points; `clouds_processed_no_commit` uses a different definition.
5. **`stored` in the observation summary is final occupancy (19), not total
   admitted (890/892).** Total admitted is `offered − skipped_test`.
6. **Source projections are 6 (cap 8)**, first two sub-clouds; evidence the
   path ran, not a diverse survey.
7. **Single seed.** All quality deltas are candidate-level; the paired SE is
   within-run across-image dispersion, not cross-run significance.
8. **No end-to-end FPS claim.** 25.836–27.601 effective events/s excludes
   publisher, ROS, startup, terminal checkpoint/export.
9. **Outside-person PSNR is not full-frame D2-A′.** The A5 values
   (18.741/19.059/19.017) are a masked domain and must not be directly
   compared to full-frame D2-A′ 18.64.
10. **One terminal-eval retry, no training retry.** The first Q_fifo eval
    invocation failed because the frozen source copy has no `output/`, while
    `utils.terminal_eval` binds its default data manifest relative to its own
    package root. It was rerun through `prepare/a5_eval_entry.py`, which loads
    the frozen eval entry unchanged and overrides only that data path. No
    training artifact, source byte, or attempt was changed or restarted.
11. **Model-cost status** is an observation only; this correction does not
    change runtime code or introduce a cost model.

---

## 10. Artifact index

```
output/stage_sota/gs_a5/
├── PROGRESS.md
├── README.md
├── prepare/
│   ├── bag_timing_check.json
│   ├── contract_tests.json / contract_tests.log
│   ├── source_manifest.json
│   ├── a5_eval_entry.py          # data-path-only wrapper for frozen eval
│   └── a5_summary.py             # CPU consolidation (initial, unchanged)
├── source/repo/                  # read-only frozen A5 source (487 files)
├── review/
│   ├── audit_conservation.json
│   ├── audit_lag_and_optimizer.json
│   ├── audit_metrics.json
│   └── visual_inspection.json
├── runs/
│   ├── Q_fifo/attempts/20261106T070247Z_a5_qf/
│   ├── Q_latest/attempts/20261106T070745Z_a5_ql/
│   ├── F_latest/attempts/20261106T070904Z_a5_fl/
│   └── <arm>/results/<arm_lower>/
│       ├── summary.json
│       ├── per_image.csv
│       └── images/               # 552 PNGs per arm
└── results/
    ├── a5_summary.json           # initial summary, preserved unchanged
    ├── targets.json              # initial verdicts, preserved unchanged
    ├── review_corrected_summary.json  # corrected, with field definitions
    ├── consumption.json
    ├── paired_deltas.json
    ├── first_update_<arm>.csv
    └── figures/
        ├── contact_fixed_a5.jpg
        ├── contact_person16_a5.jpg
        ├── source_filter_projections.json
        └── source_filter_projections/*.jpg
```

Per-attempt evidence:

- `guard/exit.json`, `guard/state.json`, `guard/supervise.log`
- `run_result.json`, `environment.json`, `runtime_source_sha.json`
- `actual_commands.txt`, `commands.json`, `prepare.json`
- `a5_<run>/model/loss_log.csv`, `r4/events.jsonl`,
  `model/gs_a3_mask_frames.csv`
- `model/gs_a4_clouds.csv` (Q_fifo) or `model/gs_a5_clouds.csv` (latest)
- `model/gs_a5_first_optimizer_complete.json` (latest only)
- `model/gs_a5_runtime_summary.json`, `model/gs_a5_observations.csv`,
  `model/gs_a5_loaded_modules.json` (latest only)
- `model/gs_a5_source_projections/*.jpg` (F_latest only)

---

## 11. What this round supports and does not support

**Supports (measured on one seed):**

- Latest-K4 with atomic take and explicit supersede removes the ~18 s FIFO
  queue backlog: mean queue wait 18.57 s → 0.13 s, arrival→commit
  18.82 s → 0.28–0.30 s.
- Q_latest (Latest-K4 + interval 220) meets the primary quality contract:
  fixed-40 outside-person per-image mean 19.059 dB (pooled 18.766
  supplementary), +0.319 dB / +0.0090 strict SSIM over Q_fifo.
- Latest-arm effective completion throughput is 27.393 / 27.601 events/s,
  inside [27,30].
- The conservation/queue ledger closes exactly at message level under the
  corrected definitions; latest arms use explicit supersede and do not claim
  no-drop.

**Does not support:**

- A ≤0.2 s source-lag claim (measured 0.52–0.80 s).
- A >85% matching claim (measured ~51%).
- A 180–220 k point-count claim (terminal checkpoints 327–378 k).
- A source-filter quality win (F−Q outside PSNR −0.043 dB; strict SSIM
  +0.0021, below +0.005).
- A claim that F_latest proves the source-filter algorithm invalid; the run's
  observation cache was not fully implemented.
- Any end-to-end real-time/FPS claim, or any direct comparison of the
  outside-person PSNR to full-frame D2-A′.
- Any cross-run significance claim from the within-run per-image SE.

The next decision (fix the observation feed, tune the filter, or accept
Q_latest as the candidate) belongs to review; this correction does not
hot-fix, retrain, render, or launch a fourth arm.
