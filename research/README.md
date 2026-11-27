# Research memory — map

Durable, model-independent memory for the 2DGS–FAST-LIVO2 project. Read in this order:

1. [`objective.md`](objective.md) — scope and claim boundaries
2. [`current_state.md`](current_state.md) — what is true now, what is in flight, next action
3. [`handoff.md`](handoff.md) — short card for a new session/subagent
4. [`../plan.md`](../plan.md) (live contract) → [`../progress.md`](../progress.md) (latest round) → [`../review.md`](../review.md) (latest verdicts)

Process rules: [`protocol.md`](protocol.md) (layers, roles, lifecycle, naming, plan hygiene).

```
research/
├── README.md  objective.md  current_state.md  handoff.md     # orientation (short, overwritten)
├── protocol.md  naming.md                                   # how we work; ID / section / audit naming
├── goal_tree.md   code_health.md                            # goals→steps with pass criteria; Architect checkpoint
├── workflow.md                                              # current workflow execution overlay (Neon stewardship)
├── decisions.md   timeline.md                               # append-only ledgers
├── claims/claim_ledger.md                                   # A/B/C epistemic separation ledger for thesis & reviews
├── evidence/literature/README.md                            # literature & baseline comparability verification queue
├── experiments/
│   ├── INDEX.md                                             # registry: ID → reports/reviews/snapshots/output
│   ├── TEMPLATE.md   active/<ID>/  closed/<ID>/             # dossiers for NEW work
├── archive/
│   ├── plan_history/   # superseded plan.md snapshots (verbatim)
│   └── legacy/         # old audit/review logs, old plans, root-level logs (verbatim)
└── tools/check_links.py  code_metrics.py                    # markdown link check & Architect metrics
```

Other places (unchanged, see [`../docs/README.md`](../docs/README.md)): `docs/` reports, reviews,
interfaces; `output/` raw artifacts (gitignored); `artifacts/` small manifests/ledgers;
[`dissertation/`](../dissertation/README.md) thesis discussion baseline, `chapter_plan.md` & literature `review/`; `.opencode/agents/` agent role prompts.

Rules: evidence separates facts / interpretation / hypothesis / unknown; history is retained but never
silently overrides current state; code paths and `output/` locations were **not** moved.
