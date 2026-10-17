# SVC-F1/F2/F3 service-fix report

Date: 2026-10-23
Role: Coder
Attempt: `output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/`
Status: CPU contract implementation complete; no commit/push and no ROS/GPU/replay/new real experiment.

## 1. Verdict and scope

This attempt implements the three contracts in `plan.md` §12.8.28 and the binding errata:

- **SVC-F1:** one ordered CSV schema for the header and every row, including the eight previously omitted AUX fields, with fail-before-write validation.
- **SVC-F2:** receive-stamped, same-process monotonic evidence propagated from the real cloud callback to the dynamic-voxel publish gate, without a global wall/source offset.
- **SVC-F3:** exactly one existing `cloud_outcome(reason=unknown_provenance)` terminal for a Provider `offer=False`/non-future unknown input.

The increment is deliberately narrow. It does not change the fixed thresholds, does not add a new event family, does not alter the accepted path, and does not claim that CPU checks establish real-time or dynamic-quality success.

## 2. Baseline and replayable increment

The pre-task working tree was already dirty. A real baseline was captured before edits:

- Path: `output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/baseline/`
- HEAD: `630f0f9ca334084647d4ec5207d41896f2e9f18a`
- Captured: `2026-10-23T03:56:45Z`
- Full dirty status: `baseline/git_status_porcelain.txt`
- Tracked dirty baseline patch: `baseline/tracked_dirty_baseline.patch`
- Baseline patch SHA256: `20dd56ac16d1f54941eef2705066090f18298d06df05c241566044efd1b8bbc4`
- Baseline key-source hashes: `baseline/key_source_hashes.sha256`

The task increment is `task_increment.patch`, not a diff against pristine HEAD. It was replayed onto a baseline reconstructed from HEAD plus the saved tracked dirty patch, and all six touched files matched the current tree byte-for-byte. The patch SHA256 is recorded in `hashes.sha256`.

The six touched files are:

| File | Role |
|---|---|
| `utils/loss_log_csv.py` | New F1 schema and writer helpers |
| `utils/evidence_clock.py` | New F2 evidence validation and publish gate |
| `ros_bridge.py` | Receive-entry stamp and evidence return |
| `scene/__init__.py` | Camera binding and F3 terminal |
| `train_slam.py` | F1 wiring, evidence propagation, production gate |
| `scripts/test_tm_service_fix.py` | CPU contract harness |

## 3. SVC-F1: one CSV schema

### 3.1 Implementation

`utils/loss_log_csv.py` owns one ordered field tuple. The default production schema has **91 columns**; the render-breakdown schema has **100 columns**. Both are built by `build_loss_log_fields()` from:

1. 23 prefix fields through `lidar_valid_ratio`;
2. the eight AUX fields at indices **23–30**;
3. the existing body fields, including `confirmed_dynamic_voxels` at index **35** and `source_to_publish_latency_sec` at index **36**;
4. the existing voxel-rate tail;
5. the metric fields.

`initialize_loss_log()` and `append_loss_log_row()` both validate the schema before opening the target file. `append_loss_log_row()` also validates the exact row key set (no missing keys, no extra keys) and compares an existing header with the canonical tuple before opening the file in append mode. An incompatible old 83-column header is rejected without truncation or modification. An empty file receives the canonical header on first append.

The production call sites in `train_slam.py` now use these helpers for both initialization and every row; the old independent header list and row-order writer are removed.

### 3.2 Verified behavior

The CPU harness verifies:

- 91-column default schema and 100-column breakdown schema;
- AUX positions 23–30 and the errata row map for indices 35/36;
- header and row share the same ordered tuple;
- every field, including all eight AUX fields, round-trips a unique sentinel;
- an optional textual value may be empty;
- a second append preserves the header and writes one ordered row;
- missing key, extra key, and old 83-column header are rejected without changing the file bytes;
- initialization rejects an incompatible old file before its truncating open.

