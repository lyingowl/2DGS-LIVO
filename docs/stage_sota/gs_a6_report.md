# GS-A6 report: complete observation cache + P1/P2 source filter

Date: 2026-11-06 (run window 11:06–11:13 UTC)
Plan contract: `plan.md` §18 (A6-0 … A6-10)
Experiment root: `output/stage_sota/gs_a6/`
Source: frozen A5 Q_latest base copy, extended and frozen read-only
`output/stage_sota/gs_a6/source/repo` (494 files, path/size/mode manifest,
no repeated full SHA-256 manifest).

**Verdict:** Q_clean passes the mechanism gate (complete observation cache,
98.79% processed match) and keeps the ~19 dB outside-person quality
(19.068 dB mean). F_clean also passes the cache/match gate (98.56%) and its
P1/P2 paths fire, but its quality is negative: fixed-40 outside-person PSNR
drops to 18.773 dB (F−Q −0.296 dB) and strict SSIM to 0.5969 (F−Q −0.0204),
with observed static-detail degradation and deletion risk. The P1 and P2
contributions to that degradation are **not separated**, so the causal wording
is limited to "static-detail degradation / deletion risk" rather than a proven
specific-path deletion. F_clean is therefore **not supported in this fixed-rule
configuration**. This does not establish that the P1/P2 mechanism is invalid;
it is a negative result for these initial thresholds (0 px / Q25 / 0.6 m /
P2 τ) without a decomposition arm. A6−A5 combines the cache completion and
interval 220→280 changes, as approved; no decomposition arm was run.

---

## 1. Protocol actually executed

- Two online arms, same seed 1 and same frozen source:
  `Q_clean → F_clean`.
- Base: A5 Q_latest (Latest-K4, atomic take, explicit supersede, no wait for
  full batch); interval **280** for both arms; S1 birth/step, B11 0.7 Hz
  admission, window 32/K32-p.3, reset/size 4800, ROI loss mask, LR unchanged.
- Budget: source 140 s / ready 160 s / hard 170 s.
- Q_clean: source filter OFF; same observation cache/matching and metadata cost
  as F_clean; no source depth render and no point rejection.
- F_clean: only added switch is `--gs_a6_source_filter`; per-sub-cloud P1/P2.
- The two actual train command lines differ only in run-id/arm/output paths and
  the `--gs_a6_source_filter` switch (verified token diff; no other A6/A5 flag
  difference).
- One attempt per arm, no restart, no third arm, no GPU probe/P5/replay/offline
  continuation/sweep. Start failures: 0/2.
- Frozen lifecycle: `scripts/gs_a6_run_guard.py` (`setsid`, persistent
  `state.json`/`exit.json`), model disconnect independent.
- Source paths/sizes/modes: `prepare/source_paths.json`; actual loaded paths:
  `model/gs_a6_loaded_paths.json` per arm (no repeated full hash).

### 1.1 Independent audit inputs used for this corrected report

- `output/stage_sota/gs_a6/review/audit_extend_points_and_batches.json`
- `audit_leakage_and_sequences.json`
- `audit_metric_verification.json`
- `audit_p1_p2_conservation.json`

These audits are the authority for the corrected extend counts, the
stored/skipped identity accounting, the accepted-total vs train-subset
distinction, and the P1/P2 union identity. The final independent review is now
delivered at `docs/stage_sota/gs_a6_review.md` and has been consumed by the
Planner; the identity and rate items below use that review plus the landed
audits. The initial machine summary `results/a6_summary.json` is preserved
unchanged; the corrected summary is
`results/review_corrected_summary.json`.

---

## 2. Actual runs

| Arm | Attempt | Guard | Wall | Iter | Terminal checkpoint | N |
|---|---|---|---|---|---|---|
| Q_clean | `runs/Q_clean/attempts/20261106T110636Z_a6_qc` | rc=0, ok | 177.1 s | 4462 | `terminal_004462.pth` | 305,129 |
| F_clean | `runs/F_clean/attempts/20261106T111034Z_a6_fc` | rc=0, ok | 176.5 s | 4520 | `terminal_004520.pth` | 271,171 |

