# GS-A8 CPU report: real-entry repair and early update-budget reconciliation

Date: 2026-11-08
Revision: post-review F1–F4 corrections (real `__init__`, checked summary,
derived-table consistency, estimand disclosure)
Plan contract: `plan.md` §20, A8-0 … A8-0d
Evidence root: `output/stage_sota/gs_a8_cpu/`
Working source: `output/stage_sota/gs_a8_cpu/source/repo/`
Frozen reference (read-only): `output/stage_sota/gs_a7/source/repo/`

**Verdict in one paragraph.** The first A8-0 submission failed independent
review: `CameraProvider` received `a7_summary()` but its real `__init__` never
initialized the four `_a7_train_*` fields, so the call raised `AttributeError`
inside the shared run-end summary block, and the 14/14 test hid this by using
`__new__` plus manual seeding. This is now repaired in the A8 working copy:
`CameraProvider.__init__` owns the four state fields through a shared
initializer, the summary call is locally checked and records
`train_admitted_error` without skipping the rest of the summary, and the test
constructs the provider through the real `__init__`. The fixed real-entry suite
passes **18/18**, the A7 contract suite **20/20**, and the derived-table
internal-consistency check **70/70**. On the existing logs, Arm-2 completed
**4,313** optimizer updates across **193** train identities versus Q_clean
**4,447** across **82**; selected but uncompleted events are **14** and **15**
and are reported separately. Early common identities (8) received a median of
**29.0** versus **91.0** updates (ratio **0.3187**), while the early fixed40
±2.0 s **multiplicity-counted neighborhood total** ratio is **0.7574**, above
the plan's **≤0.70** conjunction. The same neighborhood has unique-total ratio
**0.7243** and per-identity mean ratio **0.3431**; these are different
estimands, and the per-identity mean does not replace the multiplicity total.
The early last-update time is also worse for Arm-2 (**62.76 s** versus
**1.54 s** to measurement stop; **66.43 s** versus **5.73 s** to run end).
The operational verdict remains
**`undetermined_by_operational_thresholds`**: continuous dilution evidence is
valid, but the pre-declared conjunction does not pass and the result is far
outside the “no obvious dilution” band. No GPU run, no forced supplemental
evidence, no new rendering and no training were performed.

---

## 1. A8-0: real-entry construction, attach and runtime identity

### 1.1 Root causes

1. **A7 owner mismatch.** `train_slam.py` called
   `camera_provider.a7_summary()`, but A7 defined `a7_summary` on
   `PointCloudProvider`. `CameraProvider` had no such method, so the call
   returned `None` in all three A7 arms.
2. **The real `attach_render` entry was untested.** The A7 CPU suite
   constructed `A7SourceFilter` directly and called `filter_points`; it never
   executed the `train_slam.py` construction → `attach_render` path. The missing
   `attach_render` method was consequently found only at the A7 r3 launch.
3. **First A8 attempt: method moved, state not moved (review F1).** A8 added
   `a7_summary()` to `CameraProvider`, but the four fields it reads
   (`_a7_train_events`, `_a7_train_rows`, `_a7_train_seen_md5`,
   `_a7_train_seen_uid`) were still initialized only in
   `PointCloudProvider.__init__`. The real `CameraProvider` therefore raised
   `AttributeError`; because the call sat inside the shared
   `_a5_summary = dict(...)` construction, the exception skipped the whole
   run-end summary/CSV block. The 14/14 test used `CameraProvider.__new__` plus
   manual attribute seeding and did not exercise `__init__`.

### 1.2 Repair (A8 working copy only)

New shared module `scene/gs_a8_entry.py` (79 lines):

- `resolve_a7_filter_mode(mode_raw, legacy_bool)`: explicit mode wins; absent
  mode maps the old boolean to `p1p2`; otherwise `off`.
- `construct_a7_filter(...)`: returns `None` for `off` or no observation queue;
  otherwise constructs `A7SourceFilter` with `render_fn=None`. The filter module
  is imported lazily only for a non-OFF mode.
- `attach_a7_snapshot(ctx, pipe, background, logger)`: calls the real
  `ctx.attach_render(pipe, background)` exactly once.
- `a7_runtime_identity(provider)`: calls the provider-owned `a7_summary`.
- `a7_runtime_identity_checked(provider)`: returns `(summary, error)` and
  isolates a single failing summary without hiding it.

