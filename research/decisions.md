# Research decisions ledger

Use one entry per material decision. A later entry may supersede an earlier one,
but must not erase it.

## DEC-000: Preserve existing repository paths

- Status: accepted
- Date: 2026-11-14
- Decision: Add the OpenCode research-memory layer without moving or deleting existing
  code, reports, plans, logs, or output directories.
- Reason: Codex, Claude Code, and existing scripts already refer to the current paths.
- Consequence: New durable state goes under `research/`; old files remain compatible
  source material until a separately reviewed migration is approved.

## DEC-001: Use native compaction for the OpenAI main session

- Status: configured, pending runtime verification
- Date: 2026-11-14
- Decision: Configure OpenAI provider-native compaction for the ChatGPT-connected
  main session, with a 30k recent-token tail and 20% buffer.
- Limitation: Native checkpoints are provider/model-specific. Subagents using other
  providers must exchange durable state through files, not the main checkpoint.
- Verification: Connect OpenAI with `/connect`, choose a supported model in `/models`,
  then verify the session's compaction events before relying on it.

## DEC-002: Reorganize documentation layout (supersedes the path-freeze part of DEC-000)

- Status: accepted (user request, 2026-11-14)
- Decision: Move *documentation-only* root clutter into `research/archive/` and `docs/`; add
  `research/protocol.md`, `experiments/INDEX.md`, `timeline.md`, `docs/README.md`; add link check tool.
  Code, configs, `output/`, `docs/stage*`, `docs/arch`, `docs/graduation`, and the entry files
  (`plan.md`, `progress.md`, `review.md`, `AGENTS.md`, `CLAUDE.md`) keep their paths.
- Moves: see `research/archive/MOVES_20261114.md`. Links rewritten; link check shows no new breaks
  (23 pre-existing legacy breaks listed in `research/tools/known_broken_links.txt`).
- Not done (needs user decision): trimming `plan.md`/`progress.md`/`review.md` content, deleting stale
  `.claude/worktrees/` (registered git worktrees), committing the large untracked doc set.
- Consequence: `plan.md` may keep its scientific content untouched; future plan changes follow protocol §6.

## DEC-003: Slim review/progress, adopt naming convention, remove stale worktrees

- Status: accepted (user, 2026-11-14)
- Decision: (a) `review.md` and `progress.md` reduced to latest-round + index; full previous text archived verbatim in `research/archive/legacy/*_before_slim_20261114.md`. (b) Adopt `research/naming.md` (IDs, plan-section format, audit format, legacy §→ID map derived from `plan_audit.md`). (c) Removed six stale `.claude/worktrees/agent-*` worktrees, their registrations and branches (all at upstream `main` 335ad61, only file-mode diffs; the `/media/...` copy was not touched). (d) Work paused for model-quota exhaustion.
- Not changed: `plan.md` contract text and headings (heading migration to `[ID]` format happens at the next Planner revision).

## DEC-004: Goal tree, Architect checkpoint, change-request intake

- Status: proposed by assistant, **awaiting Planner/user confirmation of `goal_tree.md` pass criteria**
- Date: 2026-11-14
- Decision: add `research/goal_tree.md` (G1–G12), `research/code_health.md` (metric budgets, flag lifecycle, mandatory Architect triggers), `.opencode/agents/architect.md`, protocol §7a/§8.
- Reason: Architect was only used for per-experiment interface notes; `train_slam.py` = 7,339 lines / `training()` = 3,109 lines / 241 flags with no owner for removal; requests had no node to attach to.
- Not done: no code refactor; criteria marked TBD stay TBD until the Planner defines them.

## DEC-005: G4 and G9 criteria accepted; G10 quality target stated

- Status: G4/G9 accepted by user; G10 scope pending
- Date: 2026-11-14
- Decision: G4 and G9 pass criteria in `research/goal_tree.md` accepted as written (rows updated). User states G10 quality target ≈ 22 dB; dataset, metric (full image / outside-box), and frame set still to be fixed by the Planner before any run may claim it. Current TB-1 reference: 17.862 dB full / 19.068 dB outside-box (D01); Oxford not measured.
- Open: how G10 FPS and ATE rows are reworded (render-only vs input-service FPS; ATE wording depends on whether any feedback into FAST-LIVO2 exists).

## DEC-006: G9 comparison basis, G10 dataset scope, localization-claim rule

- Status: accepted by user (2026-11-15); localization item = rule pending evidence
- G9: main comparison is online-vs-online under equal causal protocol/budget (quality–time or quality–budget curves); offline results are a labelled upper reference, never the sole comparison. Baseline that cannot run → only measured resource/feasibility statements, no effectiveness claim.
- G10/G13: quality target ≈22 dB to be held across ~5 datasets. Currently 2 independent sources registered (M3DGR Dynamic01/02 same set; Oxford-Spires). Dataset list, per-dataset metric/tolerance remain TBD.
- Localization: a FAST-LIVO2 feedback patch exists (SVC-A1, `dyn_cleanup.cpp`; 30 s run passed engineering checks) but SVC-B1-R OFF→ON was never completed (OFF failed frozen gate; ON not started) and the 0.066 m trajectory metric was retracted. Localization effect = `not_measured`; SVC line is closed in plan §4–5. `plan.md` states no expected localization effect; prereg only says "not verified, no ATE fabricated". Thesis wording must follow this until a paired measurement exists.
