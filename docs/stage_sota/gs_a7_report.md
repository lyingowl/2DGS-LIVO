# GS-A7 report: P1_clean and the view-densification / low-order SH package

Date: 2026-11-06 (optimized run window 13:56–14:06 UTC)
Plan contract: `plan.md` §19 (A7-0 … A7-8)
Experiment root: `output/stage_sota/gs_a7/`
Frozen source: `output/stage_sota/gs_a7/source/repo`
Final source manifest: `prepare/source_paths.json` (501 files; path/size/mode only,
no repeated full SHA-256 manifest)

**Verdict in one paragraph.** The explicit filter-mode entry, P1_clean, the
2 Hz/K64/SH1 static package and the measurement repairs were implemented and
run as three same-seed online arms. The static package is **not supported**:
Arm-2 (Q_v2_sh1) fixed-40 outside-person PSNR is 18.297 dB, i.e. **−0.771 dB**
versus the historical Q_clean 19.068 dB, and strict SSIM is **−0.0279**; the
19.6–20.0 dB target and the +0.015 visual-quality target both fail, and the
contact sheets show visibly stronger blur/colour smear than Q_clean. P1_clean
is a **candidate positive signal**, not an adopted configuration: Arm-3−Arm-2
meets the contract numeric gate **on the mean** with **+0.187 dB** outside-
person PSNR and **+0.0090** strict SSIM (24/16 and 27/13 per-image wins/losses;
median +0.098), with **zero source renders** and source-RGB rejects that are
person-local in sampled high-confidence boxes. The contract's separate
**dynamic-ghost-removal branch is not established, and is not refuted**: no
dynamic GT exists, and person-region PSNR or terminal imagery cannot decide that
branch under a static-map protocol. Arm-3 is still far below Q_clean on fixed-40
(18.484 dB) because its base package is the failing one, so P1_clean remains a
candidate filter for a corrected base; **no production default was changed**.
Arm-1 (P1_clean on the old base) is effectively neutral (19.091 dB, +0.023 dB
versus Q_clean, strict SSIM −0.0009).

The budget/attempt-count gate is a **DEVIATION pending user ratification**, not
a PASS: Arm-1 had three pre-optimization start failures (zero optimizer steps,
no checkpoint/loss), the wiring was repaired, the source was refrozen before
the optimized Arm-1 attempt, and no source changed between optimized arms. The
A7-3 measurement item is **partial** (three known defects), and A7-4's 20/20 CPU
suite **does not cover the real `train_slam.py` construction chain** that
crashed at `attach_render`.

---

## 1. Protocol actually executed

### 1.1 Arms and fixed configuration

Three from-scratch online arms, global seed 1, same frozen source and input
bag, with the optimized attempts below:

> **A7-5 budget / attempt count = DEVIATION, pending user ratification.**
> Arm-1 has three pre-optimization start failures; none contains an optimizer
> step, checkpoint or loss row. This is not re-labelled as "one optimized
> attempt each → PASS". Arm-2/Arm-3 each started once.

| Arm | Filter | Admission | Replay | Active SH | Interval | Other |
|---|---|---|---|---|---|---|
| Arm-1 | `p1_clean` | 1.4285714286 s | K32 | ≤3 | 280 | old base |
| Arm-2 | `off` | 0.50 s (2 Hz) | K64 | ≤1 | 280 | static package |
| Arm-3 | `p1_clean` | 0.50 s (2 Hz) | K64 | ≤1 | 280 | Arm-2 + filter |

Common: seed 1, Latest-K4, explicit supersede, no full-batch wait, S1 birth
0.15 m / step 0.25 m + truncated-axis `exp_avg` zeroing, ROI training mask,
reset/size 4800, window 32, replay probability 0.3, unchanged LR/calibration/
identity split, source 140 s / ready 160 s / hard 170 s, 0.5 s stop margin.

### 1.2 Actual runs and budget

| Arm | Optimized attempt | Guard | Wall | Iterations | Terminal checkpoint | Terminal N |
|---|---|---|---|---|---|---|
| Arm-1 | `runs/Arm-1/attempts/attempt_a7_arm1_r4` | rc=0, ok | 177.00 s | 4416 | `terminal_004416.pth` | 305,344 |
| Arm-2 | `runs/Arm-2/attempts/attempt_a7_arm2` | rc=0, ok | 176.37 s | 4327 | `terminal_004327.pth` | 247,601 |
| Arm-3 | `runs/Arm-3/attempts/attempt_a7_arm3` | rc=0, ok | 176.88 s | 4074 | `terminal_004074.pth` | 232,847 |

Ready startup: 0.495 / 0.495 / 0.499 s. All eval renders and metrics below use
these terminal checkpoints; no terminal PLY was created or used.

### 1.3 Pre-optimization start failures (disclosed, no optimized rerun)

Arm-1 had three failed launches **before any optimizer completion**. They left
no checkpoint, no `loss_log.csv` rows and no `optimizer_completed` event:

| Attempt | Failure | Stage |
|---|---|---|
| `attempt_a7_arm1` | `ModuleNotFoundError: rosgraph` in the runner process | pre-training |
| `attempt_a7_arm1_r2` | `roscore exited during startup` (`roslaunch` unavailable: ROS env not sourced) | pre-training |
| `attempt_a7_arm1_r3` | `A7SourceFilter` lacked the existing `attach_render` wiring point | pre-training |