`train_slam.py` now uses those helpers at the real runner sites and no longer
contains an inline `A7SourceFilter(...)` construction or an inline
`_a4_snapshot_ctx.attach_render(...)` call. The summary call is evaluated once,
before the shared dictionary, and both the A5 and A7 summaries record
`train_admitted_error` (null on success) while the rest of the summary block
continues to write.

`scene/__init__.py` now has module-level `_init_a7_train_state(owner)`,
`_a7_train_summary(owner)` and `_write_a7_train_ledger(owner, path)` helpers.
`CameraProvider.__init__` calls `_init_a7_train_state(self)` next to
`self._flow = flow`, so the provider that owns `a7_summary()` also owns the
four state fields. `PointCloudProvider` calls the same initializer. A failure
while appending a single accepted-train row is now logged instead of swallowed
by a bare `except: pass`.

Diff against the A7 frozen source (`diff/diffstat.txt`):

| File | Change |
|---|---|
| `scene/gs_a8_entry.py` | new, 79 lines |
| `scene/__init__.py` | +65 / −37 |
| `train_slam.py` | +24 / −19 |

The A7 frozen source was not edited. No production default was changed; the
A8 code is a working copy under `output/stage_sota/gs_a8_cpu/source/repo/`.

### 1.3 CPU tests actually executed

Command:

```bash
source /opt/ros/noetic/setup.bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  output/stage_sota/gs_a8_cpu/scripts/test_gs_a8_entry.py
```

Result: **18/18 PASS** (`tests/test_gs_a8_entry_v2.log`,
`tests/test_summary.json`). Covered:

| Requirement | Test evidence |
|---|---|
| OFF constructs no filter | `off_no_construct_no_import`: `construct_a7_filter` returns `None`; fresh interpreter confirms `scene.gs_a7_source_filter` is not imported |
| `p1_clean` builds no `render_fn` | `p1_clean_constructs_with_render_fn_none`: `A7SourceFilter`, `mode=p1_clean`, `render_fn=None` |
| Real `attach_render` wiring | `real_attach_render_entry`: shared helper binds `pipe`/`background` and the object actually has `attach_render` |
| Zero source renders | `p1_clean_zero_source_render`: a throwing sentinel is installed as `render_fn`; filter reports `union_rejected=12`, `render_calls=0` |
| Runner uses the shared entry | `runner_uses_shared_real_entry` (AST scan finds the shared helpers) and `runner_has_no_inline_filter_construct` |
| Summary failure is not silent | `runtime_summary_failure_isolated`: a raising provider returns `(None, "RuntimeError: boom")`; `runner_records_identity_summary_error` confirms the field is written |
| Real `CameraProvider.__init__` owns state | `provider_init_owns_a7_state`: all four fields exist on a freshly constructed provider; `provider_init_summary_empty` succeeds before any frame |
| Legacy boolean compatibility | `mode_legacy_boolean_p1p2`; explicit mode wins; invalid mode rejected |
| Runtime summary non-null | `runtime_summary_non_null`, schema `gs-a7-train-identities-v1` |
| accept_train / flow / CSV agreement | `accept_train_matches_runtime_summary`, `test_not_in_train_summary`, `provider_owned_csv_matches_summary` |

The first-version **14/14** log is retained at
`tests/test_gs_a8_entry.log`; it is not evidence for the real `__init__`.
The pre-fix failure probe is preserved at
`tests/first_version/probe_provider_a7_state.{log,py}`. The fixture was updated
to build through the real `CameraProvider.__init__`; it never uses `__new__` and
never manually seeds the four A7 fields.

Fixture: `fixtures/real_entry_accept_train.json`. It feeds two accepted train
cameras (one ordinary, one in the fixed40 exclude set) and one test camera
through the real `_append_accepted_camera` branch, then checks that:

- the flow ledger has `accept_train = 2`;
- the runtime summary reports 2 events, 2 unique md5, 2 unique uid;
- the frozen split counts are `{"unknown": 2}` because no split manifest is
  supplied to this unit fixture (not a hidden fallback);
- test is not counted as train (`test_in_train_events = 0`);
- the fixed40 exclusion is recorded (`fixed40_in_train_events = 1`);
- the provider-written CSV has exactly `trainmd5a` and `fixedmd5`.

The A7 contract suite was also rerun in the A8 worktree: **20/20 PASS**
(`tests/test_gs_a7_contract_rerun_v2.log`), including OFF guard, P1_clean zero
render, SH cap and checkpoint restoration.