### 3.3 Boundary

The default training start still writes a fresh `loss_log.csv` at process start, matching historical behavior. A **compatible** existing file is therefore truncated at startup; the append helper preserves and appends to an existing compatible file when called directly. **Incompatible historical files are never overwritten or repaired in place.** This boundary is intentional and should be considered by the Reviewer if a future resume mode is expected to append automatically at startup.

## 4. SVC-F2: same-process monotonic evidence

### 4.1 Receive stamp

`ros_bridge.py` now stamps every cloud at the first lines of the actual `_pc_callback_impl()` receive entry, before parsing, conversion, or queueing:

- `PROCESS_CLOCK_DOMAIN`: random stable id for this process;
- `next_evidence_id()`: thread-safe stable id for each message;
- `recv_mono_ns = time.monotonic_ns()`;
- `build_evidence(evidence_id, recv_mono_ns, clock_domain, source_ts)`.

The record is attached to `pc_data` as `evidence`, and the same fields are also present as `recv_mono_ns`, `evidence_id`, `clock_domain`, and `evidence_source_ts` for diagnostics. The source header itself is preserved unchanged. A stopped callback does not stamp or enqueue.

`get_lidar_depth_with_metadata(..., return_evidence=True)` returns a fourth value: the matched cloud's evidence record, or `None` for legacy/replay data. The default three-value return remains compatible.

### 4.2 Propagation

`scene/__init__.py` requests evidence only at depth binding and copies it once onto the camera (`cam.lidar_evidence`). Reusing that camera later does not re-stamp it. If the depth match is absent, the camera does not receive evidence.

`train_slam.py` uses the camera evidence's exact source time when present, passes the same record into `_voxel_update_step()` and `DynamicVoxelMap.update()`, and stores a constant-size `last_evidence` record per cell. `latest_source_evidence` advances only when a complete, same-domain record is accepted and the source time strictly advances. A same-header second message gets a distinct evidence id at the bridge but does not fabricate a new hit or refresh the cell/reference.

An unbound observation that touches a previously bound cell removes that cell's older evidence. This prevents a newer source from being attributed to an older record that cannot be linked to it.

### 4.3 Publish gate

`utils/evidence_clock.py` implements the only allowed comparisons:

- `publish_age = publish_mono_ns - evidence_recv_mono_ns` (same process monotonic);
- `source_age = latest_source_ts - cell.last_source_ts` (same source domain);
- reference receive age = `publish_mono_ns - latest_source_evidence.recv_mono_ns`.

The production call site takes `publish_mono_ns = time.monotonic_ns()` and uses the new `_select_frontend_voxels_evidence()` gate. The whole confirmed group is published or cleared as a unit. The gate rejects:

- missing/invalid/cross-domain evidence as `clock_unbound`;
- `publish_age > 0.1 s` as `publish_late`;
- `source_age > 0.5 s` as `stale`;
- a source newer than the current reference as `future`;
- a cell whose evidence arrived after the reference while its source is not newer as `out_of_order`;
- an unrefreshed reference older than `0.1 s` as `clock_unbound`;
- an empty confirmed table as `no_confirmed_cells`.

A valid non-empty cloud keeps the original source header. A clear cloud keeps the existing ROS-time stamp path, with an offline replay source/wall fallback so replay does not ask an uninitialized ROS clock. No global offset, zeroing, or clamping is used. The logged `source_to_publish_latency_sec` now carries the same-process `publish_age_sec`; when there are no confirmed cells it is `NaN`, not a fabricated zero.

### 4.4 Fixed values

No new threshold was introduced. The gate uses `0.1 s` publish age, `0.5 s` source age, `0.5 s` observation window, `3` hits, `0.01 s` minimum dt, `0.05 s` minimum span, `4.0 s` LiDAR stale, `0.1 s` LiDAR depth match, and `use_sim_time=false`.

### 4.5 Behavior changes and boundaries