The third failure was a real software incompatibility. It was repaired as a
pre-run compatibility fix (`attach_render` is a no-op for P1_clean, which still
never renders), the 20-test CPU suite was rerun, and the source was refrozen
**before** the first optimized attempt. The 20-test suite does **not** exercise
the real `train_slam.py` construction path, so the r3 fix was validated by the
subsequent r4 startup, not by those tests; M4 is deferred. `attempt_a7_arm1_r4`
is the only Arm-1 attempt with optimization evidence. No source was changed
between the three optimized arms. Arm-2 and Arm-3 each started once and
completed.

This is the only protocol deviation; the budget/attempt-count gate is therefore
**DEVIATION pending user ratification**, not PASS. It is recorded rather than
hidden because the earlier frozen build was not runnable through the existing
entry. No GPU
probe, sweep, extra arm, replay, offline continuation or rerun was performed.

### 1.4 Frozen source / actual loaded paths

- `prepare/source_paths.json`: 501 files, read-only after freeze, path/size/mode
  manifest only; no full-SHA platform. Content-level binding is therefore
  weaker than a full hash, and the existing `runtime_source_sha.json` covers
  only 14 files (it does not include `scene/gs_a7_source_filter.py`). No
  post-hoc hash was added: it cannot prove historical frozen content and the
  contract forbids unnecessary hash work. The freeze-time mtime ordering is the
  available evidence.
- Each arm writes `model/gs_a7_loaded_paths.json`: 57–58 loaded modules, all
  under the frozen source copy, including lazy helpers
  `scene.gs_a7_source_filter`, `scene.gs_a3_source_filter`,
  `scene.gs_a4_pipeline`, `scene.gs_a5_pipeline`.
- Eval entry: `prepare/a7_eval_entry.py` → frozen
  `scripts/gs_a7_eval.py`; commands in `prepare/eval_commands.json`.
- `prepare/run_commands.json` records the actual train commands.

---

## 2. A7-0 filter mode and compatibility

`--gs_a7_filter_mode off|p1_only|p1_clean|p1p2` was added. The default is
"unspecified": the old boolean `--gs_a6_source_filter` still maps to `p1p2`,
and an explicit A7 mode always wins. `off` constructs no filter (Arm-2 has
`a7.filter = null`, no source render). `p1_clean` constructs no render function
and never calls render or reads map depth/alpha. The existing extend/optimizer
map-write path is unchanged.

Normalized command diff (`results/command_diff.json`):

- Arm-2 vs Arm-3: **only** `--gs_a7_filter_mode off → p1_clean` (run-id/path/
  arm-label tokens normalized away).
- Arm-1 vs Arm-2: rate `1.4285714286 → 0.5000000000`, replay capacity
  `32 → 64`, active SH cap `3 → 1`, filter `p1_clean → off`; the rest is
  run-id/path/label.

CPU contract tests: `prepare/contract_tests.json` is 20/20 PASS, including
`off_guard_no_construct`, `p1_clean_zero_render`, confidence/sparse/bottom-band/
overlap rules, the unchanged zero-leak cache chain, SH cap, and checkpoint
restore. **Coverage gap:** these tests construct `A7SourceFilter` directly and do
not execute the real `train_slam.py` construction path; the missing
`attach_render` call was therefore not caught until r3. M4 (real-entry CPU test)
is deferred to the next approved round, not implemented here.

---

## 3. A7-1 P1_clean mechanics and buckets

Implemented in `scene/gs_a7_source_filter.py`:

- 5th box column is confidence; `conf < 0.55` skips the box, missing 5th column
  is compatible and means `conf=1.0`.
- Core box `[x0+0.10w, y0, x1−0.10w, y1−0.10h]`.
- `k` = positive-depth valid projected points inside the core; `k < 12` skips.
- Else `z_fg = percentile_linear(core z, 25)` and only core points with
  `z <= z_fg + 0.35 m` are rejected.
- Per-sub-cloud filtering before batch merge; overlapping boxes are unioned.

Actual Arm-1 / Arm-3 buckets:

| Quantity | Arm-1 | Arm-3 |
|---|---|---|
| Filter sub-clouds | 2339 | 2223 |
| Matched / dt-fail / no-obs | 2304 / 30 / 5 | 2197 / 21 / 5 |
| No box | 1033 | 1017 |
| Boxes seen / used | 1936 / 986 | 1758 / 919 |
| `boxes_skipped_low_conf` | **618** | **553** |
| `boxes_skipped_sparse` (k<12) | **332** | **286** |
| Core points | 63,983 | 59,878 |
| P1 rejected = union rejected | **31,379** | **29,202** |
| Kept points, all sub-clouds (per-cloud sum) | 2,908,375 | 2,757,270 |
| Kept points, boxed sub-clouds | 59,108 | 56,095 |
| Core-k range | 0–396 | 0–408 |
| `z_fg` range (m) | 0.968–9.605 | 0.895–9.574 |
| Observed used-box conf min/max | 0.5577 / 0.9378 | 0.5511 / 0.9378 |
| Filter CPU mean / p95 / max | 0.398 / 1.272 / 7.806 ms | 0.395 / 1.404 / 7.016 ms |
| Total filter CPU | 0.931 s | 0.877 s |
| Source renders | **0** | **0** |
| Alpha queried | **false (N/A)** | **false (N/A)** |

The two filter arms reject 31,379 / 29,202 points while spending no source
render and no map-depth/alpha read. Low-confidence and sparse boxes are real
skips, not silent passes: 618+332 and 553+286 boxes respectively. Actual
bootstrap P1 rejection is 0 (2 bootstrap sub-clouds, no matched box); the CPU
fixture `p1_clean` path proves the rule applies when a box is present. The
bottom-10% band and overlap union are CPU-tested (`bottom_band_not_rejected`,
`overlap_union_unique`).

