# Code health and Architect checkpoint

## Why

Evidence (2026-11-14, `python research/tools/code_metrics.py`): `train_slam.py` is **7,339 lines** with a
single `training()` function of **3,109 lines** and **241 CLI flags**; `scene/__init__.py` 2,201 lines
(its `_ingest_loop_impl` 404 lines); `scripts/` has 378 entries (92 tests, 19 runners); `utils/` 40 modules.
Experimental branches (TM-R, dynamic voxel, Oxford replay, MaskedAdam, closed CROSS-C2 …) are gated by flags that
nobody is responsible for removing. The 16 documents in `docs/arch/` were all produced as *per-experiment
interface notes* (2026-11-09…13); the Architect was never asked a code-health question and had no agent file
in `.opencode/agents/`. This is a process gap, not an Architect gap: nothing in the loop *required* the role.

## Metric budgets (baseline = 2026-11-14; changes need an Architect note)

| Metric | Baseline | Budget rule |
|---|---|---|
| `train_slam.py` lines | 7,339 | must not grow net across a round without a justified waiver; target direction ↓ |
| longest function (`training`) | 3,109 | new logic goes in modules/functions ≤ 150 lines; never into `training()` unless unavoidable (then waiver) |
| `train_slam.py` flags | 241 | each new flag declares lifecycle (below); flags of closed/rejected experiments are removal candidates |
| `scripts/` entries | 378 | new script must be named `<id>_*` and referenced from an experiment record; one-off scripts live under `scripts/<id>/` |
| frozen reference | `output/stage_sota/gs_a6/source/repo` | never edited (TB-1); behaviour changes happen in a copy |

## Flag lifecycle

`experimental` (default off, named in one experiment ID) → `adopted` (default on, documented in `docs/system_contract.md`)
or `rejected` (scheduled for removal at next refactor window). Record in the flag's `help=` text:
`[ID, status]`. A round that closes a negative result must list its flags in the Architect checkpoint as `rejected`.

## Architect triggers (mandatory)

1. **Pre-round** — any round that edits `train_slam.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `ros_bridge.py`, `replay_bridge.py` or adds a data path:
   Architect states the *landing place* (module/function), the tests that pin existing behaviour, and the flag lifecycle. Output: ≤1 page in `docs/arch/<id>_landing.md`.
2. **Round close** — Architect checkpoint appended to the report: metrics diff vs. table above, new flags and their status, dead code found, verdict `ok / waiver / refactor-needed`.
3. **Refactor window** — when verdict is `refactor-needed` twice in a row, or `training()` grows, the Planner schedules a G12 round.
4. **Interface change** — as before (dataset, time-base, baseline interfaces).

## Refactor rules (behaviour-preserving rounds, goal G12)

- Verify by *equivalence*, not by new science: a pinned CPU test or a short fixed-seed run whose outputs must match the pre-refactor commit within the stated tolerance (state it in the prereg). No metric improvement may be claimed from a refactor round.
- One extraction per round (e.g. split `training()` into setup / admission / step / logging; move Oxford/TM-R/dynamic code behind modules); frozen TB-1 copy untouched.
- Dead-flag removal only after the owning experiment is `closed*` and the Planner confirms it is not needed by any open goal (`goal_tree.md`).
- Do not delete historical scripts; move closed-experiment scripts into `scripts/<id>/` only together with a link-check and a note in `archive/MOVES_*.md`.

## Checkpoint template

```
Architect checkpoint — <ID> — <date>
metrics: train_slam lines A→B, longest fn C→D, flags E→F, scripts G→H
new flags: name [ID, experimental|adopted|rejected]
dead/duplicated code found:
verdict: ok | waiver(reason) | refactor-needed
```
