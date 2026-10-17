# T-M2V implementation report (M2V1–M2V4, CPU only)

Date: 2026-10-20  
Revision 2: repairs the remaining revision-1 blockers (Provider lock/deadline
races, explicit `recv` argv wiring, HIST60 runtime applicability, C≤5% and
stride wording).  Revision-1 source/package is preserved under
`output/s6/tmr_preflight/m2v/revision1/`; the revision-2 pre-fix package and
source are under `output/s6/tmr_preflight/m2v/revision2/before/` and
`revision2/baseline/`.  No plan/review/old-M2 artifact was edited.

Scope: implement the independent terminal endpoint and fixed source split,
perform exactly one CPU streaming RGB identity/probe index of the current bag,
prepare an executable v2 pre-registration, and run only targeted CPU checks.
**No GPU, ROS node, publisher, training run or new measured result is part of
this report.**  Old M1/M2 raw artifacts and conclusions are unchanged.

## 1. M2V1: independent terminal snapshot

Implemented in `utils/tmr_boundary.py` and wired in `train_slam.py`:

- `R3Probe.capture_terminal()` is a new path, separate from `checkpoint()`.  It
  never advances `target_index`, never writes a 120/140 checkpoint directory,
  and stores its own `terminal/manifest.json`, `terminal/measurements.csv` and
  `terminal/train_event_summary.csv`.
- It is idempotent (a second call returns the first manifest and emits no second
  `terminal_watermark`), and it is not suppressed by `frozen`, missing targets
  or a live provider ingest thread.  Provider liveness is recorded as
  `ingest_alive`, not used as a gate.
- At the first common-deadline detection in `poll_checkpoint()` the terminal is
  captured before missing-target finalization.  At loop end it is captured
  idempotently **before** `final_reeval`, but only when the common deadline is
  known and has actually been reached.  Unknown/early termination writes
  `terminal_missing.json` with `deadline_unknown`/`deadline_not_reached` and does
  **not** write the success `terminal/manifest.json`.  The snapshot lease
  synchronizes already-submitted CUDA work under the existing map lock; the map
  is never rolled back.
- Both Providers now recheck the shared deadline **after** taking the same
  map/frame locks used by terminal capture: camera acceptance cannot happen
  after the lock wait, and a cloud that passed the earlier lock-free check
  cannot enter `offer`/bootstrap/extend after the deadline.  OFF/R4 covers this
  with its own lock-internal check because it has no R3 `offer` gate.
  Point-cloud bootstrap and extend run inside the shared `map_mutation` ledger,
  so a write that starts before but completes at/after the deadline sets
  `map_mutation_after_deadline=true` and refuses strict terminal adoption.
- R3-only has a deadline guard before backward/densify in addition to the
  original pre-step guard.  Since a deadline can still fall inside an iteration,
  the main loop wraps densify/merge, opacity reset and dynamic prune with a shared
  `r3_probe.map_mutation(...)` helper.  It records start/completion monotonic
  times, epoch before/after and `map_mutation_after_deadline`; the completion
  timestamp follows the existing CUDA-synchronize completion convention.
- Terminal strict adoption requires: deadline known + reached, non-empty complete
  receipt mapping, at least one valid `D_terminal`, and no optimizer completion or
  map mutation out of bounds.  A missing/incomplete receipt or a deadline-crossing
  map write keeps `D_terminal_raw` descriptive only and sets both
  `quality_adopt` and `strict_same_budget_quality_adopt` false.
- An explicit completion mapping at `torch.cuda.synchronize()` still writes
  `optimizer_completed` in the R3 ledger (evidence `torch_cuda_synchronize`).  R4
  keeps its own separate completion receipt; the two are not conflated.
- Terminal records the actual `consumed_progress_max` / observed watermark,
  pending/unknown counts, epoch, update sequence, deadline/capture/completion
  times, completion receipt mapping, snapshot digest, and explicit
  `target_label=actual_consumed_watermark_not_target_140`.
- Support selection uses the **actual admitted watermark**, not `target=140`.
- If any tracked completion is at/after the deadline, the terminal is marked
  `overrun_contaminated`, `strict_same_budget_quality_adopt=false`,
  `quality_adopt=false`, and `D_terminal` is `null` for strict adoption.  Raw
  terminal rows remain descriptive evidence.  Main throughput still excludes
  out-of-bounds completions.
- `close()` continues to compute 120/140 barrier booleans only from target rows;
  the terminal row is not counted as a target.

## 2. M2V2: one-pass RGB identity / fixed split

The first version performed the single streaming RGB pass with
`/usr/bin/python3` (rosbag).  The HIST60 correction is a `--from-cache` re-freeze
of those saved RGB records, so the bag was **not scanned or re-hashed again**.
Production conversion lives in `utils/image_identity.ros_image_to_rgb()` and is
shared by `ros_bridge.img_to_numpy()` and the index.  It validates a declared
row stride and fails closed on padding.  The frozen first-version cache predates
`step`/`row_bytes`, so it only records `bgr8 320x240`; this round explicitly does
**not** claim that tight stride was independently verified from the cache, and
the bag was not rescanned.  The current production/index path is the fail-closed
check for future conversions.  No quality column, PSNR, G, D, first/exit or
model output was read.

