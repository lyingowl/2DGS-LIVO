# Oxford entry implementation hand-off (second conformance repair)

Status: **P1-independent repairs 1–4 implemented and CPU/build-verified; the
TB1-static interface decision is recorded below, but its GPU command/governance
files are deferred until after the CPU derivative.**
No ROS master, frontend launch, bag playback, GPU training, replay experiment or
scientific evaluation was started. This is not an independent PASS.

Times are real UTC, not reset:

- initial CPU preparation window: `2026-11-13T06:51:55Z`
- original 45 min target: `2026-11-13T07:36:55Z`
- previous repair completion: `2026-11-13T08:02Z`
- this repair verification: `2026-11-13T08:22Z` (over the original target;
  quota switch and subsequent repairs are recorded separately)
- global eighth run: executed once, complete (O-1); see run report

## 1. Correct Oxford pose chain in the CPU consumer

`integration/tools/oxford_bridge_consume.py` previously hard-coded
`pose_chain='lidar_legacy'` and omitted `T_imu_lidar`. Fixed:

- loads `T_imu_lidar` with the real A6 `load_imu_lidar_extrinsic` from the
  experiment YAML `config/pinhole_oxford_320x240.yaml`;
- constructs the real `SLAMDataBridge` with `pose_chain='imu_fastlivo'` and
  `T_imu_lidar`;
- supports optional `--pose-chain-fastlivo-config`; if supplied it must agree with
  the YAML value, otherwise A6's loader raises (no identity fallback);
- writes pose-chain/source into `status.json`.

CPU evidence uses the actual `load_imu_lidar_extrinsic` + `compose_w2c` entry with
a legal SO(3) `T_wi` (det=+1), non-zero translation and the real YAML extrinsic.
The resulting `T_cw` is written through the real replay writer and read by the
real `ReplayCameraProvider`: world-point projection equals `T_cw`, det=+1.

## 2. Probe failure is terminal; controller owns the private group

Consumer (`oxford_bridge_consume.py`) now:

- evaluates the restored acceptance contract at 10–15 source seconds:
  real image/cloud queue consumption, at least one accepted qualified cloud,
  source timestamps/progress, replay not incomplete, no write/conversion errors,
  projected 140 s bytes fit the cap, and an audit of the committed
  `manifest.jsonl`/NPZ records proving every accepted keyframe source UID and
  cloud colour UID is `train` (no heldout/unknown leak);
- does **not** require unknown/expiry/duplicate or a transient in-flight pending
  count to be zero. These are safe rejects/queues and are reported as
  `safe_rejects`; only real metadata conflict/misassignment is a stop gate;
- writes separate atomically-replaced `probe.json` (with `probe_ok`, checks,
  projected bytes, current pending gauge and cumulative pending event count) and
  final `status.json`; the previous unassigned-`out` branch is gone;
- `cloud_pending` remains the cumulative number of clouds ever offered to pending;
  `cloud_pending_count` is the current locked gauge (`len(pending)`), so a normal
  cloud-first→sidecar match clears the gauge while the cumulative field stays
  non-zero;
- on any failed probe appends `fatal`, exits non-zero, and final phase is
  `incomplete` (never `complete`);
- on success continues the same run to 140 source seconds without a pre-run.

New `integration/tools/oxford_run_controller.py` prepares the whole private group:

1. private ROS master on an ephemeral local port;
2. user's `mapping_oxford_spires.launch` with `use_sim_time:=false`, no RViz and no
   `--clock`;
3. CPU consumer with status/ready files;
4. waits until `/rgb_img`, `/aft_mapped_to_init`, `/cloud_registered` show the
   consumer's subscriptions in `rostopic info`;
5. only then starts `rosbag play output/cross_dataset/oxford_spires/assets/downloads/bag0.bag` (no `--clock`);
6. monitors the whole group for source 140 s / wall 210 s / MemAvailable < 1 GiB,
   stops only its own process groups, writes logs and `global8_ledger.json`.

This controller is prepared but **not executed** in this phase.

## 3. Storage budget and reserve

`OxfordReplayRecorder` now computes:

```
allowed = min(request,
              14 GiB - actual_used - 512 MiB reserve - 64 MiB log/temp reserve,
              filesystem_free - 512 MiB - 64 MiB)
```

and refuses to start if filesystem free < 4 GiB. The 512 MiB reserve is deducted
from both the total cap and filesystem free, protecting later checkpoint/eval.
Manifest growth and temporary files are charged; each NPZ is written to a temp
file, compressed, re-checked for actual compressed bytes/free space, then committed.
Overrun deletes the temp file, marks `incomplete`, raises, and never silently
disables or deletes unique data.

Measured at `2026-11-13T08:22Z`:

- existing `output/cross_dataset/oxford_spires`: `~12.71 GiB`
- filesystem free: `~6.57 GiB`
- effective total-cap headroom after 512 MiB reserve: `~0.778 GiB`
- after 64 MiB log/temp reserve: `~0.729 GiB`
- controller/consumer request: `0.7 GiB`

The first 15 s report includes projected 140 s bytes; if it cannot fit, the run is
incomplete and stops. No expansion of 14 GiB and no deletion of unique assets.

## 4. Atomic cloud sidecar/pending coordination

The cloud path used to check the metadata cache and then insert into pending under
a different section, allowing a sidecar to arrive between the two steps and miss
the pending cloud permanently. Fixed in root and A6 copy:

- the cache check, pending insert/eviction and duplicate test are one
  `_oxford_pending_lock` critical section;
- the sidecar callback's conflict check, cache put and pending take are the same
  critical section;
