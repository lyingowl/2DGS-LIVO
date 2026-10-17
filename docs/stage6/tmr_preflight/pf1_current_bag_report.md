# PF1 Current-Bag Packaging Report

- Date: 2026-10-18
- Status: packaging complete. Code, manifest and CPU tests are frozen; no real ROS/GPU/training run was performed in this task.
- Delta base: `output/s6/tmr_preflight/pf1_current_bag/baseline/train_slam.py.before` (the train_slam working copy).

## Frozen input facts

Source: `output/s6/tmr_preflight/pf1_current_bag/manifest.json`.

- Bag: `output/s6_iso/derived_w1.bag`
- sha256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` (inherited_verified; size 1501674370 bytes)
- Duration / last record progress: 146.516043 s on all three topics
- Records: 11718 total; rgb `/rgb_img` 2929, odom `/aft_mapped_to_init` 2930, cloud `/cloud_registered` 5859
- Shared publication origin 1732437229.7428532: earliest first bag-record time across topics; bag record time, not ROS header.
- Target alignment 120 s and 140 s: covered on all three channels.
- Header diagnostics (diagnostic only): duplicates rgb 0 / odom 114 / cloud 1746; missing 0; non-monotonic 0.

## Startup prefix (frozen)

- 8 records, `end_record_index` 7, `prefix_end_progress_sec` 0.120677
- ceiling 2.0 s; min_counts 2 per topic; `has_synced_pair` true; `initialization_ok` true

## Wall protocol

- ready timeout 30 s; warmup 5 s; measurement 145 s; rate 1.0 (150 s wall = 5 s stable + 145 s measurement).
- The 120/140 target set is the new default and does not change the older default sets; target selection stays parameterized.

## New entry commands

```bash
# 1. Freeze the bag manifest (CPU, read-only)
/usr/bin/python3 scripts/pf1_bag_manifest.py \
    --bag output/s6_iso/derived_w1.bag \
    --out output/s6/tmr_preflight/pf1_current_bag/manifest.json \
    --coverage-csv output/s6/tmr_preflight/pf1_current_bag/record_coverage.csv

# 2. Inspect the prefix/remaining split without a ROS master
/usr/bin/python3 scripts/pf1_handshake.py \
    --bag output/s6_iso/derived_w1.bag \
    --manifest output/s6/tmr_preflight/pf1_current_bag/manifest.json \
    --run-id <run> --out-dir output/s6/tmr_preflight/pf1_current_bag/plan --plan-only

# 3. Real run (two processes; run ids and ready dir must match)
python train_slam.py -s <dataset> -m <model> \
    --tmr_handshake_dir <ready_dir> --tmr_handshake_run_id <run>
/usr/bin/python3 scripts/pf1_handshake.py \
    --bag output/s6_iso/derived_w1.bag \
    --manifest output/s6/tmr_preflight/pf1_current_bag/manifest.json \
    --run-id <run> --ready-dir <ready_dir> --out-dir <run_dir>
```

## Tests (results already on disk; not repeated here)

- New CPU handshake tests `scripts/test_pf1_handshake.py`: 12 run, 0 failures/errors (OK) - `tests/test_results.json`, `tests/unittest.log`.
- R3 regression `scripts/test_tmr_r3b.py`: 13 run, OK - `regression/r3b.log`.
- R4 regression `scripts/test_tmr_r4.py`: 17 run, OK - `regression/r4.log`.
- `py_compile` over the four sources plus `train_slam.py`: OK.

## Real items still not wired (reported, not hidden)

1. R3 real-source mapping. `--tmr_r3_manifest` only accepts the serial 120/150 diagnostic manifest and rejects unknown constituent provenance; the mapping from the real run's source/frame constituents to the R3 budget is not wired. Only the diagnostic probe binding (`r3_probe.bind_r4_ready`) exists; boundary inputs remain pending.
2. Last-target / 150 s wall termination. No code path terminates training at the 150 s wall or at the last frozen target. The handshake only pauses then releases the remaining input; once the remaining input drains, training continues until ROS shutdown. Runtime termination wiring is missing.
3. Publisher launch and run-id coordination. `scripts/pf1_handshake.py` must be launched externally and its `--run-id`/ready dir must match `train_slam.py --tmr_handshake_dir --tmr_handshake_run_id`. `train_slam.py` does not launch the publisher and does not auto-populate the handshake dir.
4. No real ROS/GPU/training end-to-end run was executed in this task; the wall figures are protocol constants, not measured wall times.

## Not changed

- `plan/`, prior reviews, older reports and the recorded data are untouched.
- The bag manifest and `record_coverage.csv` are retained as recorded.
- Production training/rendering logic beyond the opt-in PF1 hook was not modified.
