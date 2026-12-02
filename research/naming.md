# Naming and section conventions (v1, 2026-11-14)

Derived from the structure of the legacy audit log
[`archive/legacy/plan_audit.md`](archive/legacy/plan_audit.md): one **audit round per plan
revision** (`AUDIT-NN`, newest first), each pinned to a plan hash and addressing plan
**sections** by number (`§19 GS-A7`, `§25 EXT-G1`, `§28 DYN-V1`, later `§8`, `§9`, `§10`).
Problems that audit itself recorded (AUDIT-16 finding 5: plan section numbers have the same
shape as thesis chapter numbers; Coder opens the wrong one) and problems seen in the cleanup
(numbers reset after the plan was slimmed, so `§8` means different things in different
snapshots) motivate the rules below. Process rules stay in [`protocol.md`](protocol.md).

## 1. Identifiers (never reused, never renumbered)

| Kind | Grammar | Examples |
|---|---|---|
| Plan section / experiment | `FAMILY-TOPIC[-Rn]` upper-kebab; `Rn` = repair/rerun of the same contract | `TB-N1`, `OFF-Q2`, `EXT-G1`, `CROSS-D1-R`, `OXF-ENTRY` |
| Task inside an experiment | `<ID>/<TASK>` | `E-S6-R3/T-M4`, `OXF-ENTRY/O-2` |
| Audit round | `AUDIT-NN` (two digits, global counter, current last = 20) | `AUDIT-20` |
| Review round | `REV-<ID>[-n]` for an independent review of `<ID>`; file `docs/**/<id>_review.md` | `REV-CROSS-D1-R` |
| Decision | `DEC-NNN` (`research/decisions.md`) | `DEC-002` |
| Run / attempt | `<UTC-compact>_<ID-lower>_<tag>` under `output/…/attempts/` | `20261113T_oxford_user_entry_global8` |
| Thesis chapter | always written `Ch.N`, never `§N` | `Ch.4` |

Families in use: `GS` (stage-6/A line code & backend work: `GS-A1…A8`, `GS-B1…B11`, `GS-Q*`, `GS-S*`, `GS-P1`, `GS-HOST-B*`),
`E-S6` (stage-6 research rounds R2/R3, TM tasks), `TB` (TB-1 baseline, TB-N normals), `OFF` (offline quality),
`EXT` (external baselines), `CROSS` (cross-sequence/dataset), `DYN` (dynamic inputs), `GRAD` (graduation work packages),
`OXF` (Oxford entry/scientific eval), `CLK` (clock diagnostics),
`DIAG` (Phase 1 low-intrusion diagnostics: `DIAG-B`, `DIAG-D`, `DIAG-G`),
`CRED` (Innovation I / Module D: class-agnostic spatiotemporal dynamic credibility, or `DYN-CRED`),
`SCHED` (Innovation II / Module B: credibility- & forgetting-aware fixed-budget keyframe scheduling),
`DENS` (Innovation III / Module G: static-credibility-constrained adaptive 2DGS densification),
`ABL` (2³ factorial and module-internal ablations, e.g. `ABL-DBG`),
`SEED` (multi-seed reproducibility & paired baseline-vs-BDG verification, e.g. `SEED-D02-R1`),
`BENCH` (Phase 3 frozen Resource-Constrained Dynamic LIVO-GS Online Mapping Benchmark). New families need one line in this file.
Lower-case/snake aliases (`gs_budget_b6`) remain valid *file/dir names* and are mapped in
[`experiments/INDEX.md`](experiments/INDEX.md).

## 2. Plan sections

1. A `plan.md` heading is `## [ID] Title — status` (status from `protocol.md` §3). **No bare numeric `§N`
   for new sections.** Legacy numeric labels stay only inside archived text.
2. Fixed sub-structure (the pattern already used in plan §10 O-0…O-2), as bold run-in labels or `###`:
   **目标/输入 → 方法/唯一改动 → 预期/验证 → 预算/输出 → 停止条件 → 状态/依赖**.
   An experiment without a stop rule or output path is not approved (`protocol.md` §3 gate 1).
3. One section = one ID. Closing a section: snapshot → `research/archive/plan_history/plan_history_<id>_<before|launch|close>_<YYYYMMDD>.md`;
   leave a ≤3-line summary + link under the same `[ID]` heading.
4. References between documents use the **ID plus a link**, e.g. `CROSS-D1-R` + a link to its report;
   never "plan §9" alone.
5. The Planner changes headings only when revising the plan (with a `decisions.md` entry), because
   anchors in other files depend on them. The current headings are mapped below until then.

## 3. Audit rounds (`AUDIT-NN`)

Future audits go to `research/audits/AUDIT-NN_<target-ID>.md` (legacy log stays append-closed).
Fixed header: target plan **sha1 / bytes / lines / mtime** (as the legacy log already did) and target `[ID]`s.
Fixed body (matches legacy practice): `0 对上轮采纳情况` → `发现一…N` (each: claim, evidence, cost, suggested change) → `必答` → `精简版意见概要`.
The Planner answers each finding with `采纳 / 部分采纳 / 不采纳 + 一句理由` in the next plan revision and records it in
`decisions.md`. Index of audits: `research/audits/INDEX.md` (create with the first new audit; rows `AUDIT-01…20` point into the legacy log).

## 4. Legacy → ID map

Plan section numbers by era (from `plan_audit.md` headings and `plan_history_*` snapshots):

| Era / snapshot | Legacy label | ID |
|---|---|---|
| through A8 (2026-11-07/08) | §19 / §20 | `GS-A7` handoff / `GS-A8`, `TB-N0` draft |
| 2026-11-08/09 | §21 / §22 | `TB-N1` / `TB-N2` |
| 2026-11-09/10 | §23 / §24 | `OFF-Q1` / `OFF-Q2` |
| 2026-11-10 | §25 / §26 / §27 / §28 | `EXT-G1` / `CROSS-C1` / `CROSS-C2` / `DYN-V1` |
| slimmed plan (2026-11-11/12) | §6 / §7 / §8 / §9 | `GRAD` P0–P3 packages / `GRAD-R1` (paused) / `CROSS-D1` / `CROSS-D1-R` |
| previous `plan.md` (2026-11-16…22) | legacy §0 / §2 / §3 / §4–5 / §6 / §7 / §8–9; `[OXF-*]` | discipline / `TB-1` reference / D01 eval reference / seals & stage status / `GRAD` P0–P3 history / `AUDIT-18`+`R0` / old Oxford entry / `OXF-ENTRY` .. `OXF-FULL-B1-SUPP` |
| current `plan.md` (2026-11-23 thesis reframe) | `[THESIS-REFRAME]`, `[PHASE1-DIAG]`, `[PHASE2-CORE]`, `[PHASE3-BENCH]` | 2026-11-22 restructured `D/B/G` innovations & three-track benchmark; Phase 1 (`DIAG-B/D/G`); Phase 2 (`B → D → G`); Phase 3 (`ABL-DBG`, `BENCH`) |

Audit rounds ↔ plan revisions: `AUDIT-01` (§19) · `02` (§20) · `03` (§20–21) · `04–05` (§21) · `06` (workflow) · `07` (§21→§22) ·
`08` (§22→§23) · `09` (§23→§24) · `10` (§24→§25) · `11` (§25→§26) · `12` (§26→§27) · `13` (§27→§28) · `14` (full plan, post DYN-V1) ·
`15–16` (§6 work packages) · `17` (§6 results + GRAD-R1) · `18` (A1–A8 goals + GRAD-R1) · `19` (R0 close + CROSS-D1) · `20` (CROSS-D1 CPU close + CROSS-D1-R).