Test environment: ROS Noetic sourced; `gs_env` Python; **no GPU, no ROS online
session, no training, no rendering, no hashing**. Scope note: this verifies the
real CPU construction and accept/summary path; it does not claim a new live ROS
run.

---

## 2. A8-0b: actual completed-update budget from existing logs

### 2.1 Inputs and identity definition

Only existing logs were read:

- Arm-2: `output/stage_sota/gs_a7/runs/Arm-2/attempts/attempt_a7_arm2/a7_a2`
- Q_clean: `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc`

Identity is `(image_md5, source_ts)`, keyed as `<md5>@<source_ts>`. Source time
is `header_ts − t0`, with `t0 = 1732437229.8434126` (the first fixed40 source
camera). Observed train source-time ranges are 0.603–139.133 s (Arm-2) and
0.603–138.731 s (Q_clean), so all train identities fall inside the four fixed
segments.

Completion ledger construction:

1. take `optimizer_completed` receipts as the **only** completion evidence;
2. map each receipt through `selection_event_ids` to a `selected` event;
3. map `selected` to `accept_train` and then to the identity key;
4. count one completion per unique optimizer receipt;
5. report `selected` events without a completion separately.

Batch participation (`selected`) is not completion. `lifecycle = optimized` is
not completion. No total-step ÷ accepted-identity substitution is used.

Mapping audit (`results/denominators.json`):

| Arm | accept_train | selected | completed | selected-not-completed | unmapped selected | unmapped completed | duplicate identity keys |
|---|---:|---:|---:|---:|---:|---:|---:|
| Arm-2 | 193 | 4,327 | 4,313 | 14 | 0 | 0 | 0 |
| Q_clean | 82 | 4,462 | 4,447 | 15 | 0 | 0 | 0 |

Both arms have **0 zero-update identities**, 0 identities outside the fixed
segments, 0 missing pose mappings, and replay counts of 111 (Arm-2) / 39
(Q_clean) identities.

### 2.2 Denominator and lifecycle caveat

`lifecycle_optimized` is not a completion counter:

| Arm | lifecycle optimized | completed | overstatement |
|---|---:|---:|---:|
| Arm-2 | 4,327 | 4,313 | 14 |
| Q_clean | 4,461 | 4,447 | 14 |

For Arm-2, all 4,327 selected events carry a lifecycle “optimized” marker, but
14 never produce an `optimizer_completed` receipt. For Q_clean, 4,461 selected
events carry the marker; the remaining selected event is the run-end event at
iteration 4462, which also has no completion row. Thus “lifecycle optimized”
would overstate completed updates by 14 in both arms and cannot replace the
optimizer ledger.

### 2.3 Per-segment completed updates

Fixed source-time segments `[0,35) [35,70) [70,105) [105,140)` seconds.

**Arm-2**

| Segment | Identities | Completed | Median | P25–P75 | P90 | Zero-update | Replayed | Median last-update → stop |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `[0,35)` | 50 | 1,850 | 31.0 | 23.25–38.0 | 59.6 | 0 | 50/50 | 63.36 s |
| `[35,70)` | 50 | 986 | 19.5 | 14.0–24.0 | 28.0 | 0 | 35/50 | 25.92 s |
| `[70,105)` | 48 | 696 | 12.0 | 12.0–17.25 | 21.0 | 0 | 21/48 | 32.23 s |
| `[105,140)` | 45 | 781 | 18.0 | 13.0–21.0 | 23.0 | 0 | 5/45 | 1.08 s |

**Q_clean**

| Segment | Identities | Completed | Median | P25–P75 | P90 | Zero-update | Replayed | Median last-update → stop |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `[0,35)` | 22 | 2,412 | 93.5 | 68.5–118.0 | 184.3 | 0 | 22/22 | 3.86 s |
| `[35,70)` | 21 | 917 | 44.0 | 32.0–52.0 | 56.0 | 0 | 14/21 | 7.16 s |
| `[70,105)` | 20 | 690 | 33.5 | 31.75–37.25 | 41.0 | 0 | 3/20 | 1.51 s |
| `[105,140)` | 19 | 428 | 22.0 | 19.0–25.5 | 28.2 | 0 | 0/19 | 0.51 s |

The marginal segment distributions are not paired: Arm-2 has 50/50/48/45
identities while Q_clean has 22/21/20/19. The paired comparison below is the
relevant one for “old frames starved by new frames”.

### 2.4 Common and unique identities

Across the whole run, the identity sets overlap by **31** keys: 162 identities
are unique to Arm-2 and 51 to Q_clean. Full lists are in
`results/common_identities.csv` and `results/unique_identities.csv`.

