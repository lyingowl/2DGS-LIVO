# T-M2V budget pre-registration v2 (seed 0, OFF/ON)

Status: revision 2 prepared for re-review, **not executed**.  This revision
fixes the remaining revision-1 blockers: Provider lock/deadline races, explicit
`recv` argv wiring, and the HIST60/C≤5% documentation gaps.  Revision-1 evidence
is preserved under `output/s6/tmr_preflight/m2v/revision1/` and the revision-2
pre-fix copy is under `output/s6/tmr_preflight/m2v/revision2/before/`.  No GPU,
ROS, publisher or training process was started for this version, and no resource
usage is measured.  The package is `output/s6/tmr_preflight/m2v/`; it is separate
from M1/M2 and does not back-fill any old result.  Completion of this package
only authorises review of a new run, not the run itself.

## 1. Fixed inputs and shared budget

- Bag: `output/s6_iso/derived_w1.bag`,
  SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`.
  The bag was not re-hashed; the PF1 frozen hash is carried forward.
- Frozen PF1 origin/prefix: `output/s6/tmr_preflight/pf1_current_bag/manifest.json`.
  First remaining record index 8, progress 0.130743 s.
- Common optimization deadline remains
  `ready + (140 - 0.130743) = ready + 139.869257 s` for both arms.
- Targets `checkpoint_targets_sec = [120, 140]` remain **additional**
  diagnostics.  They never extend the budget and never gate the terminal.
- Both arms share the same new source identity/split manifest
  `output/s6/tmr_preflight/m2v/identity/identity_split.json`.
- The only quality-probe difference is the ON R3 manifest
  `runs/on_s0/r3_manifest.json`; OFF has no R3 probe.

## 2. Order and commands

Fixed order: seed-0 OFF, then seed-0 ON.  The generated per-arm argv is in
`output/s6/tmr_preflight/m2v/commands.json` (publisher and train separately).
The executable review commands are:

```bash
# preparation only: consumes the existing CPU identity index
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  prepare --package output/s6/tmr_preflight/m2v \
  --dataset /home/zcyf/Project/2d-gaussian-splatting

# CPU re-validation of real argv and arm parity
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  dry-run --package output/s6/tmr_preflight/m2v

