# PF1 Current-Bag Fix Report (F2/F3/F4)

- Date: 2026-10-18
- Status: the three minimal fixes are done and CPU-verified. No real ROS/GPU/training/recording run
  was performed in this task. First-round delivery
  (`output/s6/tmr_preflight/pf1_current_bag/`, patch
  `a9097cf65da4a0268aa7d837c5dca1c0eb15d22759d0094842408fed2ed70c17`, report
  `pf1_current_bag_report.md`) is preserved unchanged.
- Bag (unchanged, not reselected): `output/s6_iso/derived_w1.bag`,
  sha256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`,
  146.516 s / 11718 records, frozen startup prefix 8 records (end index 7, 0.120677 s).

## F2 — ready deadline consistency (`utils/tmr_handshake.py`)

`on_ready` now applies the same deadline rule as `tick` through one shared
`_expire_if_timed_out(now)`. A ready signal observed strictly after the deadline
(`now > deadline`) fails without releasing any remaining input, regardless of
whether the caller handles the signal before or after `tick`. The deadline
instant itself (`now == deadline`) is allowed on both paths because both compare
with `>`; this is the explicit equality rule.

New CPU tests in `scripts/test_pf1_handshake.py` cover both deadline sides and
both call orders: `test_ready_strictly_after_deadline_before_tick_fails`,
`test_tick_before_ready_after_deadline_same_result`,
`test_ready_at_exact_deadline_releases`, `test_ready_before_deadline_releases`.

## F3 — parameterized R3 targets (`utils/tmr_boundary.py`)

The fixed whitelist `[120]/[150]/[120,150]` is replaced by
`validate_target_schedule(...)`: any non-empty, finite, strictly increasing list
of positive bag seconds is accepted; the legacy defaults still pass. The same
finite-positive rule now bounds `BoundaryLedger`'s single target (previously the
`120/150` literal). The default protocol target set is unchanged
(`DEFAULT_TARGETS_SEC = (120.0, 140.0)` for bag coverage; the R3 diagnostic
config default remains `[target_progress_sec]`).

Real `R3Probe` construction/scheduling is exercised by
`scripts/test_tmr_r3b.py`:
`test_target_schedule_accepts_120_140_and_legacy_120_150` (both barriers,
`120 -> 140` and legacy `120 -> 150`), `test_single_new_target_140_constructs_without_whitelist`,
and `test_invalid_target_schedules_rejected_by_real_probe` (empty / duplicate /
unordered / NaN / inf / non-positive / negative rejected). These call the real
`R3Probe`/`BoundaryLedger` interfaces, not a helper substitute.

### Current-bag 120/140 configuration method

The R3 quality config is the `--tmr_r3_manifest <JSON>` input consumed in
`train_slam.py:2660` (fields per `output/s6/tmr_r3b_delivery/manifest_template_unknown.json`).
Set the schedule in that JSON:

```json
{ "target_progress_sec": 120.0, "checkpoint_targets_sec": [120.0, 140.0] }
```

Legacy `[120.0, 150.0]` keeps working. The bag manifest already records
`targets_sec = [120,140]` and `target_alignment` true for both targets on all
channels. The real input-provenance mapping (`mapping.publication_origin_sec`,
`mapping.topic_offsets_sec`, per-record `input_provenance`) is **not** fabricated
here: joining the real source/frame constituents to the R3 budget is the PF2
work item. Concrete join point: `R3Probe` config `mapping` +
`BoundaryLedger.classify` (`utils/tmr_boundary.py`), fed from the real
Provider inputs, plus `train_slam.py:2665` `R3Probe` construction.

## F4 — streaming publisher payloads (`utils/tmr_handshake.py`, `scripts/pf1_handshake.py`)

The publisher no longer materializes all Image/PointCloud2 payloads with
`_load_messages` (removed). `BagMessageStream` opens the bag lazily, advances one
record per `take(index)`, and drops the payload reference after `publish`
returns; access is strictly sequential (skip/replay raise `ValueError`, drain
past EOF raises `EOFError`). Waiting for ready reads only the frozen prefix
payload; the 11718-record time index metadata pass (`load_bag_records`) is kept.

New CPU tests in `scripts/test_pf1_handshake.py` use an injected counting reader:
`test_prefix_only_then_sequential_release_and_eof` (8 prefix reads only while
waiting, then one read per index, no leak/duplicate, correct EOF),
`test_skip_and_replay_rejected`, and
`test_handshake_publisher_streams_prefix_then_release_in_order` (integration
through the real state machine publish callback). No bag or ROS playback was
touched.

## Time caliber (report-only; R4 unchanged)

150 s stays the hard budget cap. The remaining span after ready release is
~146.4 s, so with the last target at 140 s the original ready+145 s service
window is **not** fully covered (max measurement ~141.4 s of bag input). The
next run must set its short window from the actual measured elapsed/end instead
of treating the truncated tail as a complete service. R4 service thresholds and
algorithms are unchanged, and no live/GPU/training/recording was run here.

## Verification

- New CPU handshake tests: 19 run, 0 failures/errors (OK) —
  `output/s6/tmr_preflight/pf1_current_bag_fix/tests/{unittest.log,test_results.json}`.
- R3 regression `scripts/test_tmr_r3b.py`: 16 run, 0 failures/errors (OK) —
  `output/s6/tmr_preflight/pf1_current_bag_fix/regression/r3b.log`.
- R4 regression `scripts/test_tmr_r4.py`: 17 run, 0 failures/errors (OK) —
  `output/s6/tmr_preflight/pf1_current_bag_fix/regression/r4.log`.
- Patch apply verified in an isolated `tempfile.mkdtemp` git repo via
  `git apply --check --whitespace=error-all` then `git apply`; all applied file
  hashes match the working tree — `checks.json`, `pf1_fix.patch`.

## Not changed / not run

- First-round files, original bag, `manifest.json`, `record_coverage.csv` and the
  first-round report/patch are untouched.
- Only F2/F3/F4 fixed; no other architecture, no R4 threshold/algorithm change.
- No `live`, GPU, training, recording, bag playback, or `/tmp` session log access.