Actual index result after the correction (`output/s6/tmr_preflight/m2v/identity/`):

| item | value |
|---|---:|
| RGB records / global records | 2929 / 11718 |
| RGB payload represented by cache | 674,841,600 bytes |
| test / train | **387 / 2542** |
| duplicate-MD5 ambiguous groups | 0 |
| old holdout / CAL21 / HIST60 rows | 21 / 21 / 60 |
| HIST60 new split applicability | **51 train / 9 test** |
| old test identities turned train | **0** |
| old train40 identities turned test | **4** |
| probe selected | **40 / 40** segments, 0 empty |
| identity manifest file SHA256 | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| probe selected-list SHA256 | `fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b` |

At runtime the R3 manifest carries that applicability.  Checkpoint `hist60` coverage
and the terminal manifest both retain the frozen total 60 and report
`split_applicability={train:51,test:9}`, `n_train=51`, `n_test=9`, and
`required_for_contract=51`; a 51-train domain is never required to produce 60.

Rules frozen in `identity_split.json`:

- RGB source ordinal from 0; `ordinal % 8 == 0` test, otherwise train.
- Only frozen holdout/CAL21 identities keep test priority.  HIST60 and old
  train40 keep the ordinal split; they are not forced to test or train.
- Duplicate MD5 groups are test priority and marked ambiguous, not
  train-eligible.
- Runtime lookup requires both `bag_record_index` and `image_md5`; missing,
  mismatched, changed `bag_sha256` or ambiguous provenance is unknown and
  rejected.  There is no arrival/flush counter fallback.  `test_every` is
  retained only when no identity manifest is supplied.

`scene.CameraProvider` now consumes `--tmr_identity_split`; both v2 arms use the
same path.  A test-split camera still cannot pass `BoundaryLedger.note_rgb_update`.

## 3. M2V3: quality-blind probe40

`probe40.json` freezes the exact selected list, per-segment candidate count and
denominator hash, and the selection hash.  The rule is exactly the pre-registered
UTF-8 `SHA256("tmrv2:{image_md5}:{record_index}")` minimum over 40 equal 2.5 s
left-closed/right-open segments in `[5,105)` s.  Empty segments are not filled
across segments; the actual count is kept if short.  No PSNR/G/D/first/exit value
was used.

The selected set is 40, so the probe's maximum synchronous load is 80
first/exit renders plus one terminal batch.  This is a **new load** and is
registered, not measured.  Runtime acceptance is still required: a selected
identity is scored only if it is actually accepted and `split=train`.

## 4. M2V4: executable v2 two-arm preparation

New `scripts/tm_budget_v2_runner.py` writes a separate package and real argv:

- common budget `139.869257 s`, targets `[120,140]` as additional diagnostics;
- `--dataset` defaults to the existing repository root and the actual generated
  argv uses the explicit absolute path `/home/zcyf/Project/2d-gaussian-splatting`;
- fixed order OFF then ON, seed 0, same identity/split manifest in both arms;
  `prepare`/`dry-run` assert the arm identity paths are identical and validate
  identity `bag_sha256`/origin plus the real identity file hash and probe hash;
- HIST60 support applicability is reported as 51 train / 9 test instead of
  structurally forcing all 60 to test;
- only declared difference is the ON R3 manifest (`terminal_snapshot=true`);
- both arms keep the inherited 320x240, window 32, opacity reset 0.1, prune
  from 3000, depth/dedup/dynamic-mask/publishing and recv-age semantics;
- both generated train argvs contain `--tmr_time_alignment_mode recv`.
  `train_slam.py` applies it after `rospy.init_node` and before
  `SLAMDataBridge` construction, sets `~time_offset_sec=0.0`, records the actual
  `get_param` value, and leaves the empty default as the legacy header mode.
  The prereg requires a task-local ROS master and a connectivity check, so the
  run does not depend on an M2 `rosparam` residue;
- publisher uses `/usr/bin/python3`, training uses `gs_env`, handshake semantics
  inherited from the M2 fix;
- R4 now samples whole-card memory at 1 Hz in both arms.  The sampled peak is
  explicitly a lower bound, never called a true device peak.  A missing sample
  is recorded as unavailable and does not silently pass.

Generated artifacts: `prepare.json`, `dry_run.json`, `commands.json`,
`support_domains.json`, `bag_facts.json`, per-arm `slam_cfg.json`, release plans,
ON `r3_manifest.json`, and `runs/`.  `dry-run` re-parses the **real**
`train_slam.py` argv and found 0 config-parity mismatches for both arms.  `run`
without `--execute` exits 1 with the refusal message (verified).

