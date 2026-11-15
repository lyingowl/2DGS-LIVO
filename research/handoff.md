# Session handoff

## Mission

Advance the approved 2DGS–FAST-LIVO2 research plan with auditable evidence. Do not
run a new GPU experiment merely because an old result or script exists.

## Before acting

- Locate the request in `research/goal_tree.md`; code-touching work needs the Architect landing note (`research/code_health.md`).

- Layout/process: `research/README.md`, `research/protocol.md`; history lookup: `research/experiments/INDEX.md`, `research/timeline.md`.

- Read `AGENTS.md`, `plan.md`, `progress.md`, and `review.md`.
- Identify the exact approved experiment ID and its input/output boundary.
- Check whether the task is code, CPU validation, GPU execution, analysis, review,
  or writing. Do not mix these roles silently.

## During acting

- Preserve existing paths and historical artifacts.
- Record commands, source revision, input manifest, timing basis, and failures.
- Keep online, replay, and offline/post-processing evidence separate.
- If a prerequisite is missing, report the blocker instead of inventing a result.

## After acting

- Update the relevant experiment record: INDEX row (and `research/experiments/active/<ID>/meta.md` for new work) and append `research/timeline.md`.
- Update `research/current_state.md` only with the new verified state.
- Add material decisions to `research/decisions.md`.
- Put detailed evidence in the existing report/output location and link it here.

## Current pointer

See the top section of `progress.md` for the latest execution state. The current
project-level OpenCode configuration is `opencode.jsonc`.
