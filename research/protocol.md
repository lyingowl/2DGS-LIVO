# Research workflow protocol (v1, 2026-11-14)

Normative description of how work is planned, executed, reviewed and recorded.
It is **tool- and model-independent**: roles are abstract; which model/CLI plays
a role is recorded per experiment; the current user-approved workflow overlay below specifies the active review steward.
Scientific contracts (parameters, gates, budgets) live in `plan.md` and the
experiment's own prereg — this file only governs *process and file layout*.

## 1. Information layers (single source of truth per question)

| Question | Authoritative file | Rule |
|---|---|---|
| What is the goal / claim boundary? | `research/objective.md` | rarely changes |
| What is true *now* and what is the next action? | `research/current_state.md` | ≤ 1 screen; overwrite, don't append |
| What is the approved experiment contract? | `plan.md` (live contract only) | superseded text → `research/archive/plan_history/` |
| What happened, in order? | `research/timeline.md` | append-only, one line per event |
| Why did we choose/reject X? | `research/decisions.md` | append-only, supersede never erase |
| Which experiments exist and where is their evidence? | `research/experiments/INDEX.md` | one row per experiment ID |
| Detailed run narrative / latest-round state | `progress.md` | top = latest; roll old rounds into archive |
| Latest review verdicts | `review.md` | per-round; old rounds → `research/archive/legacy/review_history.md` |
| Reports, reviews, protocols, interfaces | `docs/` (see `docs/README.md`) | never overwritten after review close |
| Raw outputs, checkpoints, logs | `output/` (gitignored) | referenced, never copied into docs |
| Session handoff card | `research/handoff.md` | rewritten at end of every session |

If two files disagree, precedence is: user-approved boundary in `plan.md` >
`research/decisions.md` > `research/current_state.md` > `progress.md` > anything in `archive/`.
`current_state.md` and the `progress.md` header must never contradict `plan.md`;
if they do, fix them in the same session (state drift is a defect).

## 2. Roles (abstract)

| Role | Does | Must not |
|---|---|---|
| Planner | decides, dispatches, accepts; owns `plan.md`, `decisions.md` | write production code |
| Architect | owns `docs/arch/` interfaces **and the code-health checkpoint** (`code_health.md`): pre-round landing note, round-close metrics/flag review | change scientific parameters or frozen implementation |
| Coder | implements, runs CPU/GPU, writes the report | review own work |
| Reviewer | independent audit of *one* round | edit artifacts, gates or next round |
| Hypothesis agents | propose next-step ideas (≥2 independent, no cross-reading) | edit plan |
| Doc Editor | mechanical transcription/archiving | alter parameters or verdicts |

Concrete tool/model assignment is written in the experiment's `meta.md` (§4) and
`plan.md` §0 (current roster). Substitutions/absences are recorded truthfully.

## 2a. Current approved workflow overlay — Neon stewardship

2026-11-22用户批准，立即生效：Antigravity Neon（实际模型`gemini-4-neon-high`）独立托管intake、审核与轮次放行；仅在已授权范围内自动推进低风险步骤。Neon标记关键节点并提交用户检查，至少包括首次宿主GPU、科学合同/指标/对照变化、预算变化及重大架构变化；用户检查放行前不得触GPU或执行相应关键动作。角色分离继续：Coder不得自审，科学Reviewer须独立于实现；Architect landing/code-health门、预注册、独审原稿和失败账本/历史留档全部保留。工具故障修复不能代替科学签收，实际模型/会话/缺席如实记录。

Neon独立审核角色不写实现或替Coder完成自审；其轮次放行是现有授权和已完成门禁内的流程决定，不能增加用户权限。前文抽象角色与责任仍适用；具体会话在dossier中登记。授权范围内低风险步骤不需逐步重复确认，未授权新方向仍按step-card intake登记并由用户批准。

只读`.agents/skills/research-workflow/SKILL.md`本次未修改；其固定旧调度描述与本节冲突时，以本节和用户已批准边界为准。可写执行说明见[workflow.md](workflow.md)，不新增另一份科学合同。

## 3. Round lifecycle (closed loop)