# NEW RUN, only after separate user authorisation
# Start a task-local ROS master; do not reuse an M2/master left on another port.
export ROS_MASTER_URI=http://127.0.0.1:11311
roscore -p 11311 &
rosnode list                       # must connect before the run is started
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  run --package output/s6/tmr_preflight/m2v --execute
# while training is up, the applied value must read back as recv:
rosparam get /slam_2dgs_train/time_alignment_mode
rosparam get /slam_2dgs_train/time_offset_sec
```

Both generated train argvs contain the explicit
`--tmr_time_alignment_mode recv`; `train_slam.py` applies it after
`rospy.init_node` and before `SLAMDataBridge` construction, and also sets
`~time_offset_sec=0.0` for the recv arm.  The run does not rely on a leftover
`rosparam` value from M2.  `dry-run` re-parses the real argv and fails unless
both arms resolve to `recv`.

`prepare`/`dry-run` fail closed if the identity `bag_sha256`/publication origin
does not match `bag_facts.json`, and `dry-run` asserts both arms use the same
identity file and that its real file hash plus the probe selected-list hash match
the ON R3 manifest.  A Provider/`SourceSplitIndex` provenance bag hash mismatch is
unknown, not accepted.

`run` refuses without `--execute`.  A dirty run directory is refused; a fresh
independent attempt is created only with `--new-attempt`.  The publisher uses
the system/ROS interpreter, training uses `gs_env`, and both inherit the M2
ready-marker / subscriber-connection handshake semantics.

## 3. Primary endpoint: terminal at the actual watermark

The primary quality endpoint is the **terminal snapshot at the actual admitted
watermark**, not a 120/140 input target and not 140.0.

- At the first common-deadline detection the run stops submitting new optimizer
  work and stops accepting new input.  One `terminal` snapshot is captured under
  the map lock after synchronizing already-submitted CUDA work.
- A terminal capture is valid only when `common_deadline_ns` is known and the
  deadline has actually been reached.  Unknown deadline or early run end writes
  a separate `terminal_missing.json` (reason `deadline_unknown` or
  `deadline_not_reached`) and does not write `terminal/manifest.json`.
- Strict adoption additionally requires a non-empty, complete completion-receipt
  mapping, at least one valid `D_terminal`, and no overrun.  A missing/incomplete
  receipt keeps raw descriptive metrics but refuses `quality_adopt` and
  `strict_same_budget_quality_adopt`.
- `D_terminal = exit − terminal` on the same frozen train identities.  `G`
  remains `exit − first` in-window.
- The terminal manifest records the actual `consumed_progress_max`,
  `observed_progress_max`, pending/unknown counts, epoch, update sequence,
  deadline/capture/completion times, receipt mapping, provider liveness and the
  snapshot digest.
- The first R3 deadline guard now sits before backward/densify; the pre-step
  guard remains.  Because a deadline can still fall inside an iteration,
  densify/merge/opacity-reset/dynamic-prune writes record start time, actual
  completion time, epoch before/after and whether the write crossed the deadline.
  A crossing sets `map_mutation_after_deadline=true`; it does not require an
  optimizer completion to be detected.
- Provider acceptance rechecks the deadline **inside** the same map/frame locks
  used by terminal capture: a camera cannot be offered/accepted after the
  deadline, and a cloud cannot enter `offer`/bootstrap/extend after the deadline
  even if it passed the earlier lock-free check.  OFF/R4 providers perform their
  own lock-internal recheck because they have no R3 `offer` gate.  Point-cloud
  bootstrap/extend intervals use the same map-mutation ledger, so a legal start
  that completes at/after the deadline marks the terminal contaminated instead
  of leaving a strict pass.
- If any tracked optimizer completion is at or after the deadline, or any map
  mutation crossed it, the map is `overrun_contaminated`: it is not rolled back,
  strict same-budget quality adoption is `false`, and `D_terminal` is `null` for
  strict adoption.  Raw terminal metrics may still be stored as evidence.  The
  main throughput denominator still excludes out-of-bounds completions.
- 120/140 rows are reported independently.  Their absence does not suppress the
  terminal; their capture does not relabel it.

## 4. Frozen split and probe

- Source ordinal is counted from 0 over RGB bag records.
  `ordinal % 8 == 0` is test, otherwise train.
- Only frozen holdout/CAL21 identities keep test priority.  HIST60 and old
  train40 identities are retained but follow the fixed ordinal split; they are
  neither forced to test nor converted to train.  Duplicate image MD5 groups are
  test priority and marked ambiguous (not train-eligible).  A Provider message
  whose record index and image MD5 do not both match the frozen index is unknown
  and is rejected; arrival/flush counters are never a fallback.
- The index and production conversion reject a non-tight row stride; the
  current production conversion fails closed on a padded `step`.  The frozen
  first-version cache predates any `step`/`row_bytes` field and only records
  `bgr8 320x240`, so this round does **not** claim that stride was independently
  verified from the cache, and the bag is not rescanned.  A corrected HIST60
  split is re-frozen from cached identity records with `--from-cache`, without
  rescanning or re-hashing the bag.
- HIST60 keeps its frozen total of 60, but runtime checkpoint and terminal
  report `split_applicability={train:51,test:9}`, `n_train=51`, `n_test=9`, and
  `required_for_contract=51` (train-applicable rows).  They must not require 60
  from a domain that can train on only 51 identities.
- Probe candidate rule (frozen before any quality view): bag progress in
  `[5, 105)` s, split=train, non-ambiguous; 40 equal left-closed/right-open
  2.5 s segments; one choice per segment by the minimum UTF-8
  `SHA256("tmrv2:{image_md5}:{record_index}")`.  Empty segments are not filled
  across segments.  The actual selected set is whatever the index produced; a
  shortfall is reported, never back-filled.
- At runtime a probe frame is scored only if it is actually accepted and
  `split=train`; identity is MD5 + record index, not `frame_uid`.
- Maximum first/exit load is `2 × selected_count`; terminal adds one batch.

Index result for this bag after the HIST60 correction: 2929 RGB records,
**387 test / 2542 train**, 0 ambiguous duplicate groups, old train40 -> test
**4**, old test -> train **0**, HIST60 applicability **51 train / 9 test**,
40/40 probe segments selected (unchanged), selected-list SHA256
`fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b`.
The real identity manifest file SHA256
(`8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f`)
and the probe selected-list SHA256 are stored in separate fields
(`identity_split_sha256` / `probe_selected_sha256`).

## 5. Metrics, denominators and engineering lines

- Main throughput: `r = N_completed / W`, window
  `[ready+5 s, common deadline)`, only in-window completion receipts.
  `C = 1 − r_ON/r_OFF`; the engineering line is explicitly **`C ≤ 0.05`**
  (5%), with the OFF denominator `> 0`.  Negative values are reported as-is,
  not clamped; `C > 0.05` is an engineering-line miss, not a quality pass.
  The 1 Hz whole-card sample is a **lower bound** on true peak.
- Probe load is reported separately and is included in the measured window cost.
- Legal ordered triples: `>= 20` valid `(first, exit, terminal)` on the frozen
  train set.
- Coverage: sampled left-window coverage `>= 90%` on the denominator of ON
  frames that actually left the window and hit a frozen train identity.
- Report separately: candidates, accepted identities, left-window identities,
  legal denominator, invalid/missing measurements, off-window/flush losses.
- Cross-arm common MD5 domain and all split conflicts are reported without
  post-hoc intersection.
- No OOM in either arm.  Missing whole-card samples are not called a true peak;
  they are reported as unavailable/lower-bound.
- 120/140 target snapshots, final re-evaluation wall time, and terminal capture
  time are secondary/diagnostic.  They do not replace `D_terminal`.

## 6. Claim boundaries

- Record-level bag boundary only; ROS headers/ATS and message-internal source
  composition stay unknown.  No post-deadline map is called “the 140 s map”.
- No history replay / M3 decision is selected by this version.
- This package contains no measured GPU quality/throughput result.  A new run
  requires separate user review.