The early `[0,35)` common set contains **8** identities. Their completed
updates and last-update times:

| md5 | source rel. (s) | Arm-2 updates | Q_clean updates | Ratio | Arm-2 last → stop | Q_clean last → stop |
|---|---:|---:|---:|---:|---:|---:|
| `7f094d79…` | 0.603 | 106 | 291 | 0.364 | 84.56 s | 0.57 s |
| `7b134a8e…` | 3.532 | 65 | 187 | 0.348 | 1.60 s | 9.90 s |
| `92ef518f…` | 9.901 | 38 | 107 | 0.355 | 62.11 s | 49.46 s |
| `8598fa60…` | 18.123 | 28 | 98 | 0.286 | 81.19 s | 1.38 s |
| `2aee2947…` | 23.133 | 30 | 84 | 0.357 | 9.21 s | 4.18 s |
| `cf2fd0ce…` | 26.233 | 24 | 76 | 0.316 | 63.42 s | 1.64 s |
| `869fb01c…` | 29.402 | 28 | 63 | 0.444 | 45.18 s | 1.43 s |
| `03a09be7…` | 32.601 | 16 | 53 | 0.302 | 84.25 s | 0.08 s |

Paired early summary:

| Quantity | Arm-2 | Q_clean | Ratio |
|---|---:|---:|---:|
| Common identities | 8 | 8 | — |
| Total completed updates | 335 | 959 | **0.3493** |
| Median updates per identity | 29.0 | 91.0 | **0.3187** |
| Median last-update → measurement stop | 62.76 s | 1.54 s | **40.85** |
| Median last-update → run end | 66.43 s | 5.73 s | **11.60** |

All eight early common identities receive fewer than half as many updates;
the median of the per-identity paired ratios is 0.3514 (the ratio of the two
medians is 0.3187). Later common segments are also
below 1.0 on the median (paired ratios 0.4333, 0.4435, 0.9535), so the direction
is not confined to the first segment, but the magnitude is largest there.

---

## 3. A8-0c: fixed40 neighborhood and decision

### 3.1 Method

The fixed40 set is the frozen 40-camera source-time reference set. For each
fixed40 camera the analysis selects legal training identities whose source
header time is within the fixed window **±2.0 s** (criteria), and separately
±1.0 s / ±3.0 s (sensitivity only). Neighbors are restricted to the **same
fixed source-time segment** as the fixed40 camera; unrestricted counts are
emitted beside them only to expose cross-segment behavior, and no cross-segment
borrowing is used for the criterion.

When both the fixed40 camera and a neighbor have directly usable `w2c`, camera
position and rotation-angle distances are reported. Calibration is the same
authoritative K for both arms; the time window remains a proxy and does not
prove spatial visibility.

Early `[0,35)` coverage: **10/10** fixed40 cameras have a same-segment neighbor
in both arms; no-neighbor count is **0/0** at ±1, ±2 and ±3 s. Median nearest
camera distance is **0.105 m / 0.789°** for Arm-2 and **0.105 m / 0.718°** for
Q_clean, so the early neighborhood is not separated by an obvious pose or
calibration mismatch.

### 3.2 Early fixed40 ratios: three estimands side by side

The reported neighborhood **total** is multiplicity-counted: a training
identity appearing in several fixed40 cameras' ±W windows contributes once per
camera. The **unique total** counts each neighbor identity once. The
**per-identity mean** is `unique total / unique identity count`; it is not the
same object as the multiplicity total.

| Window | A2 ids | Q ids | A2 total | Q total | Total ratio | A2 unique | Q unique | Unique ratio | A2 mean | Q mean | Mean ratio | No-neighbor (A2/Q) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ±1.0 s | 22 | 10 | 1,295 | 1,766 | 0.7333 | 879 | 1,184 | 0.7424 | 39.95 | 118.40 | 0.3375 | 0 / 0 |
| **±2.0 s** | **38** | **18** | **2,295** | **3,030** | **0.7574** | **1,400** | **1,933** | **0.7243** | **36.84** | **107.39** | **0.3431** | **0 / 0** |
| ±3.0 s | 44 | 18 | 2,942 | 3,855 | 0.7632 | 1,589 | 1,933 | 0.8220 | 36.11 | 107.39 | 0.3363 | 0 / 0 |

