# Current research state

> This is a compact recovery document. Update it after a material experiment or
> a decision; do not append a full session transcript here.

## In flight

- **PAUSED (2026-11-14): main-model quota exhausted.** The OXF-ENTRY CPU READY/R3 repair + scientific-eval preparation (plan §10) is not running. Resume when quota returns: re-read `progress.md` top, check whether the Coder session left partial outputs under `output/cross_dataset/oxford_spires/`, then continue; no GPU stage has been started.

## Last verified

- Date: 2026-11-14
- Source of truth for detailed status: `progress.md` and `plan.md`

## Current objective

Continue the approved 2DGS–FAST-LIVO2 research path without upgrading CPU
preparation, replay, or historical evidence into a completed scientific result.

## Current stage

- Oxford user-entry adaptation has a normal derived source run recorded.
- Training/GPU scientific evaluation is not yet reported as completed in the current
  progress record.
- Historical stage-6 backend work is archived in `docs/stage6/` and `output/s6/`;
  do not infer a new baseline from the existence of files alone.

## Active blockers

- Confirm the actual next approved experiment in `plan.md` before running GPU work.
- Keep source timestamps, identities, held-out frames, and replay causality explicit.
- Do not claim FPS, ATE, NVS, TLS, or causal attribution without the corresponding
  measurement and contract.

## Next action

0. Read `research/protocol.md` once; look up the experiment in `research/experiments/INDEX.md`.
1. Read `plan.md` current section and the top of `progress.md`.
2. Read the relevant report and review under `docs/` before touching code or output.
3. If an experiment is approved, create a directory under
   `research/experiments/active/<EXPERIMENT-ID>/` and record its protocol first.

## Files to read first

1. `AGENTS.md`
2. `plan.md`
3. `progress.md`
4. `review.md`
5. `research/handoff.md`
