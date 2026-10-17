# T-M1 budget pilot pre-registration (seed 0, OFF/ON)

This is the frozen pre-registration for the M2 two-run ctl probe
(`plan.md` §12.8.24.24).  It is prepared for user review before the GPU/ROS runs;
nothing here is a measured result yet.

## Fixed inputs

- Bag: `output/s6_iso/derived_w1.bag`,
  `sha256 e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`,
  146.516043 s / 11718 records.
- Frozen PF1 manifest: `output/s6/tmr_preflight/pf1_current_bag/manifest.json`.
  Prefix: 8 records (end index 7, 0.120677 s). First released record: index 8,
  progress 0.130743 s.  The publisher is started with `--manifest` so it reuses
  this prefix/origin instead of recomputing them.
- Targets: `checkpoint_targets_sec = [120, 140]` bag-progress seconds.  Both
  snapshots are captured.  Hard-exit guard: 150 s wall clock.
- Common deadline: `ready + (140 - 0.130743) = ready + 139.869257 s`.

## Arms and order

Fixed order seed-0 OFF then seed-0 ON. Base configuration is the last valid T-M4
control config (320x240, `window_size 32`, `opacity_reset_value 0.1`, size
pruning from iter 3000), with the recorded depth/point-cloud/dedup/dynamic-mask
and publishing defaults.  The old prequential, per-iteration and wall-clock
quality evaluations are explicitly OFF in both arms.  The only arm difference is
the R3 quality manifest.

- OFF: completion events, shared resource monitor and shared FrameLifecycle /
  frame-identity records only; no first/exit quality.
- ON: the same events and lifecycle records, plus first/exit and the fixed
  quality probes at 120 and 140.

### Exact commands (OFF, then ON)

```
# 1. freeze both arms, write configs/release plans/R3 manifest
python scripts/tm_budget_runner.py prepare --dataset <dataset_path>

# 2. CPU re-validation (no GPU/ROS)
python scripts/tm_budget_runner.py dry-run

# 3. seed-0 OFF, then seed-0 ON (refuses without --execute)
python scripts/tm_budget_runner.py run --execute

# or the two arms separately, in order:
python scripts/tm_budget_runner.py run --execute --arm off_s0
python scripts/tm_budget_runner.py run --execute --arm on_s0

# if a run directory already holds evidence, preserve it and start a fresh
# independent attempt instead of reusing/deleting it:
python scripts/tm_budget_runner.py run --execute --new-attempt
```

`commands.json` holds the per-arm publisher and backend argv.  Each publisher is
`scripts/pf1_handshake.py --manifest <frozen manifest> ...`; each backend is
`train_slam.py -s <dataset> -m <arm model dir> ...` with the explicit flags that
reproduce the declared arm config (`tests/config_parity.json`: 0 undeclared
mismatches).

## Measurement window and throughput

- Window: `[ready + 5 s, ready + 139.869257 s)` (the common optimization
  deadline).  `W` is the window's actual elapsed duration.
- Main throughput `r = N_completed / W`, where `N_completed` counts only valid
  optimizer **completion receipts** inside the window.  Submitted-but-not-
  completed steps and steps after the deadline are excluded.  An arm that exits
  before the deadline is reported as an **incomplete** window and is never mixed
  with a complete window.

## Probe overhead (for M2)

- Probe overhead `C = 1 - r_ON / r_OFF`, with the OFF denominator required to be
  `> 0`.  The engineering readiness line is `C <= 0.05`.  Negative values (ON at
  least as fast as OFF) are reported as measured, not clamped.
- The probe's own render/measurement time is reported **separately**; it is not
  used as a substitute for the total cost above.

## Coverage denominators and legal triples

- The `>= 90%` coverage denominator is the set of ON frames that have actually
  left the window **and** hit a frozen `train40` identity; the numerator is the
  subset of those with a valid first/exit pair.
- The number of legal ordered `(first, exit, final)` triples is checked
  separately and must be `>= 20`.

## Common-input MD5 domain and occurrences

- Two domains are reported **separately**: (a) all accepted train frames, and
  (b) the cross-arm common RGB MD5 domain (MD5s observed in both OFF and ON).
- Same-MD5 multiple occurrences and any split conflicts are retained and
  reported; there is no post-hoc intersection of the two arms to beautify
  coverage.  If an identity appears with conflicting splits, that is recorded.

## Resource, missing, out-of-bounds, final evaluation

- Both runs record process and whole-card resources, Gaussian count, OOM,
  missing targets and out-of-bounds steps.
- A target not reached before the shared deadline is recorded as **missing**;
  the budget is never extended to chase it.
- Steps already submitted to the GPU that cannot be pre-empted before the
  deadline are recorded as out-of-bounds; the main throughput only counts steps
  completed before the deadline.
- The post-140 final evaluation is a separate step and its elapsed time is
  reported on its own; it is not part of the optimization budget.

## Support domains

train40 (40), CAL21 (21), HIST60 (60) from the frozen sampling manifest; plus
`recent_holdout_10s` (`[130,140]`) and `cumulative_holdout` (`<=140`) taken from
the actual arrived test-split RGB at the cutoff. Dynamic domains are recorded
empty when empty and are never back-filled with a substituted identity.

## Claim boundaries

- Record-level boundary only: bag run/hash, record index and progress are
  declared; ROS headers/ATS and message-internal source composition are not
  modified or inferred.
- Message identity is correlated by the bag payload header stamp (recorded in the
  sidecar, never written back into the ROS header). A header that is not visible,
  a duplicate header, or a run/hash mismatch yields unknown provenance and never
  shifts a later message onto an earlier record.
- Test frames never receive an optimizer update.

## Engineering readiness (to be tested, not yet measured)

1. At least 20 valid ordered (first/exit/final) triples on train40.
2. Sampled coverage of the left window at or above 90% (denominator above).
3. `C = 1 - r_ON/r_OFF <= 0.05` under the shared budget, OFF denominator > 0.
4. No OOM in either arm.

## Deliverables in this package

`output/s6/tmr_preflight/m1_budget_runner/`: `prepare.json`, `dry_run.json`,
`commands.json`, `support_domains.json`, `bag_facts.json`, `checks.json`,
`increment.patch`, `delivery_manifest.json`, `tests/` (including
`config_parity.json`), and both arm run directories under `runs/`.
