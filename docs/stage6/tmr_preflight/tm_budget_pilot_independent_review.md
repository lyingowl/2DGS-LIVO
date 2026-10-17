# T-M1 budget pilot (M2) independent review

Review time: 2026-10-20 10:52 +08:00  
Reviewer scope: read-only review of the two real M2 attempts and the current M2
package. No GPU, ROS, training, old-test rerun, or code/plan/report edit was
performed.

## 1. What was reviewed

Valid attempts:

- OFF: `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024015Z/off_s0`
- ON: `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024255Z/on_s0`

Supporting records: both `handshake_report.json`, `model/slam_cfg.json`,
`model/frame_lifecycle.csv`, `r4/events.jsonl`, `r4/events.sqlite3`,
`r4/integrity_service.json`, `model/eval_frames.csv`, ON
`model/tmr_r3/{manifest.json,events.jsonl,measurements.jsonl}`, the run logs,
and the Coder's newly generated `summary.json`,
`support_domains_actual.json`, `cross_arm_md5.json`, `per_frame_*.csv`, and
`analysis/analyze_m2.py`.

The Coder report and delivery manifest appeared during this review (report
SHA256 `3d85d4e1dcd17ebd5573dcfbab4fd41e8815cc5fdf71ee6fba80c42c8026483b`;
manifest SHA256 `72ed5b4fc41621c23dfde1212ed71583bae859d393b1bee407ae05a483829b2d`).
All 59 listed artifacts/raw entries plus the docs entry hash verified. The
package is structurally sealed, but the report repeats the
final-eval-as-final P1 below.

## 2. Bottom line

The two valid runs are real and both completed the same
`W = 134.869256735 s` optimization window. The OFF/ON completion-receipt
throughput comparison is computable and passes the 5% line:

- OFF: 1365 `optimizer_completed` receipts in window, 10.120912897755803/s
- ON: 1401 receipts in window, 10.38783807308123/s
- `C = 1 - r_ON/r_OFF = -0.02637362637362628` (ON faster; report as measured)

However, M2 cannot be closed as a pass:

1. **Both 120 s and 140 s R3 checkpoints are missing.** ON has first/exit
   snapshots only. There is no strict `final` snapshot.
2. **Strict legal `(first, exit, final)` triples = 0, not 7.** The Coder's
   `summary.json` and report §6 treat `eval_frames.csv` as `final`; that is the
   separate post-deadline final evaluation and is exactly the substitution the
   task forbids (report lines 168-169 and 247-262).
3. The 7 valid first/exit pairs and their `G` values **can be retained**
   (median `G = 2.4263837285119365 dB`); `D` must be `null` for adoption.
4. The coverage ratio is `7/7 = 100%` under the pre-registered denominator
   (ON frames that actually left the window and hit train40). The denominator is
   only 7 and one train40 frame (312) is right-censored; it must not be counted
   as a left-window denominator. If it is wrongly included, `7/8 = 87.5%`, but
   that is not the pre-registered definition.
5. The runner still records failed handshake attempts 02/03 as
   `ok=true, publisher_rc=0, train_rc=0`. Those attempts have
   `handshake_report.phase=failed`, `failure="ready timeout after 30.0s"`, and
   `released=false`. This is a P1 record/validation defect.
6. ON R4 integrity is `invalid` because `rgb:10976` emitted 254 duplicate
   `policy_reject` events after the deadline; ON transport drop is also
   `1183/2687` versus `0/2494` for OFF. These do not change in-window receipts,
   but they must be reported and must not be called an integrity pass.

## 3. Shared budget and receipts

Both arms use the same bag and frozen release plan:

- bag SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`
- prefix 8 records; first remaining progress `0.13074326515197754 s`
- targets `[120.0, 140.0]`
- common deadline definition `ready + 139.869257 s`
- hard limit `150.0 s`

Measured window:

| arm | ready monotonic ns | window start | deadline | W (s) | complete |
|---|---:|---:|---:|---:|---|
| OFF | 83048784780482 | 83053784780482 | 83188654037217 | 134.869256735 | true |
| ON | 83208684340028 | 83213684340028 | 83348553596763 | 134.869256735 | true |

Receipts are from `optimizer_completed` events with `start <= ts < deadline`.
Completions after the deadline are 0 in both arms, so the budget is not
extended and the main throughput is not contaminated by post-deadline steps.
`optimizer_step_verified` counts are slightly different (OFF 1374, ON 1411) but
do not change the conclusion.

Probe cost is also reported separately: 15 first/exit snapshots, total
`5252.204235 ms`, lock-held `4854.531575 ms` (about 3.89% of W). The C is
negative, but ON accepted only 274 train frames versus 393 for OFF; the lower
accepted set means C alone is **not** evidence of zero total probe cost.

## 4. 120 s / 140 s missing: exact cause

ON's R3 `measurement_stopped` says:

- `captured_targets=[]`
- `missing_targets=[120.0, 140.0]`
- `reason="common deadline reached before all checkpoints"`
- stop iteration 1523, map epoch 2017

At the recorded target boundary:

- ledger `bag_progress_sec = 137.3014919757843`
- admitted `consumed_progress_max = 119.82188367843628`
- pending observed `{rgb: 1, cloud: 0}`
- provenance unknowns `rgb: 568`, `cloud: 2175`

The 120 s checkpoint needs the target-crossing input to be pending/admitted on
the R3 path; the admitted maximum never reached 120. The frame-312 first
snapshot at `bag_progress_sec=120.03351473808289` is a **first** phase row, not
a 120 checkpoint. It cannot be used as the 120 s final.

The 140 s checkpoint is structurally unreachable under the frozen deadline.
At the common deadline the publisher had released only through record index
11189, bag progress `139.928871 s`; record 140 had not yet been published. The
publisher continued for about 6.5 s after the optimization deadline to finish
the 146.5 s bag, but the trainer correctly stopped at the common deadline. This
is not a case where only the snapshot write was slow: the 140 s input was not
available before the optimization stop. Do not extend the budget after the fact
and do not label a later map as a 140 s snapshot.

There is also a separate manifest defect: the top-level
`all_target_barriers_captured` and `checkpoint_captured` are `true`, while both
checkpoint rows are `captured=false`. `utils/tmr_boundary.py:812-813` computes
the flags from row count, not from the captured booleans. The per-checkpoint
flags and the `measurement_stopped` event are authoritative; the top-level flags
must be fixed.

## 5. G / D / triples

ON has 8 first rows and 7 exit rows. Seven train40 first/exit pairs are valid
and finite; all 7 G values are positive:

| frame_uid | first PSNR | exit PSNR | G = exit - first | updates after exit |
|---:|---:|---:|---:|---:|
| 4 | 7.834917 | 18.939317 | 11.104400 | 0 |
| 29 | 14.504476 | 16.930860 | 2.426384 | 1 |
| 54 | 11.602490 | 15.202697 | 3.600208 | 1 |
| 85 | 13.748001 | 16.170968 | 2.422968 | 1 |
| 120 | 14.414422 | 18.282042 | 3.867620 | 0 |
| 224 | 15.524651 | 16.649713 | 1.125062 | 1 |
| 261 | 17.661341 | 18.583141 | 0.921800 | 0 |

Median `G = 2.4263837285119365 dB`; five of the seven MD5s are in the cross-arm
common train domain, with common-domain median `G = 3.600207594714167 dB`.
Those first/exit G values are valid and can be retained.

Strict `D = exit - final` is not available: there are 0 `final` rows in the R3
measurements. `eval_frames.csv` contains the separate final evaluation at
iteration 1438 (OFF) / 1523 (ON), completed 7.76 s / 4.79 s after the deadline.
The report argues the final eval is usable because no valid optimizer update
occurred after stop (report lines 168-169). Even accepting zero post-deadline
updates, this is still an `eval_frames.csv` after-the-fact evaluation event,
not the R3 `final` phase captured at the unified termination watermark with the
required event order/lease. It is useful as descriptive final-only data, but it
cannot make a legal triple. Consequently:

- `legal (first, exit, final) triples = 0`
- `D = null`
- the Coder's `valid_triples = 7` and `median_D = 3.317627...` (report §6) are
  **descriptive final-only artifacts, not adoption evidence**
- the Coder's `secondary_recommendation_using_probe_on =
  history_replay_every_10` is not supported, because it rests on that D

If someone wants the descriptive final-only pairing, it is 7 pairs, median
`D = 3.3176270787530147 dB`, 6/7 positive. It must stay labelled descriptive
and must not be used for M3 selection.

## 6. Coverage, support domains, MD5 and occurrences

Pre-registered coverage denominator is ON frames that actually left the window
and hit frozen train40:

- left-window train40 frames: 7
- with valid first/exit: 7
- ratio: 7/7 = 1.0 (passes 90% but on a very small denominator)
- frame 312 is `in_window_at_end` (first only, no exit): right-censored,
  excluded from the denominator
- wrong inclusion of frame 312 would give 7/8 = 87.5%, but that is not the
  frozen definition

Five domains for ON:

| domain | frozen denominator | accepted/observed | left-window / evicted | target checkpoint |
|---|---:|---:|---:|---|
| train40 | 40 | 11 accepted | 7 | missing |
| cal21 | 21 | 5 accepted | 3 | missing |
| hist60 | 60 | 9 accepted | 8 | missing |
| recent_holdout_10s `[130,140]` | dynamic | 0 | - | missing (empty) |
| cumulative_holdout `<=140` | dynamic | 39 test frames | - | missing |

All target-domain measurements are `null`; the final-only rows are separate and
must not be presented as checkpoint measurements. The ON accepted test set only
reaches bag progress 119.33 s, so recent holdout is genuinely empty, not
back-filled. OFF has 4 recent and 56 cumulative test frames, but OFF has no R3
first/exit probe, so it does not supply target-domain quality.

Cross-arm MD5 domains:

- all accepted unique: OFF 449, ON 313, common 87
- train accepted unique: OFF 393, ON 274, common 64
- test accepted unique: OFF 56, ON 39, common 1
- same-MD5 multiple occurrences within either arm: 0
- cross-arm split conflicts: **22**

The 87 common-all MD5 domain is not clean because it contains the 22 split
conflicts. The clean train common domain is 64, and common test is only 1. The
Coder's `cross_arm_md5.json` records the 22 conflicts; the report must keep them
and must not replace them with a post-hoc clean intersection.

Descriptive final evaluation (not a target snapshot):

- OFF iteration 1438: train_history pooled PSNR 14.3984 dB, test 14.2469 dB
- ON iteration 1523: train_history pooled PSNR 14.3536 dB, test 14.3834 dB
- common train MD5 (64): OFF 13.7996, ON 13.8271, delta +0.0275 dB
- common test MD5 (1): OFF 16.0418, ON 15.7790, delta -0.2627 dB

These are post-deadline final values on different accepted sets, not the M2
G/D adoption pair.

## 7. Update budget and M3-relevant facts

For train frames actually evicted before the deadline:

| arm | evicted train | zero in-window | zero fraction | median in-window updates | mean |
|---|---:|---:|---:|---:|---:|
| OFF | 361 | 0 | 0.0 | 4.0 | 3.6898 |
| ON | 242 | 0 | 0.0 | 5.0 | 4.9008 |

ON's median is exactly 5.0, not `<5`; OFF's is 4.0. The 10% zero-update trigger
is not met in either arm. Four of the seven measured pairs gained exactly one
update after exit; the other three gained none. No first-after-exit event was
found.

The Coder's primary `provider_new_frame_priority_n5` trigger from OFF's median
4.0 is at least numerically grounded, but M3 should not be started from this
package while D/triples are unresolved and the report section still treats the
final evaluation as legal `final`. The Coder's secondary replay
recommendation, which depends on final-eval D, is invalid.

## 8. Startup, Python split, and common `recv` semantics

- Publisher: `/usr/bin/python3` (system ROS Python), so the rosbag/Cryptodome
  import works.
- Trainer: `/home/zcyf/anaconda3/envs/gs_env/bin/python`.
- Both logs show `time_alignment_mode=recv time_offset_sec=0.000000`, and both
  CameraProvider lines show `mode=recv`.
- Both handshake logs show waiting for backend subscribers before releasing the
  frozen prefix: OFF waited then released; ON did the same.
- Both release plans use the same bag hash, prefix 8, origin and deadline
  definition. Config diff is limited to declared R3/path/run-id fields;
  `config_parity.json` reports 0 mismatches.
- `recv` is used only for runtime age/alignment scheduling; bag record identity
  stays in the sidecar. It is not being treated as a replacement source and the
  ROS header is not rewritten.

This is consistent with the intended fix. The successful runs' handshake reports
are `phase=complete`, `failure=null`, `released=true`,
`published_total=11718`.

## 9. Failed attempts and record consistency

- attempt_01 (`cryptodome`): `publisher_rc=1`, `train_rc=-15`,
  `status=publisher_failed`, `ok=false`. This is internally consistent.
- attempt_02 (`prefix_before_subscriber`): handshake `phase=failed`,
  `failure="ready timeout after 30.0s"`, `released=false`,
  `published_total=8`; but `run_result.json` says `ok=true`,
  `publisher_rc=0`, `train_rc=0`, `status=ok`. The trainer also timed out
  waiting for point cloud (300 s). This must not be reported as a successful
  OFF run.
- attempt_03 (`header_stale`): handshake `phase=failed`, ready timeout 30 s,
  released false; its `run_result.json` also says `ok=true`, rc 0/0. Same
  defect.

The runner currently derives success only from child return codes
(`scripts/tm_budget_runner.py:486-498`) and `pf1_handshake.py` returns rc 0
after writing a failed report (`scripts/pf1_handshake.py:139-146`). The report
correctly narrates the failures, but its success criteria text and the
machine-readable `run_result.json` still say `ok=true`/rc 0 for attempts 02/03.
The valid runs are still usable because their handshake reports are complete,
but the failure classification must be fixed before the package is treated as
content-clean.

Additional packaging issues:

- `runs/off_s0` is the failed attempt (phase failed, published 8), not the
  valid OFF; `runs/on_s0` has no model. Root `run_result.json` contains only
  ON. A reader must use `attempts/...` and `run_result_off_s0.json` /
  `run_result_on_s0.json`.
- ON R4 integrity is `invalid` due the 254 post-deadline duplicate
  `policy_reject` events for `rgb:10976`; transport drop is `1183/2687` versus
  OFF `0/2494`. The report's "58 stale flush log lines vs 1" is supported by
  stderr, but it is a different metric from the R4 provider flush event count
  (964 vs 2); both must be labelled. The duplicates are after the deadline, so
  they do not change the in-window receipt counts, but "integrity pass" must not
  be claimed.

## 10. Resources and OOM

| arm | RSS max | CUDA allocated max | CUDA peak allocated | CUDA peak reserved | max Gaussians | whole-card peak |
|---|---:|---:|---:|---:|---:|---|
| OFF | 1498529792 | 104939520 | 221870592 | 738197504 | 42008 | null |
| ON | 1542340608 | 139895296 | 216942080 | 562036736 | 48275 | null |

No OOM/CUDA error was found in the logs. `whole_card_peak_bytes` is `null` with
status `unknown: allocator is not whole-device usage` in both arms. Therefore
"no OOM observed" is supportable, but a measured whole-card peak below 6 GB is
not. Do not report the RTX 3060's 6144 MiB capacity as a measured peak.

## 11. Engineering readiness

| line | result |
|---|---|
| `>=20` legal ordered triples | **false** (0 strict; 7 descriptive final-only pairs do not count) |
| sampled left-window coverage `>=90%` | **true** (7/7; denominator only 7) |
| `C = 1-r_ON/r_OFF <= 0.05`, OFF rate > 0 | **true** (`-0.02637`) |
| no OOM | **observed true**; whole-card peak was not measured |

So M2 is a useful diagnostic run with a valid throughput comparison and valid
first/exit G, but it does not satisfy the triple/target-checkpoint requirement
and cannot be used to claim a complete G/D result.

## 12. Minimal next fixes

Do not rerun the whole M2 and do not start M3 automatically. The minimum needed
to make this package truthful:

1. **Correct the analysis/report:** strict legal triples = 0, strict `D = null`;
   retain the 7 valid first/exit `G` values; label `eval_frames` final-only
   pairing as descriptive only. Remove the replay recommendation that depends
   on final-eval D.
2. **Fix success gating:** have `pf1_handshake.py` exit non-zero when
   `report.phase != "complete"` or `failure` is set, and have the runner parse
   `handshake_report.json` (phase/failure/released/published_total) instead of
   accepting rc0 alone. Aggregate both arms without overwriting the root result.
3. **Fix R3 manifest close:** compute `checkpoint_captured` and
   `all_target_barriers_captured` from the per-checkpoint `captured` booleans,
   not from the number of rows (`utils/tmr_boundary.py:812-813`).
4. **Correct the R4 reporting:** keep ON integrity=`invalid` and transport
   drop/flush counts explicit; state that the duplicate `policy_reject` events
   are post-deadline and do not affect in-window receipts.
5. If a future authorized target run is desired, do not extend the current
   budget after the fact. Either trigger the barrier on the first
   target-crossing admitted RGB while recording both-topic pending state, or
   re-register the target/deadline so 140 s can be consumed before the
   optimization stop. Under the current common deadline, 140 s is structurally
   unreachable.

## 13. Artifacts for reproduction of this review

- Recomputations: `output/s6/tmr_preflight/m2_budget_pilot_review/recomputed_m2.json`
- Valid OFF: `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024015Z/off_s0`
- Valid ON: `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024255Z/on_s0`
- Coder summary under review: `output/s6/tmr_preflight/m2_budget_pilot/summary.json`
  and `analysis/analyze_m2.py` (its final-eval triple construction is the main
  item rejected above)
- Coder report: `docs/stage6/tmr_preflight/tm_budget_pilot_report.md`,
  SHA256 `3d85d4e1dcd17ebd5573dcfbab4fd41e8815cc5fdf71ee6fba80c42c8026483b`
  (report §6 and §10 repeat the rejected final-eval triple/D construction)
- Sealed manifest: `output/s6/tmr_preflight/m2_budget_pilot/delivery_manifest.json`,
  SHA256 `72ed5b4fc41621c23dfde1212ed71583bae859d393b1bee407ae05a483829b2d`;
  25 listed artifacts and the docs entry hash match the files.