Per-box `conf/k/z_fg/core box` records are emitted in the filtered projection
dumps (8 samples per filter arm; see §6.3). A full per-box ledger for every box
was **not** emitted; aggregate ranges and per-cloud low-conf/sparse/CPU fields
are available. This is a missing-evidence limitation, not a hot-fixed run.

---

## 4. A7-2 static high-fidelity package

Arm-2/3 use admission 0.50 s, replay capacity 64, window 32/probability 0.3,
and `max_active_sh_degree=1`; Arm-1 uses old admission 1.4285714286, K32 and
cap 3. `GaussianModel.max_sh_degree` remains 3 and `_features_rest` remains
`(N,15,3)`; only `oneupSHdegree` is capped by
`min(max_sh_degree, max_active_sh_degree)`.

Actual accepted train identities (authoritative derived ledger, §5.4):

| Arm | Accepted train events | Unique train MD5 | Unique train uid | Frozen split |
|---|---|---|---|---|
| Arm-1 | 82 | 82 | 82 | 82 train, 0 test |
| Arm-2 | **193** | 193 | 193 | 193 train, 0 test |
| Arm-3 | **193** | 193 | 193 | 193 train, 0 test |

The 2 Hz package therefore did increase real training coverage from 82 to 193
identities (within the expected 180–230 observation band), and the runtime
summary reports `active_sh_degree=1` for Arm-2/3 and 3 for Arm-1. The increase
did **not** improve fixed-40 quality: see §7. The combined static package is
associated with the large fixed-40 regression; this report does not assign that
regression to SH, admission or replay separately.

Checkpoint compatibility: all three terminal checkpoints restore through the
existing `GaussianModel.restore` entry with `_features_rest` exactly
`(N,15,3)` (`prepare/checkpoint_compat.json`); Arm-2/3 restore with
`active_sh_degree=1`.

---

## 5. A7-3 measurement repairs and data contract

Implemented; contract status is **PARTIAL**, not a clean PASS. Four of the
seven items are complete; three have disclosed defects: runtime
`train_admitted=null`, aggregate `kept_points_all` undercount, and the absence
of a full per-box ledger (see §5.1 and §9.2).

1. **Per-cloud A6 key mapping fixed.** The old caller asked for `a6_*` keys
   while the filter returned unprefixed keys. The A7 writer maps both the
   faithful value and the explicit A7 column. Per-cloud `a6_p1_rejected`,
   `a6_union_rejected`, `a6_boxed_points`, etc. are now non-empty on 2339
   (Arm-1) / 2223 (Arm-3) rows; previously all 5532 rows were empty.
2. **New low-conf/sparse/core/CPU buckets.** `a7_boxes_seen`, `a7_boxes_used`,
   `a7_boxes_skipped_low_conf`, `a7_boxes_skipped_sparse`,
   `a7_boxes_skipped_invalid`, `a7_core_points`, `a7_p1_rejected`,
   `a7_union_rejected`, `a7_kept_points_all`, `a7_kept_points_boxed`,
   `a7_filter_ms`, `a7_render_calls`, `a7_render_ms` are written per cloud.
3. **Alpha is N/A when not queried.** P1_clean reports
   `alpha_queried=false`, `alpha_low_p1_rejected=null`,
   `p2_skipped_*=null`, `render_calls=0`; it does not pretend to have measured
   alpha.
4. **Batch actual extend is counted once.** `gs_a7_batches.csv` has one row per
   batch (630 / 629 / 599 rows) and `a7_batch_added_points_once` only on the
   first cloud row. Actual additions: **79,853 / 89,117 / 78,723** for
   Arm-1/2/3. Per-cloud `added_points` and `batch_points_committed` are not
   summed as actual additions.
5. **Effective rate definition fixed.** `results/consumption.json` uses
   `unique optimizer_completed events / first-to-last event span`, not
   `(n−1)/span`. Arm-1/2/3: 4401/158.698575512 = **27.7318**, 4313/158.723683223
   = **27.1730**, 4060/158.717919571 = **25.5800** events/s. Raw iteration rates
   (terminal iteration / span) are 27.8263 / 27.2612 / 25.6682, reported only as
   comparison.
6. **Train admitted is true accepted train branch.** It is derived from the real
   `pair_live` decision stream + frozen identity split and written to
   `results/train_identities_{arm_1,arm_2,arm_3}.csv` (82/193/193, all train).
   The runtime `a7.train_admitted` field is null because the frozen build placed
   the helper on the wrong provider; this is a missing runtime field, not a
   fabricated count. The derived ledger is the authoritative record.
7. **Kept points have both scopes.** Per-cloud `a7_kept_points_all` and
   `a7_kept_points_boxed` are populated. The aggregate
   `filter.summary.kept_points_all` undercounts because the no-box pass path
   does not update aggregate stats; the per-cloud sums
   (2,908,375/2,757,270 all; 59,108/56,095 boxed) are authoritative.

Conservation checks:

- `sampled − after_filter = rejected` exactly:
  2,939,754−2,908,375=31,379; 2,936,316−2,936,316=0;
  2,786,472−2,757,270=29,202.
- Per-cloud `points_rejected` sums equal per-cloud `a7_union_rejected` and
  `a6_union_rejected` exactly on all three arms.
- Queue conservation closes: 5595 = 63 invalid + 5532 enqueued;
  5532 = superseded + taken; pending=inflight=0; ledger rows close.