Ready startup: 0.506 / 0.512 s. All eval renders/metrics use the terminal
`*.pth` above; no terminal PLY was created or used.

### 2.1 Effective throughput

| Arm | Completed events | First/last iter | Event span (s) | Effective events/s = events/span | Historical (n−1)/span | Raw iter/s (comparison) |
|---|---|---|---|---|---|---|
| Q_clean | 4447 | 1 / 4461 | 158.624459576 | **28.034768483289** | 28.028464 (historical) | 28.116723 |
| F_clean | 4504 | 1 / 4519 | 158.733284596 | **28.374641219473** | 28.368341 (historical) | 28.462839 |

Target 28–30 effective events/s: **PASS** both. The contract rate is
`completed_events / first-to-last span` (4447/158.624459576 and
4504/158.733284596). The earlier 28.028464/28.368341 are the reciprocal of
the mean completion interval, `(n−1)/span`; they are retained only as
historical comparison. Raw iteration difference/span is comparison only.

---

## 3. Complete observation cache (A6-0)

The metadata cache hook is now before the low-motion pose filter and before
the rate limit, after identity/pose/K/source metadata are available. It stores
numbers only (pose/K/identity/boxes); no RGB or GPU image and no per-frame GPU
training Camera.

### 3.1 Layer accounting

| Quantity | Q_clean | F_clean |
|---|---|---|
| Bridge cloud recv | 5595 | 5595 |
| Bridge invalid / drop / enqueued | 63 / 0 / 5532 | 63 / 0 / 5532 |
| Camera metadata offered | 2785 | 2786 |
| Test-skipped | 366 | 367 |
| Non-test admitted to 2 s cache | **2419** | **2419** |
| — of which low-motion pose | **1522** | **1526** |
| — of which valid pose | 897 | 893 |
| Admitted with ≥1 box | 1378 | 1378 |
| Final cache occupancy | 36 | 36 |
| Age-evicted | 2383 | 2383 |
| `pair_live` low-motion / rate-limit / **accepted total (test+train)** | 1653 / 815 / 317 | 1657 / 811 / 318 |

- **Low-motion no longer blocks metadata:** 1653/1657 low-motion decisions,
  1522/1526 of their non-test observations were stored. The previous A5 defect
  (low-motion dropped before `note_arrival`) is removed.
- **Rate limit does not block metadata:** 815/811 rate-limited frames are
  downstream train-admission decisions; the cache hook already ran before
  them. They are not subtracted from the 2419 admitted observations.
- **Test/fixed-40 (corrected):** `skipped_test` is 366/367 and contains all
  **40/40** fixed-40 MD5s; `fixed40_in_stored_cache=0` and
  `test_in_stored_cache=0`. The dedicated `fixed40` counter is 0 because the
  test branch is checked first; it does **not** mean fixed-40 identities were
  absent from the queue. Separately, 25 fixed-40 frames are inside the test
  count of the mixed accepted total (§3.2); fixed40 is a subset of test, not
  an extra bucket. The true train identity is resolved at 82/82 train, with
  0 test/fixed40 in cache/train/replay/optimizer. Authoritative identity
  counts: `test_md5_count=387`,
  `fixed40_md5_count=40`.
- `gs_a6_observations.csv` is the per-identity ledger with `outcome`
  (`stored`/`skipped_test`), `train_state` (`valid`/`low_motion`), timestamp,
  callback/ready and boxes. Rows: 2785/2786.
- Callback→ready mean 13.87 / 13.90 ms, max 100.59 / 72.55 ms.

### 3.2 Reported accepted total is not train admitted

`pair_live` "accepted" is a mixed test+train branch total. The final Haiku
review (`docs/stage_sota/gs_a6_review.md` §4) resolved the true train identity
from `pair_live` and the `selected ∩ accept_train` intersection:

| Field | Q_clean | F_clean |
|---|---|---|
| reported accepted total | 317 | 318 |
| test branch in accepted total | 235 | 236 |
| **true train branch in accepted total** | **82** | **82** |
| fixed40 inside test in accepted total | 25 | 25 |
| fixed40 inside train branch | **0** | **0** |

