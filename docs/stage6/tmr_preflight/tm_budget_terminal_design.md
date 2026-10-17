# T-M2 terminal snapshot design note (recommendation only)

Status: design only. This note does not implement a terminal snapshot, change
sampling, alter the 120/140 targets, or start GPU/ROS work. The M2 correction
keeps the frozen common budget `ready + (140 - 0.13074326515197754)` =
`139.869257 s`.

## 1. Problem with the current stop path

The current R3 stop path is target-coupled:

- `utils/tmr_boundary.py::poll_checkpoint()` captures a checkpoint only when
  `pending_topics == {'rgb','cloud'}`; otherwise at the common deadline it calls
  `_finalize_missing_targets('common deadline reached before all checkpoints')`.
- `train_slam.py` shutdown does the same for multi-target probes: it calls
  `_finalize_missing_targets` instead of taking one terminal snapshot.
- In M2 the 120 s target never reached the admitted boundary (admitted max
  `119.82188367843628 s`, observed max `137.3014919757843 s`), and the 140 s
  record was not released before the common deadline. The terminal map was
  therefore never captured, even though the training state at the deadline is a
  well-defined diagnostic object.

The result is that a missing target barrier also destroys the terminal
observation. That coupling is the thing to remove.

## 2. Proposed terminal object

At the common deadline, independently of target barriers:

1. Freeze the map under the existing `map_lock` and capture one terminal state
   with the same `RenderSnapshotSlot` / lease semantics used by `checkpoint()`.
2. Emit one terminal watermark event, e.g. `terminal_watermark`, containing:
   - `common_deadline_monotonic_ns` (the frozen `139.869257 s` anchor),
   - actual `consumed_progress_max`, `observed_progress_max`,
     `bag_progress_sec`, `pending_topics`, and the ledger unknown/drop/pending
     counters,
   - `iteration`, `map_epoch`, `rgb_update_seq`, and the last admitted camera
     identities,
   - the GPU completion boundary (last `optimizer_completed` event id and
     `monotonic_ns`), with in-flight CUDA work marked explicitly.
3. Measure the terminal snapshot as a separate phase (e.g. `phase='final'` or
   `phase='terminal'`) over the supported frozen identities that actually
   arrived. Store it in its own directory; do not overwrite a 120/140
   checkpoint directory.
4. Keep 120 and 140 as independent target-attempt rows. If their dual-topic
   barriers were not reached, they remain `captured=false` with the existing
   missing reason. The terminal snapshot is not relabelled as 120 or 140.

This preserves the already-frozen optimization budget. It does not extend the
training window and does not turn a post-deadline evaluation into a target
checkpoint.

## 3. Explicit watermarks, unknown and GPU out-of-bounds

The terminal record must distinguish three clocks/boundaries instead of
collapsing them:

- **Input watermark**: the actual admitted/consumed progress at capture. The
  terminal target field is this value, not `140.0`. A missing 140 s input is
  recorded as missing, not back-filled.
- **Unknown/pending**: retain `rgb:unknown`, `cloud:unknown`, pending counts,
  and `provenance_scope='bag_record'`. Unknown inputs never become terminal
  evidence.
- **GPU boundary**: a completion with `monotonic_ns >= common_deadline_ns` is
  out-of-bounds and must be listed by event id/occurrence. In-flight CUDA work
  at capture is explicitly `in_flight` / `not_preemptible`; it is not treated as
  completed terminal evidence. The existing `optimizer_completed` receipt
  semantics stay unchanged.

The terminal snapshot may render a map that includes the last in-budget update
only. If a GPU operation completes after the deadline, the terminal record says
so and excludes it from the in-window receipt count.

## 4. Non-blocking rule for dual-topic targets

Terminal capture must not depend on `{'rgb','cloud'}` being simultaneously
pending. It should use the cameras already archived/admitted by the provider and
the map state under `map_lock`. Consequences:

- If both target barriers are missing, the package still has one legal terminal
  diagnostic per arm.
- Support-domain target measurements remain `null`; the terminal snapshot is a
  separate descriptive endpoint and must be labelled as such.
- No later map may be called "the 140 s snapshot". If 140 s input was never
  consumed before the deadline, the terminal record states the actual consumed
  watermark.

## 5. Frozen train40 candidate for a future run

M2 exposed 11 accepted train40 identities (8 train + 3 test) and 8 legal R3
train observations (7 left-window first/exit pairs plus one right-censored).
Those are two different populations; the 3 test/unknown frames must not be
counted as train observations.

A future train40 candidate should be frozen from bag identity and arrival only:

- Build the candidate pool from record-level bag identity plus the actual
  train/test split recorded by the frozen sidecar, before viewing any PSNR.
- Use a deterministic, pre-registered rule (for example, ordered distinct
  train-split MD5s in a declared arrival prefix, or a hash rule over a
  pre-committed identity list). Do not use quality, first/exit values, or
  model behaviour to choose identities.
- If the current bag cannot supply 40 distinct train identities, keep the
  smaller frozen set and report the shortfall. Do not back-fill from test,
  unknown, CAL21, or a later quality-screened pool.
- Freezing a larger train40 set changes the number of synchronous first/exit
  renders and therefore the probe load. That is a new probe configuration and
  requires a separate pre-registration; it must not be introduced silently in
  the current M2 package.

## 6. Minimal production touch points for a future authorised change

Only these interfaces need to change later:

- `utils/tmr_boundary.py::poll_checkpoint()` / `checkpoint()`: separate
  terminal capture from target advancement; write captured booleans from actual
  captures.
- `train_slam.py` shutdown: request one terminal capture even when target rows
  are missing; keep the existing final evaluation separate.
- `scene/__init__.py` provider close: stop ingestion once the shared deadline
  closes; do not replay a retained pending occurrence.
- `utils/tmr_flow.py`: expose the deadline, actual watermark and GPU
  out-of-bounds/in-flight facts used by the terminal record.

No sampling change and no GPU run is part of this design note.