每轮先向用户说明要解决的项目问题、准备改什么、怎样用对照实验判断成效，以及预算和停机条件，一并申请批准。用户批准后，执行者在授权范围内主动完成修改、测试、实验、结果审查和 Git 提交。若需要改变科学问题、对照、预算或停机条件，再提交变更。

结案先回答本轮目标有没有改善，并给出支持判断的对照结果。与项目目标无关的指标留在日志中；只有它们严重影响系统运行时才单独处理。已经批准的硬性资源和数据隔离条件继续执行。结果审核通过后，根据证据提出下一轮计划，由用户批准后执行。

```
PREREG → IMPLEMENT → (CPU check) → RUN → REPORT → REVIEW → REPAIR/close → HYPOTHESES → DECISION → ARCHIVE+NEXT PREREG
```

Status vocabulary (use exactly these in INDEX/timeline):
`planned` · `running` · `reported` · `reviewed` · `closed` · `closed_limited` ·
`failed` · `withdrawn` · `paused` · `superseded`. Result qualifiers (`passed`,
`NA`, `unknown`, `not_measured`) go in the result column, never in status.

Gates:
1. **Before run**: prereg exists (hypothesis, arms, metric, budget, stop rule, artifact paths). No prereg → no GPU.
2. **After run**: report exists with commands, source revision, input manifest, timing basis, failures (including launch failures; missing log = `unknown`).
3. **Before the next round starts**: reviewer verdict recorded; Architect checkpoint appended (`code_health.md`); goal-tree row updated; plan snapshot archived; `current_state.md`, `timeline.md`, `INDEX.md` updated.
4. An agent still running must be mentioned in `current_state.md` ("In flight"); never end a session with an unrecorded running job.

## 4. Experiment records

Identifier grammar, plan-section format, audit-round format and the legacy `§N`→ID map are in [`naming.md`](naming.md).
Every experiment/round has one **ID** (`UPPER-KEBAB`, e.g. `CROSS-D1-R`, `GS-B6`,
`E-S6-R3-Q1`). Legacy lowercase/snake aliases (e.g. `gs_budget_b6`) are listed in INDEX.
Location of the pieces (existing convention, kept for script compatibility):

| Piece | Path pattern |
|---|---|
| Prereg / protocol | `docs/<stage>/<id>_prereg.md` (or `*_protocol.md`) |
| Report | `docs/<stage>/<id>_report.md` |
| Independent review (+evidence) | `docs/<stage>/<id>_review.md`, `<id>_review_evidence/` |
| Hypotheses | `docs/<stage>/<id>_hypotheses_<author>.md`, `<id>_planner_synthesis.md` |
| Architect interface | `docs/arch/<topic>.md` |
| Plan snapshot at close | `research/archive/plan_history/plan_history_<id>_<before\|launch\|close>_<YYYYMMDD>.md` |
| Raw artifacts | `output/<family>/<id>/…` |
| Small machine-readable manifests/ledgers | `artifacts/{manifests,ledgers,checksums}/<id>.*` |
| Optional per-experiment dossier (new work) | `research/experiments/<active\|closed>/<ID>/meta.md` |

New work: create `research/experiments/active/<ID>/meta.md` from
`research/experiments/TEMPLATE.md` (owner roles, tool/model per role, links to all
pieces above). On closure move the folder to `closed/` and set status in INDEX.
Do not retro-create dossiers for historical experiments — INDEX rows are enough.

## 5. Naming and dating

- Dates in file names: `YYYYMMDD` (UTC). Inside text, state timezone.
- Snapshot suffix: `before_<event>` (taken before a revision), `launch`, `close`.
- Never rename or delete a file that other documents link to without running the link check (§7).
- No new files in the repo root. Allowed root entries: entry points (`train*.py`, `render.py`, …),
  `README.md`, `AGENTS.md`, `CLAUDE.md`, `plan.md`, `progress.md`, `review.md`, `environment.yml`, configs dirs.
  Logs/scratch → `output/`; ad-hoc analysis → `docs/<stage>/…_evidence/`.

## 6. Plan hygiene (rules for `plan.md`)