- Stored observation cache contains only `split=train` (2420/2405/2408 rows);
  test observations are `skipped_test` only; fixed-40 is inside the test branch.
- Cache, train pool, history replay and optimizer selection: all 82/193/193
  train identities are frozen `train`; 0 test/fixed-40 in the train branch; 0
  test/fixed-40 in selected/completed train occurrences. History replay uids:
  82/193/193 unique, all train, 0 fixed-40.
- Per-cloud `committed` flag is noisy for tiny/bootstrap rows (tiny rows can
  carry `True` and bootstrap rows `False`); use the reason counts, queue
  conservation and `gs_a7_batches.csv`, not that flag, for actual additions.

### 5.1 A7-3 status and deferred code fixes

A7-3 is **partially satisfied**:

- **Complete:** per-cloud A6/A7 key mapping, batch actual-extend once, correct
  effective-rate definition, per-cloud kept-point scopes, alpha N/A.
- **Defective but non-blocking:** runtime `train_admitted` is null; the derived
  `results/train_identities_*.csv` is authoritative; aggregate
  `filter.summary.kept_points_all` undercounts; full per-box `conf/k/z_fg/core`
  ledger is missing (8 sampled dumps per filter arm cover only ~0.5%/0.4% of
  rejected points).
- **Deferred code fixes:** M1 (aggregate kept), M2 (runtime train admitted),
  M3 (full per-box CSV), M4 (real-entry CPU test) are **not implemented in this
  round** and require the next user-approved round. This report did not change
  implementation, frozen source or raw data.
- **No new significance gate:** iid bootstrap over 40 correlated views is a
  descriptive sensitivity only; it is not a PASS/FAIL gate here.

---

## 6. A7-4 CPU tests and endpoint evaluation evidence

### 6.1 CPU contract tests

`prepare/contract_tests.json` / `.log`: **20/20 PASS**. Covered: off does not
construct; P1_clean `render_calls=0` with a throwing renderer; conf<0.55 skip;
missing conf compatibility; k<12 sparse skip; core k≥12 rejection; bottom-10%
band not rejected; overlapping-box unique count; real low-motion/outlier/test/
fixed-40/identity cache chain; SH cap after 1000/2000/3000; A6 checkpoint
restore into the existing entry with `(N,15,3)`; runner Arm-1/2/3 commands;
Arm-2 vs Arm-3 only-filter diff.

**Coverage gap (confirmed by the review):** these 20 tests instantiate
`A7SourceFilter` directly and call `filter_points`; they do **not** execute the
real `train_slam.py` construction path around `attach_render`. That is exactly
the call that crashed in r3. A7-4's "real wiring" requirement is therefore
**not fully covered**; M4 is a deferred code fix, not something this report
retrofits with a new GPU run or hash.

`prepare/checkpoint_compat.json`: all three A7 terminal checkpoints restore
with `(N,15,3)`; active SH 3/1/1.

### 6.2 Endpoint eval

Frozen A7 eval renders the same fixed-40 and last-98 identities, legacy and
strict whole-window SSIM, full/background/person masks, and saves 552 PNGs per
arm. Person-16 is the frozen A2 list including ord 08/09:
`[1,3,8,9,10,14,15,16,21,22,23,28,29,33,34,35]`.

### 6.3 Source-RGB projections

16 overlays (8 per filter arm) are in
`results/figures/source_filter_projections/`; all source MD5s are frozen
`train` (non-test). The runtime dump stores only numbers; the report stage
streams the frozen bag once and composes the real source RGB. Blue = original
box, yellow = core box, green = kept point, red = rejected point, with
`frame_uid/conf/k/z_fg/dt` labels.

Selected early/mid/late examples:

| Arm | Samples | What is visible |
|---|---|---|
| Arm-1 | uid 69, 125, 226 | red points on person/legs; green on cabinets, floor, background |
| Arm-3 | uid 115, 181, 275 | red points on one/two people; green on cabinets/boxes/background; no red on static background in these frames |
| Skipped examples | uid 15/48/272 (Arm-1), 17/205/309 (Arm-3) | low-confidence box, no red rejection (box skipped) |

These are source-RGB spot checks, not a dynamic GT. They support “the sampled
rejections are person-local, not static background”; they do not prove zero
static deletion over all frames, and no P/R is claimed.

---

## 7. A7-5 service, throughput and conservation

| Quantity | Arm-1 | Arm-2 | Arm-3 |
|---|---|---|---|
| Guard rc / wall | 0 / 177.00 s | 0 / 176.37 s | 0 / 176.88 s |
| Ready startup | 0.495 s | 0.495 s | 0.499 s |
| Unique `optimizer_completed` | 4401 | 4313 | 4060 |
| Event span (s) | 158.698576 | 158.723683 | 158.717920 |
| Effective events/s | **27.7318** | **27.1730** | **25.5800** |
| Raw iter/s (comparison) | 27.8263 | 27.2612 | 25.6682 |
| Terminal N | 305,344 | 247,601 | 232,847 |
| Match ok / offered | 2431/2468 (98.50%) | 2430/2468 (98.46%) | 2318/2344 (98.89%) |
| Match dt-fail / no-obs | 32 / 5 | 33 / 5 | 21 / 5 |
| Bridge recv / invalid / enqueued | 5595 / 63 / 5532 | 5595 / 63 / 5532 | 5595 / 63 / 5532 |
| Superseded / taken / committed batches | 3064 / 2468 / 627 | 3064 / 2468 / 626 | 3188 / 2344 / 595 |
| Batch actual added points | 79,853 | 89,117 | 78,723 |
| Queue wait mean | 127.6 ms | 130.1 ms | 136.8 ms |
| Arrival→commit mean | 280.2 ms | 280.2 ms | 293.6 ms |
| Source lag final / max / p95 | 0.523 / 0.695 / 0.593 s | 0.624 / 0.624 / 0.515 s | 0.493 / 0.624 / 0.595 s |
| Bins ≤0.2 s | 1.43% | 2.86% | 3.57% |
| Decision lag max | 0.141 s | 0.171 s | 0.123 s |

