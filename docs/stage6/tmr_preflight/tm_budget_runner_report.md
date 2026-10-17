# T-M1 budget runner report (M1 Coder)

## What was delivered

A runnable entry, `scripts/tm_budget_runner.py`, that prepares and can launch the
seed-0 OFF/ON pair from frozen facts, plus the record-level boundary wiring that
makes the two arms stop at the same optimization deadline.  This revision closes
the four items of `tm_budget_runner_independent_review.md` §8 (M1-F1..F4): the
declared configuration now reaches the real training argv, the 120/140 checkpoint
schedule reaches the R3 probe, the publisher reads the frozen PF1 manifest, and
`run` refuses to reuse a dirty run directory (or starts a fresh attempt) and
fails non-zero when a child dies.

- **OFF arm** (`runs/off_s0`): completion events and the shared resource monitor
  through the R4 ledger, plus the shared FrameLifecycle/identity records, no R3
  quality probe.
- **ON arm** (`runs/on_s0`): the same OFF events and lifecycle records, plus the
  first/exit quality probes, the 120/140 snapshots and the five support-domain
  outputs.  The R3 manifest is the **only** arm difference.

## Declared configuration overrides (M1-F1)

The arm configuration is the last valid T-M4 control config
(`output/s6/tm4_ctl_s0/slam_cfg.json`) plus an explicit, declared override set.
The frozen `train_slam.py` argparse block is re-parsed against the generated argv
and every shared key is compared (`tests/config_parity.json`): **mismatch = 0**
for both arms.  The declared overrides relative to the T-M4 base are exactly:

| key | T-M4 base | arm | reason |
|---|---|---|---|
| `prequential_eval` | true | false | old prequential quality eval explicitly OFF |
| `prequential_run_id` | `tm4_ctl_s0` | `''` | consequence of the above |
| `eval_wall_sec` | `[30,60,90,120]` | `null` | old wall-clock quality eval explicitly OFF |
| `record_replay_dir` | `replay` | `''` | budget diagnostic does not record a replay tree |

Baseline point-cloud/depth/dedup/dynamic-mask/publishing settings are preserved
by emitting them explicitly (`--loop_dedup`, `--dynamic_mask_from_depth`,
`--dynamic_mask_from_residual`, `--publish_dynamic_voxels`,
`--dynamic_voxel_frame_id camera_init`), and the old per-iteration quality eval is
switched off (`--test_iterations 999999999`).  Both arms share
`--frame_lifecycle_csv` and the frame-identity probe, with the run label as the
only per-arm identity value.  Cameras stay fixed by the calibration file
(`--calib_yaml config/pinhole_m3dgr.yaml`, 320x240, fx~=303.9).  The ghost key
`disable_iter_eval` (never a `train_slam.py` argument) has been removed.

`train_slam.py` has **no** config-loading entry, so the runner builds the argv
itself; the config JSON is a record, and the parity test proves record == argv.
The argv is the real command in `commands.json` and in the printed run report.

## M1-F2: dual targets and frozen publisher manifest

- Targets are `checkpoint_targets_sec = [120, 140]` on the R3 manifest, with the
  legacy `targets_sec` kept for compatibility.  Without this key `R3Probe` only
  fires at `target_progress_sec`, so the 120 snapshot never appeared.
- The common optimization deadline is unchanged:
  `ready + (140 - 0.130743) = ready + 139.869257 s`.  150 s stays a hard-exit
  guard, not an optimization budget.
- The publisher command now passes `--manifest
  output/s6/tmr_preflight/pf1_current_bag/manifest.json`, so it reuses the frozen
  prefix/origin instead of recomputing and overwriting the prepared plan.  Since
  `--manifest` freezes the prefix, the publisher's `write_release_plan` output
  equals the prepared plan.

## Record-level boundary

The fixed bag `output/s6_iso/derived_w1.bag`
(`sha256 e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`,
146.516043 s / 11718 records) is reused. The prefix is 8 records (end index 7,
progress 0.120677 s); the exact first released record is index 8, bag progress
0.130743 s (topic `/aft_mapped_to_init`).

`scripts/pf1_handshake.py` declares a release plan and one provenance sidecar
record before each publish; `ros_bridge.py` correlates each received message to
its declared record and hands the boundary to the Providers. ROS headers and the
ATS contract are not touched, and the message-internal source composition stays
unknown. When the strict R3 constituent contract would reject this, the R3
manifest uses the explicit `bag_record` diagnostic scope; strict validation is
kept unchanged for the original path.

### Product identity is actually wired