- `fixed40` is a **subset of the test holdout**, not an extra mutually
  exclusive bucket: all 25 fixed40 frames are inside the 235/236 test count.
  The correct layering is `317 = 82 train + 235 test` and
  `318 = 82 train + 236 test`; subtracting fixed40 again is wrong.
- The 82 train MD5s are all frozen-split `train`; the 235/236 test MD5s are
  all frozen-split `test`. No test or fixed40 identity entered the stored
  observation cache, the train pool, the history replay pool, or optimizer
  selection.
- Optimizer sampling: 4462/4520 `selected` events reduce to 82/82 unique
  occurrences, all in `accept_train`, 0 in `accept_test`.
- History replay: 39 sampled uids, 0 test/fixed40.
- **No training-set leakage was detected** in A6. The audit field
  `train_accepted_count = 317/318` is misnamed; it is the mixed total.
- The two admission sequences are still **not identical**: Q 317 vs F 318,
  common prefix 174, one F-only frame
  (`0e76608f86ca576adea814fc5d642d6a`). The reason is now resolved as
  consumption-side timing (F took 261 fewer clouds) and history-replay RNG
  divergence from row 50, not missing identity layering.

- `gs_a6_observations.csv` is the per-identity ledger with `outcome`
  (`stored`/`skipped_test`), `train_state` (`valid`/`low_motion`), timestamp,
  callback/ready and boxes. Rows: 2785/2786.
- Callback→ready mean 13.87 / 13.90 ms, max 100.59 / 72.55 ms.

### 3.3 Gate order evidence

`scene/__init__.py` calls `_a6_cache_observation` before the
`if pose_drop_reason is None` training block and before
`train_accept_rate_decision`. CPU test `gate_order_before_low_motion_and_rate`
checks this order; the low-motion/outlier/test/fixed-40/identity-missing
semantics are tested through the real provider method.

---

## 4. Consumption-time matching (A6-5)

| Arm | Processed | Matched | dt fail | No obs | Matched/processed | Matched/all accepted |
|---|---|---|---|---|---|---|
| Q_clean | 2489 | 2459 | 26 | 4 | **98.79%** | 44.45% |
| F_clean | 2228 | 2196 | 27 | 5 | **98.56%** | 39.70% |

- Target >85% processed match: **PASS** both. This closes the A5 mechanism gap.
- `matched + dt_fail + no_obs = processed` exactly.
- Mean `|dt|` among matched-or-failed rows: 7.52 / 7.27 ms.
- All accepted denominator includes 3043/3304 superseded clouds; superseded
  clouds remain in the accepted/ledger denominators and are not hidden.
- F filter denominator detail (aggregate): 2107 filter sub-clouds; snapshot
  matched 2077, dt-fail 25, no-obs 5; matched with no box 1011; boxes used
  1381; boxed candidate points 95,104; actual filtered sub-cloud rows 990,
  kept-with-box rows 76.

---

## 5. Timing / watermarks (A6-8)

| Arm | Source lag final / max / p95 (s) | Bins ≤0.2 s | Queue wait mean (ms) | Arrival→commit mean (ms) |
|---|---|---|---|---|
| Q_clean | 0.332 / 0.676 / 0.565 | 3.57% | 126.29 | 277.03 |
| F_clean | 0.493 / 0.810 / 0.628 | 2.14% | 140.54 | 303.44 |

- Final source lag <0.5 s: **PASS** (0.332 / 0.493).
- Run-long ≤0.2 s: **FAIL** (max 0.676 / 0.810; only 3.6%/2.1% of bins).
- Latest-K4 still removes the old FIFO backlog: queue wait ~0.13–0.14 s and
  arrival→commit ~0.28–0.30 s, versus A5 Q_fifo's 18.57 s / 18.82 s.
- `decision_lag` is the source-timestamp distance
  `max |matched nearest eligible cached observation source_ts - cloud source_ts|`:
  0.111 / 0.141 s. It is **not** wall-clock queue latency.
- Final watermark (both arms): last committed cloud source_ts
  1732437369.6717243 s; last camera source_ts 1732437369.4704943 s;
  camera−cloud = −0.201 s (map committed slightly ahead of the last camera).
  The 1 s-bin lag series' last bin uses its own last committed/max-arrived
  watermarks, which is why its final value (0.332/0.493 s) differs slightly
  from the terminal camera−cloud gap.