Runner entry wall (handshake to result) is 176.53 / 175.90 / 176.35 s; guard
wall (including process lifecycle) is 177.00 / 176.37 / 176.88 s. Terminal
eval/export (checkpoint render to 40+98 CSV/images) took 12.10 / 12.00 / 11.72 s
per arm. These are separate from the effective event rate, which excludes
startup, publisher/ROS and export.

Per-cloud fate (reason counts, not the noisy committed flag):
Arm-1 `extended` 2329, `tiny` 129, `loss_gate` 6,
`stop_gate_pre_bound` 2, `batch_bootstrap` 2, `superseded_by_latest` 3064;
Arm-2 2331/127/6/3/1/3064; Arm-3 2210/121/9/2/2/3188. Every row has exactly one
reason; totals close to 5532.

Targets: effective 28–30 events/s **FAIL** all three (27.73/27.17/25.58).
N 200–240 k: Arm-1 **FAIL** (305k), Arm-2 **FAIL** (247.6k, just above), Arm-3
**PASS** (232.8k). Final lag <0.5 s: Arm-1 **FAIL** (0.523 s, marginal),
Arm-2 **FAIL** (0.624 s), Arm-3 **PASS** (0.493 s). Run-long ≤0.2 s: **FAIL**
all three (max 0.695/0.624/0.624 s; only 1.4–3.6% of bins). No parameter was
tuned to chase these.

---

## 8. A7-6 / A7-7 quality

### 8.1 Fixed-40

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_clean (historical) | 17.862 | 19.068 | 0.6163 | 0.6173 |
| Arm-1 | 17.865 | **19.091** | 0.6155 | 0.6164 |
| Arm-2 | 17.202 | **18.297** | 0.5884 | 0.5894 |
| Arm-3 | 17.298 | **18.484** | 0.5975 | 0.5984 |

### 8.2 Last-98 terminal train frames

| Arm | Full PSNR | Outside PSNR | Outside legacy SSIM | Outside strict SSIM |
|---|---|---|---|---|
| Q_clean | 15.830 | 18.535 | 0.5744 | 0.5745 |
| Arm-1 | 15.839 | 18.493 | 0.5754 | 0.5755 |
| Arm-2 | 15.848 | 18.900 | 0.6042 | 0.6048 |
| Arm-3 | 15.939 | 18.968 | 0.6105 | 0.6112 |

### 8.3 Person-16 (including 08/09)

| Arm | Outside PSNR | Person PSNR | Outside strict SSIM |
|---|---|---|---|
| Q_clean | 19.079 | 12.764 | 0.5800 |
| Arm-1 | 19.143 | 12.679 | 0.5813 |
| Arm-2 | 18.395 | 12.189 | 0.5584 |
| Arm-3 | 18.571 | 12.074 | 0.5686 |

### 8.4 Paired deltas (within-run per-image SE only)

| Comparison / metric | Mean Δ | Wins / losses | SE |
|---|---|---|---|
| Arm-2−Q_clean fixed-40 outside PSNR | **−0.7713 dB** | 12 / 28 | 0.1295 |
| Arm-2−Q_clean fixed-40 outside strict | **−0.02785** | 16 / 24 | 0.00429 |
| Arm-2−Q_clean fixed-40 full PSNR | −0.6600 dB | 11 / 29 | — |
| Arm-2−Q_clean last-98 outside PSNR | **+0.3649 dB** | 60 / 38 | 0.0904 |
| Arm-2−Q_clean last-98 outside strict | +0.03030 | 62 / 36 | 0.00400 |
| Arm-2−Q_clean Person-16 outside PSNR | −0.6842 dB | 6 / 10 | 0.1682 |
| Arm-2−Q_clean Person-16 outside strict | −0.02162 | 2 / 14 | 0.00484 |
| Arm-3−Arm-2 fixed-40 outside PSNR | **+0.1870 dB** | 24 / 16 | — |
| Arm-3−Arm-2 fixed-40 outside strict | **+0.00901** | 27 / 13 | — |
| Arm-3−Arm-2 fixed-40 full PSNR | +0.0963 dB | 19 / 21 | — |
| Arm-3−Arm-2 last-98 outside PSNR | +0.0677 dB | 57 / 41 | — |
| Arm-3−Arm-2 last-98 outside strict | +0.00633 | 58 / 40 | — |
| Arm-3−Arm-2 Person-16 outside PSNR | +0.1764 dB | — | — |
| Arm-3−Arm-2 Person-16 outside strict | +0.01026 | — | — |
| Arm-1−Q_clean fixed-40 outside PSNR | +0.0227 dB | 20 / 20 | — |
| Arm-1−Q_clean fixed-40 outside strict | −0.00090 | 20 / 20 | — |
| Arm-1−Q_clean last-98 outside PSNR | −0.0426 dB | 43 / 55 | — |
| Arm-1−Q_clean last-98 outside strict | +0.00101 | 53 / 45 | — |