The sidecar reader is constructed with the frozen bag identity. The release plan
is read once, *before* the bridge is built, and `train_slam.py` passes its
`run_id`/`bag_sha256` to `SLAMDataBridge(bag_run_id=..., bag_sha256=...)`. The
reader's run/hash gate is therefore active in production, not skipped. The runner
generates the same identity in all three places from one source: release plan,
per-record sidecar (via the publisher command's `--run-id`/`--bag-sha256`) and
the R3 manifest `mapping`.  (This is the previously accepted follow-up; unchanged
here.)

### Gaps no longer shift silently

The sidecar writer records the message header stamp, copied unchanged from the
bag payload. The reader matches a received message to its declared record **by
header identity**, not by blind per-topic order:

- a header that is not (yet) visible, or was dropped by ROS, returns `None`
  (fail-closed) and **never** consumes a later record;
- a header mapping to more than one record (duplicate header) cannot uniquely
  identify the record and returns `None` (fail-closed), counted separately;
- writers flush before publish, but write-before-publish does **not** rule out a
  ROS drop; the header correlation and fail-closed rule cover that case.

## M1-F3: single-run lifecycle

`run` refuses to start when the arm's run directory already contains evidence
(`ready/ready.json`, any other ready artifact, a non-empty `bag_provenance.jsonl`,
or a non-empty R4/model directory).  Instead of deleting old evidence, the caller
can pass `--new-attempt`, which writes a fresh, independent
`attempts/attempt_<nonce>/` tree and leaves the dirty directory untouched.

Both child processes (publisher and trainer) are supervised.  A non-zero exit on
either side stops the other and makes `run` (and `main`) return non-zero.  A
publisher rc==0 means it finished releasing the frozen input; the trainer is
still allowed to finish.  `--dataset` flows into the real `-s` argv.

## Common deadline

Both arms stop at `ready + (target - first_released_progress)/rate`. With
`first_released_progress = 0.130743` and `target = 140`, the offset is
**139.869257 s** (verified by `dry-run` and by test). 150 s is a hard-exit guard,
not an optimization budget.

If 140 is not reached before the shared deadline, the 140 checkpoint is recorded
as **missing** and optimization is **not** extended: uncaptured targets are
recorded missing, and a separate final evaluation runs after the stop. The
pre-registered pass conditions remain claims to be measured, not results.

## Support domains

`support_domains.json` freezes five domains: train40 (40), CAL21 (21), HIST60
(60), and the actual arrived test-split RGB hold-outs `recent_holdout_10s`
(`[target-10, target]`) and `cumulative_holdout` (`progress <= target`). The two
dynamic domains use the actual arrived set, not the CAL21 subset; an empty domain
is recorded empty and never filled by substituting an identity. Test frames
never receive an optimizer update (enforced in the input ledger).  Coverage
denominators/numerators and the triple count are frozen in
`tm_budget_pilot_prereg.md`.

## Commands

```
python scripts/tm_budget_runner.py prepare
python scripts/tm_budget_runner.py dry-run
# real launch (requires GPU/ROS and is refused without the flag):
python scripts/tm_budget_runner.py run --execute
# or, if runs/ is dirty, preserve it and start a fresh attempt:
python scripts/tm_budget_runner.py run --execute --new-attempt
```

`commands.json` holds the exact per-arm publisher/backend commands that `run`
executes, including the publisher `--manifest` and the full explicit train argv.

## Checks and tests

- `dry-run` passes, reproduces the 139.869257 s offset and asserts
  `checkpoint_targets_sec = [120, 140]`; it also asserts both publisher commands
  carry the frozen `--manifest`.
- `output/s6/tmr_preflight/m1_budget_runner/tests/config_parity.json`: the real
  `train_slam.py` parser re-reads each generated argv; **0 undeclared mismatches**
  (OFF and ON).
- `output/s6/tmr_preflight/m1_budget_runner/tests/test_tm_budget_runner.log`: 24
  CPU tests pass, covering config parity, the 120/140 schedule, publisher
  manifest/dataset wiring, dirty-run refusal, publisher early-exit, train
  failure, normal completion and fresh-attempt preservation.  No CUDA/ROS/bag.
- Every fresh check was run with a **new unique `--out`** under this package. No
  test in this round wrote to `output/s6/tmr_r4_delivery/` or any other prior
  evidence directory.  The prior R3b/R4/PF1 regressions were **not** re-run here
  because this round changes only the runner and its test.
- `increment.patch` is regenerated from the saved dirty baseline only, validated
  with a temp-tree `git apply --check`, and every patched file is byte-compared
  against the working tree.

## Incident: accidental write to `output/s6/tmr_r4_delivery/`

An earlier `test_tmr_r4.py` run in this session was invoked **without** `--out`,
so it fell back to its default directory `output/s6/tmr_r4_delivery/` and
overwrote/created top-level artifacts at `2026-10-19 10:15:09 +0800`. The old R4
independent acceptance ruling is **not** replaced by this rerun; this section only
records the damage. No further test was (or will be) run against that directory.

**Recovery check: failed.** The only surviving reference to the original top-level
contents is the hash list in `output/s6/tmr_r4_delivery/delivery_manifest.json`
(written 18:34). No file copy matching those hashes exists anywhere on disk (the
`/tmp/opencode/tmr_r4_check*` copies and the `*_review/r4_regression` dirs match
the rerun or other earlier runs, not the originals). Per instruction, no guessed
reconstruction was performed.

Affected paths and **current** sha256 (original sha256 in parentheses):

Overwritten top-level files:

- `boundary_truncation.json` — `183c5b28fd27b2c502c548ea3ab1f0e5a5a7436d36f0c7e8e37110e3cf016289` (was `c2ea8c1ce45b140235103aad0d8fdb5c0daf1cc8ccce5681b53b754669bbd7bb`)
- `cpu_enqueue_not_completion.json` — `d8a51841b4d4978299e987ca46e51fffb928b0ced75682fbae1cb0d41f7525eb` (was `0c25dd5a12199d40a5518840dc1abcade50de41648a44d7acc4605b9a7c5d4ed`)
- `no_preview.json` — `51ae0599a0eafd04d99886c66d98564cdfbbfb9cfcfcc268e59f15bcf36b6d80` (was `d226d5bfb0a368348e10cf2bd631207f3d35d7b8b33b3c7d04ae9b6c1e114d30`)
- `old_log_unknown_upstream.json` — `99528b8febab5170598c1923fc2365a248cb2372514b80f2c4cd423936ea0342` (was `f8f16d8ab9a293cc4e2363b36ed7d1b1c9f97877fa9bfa0674212bb3c99a5ca8`)
- `quantile_linear_29.json` — `694a971d4a296b1007a70aeb06e49ccd9fd6dcca1b18e81ae4061609407e9107` (was `05bd824e0a8f3a02d73ba85af9391ada576c8caa2ae26ada21edf1d87759e998`)
- `service_controlled_pass.json` — `35b88f340d607b4ec9ef0065ce622fde6c5baa3b943f022cf12784f78a043ca9` (was `49c309780deb614f1daca9d1b9e233051975ac95db8527296c72e0cedc88adfc`)
- `test_results.json` — `c1a0815ad7a6662799eb4b9a26cd652de7b72e3e14683da638028a3ede886992` (was `a1c33a34d8a42da8c85e7e1841c1e7590e9b934c1351e1aee9ce1ec6e1e2c733`)
- `uncompleted.json` — `563dab1c61e4739d1ab103f33f0ab995b0ae07694602d07791421bde5a9d839e` (was `e88df78d07685c818ca47c220f519911a4ccf4c34f3e4f3dc3cee2b15667497b`)

Created top-level files (did not exist at top level in the original):

- `delete_preview_render_completed_reindexed.json` — `9540a1c1400bfc2fcac8cbe23e829028c116b4279a15e622445eb0d14ec98ca6`
- `delete_selected_reindexed.json` — `4d45a78e6a2573c1e1cecb6fb14c2bacb13c7d65206882b3ddb834609a962ab3`
- `delete_state_captured_reindexed.json` — `f2e31443829d273ea23d318db5e96279515aed9fd3cd85be21378a6ee53e35b2`
- `forged_publish_epoch.json` — `2eda7ca77a94490e625e0ce911a58c05a1e2d614522d24d745e8bfb449112707`
- `preview_orphan_or_stale_epoch.json` — `2eda7ca77a94490e625e0ce911a58c05a1e2d614522d24d745e8bfb449112707`
- `source_complete_ATS_outcome_unknown.json` — `34575688f59665ed6d93ce6f9b8943e62e5001a9b4ba060e4302b3da204b6b90`
- `unittest.log` — `ad0f619963a0a3d3f2ef434dcfb965c896f40177cb5a46b967a2eca858ef078c`
- `gpu_observer_cpu_control/events.jsonl` — `5b89a22e4e21ace4b4846bb5b1a7e0efd8f00d2ddb88abc45c29fb2003aee632`
- `gpu_observer_cpu_control/events.sqlite3` — `a172a10fd8251617fd8714c58d8b154ad93139d33381d25ae642fc324a3c72b4`
- `gpu_observer_cpu_control/integrity_service.json` — `3f25907fcffd81276b62b712f1d791911da108fd782c87b01627a112e0764e29`
- `source_complete_real_tap/events.jsonl` — `d204ca0c0fac15ab709046ad83695d30461205b217c3812ca791b439f882cb4e`
- `source_complete_real_tap/events.sqlite3` — `a425467e50da259bb4c59201629487910e282550f13b7dd4218e6d57e368440a`
- `source_complete_real_tap/integrity_service.json` — `3a1bf9711186ba7ff83bcace9310744f02af69057987b115e3f9819fe96cb7b6`

Failing-test facts from the mis-write (`test_results.json`:
`{"tests": 17, "failures": 0, "errors": 4}`; `unittest.log`): all four errors are
`FileExistsError: R4 requires an empty ledger` raised at `utils/tmr_flow.py:48`
(`FlowLedger.__init__`) because the target directories already contained
non-empty ledgers. The errors are an artifact of reusing the populated delivery
directory, not a regression in the code under test.

## Scope

No GPU, ROS, bag replay, training, quality, or throughput claim is made here.
The delivered evidence is a prepared, launchable configuration plus CPU-level
integration checks; the real OFF/ON measurement is M2 and remains subject to the
user-approved pre-registration.
