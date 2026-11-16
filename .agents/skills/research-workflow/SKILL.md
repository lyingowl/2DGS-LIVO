---
name: research-workflow
description: >-
  Operational runbook for the 2DGS–FAST-LIVO2 research project: handling user
  progress queries or new-direction requests via the goal tree, enforcing
  pre/post-round Architect code-health gates, and slimming or archiving
  plan/progress/review files with link verification. Use when starting or closing
  an experiment round, decomposing a new user direction, or rolling up workspace docs.
---

# Research Workflow Runbook

Authoritative specifications live in [research/protocol.md](../../../research/protocol.md),
[research/naming.md](../../../research/naming.md), [research/goal_tree.md](../../../research/goal_tree.md),
and [research/code_health.md](../../../research/code_health.md). Use this skill to execute
the multi-step procedures consistently without skipping gates.

## 1. User Request Intake (Progress Query vs. New Direction)

1. **Progress query**:
   - Read `research/goal_tree.md` and `research/current_state.md` (plus `progress.md` top).
   - Answer per goal node: current status, last verified evidence link, blockers, and next verifiable step. Do not launch runs.
2. **New direction / modification request**:
   - Check if it fits an existing node in `research/goal_tree.md`; if not, draft a **step card** (`Goal`, `Question`, `Arms`, `Metric+denominator`, `Pass criterion`, `Budget/stop`, `Artifacts`, `Reviewer`) per `research/protocol.md` §8.
   - Ensure the step is independently runnable and judgeable (split or state dependencies if blocked by unfinished steps; prefer CPU checks before GPU).
   - Get user approval on the card before registering `[ID]` in `plan.md`, `research/goal_tree.md`, and `research/experiments/INDEX.md` (`planned`).

## 2. Experiment Round Lifecycle & Architect Gate

1. **Pre-round (before coding or GPU)**:
   - Confirm prereg exists (`docs/<stage>/<id>_prereg.md`) and `research/experiments/active/<ID>/meta.md` is created from `research/experiments/TEMPLATE.md`.
   - If touching core files (`train_slam.py`, `scene/__init__.py`, `ros_bridge.py`, `replay_bridge.py`) or CLI flags, run `python research/tools/code_metrics.py` for baseline and require an Architect landing note (`docs/arch/<id>_landing.md`).
   - Tag any new CLI flag `help=` with `[ID, experimental|adopted|rejected]`. Never edit `output/stage_sota/gs_a6/source/repo`.
2. **Post-round (closure)**:
   - Record report (`docs/<stage>/<id>_report.md`) and independent review (`docs/<stage>/<id>_review.md`).
   - Run `python research/tools/code_metrics.py` and append the Architect checkpoint (`ok | waiver | refactor-needed`). Schedule a `G12` equivalence-verified refactor if `refactor-needed` occurs twice consecutively or `training()` grows.
   - Move dossier to `research/experiments/closed/<ID>/`, update `research/experiments/INDEX.md`, `research/goal_tree.md`, `research/current_state.md`, `research/timeline.md`, `research/decisions.md` (if applicable), and `research/handoff.md`.

## 3. Plan / Progress / Review Slimming & Archiving

1. Never delete historical text: copy superseded `plan.md` sections verbatim to `research/archive/plan_history/plan_history_<id>_<before|launch|close>_<YYYYMMDD>.md`, or roll older `progress.md`/`review.md` rounds verbatim to `research/archive/legacy/`.
2. Leave only the live contract / latest round + concise index links in the root files; record any file moves in `research/archive/MOVES_<YYYYMMDD>.md`.
3. Update relative markdown links pointing to moved sections, then verify:
   ```bash
   python research/tools/check_links.py
   ```
   Confirm `new_broken=0` (exit code 0) before committing.