All three windows point in the same direction (<1, Arm-2 lower). The plan's
conjunction names the **±2 s neighborhood total**, so the relevant value is
**0.7574**, which is above 0.70. The unique-total ratio **0.7243** is also
above 0.70. The per-identity mean ratio **0.3431** is below 0.70, but it
normalizes by identity count and therefore answers a different question.

**Planner ruling applied here:** the per-identity mean 0.343 and the original
multiplicity total 0.757 are different estimands. The mean **cannot** be
substituted for the total to claim the A8-0c conjunction passes. The continuous
dilution evidence (common median ratio 0.3187, total ratio 0.3493, neighborhood
mean 0.3431) remains valid; the formal conjunction remains failed.

Last-update times for the same neighborhood identity unions, at both terminal
clocks:

| Window | A2 last → stop | Q last → stop | Stop ratio | A2 last → run end | Q last → run end | Run-end ratio |
|---|---:|---:|---:|---:|---:|---:|
| ±1.0 s | 63.36 s | 2.84 s | 22.33 | 67.03 s | 7.03 s | 9.54 |
| **±2.0 s** | **59.93 s** | **3.86 s** | **15.51** | **63.60 s** | **8.05 s** | **7.90** |
| ±3.0 s | 62.70 s | 3.86 s | 16.23 | 66.37 s | 8.05 s | 8.24 |

Both clocks are worse for Arm-2; using the later run-end clock reduces the
ratio but does not change the direction. The stop-clock values were the primary
ones in §2; the run-end values are a conservative cross-check.

Across the later segments the ±2 s multiplicity total ratios are 1.2209
(`[35,70)`), 0.9916 (`[70,105)`) and 1.5197 (`[105,140)`); the early deficit is
not a whole-run constant. The full per-camera and per-segment tables, including
pose distances, are in `results/neighborhood_fixed40.csv`,
`results/neighborhood_segments.csv` and `results/neighborhood_ratios.csv`.
The side-by-side estimands are in `results/early_estimands.csv` and
`results/early_estimands.json`.

### 3.3 Decision

Applying the declared operational thresholds literally:

- Early common median ratio **0.3187 ≤ 0.70**: true.
- Early ±2 s **neighborhood total** ratio **0.7574 ≤ 0.70**: **false**.
- Early ±2 s unique-total ratio **0.7243 ≤ 0.70**: also false.
- Early ±2 s per-identity mean ratio **0.3431 ≤ 0.70**: true, but this is a
  different estimand and is **not** substituted for the neighborhood total.
- ±1 s / ±3 s direction consistent with ±2 s: true.
- “Clearly reduced” conjunction: **false**.
- “No obvious dilution” band 0.90–1.10 for both early common and ±2 s
  neighborhood: false (0.3187 is far below 0.90; 0.7574 is below 0.90).
- Last-update not worse: **false** — Arm-2's early common median
  last-update-to-stop is 62.76 s versus 1.54 s for Q_clean; the run-end
  medians are 66.43 s versus 5.73 s.

Result: **`undetermined_by_operational_thresholds`**. The continuous numbers are
the primary output; 0.70 and ±10 % are resource-allocation thresholds, not
causal-significance gates. The evidence does **not** support cancelling the
2 Hz/K64 rescue route on this criterion, and it also does **not** support
declaring “no count dilution”. Per the plan, no forced supplemental evidence
and **no GPU run** are added.

---

## 4. Missing evidence and scope limits

1. **Selected but not completed:** 14 Arm-2 and 15 Q_clean events have no
   `optimizer_completed` receipt. They are not counted in the 4,313 / 4,447
   totals. The rows are listed in `results/missing_completion_events.csv`.
   Fourteen in each arm occur at iterations 560, 840, …, 4200 — exactly the
   280-step densification cadence; this is an observed association, not a
   proven cause. One Q_clean event is iteration 4462 at run end.
2. **Lifecycle overstatement:** “lifecycle optimized” exceeds completed updates
   by 14 in each arm, and Q_clean has one selected run-end event with neither
   marker. Lifecycle state is not used as completion evidence.
3. **Small paired denominator:** only 31 identities are common overall and only
   8 are common in `[0,35)`. Ratios are descriptive; no confidence interval or
   causal claim is attached, and the marginal segment tables are not paired.
4. **Time proxy:** ±2 s fixed40 neighborhoods are a time-proximity proxy, not a
   visibility guarantee. Pose distances are reported where directly mappable
   but do not replace visibility testing.
5. **No re-hash, no raw-data change:** the analysis reads existing SQLite/
   JSONL/CSV logs in place. The A7 frozen source and raw run directories were
   not modified.
