# Research objective

## Scope

Resource-constrained (RTX 3060 Laptop 6 GB, 320×240, ROS 1× ~20 Hz) FAST-LIVO2 + 2D Gaussian Splatting / surfel online mapping system, focusing on class-agnostic dynamic robustness and long-term map retention through the co-optimization of:
1. **Observation credibility** (`Module D` / Innovation I: multimodal spatiotemporal class-agnostic dynamic credibility);
2. **Training-time budget & anti-forgetting scheduling** (`Module B` / Innovation II: credibility- & forgetting-aware fixed-budget keyframe scheduling);
3. **Adaptive surfel allocation** (`Module G` / Innovation III: static-credibility-constrained adaptive 2DGS densification);
together with geometry evaluation, cross-dataset evaluation, and reproducible experimental evidence.

## Working principles

- **Strict A/B/C epistemic separation**: Distinguish **(A) established empirical results**, **(B) proposed hypotheses, candidate methods & conditional mathematical propositions**, and **(C) proposed target metrics (frozen prior to formal testing)**. Conditional mathematical proofs never substitute for system-level experiments.
- Do not turn an unmeasured result into a claim.
- Keep online main results (no post-replay offline training), fixed-iteration/fixed-count mechanism controls, and offline upper-bound references separate.
- Preserve negative results and withdrawn directions.
- Every accepted claim must point to a reproducible artifact or source.
- Existing experiment contracts and user-approved boundaries take precedence over a subagent's convenience.

## Canonical sources

- Process rules: [`research/protocol.md`](protocol.md) (`naming.md` for IDs)
- Thesis innovation & target restructuring baseline (2026-11-22): [`dissertation/thesis_innovation_and_targets_20261122.md`](../dissertation/thesis_innovation_and_targets_20261122.md)
- Claim–evidence classification ledger (A/B/C): [`research/claims/claim_ledger.md`](claims/claim_ledger.md)
- Goal tree & step cards: [`research/goal_tree.md`](goal_tree.md)
- Current plan (live contract): [`plan.md`](../plan.md); superseded snapshots: `research/archive/plan_history/`
- Current state / next action: [`research/current_state.md`](current_state.md); latest round: [`progress.md`](../progress.md)
- Latest review conclusions: [`review.md`](../review.md); older: `research/archive/legacy/review_history.md`
- Experiment registry: [`research/experiments/INDEX.md`](experiments/INDEX.md); chronology: [`research/timeline.md`](timeline.md)
- Reports/reviews/interfaces: [`docs/`](../docs/README.md); raw artifacts: `output/`