Primary endpoint in the pre-registration is `G=exit−first` in-window and
`D_terminal=exit−terminal` at the actual admitted watermark, with common
cross-arm MD5/split denominators; 120/140 are secondary.  The detailed metrics,
coverage/legal-triple lines and claim boundaries are in
`tm_budget_v2_prereg.md`.

## 5. Targeted CPU checks (all rc preserved)

| check | result |
|---|---|
| `scripts/test_tmr_v2.py --out .../revision2/tests` | **22 tests, 0 failures, 0 errors** |
| v2 `prepare` (explicit repo-root dataset) | rc 0 |
| v2 `dry-run` | rc 0, identity parity true, `recv`/`time_offset_sec=0.0` effective, 0 config mismatches |
| v2 `run` without `--execute` | rc 1, refused as designed |

This round did not rerun the old R3b/R4/budget regression suites; their
reviewed result files remain in the preserved revision-1 package.  The v2 suite
retains the prior 16 cases and adds six L1/L2/L3 cases: real `CameraProvider`
lock wait past the deadline (no accept), real `PointCloudProvider` map-lock and
self-lock waits (no bootstrap/extend), a point-cloud write that starts legally
but completes after the deadline (terminal contaminated), the real
`_apply_tmr_time_alignment_mode` helper under a mock ROS order check, and the
HIST60 runtime 51/9 contract.  No bag scan or GPU/ROS process was started.

The new tests cover the real terminal end point (poll deadline, two missing
targets, live ingest, repeat close => exactly one terminal), overrun
contamination, first/exit/terminal metric contract, the three review
counterexamples (deadline unknown, early capture, missing receipt), a real
shared `map_mutation` interval crossing the deadline without any optimizer
completion, production conversion hash vs camera identity, tight/padded row
stride handling, fixed split independence from other-record order/drop and test
zero-update, HIST60 `--from-cache` ordinal re-freeze, missing/ambiguous identity
and provenance-bag-hash rejection, quality-blind segment selection with empty
segments, tampered identity bag/origin rejection, separate identity/probe hashes,
real v2 argv parity, and whole-card sampler failure lifecycle.

## 6. Dirty baseline, patch and remaining boundaries

`output/s6/tmr_preflight/m2v/revision2/before/` preserves the revision-1
package (identity, prepare/dry-run, commands, checks, patch and delivery) before
this repair.  `revision2/baseline/` preserves the revision-1 source tree,
reconstructed byte-for-byte from `revision1/baseline` plus `revision1/fix.patch`
(all 10 hashes match `revision1/patch_check.json`).  The repair patch
`revision2/fix.patch` is generated against that pre-fix source.  The total
`increment.patch` remains generated against the **original pre-M2V dirty
baseline** in `m2v/baseline/`; the four new files are `/dev/null` additions, not
HEAD diffs.  The original first version and `revision1/` are preserved unchanged.

Verification used a tempfile tree with `subprocess cwd`:
`git apply --check --whitespace=error-all`, actual `git apply`, then byte
comparison.  Both the total and repair patches have rc 0/0 and 10/10 identical
files.  Final hashes:

- total `increment.patch` SHA256:
  `265041c10f437428ab4ea1db0e6640dd88d5e8aa843b672188373c15eb841b8a`
- repair `revision2/fix.patch` SHA256:
  `418afef4c138c23b0f84926b830656c08d97dd74000883e6356ba34cda54075f`
- `patch_check.json` SHA256:
  `f7f20bd42f5e8f9e6f835691326577f564c405adf3e294f73661889125d4b136`
- `revision2/patch_check.json` SHA256:
  `25e50fdffd094a34e7dfbaf27493f382a4b296ff98e1bfdf043f8336d241b5a5`
- `checks.json` SHA256:
  `d5968b7102889f7410c715209bae14c8f244c3b86b8faa1c988b3832252a2a69`
- `revision2/summary.json` SHA256:
  `5a30f07eb9023a19d6f6f024174b90084569576571744e252379af5249ade3a5`
- `delivery_manifest.json` SHA256:
  `3217158a23ead76ce407189a859d1a0aecc5e577e8a2cc7bd1e94b3083db4044`
  (826 entries, 0 missing / 0 size mismatch / 0 SHA mismatch at this point)

Remaining, explicitly not done here:

1. No new GPU/ROS run: no measured G/D_terminal, throughput, C, OOM or resource
   peak yet.  M2V must wait for a separate user authorisation and a new
   independent review of this repaired package.
2. The 80 first/exit batches plus terminal may exceed the 5 s probe-cost concern;
   this is a measured question, not silently reduced.
3. 120/140 target reachability is still unresolved; terminal does not relabel or
   repair those targets.
4. Whole-card 1 Hz peak is a sampled lower bound; true device peak is unmeasured.
   The absence of a GPU in this CPU repair is not evidence about resource usage.
5. Old M2 results are not back-filled or reclassified; M3 remains not executed.
6. The task-local ROS master / `rosparam get` check is documented for the run,
   but no ROS master was started in this CPU-only round, so it is not claimed as
   executed evidence.