The SE is the sample dispersion of per-image deltas within one run/seed; it is
not a cross-run significance claim. No iid-bootstrap significance gate is used;
the 40 fixed-40 views are strongly correlated and a bootstrap over them is only
a descriptive sensitivity, not a new contract criterion.

**Arm-3−Arm-2 distribution disclosure.** The +0.187 dB mean is concentrated in a
few frames: median **+0.098 dB**; after removing the largest absolute 1/2/3
frames the sensitivity values are **+0.125 / +0.073 / +0.030 dB**. These are
disclosure only and do not replace the contract's per-image-mean gate. The
contract numeric gate is reached on the mean; the ghost-removal branch is not
established (see §8.5).

**Last-98 is not “all just seen”.** Only **16 of 98** last-98 frames were
actually accepted as Arm-2 training frames; **82/98 were not trained**. The
review's independent split gives Arm-2 +1.0776 dB on the trained 16 and
**+0.2259 dB on the untrained 82**; Arm-3 gives +1.1980 / **+0.2833 dB**. Both
subgroups improve, so the last-98 gain is not fully explained by recent-frame
memory. Conversely, the same source window contains fixed-40 frames that get
worse. The mechanism (admission/replay timing vs SH1) is unresolved and the two
hypotheses remain parallel; this round cannot assign the effect to either.

### 8.5 Acceptance decisions

| Gate | Result | Evidence |
|---|---|---|
| A7-0 modes / OFF compatibility | **PASS** | 20/20 CPU; Arm-2 filter null; Arm-3/Arm-2 only mode diff |
| A7-1 P1_clean buckets / zero render | **PASS** | 31,379/29,202 rejects; 618/553 low-conf; 332/286 sparse; render 0 |
| A7-2 static package fixed-40 quality | **FAIL** | 18.297 dB vs 19.6–20.0 target; strict −0.0279 vs +0.015 |
| A7-2 coverage increase | **PASS** | 82 → 193 train identities |
| A7-2 SH1 state / checkpoint compatibility | **PASS** | active 1/1; `(N,15,3)` restore |
| A7-3 measurement repairs | **PARTIAL** | four items complete; runtime `train_admitted=null`, aggregate kept undercount, full per-box ledger missing |
| A7-4 CPU suite | **20/20 PASS, but real-entry coverage gap** | direct filter tests only; `attach_render` real path untested until r3 crash |
| A7-5 budget / attempt count | **DEVIATION — pending user ratification** | Arm-1 has 3 pre-optimization start failures; zero optimizer steps/checkpoints; source refrozen before r4; not re-labelled PASS |
| A7-5 match >85% | **PASS** | 98.50 / 98.46 / 98.89% |
| A7-5 leakage | **PASS** | cache/train/replay/optimizer 0 test/fixed-40 in train |
| A7-6 effective 28–30 events/s | **FAIL** | 27.73 / 27.17 / 25.58 |
| A7-6 N 200–240 k | **PARTIAL** | Arm-3 232.8k PASS; Arm-1 305k, Arm-2 247.6k FAIL |
| A7-6 final lag <0.5 s | **PARTIAL** | Arm-3 PASS; Arm-1 0.523, Arm-2 0.624 FAIL |
| A7-6 run-long lag ≤0.2 s | **FAIL** | max 0.695/0.624/0.624; 1.4–3.6% bins |
| A7-7 static package Arm-2−Q | **FAIL** | −0.771 dB, −0.0279 strict, visually worse |
| A7-7 source filter Arm-3−Arm-2 | **NUMERIC GATE MET (mean); ghost-removal NOT ESTABLISHED (not refuted); candidate only** | +0.187 dB mean, +0.0090 strict, median +0.098, 24/16, zero render, source-RGB person-local in sampled high-conf boxes |
| A7-7 Arm-1−Q auxiliary | **NEUTRAL / not supported as gain** | +0.023 dB, −0.0009 strict, last-98 −0.043 |
| A7-8 delivery / no production default change | **PASS** | this report + artifacts |

**Interpretation.** The 2 Hz/K64/SH1 package is the wrong lever in this form:
it improves the last-98 window (including the 82/98 frames it did not train)
but degrades held-out fixed-40 and Person-16 background by a large margin, and
the contact sheets show heavy blur/colour smear. The last-98 gain is therefore
not simply “the model has just seen these frames”; the time-window pattern
cannot exclude an SH1 explanation either, because admission/replay/SH are
changed together and the design cannot separate H-a (budget/replay timing) from
H-b (SH1 underfit). P1_clean has a positive mean-only incremental signal on
that base, but the effect is small and concentrated relative to the base
regression, and its ghost-removal branch is unproven. It does not rescue Arm-3
as a configuration. P1_clean is retained as a candidate filter; the static
package is rejected for this round. Person-region PSNR is reported as
descriptive only and is not used to prove or disprove ghost removal.

### 8.6 Visual inspection

Contact sheets viewed: `results/figures/contact_fixed_a7.jpg`,
`contact_person16_a7.jpg`, `contact_fixed_worst5_a7.jpg`, and the 16 source-RGB
projections. The shared worst-5 list is the union of the Q_clean and Arm-3
fixed-40 outside-PSNR worst five plus ord 26/28:
`[5,23,25,26,27,28,31,32,35]` (`results/worst5.json`); per-arm worst five are
also listed there.

- Q_clean and Arm-1 are visually similar: same ~19 dB outside-person quality,
  similar blur/colour speckle, similar static structures.