- First real optimizer completion (iter 1):

| Arm | Committed clouds | Selected | Superseded | Pending/inflight | Last committed source ts |
|---|---|---|---|---|---|
| Q_clean | 25 | 27 | 6 | 4 / 1 | 1732437230.4468584 |
| F_clean | 22 | 27 | 2 | 4 / 1 | 1732437230.4468584 |

The A5-style first-optimizer JSON has an empty `arm` field for A6 (the writer
still reads `_a5_arm`); the arm is recorded in `gs_a6_runtime_summary.json`.
This is a logging gap, not an execution gap.

---

## 6. F_clean P1/P2 source filter (A6-4a/b/c)

### 6.1 Aggregate buckets

| Quantity | Value |
|---|---|
| Filter sub-clouds | 2107 |
| Snapshot matched / dt-fail / no-obs | 2077 / 25 / 5 |
| Matched with no box | 1011 |
| Boxes used | 1381 |
| Inside-image points | 435,551 |
| Boxed candidate points | 95,104 |
| P1 rejected | **49,293** |
| P2 rejected | **27,455** |
| P1-only / P2-only / both | 25,820 / 3,982 / 23,473 |
| **Union rejected (unique points)** | **53,275** |
| Kept points in boxed sub-clouds (not global) | 1,303,986 |
| Alpha-low P1 rejected | **3,012** |
| No-map P1 rejected | 0 |
| Bootstrap sub-clouds / P1 rejected | 1 / 0 |
| P2 skipped: no map / alpha / depth | 0 / 5,748 / 0 |
| P1 z_fg range | 0.974 – 9.587 m |
| Source renders / cache hits | 479 / 587 |
| Source render time | 12.35 s |

- P1 is map-independent and fired on 3,012 points even where render alpha was
  below 0.8. This is the required proof that low-alpha cannot silently pass all
  person candidates.
- The single bootstrap sub-cloud had no matched box, so actual bootstrap P1
  rejection is 0; the CPU fixture `p1_bootstrap_applies` proves P1 fires on a
  bootstrap sub-cloud with a box. The filter is called before `_bootstrap`, so
  there is no "add then filter" hole.
- No-map actual rejection is 0 because `no_map_subclouds=0` (the map existed by
  the first matched box); the CPU fixture `p1_no_map_rejects_foreground` proves
  P1 alone rejects without a map and without calling render.
- P2 uses strict `z < z_render - max(0.15, 0.03z)`; CPU test
  `p2_strict_inequality_equality_kept` verifies equality is kept.
- Multi-box union: CPU test `multi_box_union_unique` verifies overlapping boxes
  do not double-count a point.
- `kept_points=1,303,986` is **kept points inside boxed sub-clouds**, not the
  global after-filter kept total (2,589,353). It must not be used as a global
  denominator.
- **Per-cloud P1/P2 bucket columns are empty** in `gs_a5_clouds.csv`: the
  provider copied `a6_*` keys while the filter info uses unprefixed keys
  (`p1_rejected`, …). Per-cloud `points_rejected` and `filter_reason` are
  intact, and the aggregate `provider.snapshot_filter` is intact. This is
  missing per-cloud evidence, not a hot-fixed run.
- 990 sub-cloud rows were actually filtered and 76 kept with boxes; 53,275
  points is the sum of per-cloud `points_rejected`.

### 6.2 Representative projections

7 early/mid/late projections are saved under
`results/figures/source_filter_projections/` and indexed by
`source_filter_projections.json`. Red = P1-only, magenta = P2-only,
orange = both, green = kept; blue rectangles are original 0 px boxes.
`a6_00150_uid16_b16dd623_mdt0.0101.jpg` shows red P1 and magenta P2 points at
boxed projections, confirming both paths ran. However, the projections are
white-background scatter with boxes and **no source RGB**; they cannot
visually confirm that the rejected points are person rather than background.
Low-alpha P1=3,012 is aggregate-count evidence, not a visual identity proof.

---

## 7. Conservation and points (A6-8)

### 7.1 Messages