- a matched flush preserves the original receive monotonic/ROS time.

A real-message CPU interleaving fixture runs 60 cloud/sidecar pairs concurrently
with a barrier; it verifies no pair is lost, no extra expiry occurs, and accepted
counts match. Unknown/conflict/duplicate/expiry remain counted and rejected.

## 5. Other closed items retained

- replay writer stores full original `T_cw`; actual A6 reader transposes once for
  `Camera.R`; source UID/split and cloud colour UID restored and re-filtered
  against the real manifest (in∪out = test, unknown rejected);
- stable cloud key uses stamp/frame/width×height, never `header.seq`;
- C++ cloud sidecar is published before the cloud; scan range is explicitly
  unknown (`scan_range_known:false`) and not consumed this phase; reference time
  is the processing state and colour UID is the actual VIO frame;
- image/identity deques share `mtx_buffer` on push/read/pop and early discard;
- full external `catkin_make --pkg fast_livo` completed with `BUILD_RC=0`:
  source `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2`, executable
  `/home/zcyf/Project/FAST_LIVO2_ws/devel/lib/fast_livo/fastlivo_mapping`;
- consumer's `queue.Queue(maxsize=4)` is only a bounded recording-side stand-in.
  It does **not** claim to be A6 LatestK4; the real LatestK4 selection remains in
  the A6 training path and is preserved by `pointcloud_queue=_a5_latest_queue`.
  Recording occurs before that queue and preserves original arrival order.

## 6. Verification commands/results

| command | result |
|---|---|
| `gs_env python tests/cpu_verify.py` | exit 0, `FAILURES: none` |
| `/usr/bin/python3 tests/cpu_verify.py` | exit 0, `FAILURES: none` |
| `/usr/bin/python3 tests/bridge_gate_test.py` (root) | exit 0, `FAILURES: none` |
| `/usr/bin/python3 /tmp/opencode/a6_bridge_gate_test.py` | exit 0, `FAILURES: none` |
| `gs_env python tests/consumer_control_test.py` | exit 0, actual-loop success/failure/gauge cases pass |
| `python3 -m py_compile` root + A6 + integration tools | exit 0 |
| `catkin_make --pkg fast_livo` | `BUILD_RC=0` |

Logs: `output/cross_dataset/oxford_spires/integration/verification/`.

New CPU evidence includes: real YAML `T_imu_lidar`, det=+1 non-symmetric `T_wi`,
actual `compose_w2c` formula and replay-reader projection; the actual consumer
control loop was executed with a fake ROS/bridge boundary but the real recorder
and real committed-record audit for (a) first-probe success with non-zero safe
reject counters then completion, (b) transient pending gauge=1 allowed and
completion, (c) real metadata conflict → non-zero exit and `incomplete`.
The control test also verifies the recorded accepted keyframe/cloud UIDs are
train and the probe JSON contains `safe_rejects`, `replay_audit`, current
`cloud_pending_count` and cumulative `cloud_pending`. Real bridge fixtures assert
the same gauge. Total-reserve budget stop deducts the reserve from 14 GiB, not
only from free; 60-pair concurrent pending interleaving has no lost pair; A6
empty injected LatestK4 queue identity passes.
No live subscription, bag, GPU or training evidence is claimed.

## 7. Remaining gaps

- The run controller and consumer have not executed; private master/launch/ready/
  bag ordering and first 15 s real three-stream matching remain unobserved.
- O-1 global eighth CPU derivative is complete; no GPU training/eval or scientific result.
- C++ queue lifecycle is source/build verified, not runtime-tested.
- Scan range remains unknown; it is not consumed.
- **TB1-static interface is now recorded for the next phase** (see §8); actual
  GPU command/governance files are deferred until after the CPU derivative. No
  invalid `--gs_a3_mask_enabled`-without-detection-cache template is retained, and
  no D01 identity/detection/mask cache or placeholder may be substituted.

## 8. TB1-static interface for the next phase

The Architect decision, now recorded in the handoff:

- source/core: A6 `Q_clean` experiment copy; keep `--gs_a3_scale_clamp`,
  `--gs_a5_latest_enabled`, `--gs_a5_latest_max 4`, `--gs_a6_arm Q_clean`;
- keep the existing S1, LatestK4, A6 Q_clean and other training/admission
  `SH3`/`K32` semantics unchanged;
- do **not** pass `--gs_a3_mask_enabled`, `--gs_a3_source_filter`,
  `--gs_a5_source_filter`, `--gs_a6_source_filter`, dynamic ROI/depth/residual
  switches or a detection cache;
- no new flag is needed; the existing CLI expresses this combination;
- original D01 calls are not modified.

The real Oxford GPU command and governance files will be generated after the CPU
derivative, using this interface and the new replay path. They are not claimed
ready now.

## 9. Prepared entry (not executed)

Once the Architect interface decision is delivered, the CPU derivative entry is:

```bash
source /opt/ros/noetic/setup.bash
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env
python output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py \
  --run-dir output/cross_dataset/oxford_spires/runs/<NEW_RUN> \
  --bag output/cross_dataset/oxford_spires/assets/downloads/bag0.bag \
  --max-gib 0.7 --total-cap-gib 14 --reserve-mib 512 \
  --log-reserve-mib 64 --min-free-gib 4
```

The controller owns only that private group, uses `use_sim_time=false`, no
`--clock`, no RViz, and writes `global8_ledger.json`. It must not be started until
the Architect/Planner authorizes global run 8.

## 10. Review state

Stopped for the same Architect's targeted closure review. No independent PASS, no
ROS/scientific execution, and no edits to plan/progress/arch/review/old reports.
