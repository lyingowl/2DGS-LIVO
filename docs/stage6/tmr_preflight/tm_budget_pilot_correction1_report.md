# T-M2 correction1 report (F1–F3)

Date: 2026-10-20  
Scope: limited correction of the existing M2 package. No GPU/ROS/training
rerun, no new seed, no M3, no change to the frozen bag/targets/common budget.

## 1. Why correction1 exists

The first M2 report/analysis treated the post-deadline `eval_frames.csv` as the
R3 `final` snapshot. That produced 7 "legal" triples and a median `D` that were
not supported by the R3 event/lease contract. The first report and summary are
preserved under
`output/s6/tmr_preflight/m2_budget_pilot/correction1/before/`.

## 2. Corrected result (F1)

- Strict legal `(first, exit, final)` triples: **0**. R3 has no `final` phase.
- Strict `D`: **null**.
- Valid first/exit `G` pairs: **7**; median `G = 2.4263837285119365 dB`,
  7/7 positive. Retained.
- Descriptive final-only pairing (post-deadline `final_reeval`): 7 pairs,
  median `D = 3.3176270787530147 dB`, 6/7 positive. Descriptive only; not a
  legal triple, not adoption evidence, not used for M3.
- Coverage: 7/7 on the pre-registered ON train40 left-window denominator;
  uid 312 is right-censored and excluded.
- Throughput retained: OFF 1365 / ON 1401 completions,
  `W = 134.869256735 s`, `C = -0.02637362637362628`. The negative measured
  value is not a zero-cost claim because the accepted sets differ.
- Support populations kept separate: train40 accepted **11** identities
  (8 train + 3 test), R3 train observations **8**, left-window first/exit
  **7**. The 3 test identities are not mixed into train.
- Support-domain target measurements remain `null` (120/140 barriers missing).

R4 facts reported explicitly:

- ON integrity = `invalid`; same occurrence `rgb:10976` emitted 254
  post-deadline `policy_reject` events.
- transport drop ON `1183/2687` vs OFF `0/2494`.
- provider flush events ON `964` vs OFF `2`; stderr stale-flush lines ON
  `58` vs OFF `1` (different metrics).
- These events are after the deadline and do not change in-window receipts.

M3: OFF median in-window updates is **4 (<5)**, which is retained only as the
numerical N=5 indication; `D=null` means history replay is not selectable from
this package. M3 was not started.

## 3. Code fixes (F2/F3)

- `scripts/pf1_handshake.py`: main entry returns non-zero when handshake
  `phase != complete` or `failure` is set.
- `scripts/tm_budget_runner.py`: success now requires a handshake report with
  `phase=complete`, clear `failure`, `released=true`, and
  `published_total == frozen record count`; missing report fails. Per-arm
  results are written separately and the root aggregate is merged instead of
  overwritten by a later single-arm call.
- `utils/tmr_boundary.py`: successful checkpoints write `captured=true`;
  `close()` computes `checkpoint_captured` and `all_target_barriers_captured`
  from actual captured booleans (empty/missing -> false).
- `scene/__init__.py`: retained R3 pending keyframe no longer spins after the
  shared deadline. The stop path emits one terminal `policy_reject` for that
  occurrence and ends ingestion; other necessary events are retained.

Old failed `run_result.json` files (attempt_02/03 with rc0/ok=true) were **not**
modified. `correction1/reconciled_run_index.json` records their handshake facts
and `reconciled_ok=false`.

## 4. Verification

- `test_pf1_handshake.py`: 21/21.
- `test_tm_budget_runner.py`: 28/28.
- `test_tmr_r4.py`: 19/19 (run in `gs_env`).
- All test outputs use unique new directories under
  `output/s6/tmr_preflight/m2_budget_pilot/correction1/check/`.
- Patch apply check was run with tempfile + subprocess cwd:
  `git apply --check` rc=0, `git apply` rc=0, 8/8 files byte-identical.
- Patch SHA256:
  `31aa92dae951c362224f3b51a9ed81cca935262c4d07d7daea8287a927beee6d`.

## 5. Packaging

- Pre-edit code baseline: `correction1/baseline/`.
- First report/summary: `correction1/before/`.
- New patch/check: `correction1/increment_correction1.patch`,
  `correction1/patch_check.json`.
- Reconciled failure index: `correction1/reconciled_run_index.json`.
- Sealed `delivery_manifest.json` and `run_index.json` were regenerated; raw
  attempt artifacts and their hashes are unchanged.

## 6. Unresolved design (not implemented)

The terminal snapshot recommendation is in
`docs/stage6/tmr_preflight/tm_budget_terminal_design.md`. It proposes an
independent common-deadline terminal capture that does not wait for the
120/140 dual-topic barriers, records the actual watermark/unknown/GPU
out-of-bounds state, and never relabels a later map as 140 s.

A new train40 candidate must be frozen from bag identity/arrival without
looking at quality. The current bag supplies only 8 train identities, so a
40-identity probe would be a new, larger probe-load configuration and needs a
separate pre-registration; it is not part of correction1.