- Arm-2/3 are visibly worse on fixed-40 and Person-16: white walls, boxes,
  checkerboard, tripod/chair edges are softer or washed out; several frames show
  broad colour smear and stronger GT−R residuals. The degradation is not
  explained by a person-only mask effect.
- Arm-3 is not visually rescued by P1_clean; its fixed-40 images remain much
  closer to Arm-2 than to Q_clean. The numerical Arm-3−Arm-2 gain is real but
  small relative to the static-package loss.
- Source-RGB projections: red points fall on the person in uid 69/125/226
  (Arm-1) and 115/181/275 (Arm-3); green points cover static cabinets, boxes,
  floor and background. In low-confidence samples the box is skipped and no red
  points appear. This is the requested source-RGB confirmation that sampled
  rejections are not visibly static background; it is not a global deletion
  proof and no dynamic GT/P-R is claimed.
- Person-box high photometric error alone is not used as ghost proof. The static
  background/visible residual comparison is the defensible observation.

---

## 9. Failures, missing evidence and scope limits

1. **Static package fails the main gate, mechanism unresolved.** Arm-2−Q_clean
   fixed-40 outside −0.771 dB and strict −0.0279; target 19.6–20.0 dB and
   +0.015 are missed. Arm-3 is 18.484 dB, still far below Q_clean. Visual static
   degradation is visible. The package changes admission, replay and SH
   together; the time-correlated degradation does **not** exclude an SH1
   explanation. H-a (budget/replay timing) and H-b (SH1 underfit) are parallel,
   undisentangled hypotheses for the next approved round.
2. **P1_clean is a candidate positive signal, not an adopted filter.**
   Arm-3−Arm-2 +0.187 dB mean and +0.0090 strict meet the numeric gate, but the
   median is +0.098 and the contract's dynamic-ghost-removal branch is **not
   established (not refuted)**. Arm-1−Q_clean is +0.023/−0.0009. P1_clean
   remains a candidate for a corrected base; it is not an overall quality win.
3. **Person-region PSNR cannot decide ghost removal.** The static map has no
   obligation to reconstruct people; a person-area PSNR drop is neither
   sufficient nor necessary evidence of residual dynamic contamination.
   Source-RGB projections show person-local rejection in sampled high-confidence
   boxes, but no P/R or ghost-removal percentage is claimed. Terminal imagery
   shows colour blobs/smear; the present comparison neither proves nor refutes
   ghost removal.
4. **Runtime `train_admitted` field is null.** The frozen build put `a7_summary`
   on the wrong provider. `results/train_identities_*.csv` is the authoritative
   pair_live+identity_split ledger (82/193/193). This is a missing runtime field,
   not a rerun.
5. **Full per-box ledger is missing.** Per-box conf/k/z_fg/core records exist in
   the 8 sampled dumps per filter arm; every box in every sub-cloud was not
   emitted as a separate ledger. Aggregate ranges and per-cloud low-conf/sparse/
   CPU fields are present.
6. **Aggregate `kept_points_all` is undercounted.** The no-box pass path does
   not update aggregate stats; per-cloud sums (2,908,375 / 2,757,270) are the
   authoritative all-sub-cloud kept points. `kept_points_boxed` is 59,108 /
   56,095.
7. **Per-cloud `committed` flag is noisy** for tiny/bootstrap rows; use reason
   counts, queue conservation and the batch ledger for actual additions.
8. **No-map/bootstrap P1 actual rejection is 0** in these runs (no matched box
   at bootstrap); CPU fixtures prove the rule, not an actual rejection.
9. **Budget/attempt count is a DEVIATION, pending user ratification.** Three
   Arm-1 pre-optimization start failures are disclosed in §1.3; none contains an
   optimizer step, checkpoint or loss row. The source was refrozen before r4
   and no source changed between optimized arms. This is not re-labelled as
   “one optimized attempt each → PASS”.
10. **Rate, N and lag targets are missed** as listed. Arm-3 reaches the N target
    and final lag <0.5 s, but not the rate target; Arm-1/2 miss N and final lag.
11. **Single seed**, within-run per-image SE; no cross-run significance. No iid
    bootstrap gate is used or added.
12. **No end-to-end FPS**; effective events/s excludes publisher/ROS/startup/
    export.
13. **Outside-person PSNR is not full-frame D2-A′**; do not compare directly.
14. **M1–M4 code fixes are deferred.** Aggregate kept-point accounting, runtime
    `train_admitted`, full per-box CSV, and the real-entry CPU wiring test are
    **not implemented in this round**; they need the next approved round. This
    report changed no implementation, frozen source, raw data or `plan.md`.
15. **No production default change.** No `plan.md` write; dirty worktree was
    preserved; no other agent was dispatched.

---

## 10. Artifact index