1. `plan.md` = live contract only: header status (≤5 lines) · goal & numeric-target ledger · discipline · active experiment sections · pointers to archive.
2. When a section is closed/withdrawn/superseded: snapshot full text to `research/archive/plan_history/`, leave a ≤3-line summary + link in `plan.md`.
3. Status text appears in one place first (`current_state.md`), then is mirrored into the `plan.md`/`progress.md` headers.
4. Every contract item carries ID, status vocabulary from §3 and an artifact link; unmeasured targets are written `not_measured`, not omitted.
5. Do not edit contract numbers during cleanup; only Planner changes them, with a `decisions.md` entry.

## 7a. Goals before experiments

Every round belongs to a node of [`goal_tree.md`](goal_tree.md) (goal → step). A round without a goal row,
question and pass criterion is not approved. The Planner keeps the tree current; the user may point at any row
("check G6", "add a branch under G3").

## 8. Change-request intake (user proposes a new direction or asks for progress)

1. **Progress query** → Planner answers from `goal_tree.md` + `current_state.md`: node, status, last evidence link, next verifiable step. No new run needed.
2. **New direction** → Planner writes a *step card* (fields in `goal_tree.md` Level 2) within the session and answers: which goal does it serve, what independent experiment tests it, pass criterion and baseline, budget/stop, which flags/modules it touches (Architect landing note if code), what it displaces.
3. New scope or a Neon-marked critical node requires user approval/check; already-authorized low-risk continuation is released by the independent Neon steward after applicable gates. The accepted card goes into `plan.md` as `[ID]` section + `goal_tree.md` row + INDEX row (`planned`). Only then Coder is dispatched.
4. Decomposition rule: a step must be runnable and judgeable alone (own arms, own metric, own stop rule); if it needs another unfinished step's output, split or declare the dependency. Prefer CPU-checkable steps before GPU steps.

## 7. Maintenance checks

- Link check (markdown relative links, excludes `output/`): `python research/tools/check_links.py` (non-zero exit on new broken links; known legacy breaks are listed in `research/tools/known_broken_links.txt`).
- Code health: `python research/tools/code_metrics.py` at each round close (Architect).
- Session end checklist: update `current_state.md` → append `timeline.md` → (if decision) `decisions.md` → (if experiment state changed) `INDEX.md` → rewrite `handoff.md`.
- Periodic roll-up (when `progress.md` or `review.md` > ~60 KB): move older rounds verbatim to `research/archive/legacy/` and leave a summary + link.

<a id="storage-policy"></a>

## Storage policy — latest round local, historical bulk external

Accepted user direction, 2026-11-17 UTC. This section is the single detailed source for storage discipline; plan/state/decisions link here rather than maintaining parallel rules.

The local machine retains only the **latest experiment round's complete working set**. A round includes all its arms/seeds and the necessary logs, checkpoints and recovery material, not merely the newest attempt or model. Reports, configuration, small manifests/indexes and maintained source code remain in the repository. Historical bulky output, renders, replay records, checkpoints and frozen experiment-source snapshots belong on the external disk; their frozen contents must not change.

Keep existing `output/...` entry points and references usable. Prefer per-directory symlinks to the external archived directory, and record the actual archive target in the corresponding experiment metadata. Establish the real mounted disk and archive path first; a similarly named old project or backup is not evidence that it is the current archive root.

Remove a local historical copy **only after the corresponding originals have been fully transferred**, critical assets are readable, and the retained entry points/relative references work. Use direct inventory/readability checks, not hashes, for this storage workflow. Never remove the sole copy or alter frozen content. These conditions protect the whole round's recovery material, not only its final checkpoint.

If the external disk is unmounted or the archive directory is unknown, report the specific affected assets and the condition for reconnecting them. Do not automatically re-download or copy historical bulk back to local storage, create substitute artifacts, or infer loss from unresolved references. Restore access through the authentic archive/mapping once confirmed. A storage-location blocker applies to the affected transfer/reference operation, not to unrelated ready scientific or documentation work.

Policy registration does not itself perform transfers/deletions or claim a completed migration. Current verified location and entry mapping are maintained in [handoff: confirmed archive](handoff.md#archive-map), with current operational state in `current_state.md`; this does not change the storage, scientific or permission boundaries above.
