# Goal tree — independently verifiable steps

Owner: Planner. Purpose: every user-proposed change or progress check maps to **one node** with a
question, an independent experiment, a pass criterion and a status. If a request fits no node,
the Planner adds a node (via the intake procedure in [`protocol.md`](protocol.md) §8) *before* any
run. Criteria are copied from `plan.md`/prereg documents; `TBD` means the Planner still has to
define it and no run may claim the node until it does. Unmeasured ≠ failed: use `not_measured`.

Status vocabulary: `protocol.md` §3. Result qualifiers: `passed` / `failed` / `NA` / `not_measured`.
Last status sync: 2026-11-17; OXF-ENTRY closed_limited/accept_with_limits. Only the already approved G6/G7 contract (G5 measurement scope) is confirmed by [DEC-007](decisions.md#dec-007-oxf-entry延续与预算操作口径); other criteria and TBDs retain their existing status.

## Level 0 — Deliverable (thesis claim boundary)

Online, causal LiDAR–visual 2DGS under a 6 GB GPU on FAST-LIVO2 inputs, with three studies
(heterogeneous mapping, normal initialisation, dynamic protection), ≥3-seed main table, fair external online comparison
(or user/advisor-approved substitute), reproducible code + independent review closed. Source: `plan.md` header + `research/objective.md`.

## Level 1 — Goals (each is independently experimentable)

| Goal | Question | Independent experiment (ID) | Pass criterion (source) | Depends on | Status / result |
|---|---|---|---|---|---|
| **G1 Causal runnable system** | Does the online pipeline run causally and recover from checkpoints? | `TB-1` = A6 Q_clean (`GS-A1…A8`) | fixed reference: fixed40 outside-box 19.068 dB, full 17.862 dB, 28.03 valid events/s (`plan.md` §2) | — | closed; reference frozen |
| **G2 Normal-init study** | Does normal initialisation speed early convergence? | `TB-N1`, `TB-N2` | early convergence passed (plan §4–5); normal-init geometry causality **not measured**, independent limited TLS in G5 | G1 | closed_limited; normal-init geometry causality `not_measured`; G5 independent TLS measured with limits |
| **G3 Heterogeneous-mapping study** | Does LiDAR-seeded/hetero mapping improve quality/speed vs vision-only at fixed budget? | stage-6 `GS-B*/Q*/S*` rounds, `E-S6-R3` | per-round prereg (see INDEX); P3: TB1 package +0.701±0.021 dB over B11 (3 seeds, `completed_limited_repeatability`) | G1 | closed_limited; single-factor causality **not** claimed |
| **G4 Dynamic-protection study** | Does dynamic protection help on scenes with moving objects? | `DYN-V1`, `CROSS-C1/C2` | **Accepted 2026-11-14 (user):** paired ON/OFF, same data/seeds/budget, ≥3 seeds; dynamic-region PSNR/SSIM paired diff > 0 with CI excluding 0, static-region drop ≤ tolerance (suggested 0.1 dB, to be fixed in prereg); on fail → report as same-set negative result. Annotation masks must be frozen first (stage5 annotations reusable) | G1 + labelled dynamic data | negative/withdrawn; Oxford has no motion labels → cannot extend |
| **G5 Independent geometry** | Is surface geometry accurate (TLS depth/surface)? | `OXF-ENTRY/O-2` TLS part | official TLS depth-surface metric per [OXF-ENTRY prereg](../docs/graduation/oxf_entry_prereg.md), preserving the original contract | G7 | closed_limited; independent TLS depth-surface measured/accept_with_limits, not normal-init causal proof |
| **G6 Cross-dataset online input** | Can a new dataset (Oxford-Spires) be fed through the *same* online provider path with correct source time/UID/frames/test isolation? | `OXF-ENTRY/O-0, O-1` | [OXF-ENTRY](../plan.md#oxf-entry) (topic table closed, bridge-only consumption verified, no test leakage) | G1 | closed_limited; adaptation usable with replay/identity limits; pose-reference coupling risk located, unmodified/quality contribution unmeasured |
| **G7 Oxford scientific eval** | NVS quality (cam0 in23/out105 held-out), TLS surface, FPS on Oxford with TB1-static seed1 | `OXF-ENTRY/O-2` | original contract: 1 train (140/160/170 s) + 1 eval ≤180 s, ≤2 CUDA stages ≤350 s; metrics per `docs/metrics_protocol.md` | G6 | closed_limited/accept_with_limits; all128 NVS/render-FPS source137.698s partial, CUDA3/upper353.170320234<430; [final close](../docs/graduation/oxf_entry_review_codex_close.md), not normal train/quality-goal PASS |
| **G8 Multi-seed main table** | Are the headline numbers stable? | ≥3 seeds of the final configuration | mean ± SD over ≥3 seeds (plan header) | G7 | `not_measured` on Oxford |
| **G9 Fair external online baseline** | How does the system compare with an online external system under the same protocol? | `EXT-G1` (attempt closed), successor TBD | **Accepted 2026-11-14 (user):** protocol parity (inputs, causal, held-out frames, time/memory budget, metrics) + ≥3 seeds; win or lose reported. Main comparison = online systems under equal budget, as quality-vs-time/budget curves (or fixed-latency quality / fixed-quality throughput); offline = labelled upper reference. If no system runs: only a *measured* resource/feasibility statement (peak memory, rate) is claimable — **not** an effectiveness claim; offline results = labelled upper reference, not the competitor | G7 | blocked: Gaussian-LIC NOT READY; user/advisor decision pending |
| **G10 Original numeric targets** | Are the opening-report targets met? | FPS≥30 (full pipeline); PSNR>30 dB & SSIM>0.9 and better than externals; ATE<0.05 m | user-stated quality target ≈ 22 dB (2026-11-14) to be held across ~5 datasets (see G13); metric (full vs outside-box) / frame set **TBD**; ATE row: localization effect of the SVC FAST-LIVO2 feedback patch is `not_measured` (SVC-B1-R OFF failed its frozen gate, ON never ran; 0.066 m trajectory number retracted) — until measured, thesis may only say "main pipeline has no feedback into FAST-LIVO2" or "not measured"; other rows per plan target ledger | G7/G9 | FPS `not_measured`; PSNR 17.86 dB not met; ATE `NA` — disposition of the original targets needs user confirmation |
| **G13 Dataset coverage** | Does the quality target hold across datasets, not one sequence? | same fixed protocol on each registered dataset | target ≈5 datasets, quality ≈22 dB on each (user, 2026-11-14; exact tolerance/metric **TBD**) | G7 per dataset | registered/usable so far: M3DGR Dynamic01 (+D02, same set) and Oxford-Spires (limited measurement accepted) = 2 independent sources; remaining sources **unknown** |
| **G11 Thesis alignment** | Does every thesis claim point to evidence, with review blockers closed? | `paper_evidence` audit + independent review | claim–evidence table complete; no open blocking finding | G1–G10 as available | in progress (`docs/paper_evidence.md`, `dissertation/`) |
| **G12 Code health** | Can the codebase stay maintainable? | Architect checkpoint ([`code_health.md`](code_health.md)) | metric budgets in `code_health.md` | — | OXF-ENTRY final Architect waiver: root training unchanged, A6 copy+1 existing flow injection; refactor not started |

## Level 2 — Step cards (granularity of a single round)

A round is a node under a goal and must be answerable by yes/no/not_measured. Template fields (also in
[`experiments/TEMPLATE.md`](experiments/TEMPLATE.md)): `Goal` · `Question` · `Arms` · `Metric+denominator` · `Pass criterion` ·
`Budget/stop` · `Artifacts` · `Reviewer`. Example decomposition of the current work:

| Step | Goal | Verifiable done-criterion | Resource |
|---|---|---|---|
| OXF-ENTRY/O-0 CPU adaptation | G6 | architect topic table + real-message unit checks pass | CPU |
| OXF-ENTRY/O-1 bridge-only on live derivation | G6 | RGB/odom/cloud consumed, UID/source-time contract closed (global8 done) | CPU |
| OXF-ENTRY/R3 READY repair | G6 | A6 online-provider/LatestK4 injected, no future visibility, test never reaches training (CPU evidence) | CPU |
| OXF-ENTRY/O-2a isolation + ray checks | G7 | 9 rays ≤0.5 px; world→TLS chain closed | CPU |
| OXF-ENTRY/O-2b train + eval | G7 | NVS in23/out105, TLS, FPS tables from one train + one eval | GPU |
| (next) seeds 2–3 | G8 | mean±SD table | GPU |

## Dependency view

```mermaid
flowchart LR
  G1 --> G2 & G3 & G4 & G6
  G6 --> G7
  G7 --> G5 & G8 & G9 & G13
  G8 & G9 & G13 --> G10
  G2 & G3 & G4 & G5 & G10 --> G11
  G12 -.-> G6
```

## Maintenance

Update this file when: a goal's status changes, a criterion is defined/changed (Planner + `decisions.md` entry), a step is added.
Do not delete rows; mark `superseded` or `withdrawn` with a link.

OXF-GATE/OXF-DOMAIN are user-review proposals only in [synthesis](../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package), not registered active steps or new approved goal criteria. G8 Oxford multi-seed and G10/G13 precise metric/TBDs remain unfulfilled.