| Arm | recv | invalid | drop_full | enqueued | superseded | taken | committed | taken uncommitted |
|---|---|---|---|---|---|---|---|---|
| Q_clean | 5595 | 63 | 0 | 5532 | 3043 | 2489 | 2484 | 5 |
| F_clean | 5595 | 63 | 0 | 5532 | 3304 | 2228 | 2218 | 10 |

Identities: `5595 = 63 + 0 + 5532`; `5532 = superseded + taken`;
`taken = committed + uncommitted`; `ledger rows = 5532` includes superseded
rows with `committed=false`. `pending = inflight = 0` at end.

### 7.2 Points (do not confuse the four quantities)

| Arm | Input | Sampled | After filter | Rejected | Pre-dedup `points_committed` sum | Actual batch extend calls | Actual added by batch extend | Terminal N |
|---|---|---|---|---|---|---|---|---|
| Q_clean | 16,348,403 | 2,970,942 | 2,970,942 | 0 | 2,965,300 | **634** | **87,102** | 305,129 |
| F_clean | 16,348,541 | 2,642,628 | 2,589,353 | **53,275** | 2,575,911 | **566** | **73,679** | 271,171 |

- Correct actual values are from `train.log` batch extends and
  `review/audit_extend_points_and_batches.json`: Q_clean 634 calls / 87,102
  points; F_clean 566 / 73,679.
- **Historical error preserved:** the initial report's 2,358 / 315,691 and
  2,097 / 260,358 were produced by summing `cloud_outcome.added_points` on
  every constituent cloud; each batch total was duplicated across ~3.6 cloud
  outcomes. Those values are **not current** and are kept only as the
  erroneous first-submission history.
- F: `sampled − after_filter = 53,275 = rejected` exactly.
- `points_committed` is the per-cloud pre-dedup candidate sum offered to
  `extend`; it is not actual additions.
- `batch_points_committed` is a per-batch value repeated on every cloud row and
  must not be summed; the same duplication trap applies to per-cloud
  `cloud_outcome.added_points`.
- Terminal N is the checkpoint map size after later densify/prune. Candidate
  points, union-rejected points, actual batch additions and terminal N are four
  separate quantities.
- `after_filter − pre-dedup points_committed` is 5,642 (Q) / 13,442 (F), the
  zero-point/uncommitted remainder, not an unlogged drop.

### 7.3 Consumption sampling arithmetic (not quality attribution)

| Quantity | Q_clean | F_clean | F − Q |
|---|---|---|---|
| taken clouds | 2489 | 2228 | **−261** |
| sampled points | 2,970,942 | 2,642,628 | **−328,314** |
| union rejected points | 0 | 53,275 | +53,275 |
| after-filter points | 2,970,942 | 2,589,353 | **−381,589** |

Arithmetic: `−381,589 = −328,314 + (−53,275)`. This reconciling arithmetic is
**not** an image-quality attribution. Do not say 86% is "unrelated to source
filtering" and do not use point ratios as quality attribution. The F switch
also adds source render/lock contention and can reduce consumption; the
geometric rejection, P1/P2, and runtime-cost contributions are not decomposed.
Q/F overall ON quality is comparable, but the path-level contributions are not
separated.

---

## 8. Quality (fixed 40 / last 98 / Person-16)

### 8.1 Fixed-40

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_clean | 17.862 (17.218) | **19.068** (18.788) | 0.6163 | 0.6173 |
| F_clean | 17.633 (16.960) | 18.773 (18.459) | 0.5961 | 0.5969 |

### 8.2 Last-98 terminal train frames

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_clean | 15.830 (15.200) | 18.535 (17.923) | 0.5744 | 0.5745 |
| F_clean | 15.582 (15.027) | 18.107 (17.630) | 0.5541 | 0.5540 |

### 8.3 Person-16 fixed identities (including 08/09)

16 frozen A2 frames: 01, 03, 08, 09, 10, 14, 15, 16, 21, 22, 23, 28, 29,
33, 34, 35.

| Arm | Outside PSNR | Person PSNR | Outside strict SSIM |
|---|---|---|---|
| Q_clean | 19.079 | 12.764 | 0.5800 |
| F_clean | 18.697 | 12.655 | 0.5604 |