6. **No quality outcome:** this round has no GPU run, no new rendering and no
   training. Nothing here proves forgetting, SH invalidity, or a quality gain.

---

## 5. A8-0d delivery checklist

| Item | Status | Location |
|---|---|---|
| Real-entry CPU test through real `CameraProvider.__init__` + `attach_render` | PASS 18/18 | `scripts/test_gs_a8_entry.py`, `tests/test_gs_a8_entry_v2.log` |
| First-version failure evidence retained | preserved | `tests/first_version/` |
| Code diff vs A7 frozen source | delivered | `diff/` |
| accept_train / runtime identity consistency fixture | delivered, real `__init__` | `fixtures/real_entry_accept_train.json` |
| Per-identity accepted / completed / first-last / replay / missing | delivered | `results/per_identity_Arm-2.csv`, `results/per_identity_Q_clean.csv` |
| Fixed-segment identity counts, totals, quantiles, zero ratio, last-update | delivered | `results/segments_*.csv` |
| Common paired and unique identity lists separated | delivered | `results/common_identities.csv`, `results/unique_identities.csv` |
| fixed40 ±2 s neighborhood, pose distance, no-neighbor coverage | delivered | `results/neighborhood_*.csv` |
| ±1 s / ±3 s sensitivity only | delivered | `results/neighborhood_ratios.csv` |
| Neighborhood total / unique total / per-identity mean / stop / run-end side by side | delivered | `results/early_estimands.csv` |
| Derived-table internal consistency (not raw-log recomputation) | PASS 70/70 | `scripts/crosscheck_results.py`, `results/crosscheck.json` |
| Decision with failed conjunction | `undetermined_by_operational_thresholds` | `results/decision.json` |
| No GPU / training / rendering / hashing / `plan.md` edit | respected | this report and logs |

---

## 6. Review response and errata

| Review item | Resolution |
|---|---|
| **F1** `CameraProvider` got the method but not the four state fields; real call raised `AttributeError`; test used `__new__` + seeding | Fixed in the A8 working copy: `_init_a7_train_state(self)` is called from the real `CameraProvider.__init__` (and from `PointCloudProvider`); the test now constructs through `__init__`, never seeds the four fields, and asserts the empty summary before any frame. First-version failure evidence is preserved in `tests/first_version/`. |
| **Summary-block blast radius** | `a7_runtime_identity_checked()` isolates the call into `(summary, error)`; `train_slam.py` evaluates it once before the shared dictionary and writes `train_admitted_error` in both summaries. A single-field failure no longer skips the A5/A6/A7 summaries or CSVs. |
| **Silent accept-row failure** | The `_append_accepted_camera` bare `except: pass` now logs via `rospy.logwarn_throttle`; ingestion still continues. |
| **F2** “Independent recomputation 66/66” overstated | Renamed to **derived-table internal consistency**; the script/schema and this report now say it checks shipped derived tables, not raw logs. The Haiku review's raw-log recomputation remains the independent evidence. New result: **70/70** including the early-estimand checks. |
| **F3** Fixture purpose hid `__new__` seeding | Fixture rewritten for the real `__init__`; `manual_a7_state_seeding=false`, and the frozen split expectation is `{"unknown":2}` because no manifest is supplied. |
| **F4** Neighborhood denominator not disclosed | §3.2 now lists multiplicity total (0.7574), unique total (0.7243) and per-identity mean (0.3431) side by side, plus last-update to measurement stop and run end. Per the Planner ruling, the mean is not substituted for the total and the conjunction remains failed. |

Web handoff check (no behavior changed): `scripts/build_web_hypothesis_pack.py
build --round a8` looks for `docs/stage_sota/gs_a8_review.md` and
`docs/stage_sota/gs_a8_report.md`. Only `gs_a8_cpu_review.md` and
`gs_a8_cpu_report.md` exist, so the pack contains “（本轮独审文件不存在）” and
“（本轮报告不存在）” (probe log: `tests/web_pack_probe.log`). Minimal necessary
change, **not applied**: in `review_part()` / `report_part()`, when the exact
`gs_<round>_*` file is absent, fall back to
`docs/stage_sota/gs_<round>_cpu_review.md` / `gs_<round>_cpu_report.md`. Passing
`--round a8_cpu` is not equivalent because `plan_part()` would then look for a
nonexistent `GS-A8_CPU` plan section and the answer path would change.

Reproduction commands and layout are in `output/stage_sota/gs_a8_cpu/README.md`.