```
output/stage_sota/gs_a7/
├── prepare/
│   ├── contract_tests.json / .log         20/20 CPU tests (real-entry gap noted)
│   ├── checkpoint_compat.json             A7 checkpoint restore (N,15,3)
│   ├── start_failures.json                3 pre-optimization Arm-1 failures
│   ├── source_paths.json                  frozen path/size/mode manifest
│   ├── freeze_paths.py
│   ├── run_commands.json                  actual train commands
│   ├── eval_commands.json                 eval entry/out dirs
│   ├── a7_eval_entry.py                   data-path repoint wrapper
│   ├── gs_a7_analysis.py                  report-stage analysis (derived train ledger)
│   ├── build_a7_summary.py
│   └── source_rgb_projections.py          source-RGB report compositor
├── source/repo/                           final frozen A7 source (read-only)
├── runs/Arm-1/attempts/attempt_a7_arm1_r4/
├── runs/Arm-2/attempts/attempt_a7_arm2/
├── runs/Arm-3/attempts/attempt_a7_arm3/
├── runs/<arm>/results/<arm_x>/
│   ├── summary.json, per_image.csv
│   └── images/                            552 PNGs per arm
├── results/
│   ├── a7_summary.json                    machine summary + caveats
│   ├── consumption.json                   rate/lag/match/points/batches
│   ├── paired_deltas.json                 Arm2−Q, Arm3−Arm2, Arm1−Q, Arm3−Arm1
│   ├── command_diff.json                  normalized token diff
│   ├── worst5.json                        per-arm and shared worst5
│   ├── train_identities_arm_*.csv         true accepted train identities
│   ├── first_update_Arm-*.csv
│   └── figures/
│       ├── contact_fixed_a7.jpg
│       ├── contact_person16_a7.jpg
│       ├── contact_fixed_worst5_a7.jpg
│       ├── source_filter_projections.json
│       └── source_filter_projections/*.jpg/.npz   16 source-RGB overlays
└── runs/<arm>/.../model/                  per-attempt logs/ledgers
```

Per-attempt evidence includes `guard/{state,exit,launch,supervise}`,
`run_result.json`, `environment.json`, `runtime_source_sha.json`,
`actual_commands.txt`, `commands.json`, `prepare.json`, `train.log`, `r4/events*`,
`model/gs_a5_clouds.csv`, `model/gs_a7_batches.csv`,
`model/gs_a7_observations.csv`, `model/gs_a7_train_identities.csv` (when the
runtime field existed) or the derived `results/train_identities_arm_*.csv`,
`model/gs_a7_runtime_summary.json`, `model/gs_a7_loaded_paths.json`, and the
filter-arm `model/gs_a7_source_projections/`.

---

## 11. What this round supports / does not support

**Supports**

- Explicit `off / p1_only / p1_clean / p1p2` modes with old-boolean compatibility
  and zero-render P1_clean.
- P1_clean's confidence/core/sparse rules are live: 618/553 low-confidence boxes
  and 332/286 sparse boxes skipped; 31,379/29,202 points rejected; 0 source
  renders; 0 alpha reads.
- The 2 Hz/K64/SH1 package raises real train identity coverage from 82 to 193 and
  caps active SH at 1 without changing tensor shapes.
- Partial measurement repairs: per-cloud A6/A7 buckets, per-batch actual extend
  counted once, correct effective-rate definition, true train identity ledger,
  per-cloud kept-point scopes, alpha N/A. Three defects remain (runtime
  `train_admitted=null`, aggregate kept undercount, no full per-box ledger).
- Zero train leakage: 82/193/193 train identities; 0 test/fixed-40 in cache,
  train pool, replay pool or optimizer selection.
- Match 98.50/98.46/98.89%; message/point/batch conservation closes.
- Source-RGB sampled evidence: rejected points are on people in high-confidence
  sampled boxes; static background is green in those selected frames. This does
  not establish global static-zero-deletion.
- P1_clean candidate positive signal on the SH1 base: the contract numeric gate
  is met on the **mean** (+0.187 dB outside; +0.0090 strict; median +0.098),
  with zero source render. The dynamic-ghost-removal branch is **not
  established and not refuted**.

**Does not support**

- The fixed 2 Hz/K64/SH1 static package as a quality improvement: fixed-40
  outside −0.771 dB and strict −0.0279 versus Q_clean; 19.6–20.0 dB not reached;
  visual blur/colour smear is worse.
- Arm-3 as an overall improvement over Q_clean: 18.484 dB vs 19.068 dB.
- Arm-1 as a gain over Q_clean: +0.023 dB, strict −0.0009, last-98 −0.043 dB.
- Any dynamic ghost-removal claim, positive or negative, without a dynamic GT;
  source-RGB projections are spot checks only. Person-region PSNR is descriptive
  and cannot decide this branch.
- Any claim that the P1_clean algorithm is invalid or that ghost removal failed;
  the mean numeric gate is met, the ghost branch is unproven.
- Any claim that time correlation excludes an SH explanation, or vice versa:
  admission/replay/SH are entangled and H-a/H-b are unresolved.
- The budget/attempt-count gate as PASS; it is a DEVIATION pending user
  ratification.
- 28–30 effective events/s (27.73/27.17/25.58), N 200–240 k for Arm-1/2, final
  lag <0.5 s for Arm-1/2, or run-long ≤0.2 s (all fail).
- A full per-box ledger for every box, a non-null runtime
  `a7.train_admitted` field, or a complete A7-3/A7-4 clean PASS; M1–M4 remain
  next-round code fixes.

---

## 12. Handoff

No `plan.md` edit, no production default change, no subagent dispatch. The
evidence is ready for the Planner to dispatch the independent Haiku numeric/
OFF/leakage/denominator/service/visual review (`gs_a7_review.md`) and then the
independent hypothesis rotation (`gs_a7_hypotheses.md`). The most discriminating
next question is not another threshold sweep: it is why the 2 Hz/K64/SH1
package improves the last-98 window (including the 82/98 frames it did not
train) while losing ~0.8 dB on held-out fixed-40, and whether a corrected static
package can be tested without changing the P1_clean filter. H-a (budget/replay
timing) and H-b (SH1 underfit) are parallel hypotheses for a new approved round;
the budget deviation needs user ratification before the next round. M1–M4 are
deferred code fixes, not part of this report-only correction.