### 8.4 Paired deltas F_clean − Q_clean

| Metric | Mean Δ | Wins / losses | Within-run per-image SE |
|---|---|---|---|
| Fixed-40 outside PSNR | **−0.2957 dB** | 15 / 25 | 0.1295 |
| Fixed-40 full PSNR | −0.2293 dB | 14 / 26 | 0.1176 |
| Fixed-40 outside strict SSIM | **−0.0204** | 7 / 33 | 0.00429 |
| Fixed-40 outside legacy SSIM | −0.0202 | 7 / 33 | 0.00428 |
| Fixed-40 person PSNR | −0.1086 dB | 6 / 10 | 0.1094 |
| Last-98 outside PSNR | **−0.4282 dB** | 30 / 68 | 0.0904 |
| Last-98 outside strict SSIM | −0.0205 | 28 / 70 | 0.00400 |
| Person-16 outside PSNR | **−0.3818 dB** | 6 / 10 | 0.1682 |
| Person-16 outside strict SSIM | −0.0196 | 2 / 14 | 0.00484 |

The SE is the sample SE of per-image deltas within one run/seed; it is not a
cross-run significance claim.

### 8.5 Target verdicts

- F−Q outside PSNR ≥ +0.20 dB: **FAIL** (−0.296).
- F−Q strict SSIM ≥ +0.005: **FAIL** (−0.0204).
- Person-16 background/visible residual improvement: **FAIL** (outside PSNR
  18.697 vs 19.079; person PSNR −0.109).
- Q_clean ≥19 dB outside mean: **PASS** (19.068; pooled 18.788 supplementary).
- F_clean ≥20 dB: **FAIL** (18.773).
- Terminal N 200–240 k: **FAIL** (305,129 / 271,171).
- Effective rate 28–30 events/s: **PASS** (28.034768 / 28.374641; contract
  events/span).
- Processed match >85%: **PASS** (98.79% / 98.56%).
- Source lag final <0.5 s: **PASS** (0.332 / 0.493); run-long ≤0.2 s: **FAIL**.

---

## 9. Visual inspection (executor)

Viewed `results/figures/contact_fixed_a6.jpg`,
`contact_person16_a6.jpg` and the 7 source projections.

- Q_clean looks similar to the A5 Q_latest base: blur and color speckle remain,
  but static boxes/tripod/background structure are largely present.
- F_clean is visibly worse: static foreground/box content is smoothed or
  erased (e.g. fixed-40 ord 08/09/21/22/23/26 and Person-16 ord 16/22/23/28),
  and the person regions are blurred/darkened. The F diff panel shows larger
  missing/dark residuals. This is an observation of static-detail degradation
  and deletion risk; the P1 and P2 contributions are not separated and no
  specific-path cause is asserted.
- The person box itself is still not a clean dynamic GT: high person-box
  photometric error cannot by itself prove a geometric ghost or prove that the
  model is mainly "actively not fitting"; the static background/visible
  residual comparison is the defensible observation.
- The source projections show P1 (red), P2 (magenta), both (orange) and kept
  (green) points at boxed projections, but they are white-background scatter
  with **no source RGB**. They cannot visually confirm that the rejected
  points are person rather than background. Low-alpha P1=3,012 is aggregate
  evidence, not visual identity proof.
- Ord-26 is a no-box frame and still degrades; this **cannot** prove that its
  local map was unaffected by earlier boxed source filtering. The F switch is
  an overall ON effect, and P1/P2/geometric/runtime contributions are not
  decomposed.
- **Static-detail degradation / deletion risk is observed** on fixed-40 and
  Person-16 background: F_clean loses static detail and lowers outside
  PSNR/SSIM. The negative result is limited to the current fixed P1/P2 rules.
  No counterfactual threshold sweep or path decomposition was run, so the exact
  share attributable to P1 vs P2 vs the 0.6 m margin is **not** established.

---

## 10. Plan §18 item status