- Legacy/replay/offline inputs without evidence now fail closed as `clock_unbound` and publish a clear cloud. Previously they could pass through a wall/source comparison by coincidence. This is the intended fail-closed change.
- The real 0.1 s budget is **not** proven by CPU checks; it remains a restricted-run question.
- The gate assumes one LiDAR stream per process. The current bridge exposes one cloud topic; no cross-stream provenance graph was added.
- A same-source duplicate message does not refresh the cell or the reference. This is conservative and prevents mixing.
- An unbound observation invalidates older cell evidence rather than allowing the old record to look current.
- No R4 flow is required: evidence stamping is independent of the flow ledger, and the F3 terminal uses the existing flow only when present.

## 5. SVC-F3: unknown provenance terminal

In `scene/__init__.py`, the Provider `offer=False` branch now classifies the input once:

- `future`: retain as `_r3_pending_cloud`, emit no terminal;
- `unknown`: emit one existing `cloud_outcome(reason='unknown_provenance')` and do not enter bootstrap/extend;
- if the unknown input was a retained future pending retry, clear `_r3_pending_cloud` so the loop cannot emit a second terminal for the same occurrence;
- accepted path: unchanged.

No new event family or unbounded dedup set was added. With no R3 probe, the historical path is unchanged.

## 6. CPU verification

Command:

```bash
python scripts/test_tm_service_fix.py
```

Result:

```text
SVC-F1/F2/F3 CPU contract tests passed (57 checks)
```

Breakdown: 13 F1 checks, 39 F2 checks, 5 F3 checks. The harness imports the actual production modules with CPU stubs for ROS/CUDA-only dependencies and exercises the real receive entry, real `CameraProvider` binding, real `DynamicVoxelMap`, real publish gate, real CSV helpers, and the real Provider branch. It does not copy the algorithms under test.

Representative F2 cases:

- receive stamp before queueing; header shift does not change `recv_mono_ns`;
- same header, distinct messages, distinct evidence ids;
- camera receives and reuses the original record without re-stamping;
- stopped callback writes nothing;
- fresh valid publish; header translation keeps publish age;
- `0.12 s` publish age rejected; `0.6 s` source age rejected;
- missing, negative, non-finite, cross-domain, future, and out-of-order records rejected;
- group worst member fails the whole group;
- source stall clears; quiet cells expire; resumed motion needs three hits again;
- stop gate performs no map write;
- unbound touch clears an older cell record.

Compile check also passed for all six touched Python files (`compile_check.txt`).

### 6.1 Pre-existing test limitations

Two existing AST-style checks (`scripts/test_dynamic_voxels.py` and `scripts/test_dynamic_voxel_pointcloud_contract.py`) fail before exercising this increment because their helper namespace omits `deque`/`threading`. `scripts/test_tm_kf_stop_callsites.py` cannot import in this environment because `rospkg` is missing. These are environment/pre-existing harness limitations, not acceptance evidence for this attempt.

## 7. What this does not prove

- CPU checks do not prove real-time behavior, actual publish age on ROS, dynamic-detection quality, throughput, or AUX benefit.
- The 0.1 s publish budget was not exercised against a live bag/GPU run.
- The unknown-provenance root cause and the old service/timeliness failures are not re-litigated or improved by this patch.
- The existing 4 s stale, 0.1 s LiDAR, KF-STOP, and fixed-40 contracts are unchanged.
- No new real experiment was started.

## 8. Artifacts and handoff

All artifacts are under `output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/`:

- `baseline/` — real dirty baseline and hashes;
- `task_increment.patch` — replayable six-file increment;
- `task.md` — authority and scope;
- `consumed_sources.md` — consumed inputs and baseline hashes;
- `delivery.md` — reading order and verification;
- `test_output.txt` — full 57-check output;
- `compile_check.txt` — compile result;
- `hashes.sha256` — artifact hash binding.

This attempt stops here for independent Reviewer inspection. No commit or push was performed.
