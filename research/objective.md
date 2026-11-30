# Research objective

## Scope

Resource-constrained (RTX 3060 Laptop 6 GB, 320×240, ROS 1× ~20 Hz) **FAST-LIVO2 + 2D Gaussian Splatting online SLAM system** targeting both foundational 2DGS-SLAM system goals and three co-optimized methodological innovations:

### System-Level 2DGS-SLAM Objectives (系统基础目标)
1. **Online rendering quality (在线渲染质量)**: sharp, low-artifact 2DGS rendering meeting visual and quantitative NVS targets (`G10` / `DEC-014`);
2. **Localization & pose accuracy (定位精度与位姿闭环)**: FAST-LIVO2 + 2DGS differentiable SE(3) pose refinement / trajectory bridge evaluated by rigid Umeyama `ATE`/`RPE` (`G10`);
3. **Surface geometry fidelity (几何重建精度)**: 2D surfel geometry verified via independent TLS/LiDAR depth-surface & mesh metrics (`G5`);
4. **Resource-constrained real-time stability (受限算力实时稳定运行)**: causal 1× ROS operation within RTX 3060 Laptop 6 GB (`100 W / 1455 MHz`, zero OOM/backlog, `G1`/`G10`);
5. **Cross-dataset & fair external validation (跨数据集与公平外部基线)**: normal-lighting static & dynamic benchmarks only (excluding occluded/light-swing bags), $\ge 3$-seed ablation, and equal-budget external online baselines (`G8`/`G9`/`G13`/`G17`).

### Three Core Methodological Innovations (三大核心方法创新)
1. **Observation credibility** (`Module D` / Innovation I, `G15`): multimodal spatiotemporal class-agnostic dynamic credibility;
2. **Training-time budget & anti-forgetting scheduling** (`Module B` / Innovation II, `G14`): credibility- & forgetting-aware fixed-budget keyframe scheduling;
3. **Adaptive surfel allocation** (`Module G` / Innovation III, `G16`): static-credibility-constrained adaptive 2DGS densification;
together with geometry evaluation, localization verification, cross-dataset evaluation, and reproducible experimental evidence.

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