| Item | Status | Evidence |
|---|---|---|
| A6-0 complete source observation cache | PASS | 2419 admitted; low-motion 1522/1526 stored; per-identity ledger |
| A6-1 CPU real-chain + P1/P2 fixtures | PASS | 17/17 `prepare/contract_tests.json` |
| A6-2 same frozen source / guard / no hash platform | PASS | `prepare/source_paths.json`; `gs_a6_loaded_paths.json`; one attempt/arm |
| A6-3 Q_clean base (interval 280, filter OFF) | PASS | command diff; no render/reject; quality 19.068; rate 28.0348; N 305k (N target fail) |
| A6-4a P1 Q25+0.6, map-independent, 0 px | PASS | aggregate P1 49,293; alpha-low P1 3,012; CPU fixtures |
| A6-4b P2 strict inequality + unique union | PASS | P2 27,455; union 53,275; strict test; union test |
| A6-4c buckets / projections / no fallback | PARTIAL | aggregate buckets + 7 projections; per-cloud bucket columns missing |
| A6-5 Q/F cache and match gate >85% | PASS | 98.79% / 98.56% |
| A6-6 expected F−Q gain | FAIL | −0.296 dB / −0.0204 strict; Person-16 worse; static-detail degradation/deletion risk observed, P1/P2 contributions not separated |
| A6-7 eval identities/SSIM/images | PASS | 552 PNGs/arm; 40 full/outside legacy+strict; last98; Person16 incl 08/09; worst5/26/28 |
| A6-8 service/conservation | PARTIAL | message/points closed; effective rates; lag/N targets missed; per-cloud buckets missing; `arm` field empty |
| A6-9 budget/two arms | PASS | 2 arms, 140/160/170, rc=0, no third arm |
| A6-10 delivery | PASS (report) | this report + `output/stage_sota/gs_a6/` |

---

## 11. Failures, missing evidence, and scope limits

1. **F_clean quality is negative in this configuration.** F−Q outside PSNR
   −0.296 dB, strict SSIM −0.0204, last98 −0.428 dB, Person-16 outside
   −0.382 dB. The visual evidence shows static-detail degradation and deletion
   risk, but the P1 and P2 contributions are not separated and the data do not
   prove that a specific path caused the entire decline. The F switch also
   changes consumption/render/lock behavior; those contributions are not
   decomposed. Ord-26 degradation without a box cannot prove that its local map
   was unaffected by earlier boxed source filtering. Do not generalize to the
   P1/P2 algorithm as invalid; do not claim a tuned threshold would pass
   (no sweep was run).
2. **Per-cloud P1/P2 buckets are missing and projections are not source-RGB.**
   The aggregate filter summary is complete, but `gs_a5_clouds.csv` `a6_*`
   columns are empty due to a key-name mismatch in the provider. Per-cloud
   `points_rejected` and `filter_reason` exist, so the union total is
   auditable, but the per-cloud P1/P2 split is not. The 7 projections are
   white-background scatter with no source RGB; they prove rejection at boxed
   projections but cannot confirm person vs background. This is recorded
   missing, not hot-fixed.
3. **Bootstrap actual P1 is 0** because the single bootstrap sub-cloud had no
   matched box; the CPU fixture proves the path. **No-map actual P1 is 0**
   because no filter sub-cloud lacked a map; the CPU fixture proves P1-only
   behavior without render.
4. **First-optimizer/runtime `arm` field is empty** for A6 (writer still uses
   `_a5_arm`); `gs_a6_runtime_summary.json` and `run_result.json` carry the A6
   arm correctly.
5. **N target missed** (305k/271k vs 200–240k) and **run-long lag ≤0.2 s
   missed** (max 0.676/0.810 s). Final lag <0.5 s passed. Do not adjust
   parameters or add arms.
6. **Single seed.** Paired SE is within-run across-image dispersion, not
   cross-run significance.
7. **No end-to-end FPS claim.** 28.0348/28.3746 effective events/s (contract
   events/span) excludes publisher/ROS/startup/export.
8. **Outside-person PSNR is not full-frame D2-A′**; do not compare directly.
9. **A6−A5 is combined** (cache completion + interval 220→280); no
   decomposition arm, as approved.
10. **Model-cost status** is reported only as source-render calls/time
    (479/587 cache hits, 12.35 s); no runtime code cost model was added.
