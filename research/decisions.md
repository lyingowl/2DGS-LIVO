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

## DEC-007: OXF-ENTRY延续与预算操作口径

- Status: accepted (user-approved continuation, 2026-11-16 UTC), not a new direction or fresh experiment arm.
- Canonical ID `OXF-ENTRY` retains `OXFORD-ENTRY/global8/O-0/O-1/O-2` aliases; the active plan heading becomes [OXF-ENTRY](../plan.md#oxf-entry). [Prereg](../docs/graduation/oxf_entry_prereg.md) and [dossier](experiments/closed/OXF-ENTRY/meta.md) are registered before unconsumed O-2, not retrospectively before global8.
- Confirm only the corresponding original approved G6 input and G7 NVS/FPS contract, with G5 TLS depth-surface measurement preserved. Global8 final inventory2582KF+1461cloud=4043; status2581KF was pre-end snapshot. No frontend rerun/global9; original records unchanged. Approved recorded processing-wall releases do not establish strict cloud entrance monotonic order or concurrent frontend/backend speed.
- Budget operational meaning: train subprocess launch→group exit≤170s includes initialization, READY wait and cleanup/grace; work cutoff=min(READY+160s, launch+170s). Eval launch→exit≤180s, at most2 CUDA stages/350s. Source140 is a target; insufficient source remains truthful partial, not compressed, extended or rerun; touched-CUDA failure no automatic rerun.
- Five Architect defects (guard, CHW RGB, Sim3 rotation scale, eval virtual320, log directory) require CPU repair; no new scientific criterion or passing measurement is created. FreeDS job requested CPU-only, actual result pending. G4/G9 prior accepted rules and G10/G13 ≈22dB/≈5 datasets with exact metric/TBD remain unchanged; no blanket adoption of other proposed criteria.

## DEC-008: OXF-ENTRY主Planner误中断与一次补偿例外

- Status: user explicitly approved, registered 2026-11-17 UTC before any compensation GPU. User wording: **“允许一次补偿训练，累计上限430秒”**。
- Intervention: main Planner cancelled scientific Coder job `job_1794899616695_4sq61p` (cancelled/exit143) based on stale launch errors and inadvertently interrupted the already-running unique training. Responsibility is Planner intervention, not algorithm/guard failure or a safe CPU boundary. The original two pre-CUDA shell source failures (ROS_DISTRO, ROS_MASTER_URI) remain in the ledger; actual CUDA consumption is now1 interrupted train, eval0, compensation0.
- Evidence supplied at registration: guard started_wall1794900480.480843, READY1794900486.9862566; train_console last normal log1794900556.33, about2145 raw iter/40 train cameras. True optimizer_completed requires Coder recount. About75.85s activity is not a proven exact whole-process-group exit duration. MCP finished_at2026-11-17T07:29:15.727Z precedes the model’s last log by about.6s; guard remained ready without final exit fields. No evaluable checkpoint has yet been found, absence not yet confirmed. Original model/log/guard/phase ledgers remain untouched; see [pre-exception plan](archive/plan_history/plan_history_oxf_entry_before_compensation_20261117.md).
- Sole exception to original2CUDA/350s/no-post-CUDA-rerun: **only if CPU inspection confirms no evaluable checkpoint**, add exactly one compensation train≤170s, then original unused unique eval≤180s. Total≤3 touched-CUDA phases (old partial + compensation train + eval), cumulative≤430s including old partial; eval also bounded by actual remaining cumulative allowance. If original checkpoint is usable, do not add compensation train; use the original conditional evaluation path. No automatic further retry, no frontend/global9.
- Original seed1, source140 target, READY+160 optimization cutoff/natural finalization, launch absolute170 and all data/algorithm/eval parameters stay unchanged. Use a separate compensation child-attempt/output directory; never cover interrupted artifacts. Old exit-time precision remains unknown until supported; disclose uncertainty and settle real phase times, never fabricate a duration to meet430. Old350/2-phase contract is historical, not retrospectively declared satisfied; [prereg dated addendum](../docs/graduation/oxf_entry_prereg.md#2026-11-17-utc补充主planner误中断后唯一补偿) makes this explicit.
- Current state: no training running, old Coder stopped. Its private ROS masters33516/33547/33557 may remain; only original owner may inspect/clean its own RUN processes, check checkpoint/residuals, and fix set-u/real Noetic environment before any conditional compensation. G7 quality/FPS and G5 TLS remain not_measured. This decision does not accept other unresolved goal criteria.

## DEC-009: OXF-ENTRY受限结案与下一CPU卡待审

- Status: current closure accepted by Planner, 2026-11-17 UTC; proposed future cards **not approved for execution**.
- Final [Codex point closure](../docs/graduation/oxf_entry_review_codex_close.md) accepts corrected [Gemini initial audit](../docs/graduation/oxf_entry_review_gemini.md) as accept_with_limits; status closed_limited, not normal training/full-goal PASS. Roles actual Gemini initial + independent Codex substitute close; hypotheses main+Sonnet+isolated Codex, Gemini hypothesis absent; Doc Codex fallback, Architect Terra final waiver consumed.
- Preserve frozen128/TLS/checkpoint and original failures: completed4435/old2139, historical attribution unknown, checkpoint then TypeError/124, Planner interruption responsibility and DEC-008 sole compensation. Exact old exit unknown, cumulative conservative353.170320234<430 vs observed activity259.019525; no retrospective fulfillment of original350/2phase/no-rerun contract.
- G5/G7 are limited measurements, G6 input usable with known unmodified pose-reference risk, G8 Oxford seeds unmeasured/G13 only2 sources. ≈22dB across≈5 datasets exact metric/TBDs do not pass by closure or a new mask. Native-gauge bbox is not metres; temporal lateness does not establish spatial non-coverage; quality root cause unproven.
- Scientific next choice is prioritize identified source/training-reference coupling, then fixed-prediction raw/processed-domain and view-support CPU evidence. [Two independent pending cards](../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package) share one eventual approval/report/review, no mutual prerequisite; no GPU. They are not active/INDEX planned and cannot execute before user approval/new Architect landing. No oracle gain/paintwhite or SH/reset/exposure/normal sweep adopted.
- Architect waiver scope: root training3109→3109, experimental A6 training3951→3952 only existing flow injection, root flags241→241; helper guard flags stay experimental. Frozen A6 remains read-only. All jobs completed; no new AGY attempts, agents or experiments dispatched by this closure.
- Five missing historical assets remain a genuine documentation traceability gap, owner Planner/backup recovery, non-blocking to limited scientific acceptance; require authentic originals/authoritative mapping, not placeholders/knownbroken/old-text edits or unrelated B6 evidence.

## DEC-010: 最新完整一轮本机保留、历史大产物外接归档

- Status: accepted user long-term policy, 2026-11-17 UTC; not an experiment or approval of the pending CPU cards.
- User direction: “output现在在外接硬盘上，为了节约硬盘空间，以后除了最新的实验内容，不放在本机上。” Detailed rule has a single source: [protocol storage policy](protocol.md#storage-policy). Local-round scope includes every arm/seed and recovery material; historical bulk stays external while stable output entry points/metadata retain access. Repository reports/config/small indexes/maintained source remain.
- This update records policy only, not migration/deletion. Planner found current output/global8 still local ext4/no depth2 symlink; USB mounted at `/media/zcyf/新加卷`. The discovered old project/backup outputs are not confirmed as this migration’s root; the old project lacks A6/global8/the5 unresolved assets. User’s absolute target path is pending; it blocks actual transfer/reference repair, not this policy or unrelated work.
- Five current unresolved references may be unconnected migrated assets, not proven loss. No historic/knownbroken rewrite, placeholder, unique-copy cleanup, hash calculation or automatic historical re-download/local copy. Future connection relies on corresponding originals/authoritative target mapping and the protocol checks. Actual Doc Editor Codex fallback; scientific parameters/results unchanged, no new active/INDEX entry.

## DEC-011: 先恢复外接归档引用再提交Git

- Status: user explicitly chose “先恢复外接盘引用，再提交”, 2026-11-17 UTC; the5-link waiver was rejected. No scientific/new CPU-card approval.
- Confirmed archive root: `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`, with `MOVE_MANIFEST_2026-11-17.txt` recording “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries. This supersedes DEC-010’s then-unknown target; old project/backup candidates were not adopted.
- Planner restored38 local top-level output symlinks, all entries previously absent, including s6≈24G external. No overwrite of local entries, no copying/moving/deleting bulk or writing external data. All5 original references directly readable; B3/B4 schemas match gs-b3-review-evidence-v1/gs-b4-haiku-review-evidence-v1, PNG/Q4diff/Q5note originals readable. [Current mapping](handoff.md#archive-map). No hashes, placeholders, unrelated B6 replacements or checker/knownbroken/historical-body edits.
- Planner check: links1023/broken23/new_broken0, exit0; original known23 remain. Historical review5-gap wording remains as its original-time observation; current dates/prefaces distinguish recovery. Actual final Doc link check recorded at delivery.
- Portable permanent CPU regression already accepted: scripts/oxf_entry/test_oxf_entry_cpu_regressions.py,220lines,9tests/.891s/OK, CUDA uninitialized, no output/external disk/HEAD/ROS dependence; no rerun. User-authorized Git review snapshot36staged files (6code+docs), cached --check0; exclude pre-existing external_baselines, third_party/LRRU, dirty submodules and bulk output. Two retained-snapshot end markers preserve full originals.
- Git review, portable regression and original-asset reconnection completed. Actual submission scope/record is authoritative in `git log`; no self-referential commit ID or unobserved submission success is written here. Prior path/waiver wait resolved; scientific runs/pending OXF-GATE/OXF-DOMAIN still unapproved. All external tasks delivered; Doc actual Codex fallback, no Git/data operation by Doc.