11. **`kept_points=1,303,986` is boxed-subcloud scope**, not the global
    after-filter total (2,589,353); do not use it as a global denominator.
12. **Consumption sampling arithmetic is not quality attribution.** Taken
    2489/2228 (−261), sampled −328,314, union reject 53,275, after-filter
    −381,589 = −328,314 + −53,275. Do not say 86% is unrelated to source
    filtering or use point ratios as image-quality attribution; F render/lock
    cost and P1/P2 contributions are not decomposed.

---

## 12. Artifact index

```
output/stage_sota/gs_a6/
├── PROGRESS.md
├── README.md
├── prepare/
│   ├── bag_timing_check.json          # reused A5 CPU bag evidence (no rerun)
│   ├── contract_tests.json / .log     # 17/17 A6 CPU tests
│   ├── source_paths.json              # path/size/mode freeze, no full hash
│   ├── a6_eval_entry.py               # data-path-only eval wrapper
│   └── freeze_paths.py
├── source/repo/                       # read-only frozen A6 source (494 files)
├── runs/Q_clean/attempts/20261106T110636Z_a6_qc/
├── runs/F_clean/attempts/20261106T111034Z_a6_fc/
├── runs/<arm>/results/<arm_lower>/
│   ├── summary.json
│   ├── per_image.csv
│   └── images/                        # 552 PNGs (40+98 × render/GT/mask/diff)
├── review/
│   ├── audit_extend_points_and_batches.json
│   ├── audit_leakage_and_sequences.json
│   ├── audit_metric_verification.json
│   └── audit_p1_p2_conservation.json
└── results/
    ├── a6_summary.json                  # initial, preserved unchanged
    ├── review_corrected_summary.json    # corrected, with field definitions
    ├── consumption_initial.json         # initial, preserved unchanged
    ├── consumption.json                 # corrected event_points/rate only
    ├── paired_deltas.json
    ├── first_update_<arm>.csv
    └── figures/
        ├── contact_fixed_a6.jpg
        ├── contact_person16_a6.jpg
        ├── source_filter_projections.json
        └── source_filter_projections/*.jpg   # 7 early/mid/late samples
```

Per-attempt evidence: `guard/{state,exit,launch}.json`, `guard/supervise.log`,
`run_result.json`, `environment.json`, `runtime_source_sha.json`,
`actual_commands.txt`, `commands.json`, `prepare.json`,
`a6_<run>/model/loss_log.csv`, `r4/events.jsonl`,
`model/gs_a3_mask_frames.csv`, `model/gs_a5_clouds.csv`,
`model/gs_a6_observations.csv`, `model/gs_a6_runtime_summary.json`,
`model/gs_a6_loaded_paths.json`, `model/gs_a5_first_optimizer_complete.json`
(F_clean has `model/gs_a6_source_projections/`).

---

## 13. What this round supports / does not support

**Supports**

- Complete observation metadata caching before low-motion/rate admission:
  2419 non-test observations admitted per arm; 1522/1526 low-motion frames
  stored; rate-limit frames are not subtracted from metadata.
- Consumption-time match >85%: 98.79% / 98.56%.
- Latest-K4 queue timing remains fast: queue wait ~0.13–0.14 s,
  arrival→commit ~0.28–0.30 s.
- P1/P2 paths are live: P1 49,293 points, P2 27,455, union 53,275, including
  3,012 alpha-low P1 points.
- Q_clean keeps ~19 dB outside-person quality (19.068 mean) and 28.0348
  effective events/s (contract events/span).
- F_clean runs with only the source-filter switch changed; no other command
  difference.

**Does not support**

- F_clean as a quality improvement: F−Q outside PSNR −0.296 dB, strict SSIM
  −0.0204; Person-16 worse; static-detail degradation/deletion risk observed,
  with P1/P2 contributions not separated.
- The 200–240 k N target (305k/271k).
- Run-long source lag ≤0.2 s (max 0.676/0.810; final <0.5 passes).
- Per-cloud P1/P2 split (missing; aggregate only).
- Any claim that the P1/P2 algorithm is invalid; this is one fixed-threshold
  configuration without a decomposition/sweep.
- Any end-to-end FPS or full-frame D2-A′ comparison.
