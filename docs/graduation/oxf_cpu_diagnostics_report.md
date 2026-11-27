# OXF-GATE + OXF-DOMAIN — CPU diagnostics report

2026-11-17 UTC · approved cards:
[prereg](oxf_cpu_diagnostics_prereg.md) · landings:
[OXF-GATE](../arch/oxf_gate_landing.md), [OXF-DOMAIN](../arch/oxf_domain_landing.md)

Status (revision 3, independent review closed): **GATE = closed / CPU fix passed; DOMAIN = closed_limited / partial, raw attribution not_measured (both correspondence gates failed).** Neither card is a quality
improvement, a GPU run, or a new goal PASS.

**Revision record.** The first version of this report claimed "thresholds
unchanged" while the helper actually scaled the 2 m/45 deg allowance by the
source interval and added a pending/anomaly auto-recovery; that was not the
approved contract. Both mechanisms are removed. This revision also replaces
the "off vs on" equivalence test with an original-build vs patched-default-off
comparison in separate processes, adds a complete runnable assembly path, and
fixes the DOMAIN 15/8 and 13/10 grouping. Only these defects are repaired; the
scientific contract is unchanged.

## Execution record

* Coder model actually running this task: `deepseek/deepseek-flash`
  (session `ses_e1630ee3affezjzqzTpP39zLHB`). Before it, free DS
  `job_1794924024180_udrcai`, free GLM `job_1794924047020_ke4ptg` and Go DS
  `job_1794924059076_rlhab3` were refused by provider quotas (free-limit /
  monthly-limit 429) with zero tool calls and no experiment start.
* Package budget starts at the original job `job_1794924024180_udrcai` and is
  not reset. **Revision 3 (review R1–R4 fixes) completed 2026-11-17 14:27 UTC**;
  the initial delivery was 14:16 UTC and revision 2 (Architect items) at
  14:24 UTC; revision 3 was verified at 14:27 UTC. Observed implementation window: first artifact 14:05 UTC, report
  14:16 UTC; the wall figure includes the previous quota-refused attempts only
  as zero-work time. No GPU/CUDA context was created, no ROS master/node was
  started, no frontend, no download, no new package, no git commit.
* GATE work is fully CPU. DOMAIN raw decoding used the offline bag reader only
  (`rosbag`/`cv2` file reader under the ROS Noetic system python); no roscore
  or node ran.

## Commands and timings (observed)

| step | command | wall |
|---|---|---|
| workcopy+patch | `python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --write` | <1 s |
| GATE fixtures | `python cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py` | 3 s |
| GATE legacy control | `python cross_dataset/oxford_spires/oxf_gate/tests/test_legacy_equivalence.py` | 12 s |
| GATE assembler safety | `python cross_dataset/oxford_spires/oxf_gate/tests/test_assemble_safety.py` | <1 s |
| GATE real trace | `python cross_dataset/oxford_spires/oxf_gate/trace_global8.py` | 1.0 s |
| DOMAIN raw extract | `PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /usr/bin/python3 cross_dataset/oxford_spires/oxf_domain/extract_raw_virtual.py --uids .../raw_uids.json --out .../raw_virtual` | ≈5.5 min (single bag scan, 131 UIDs) |
| DOMAIN analysis | `python cross_dataset/oxford_spires/oxf_domain/oxf_domain_diagnostics.py` | 9.3 s |
| DOMAIN fixtures | `python cross_dataset/oxford_spires/oxf_domain/tests/test_oxf_domain.py` | <1 s |
| code health | `python research/tools/code_metrics.py` | <1 s |

All commands are re-runnable; outputs are listed under *Deliverables*.

## OXF-GATE (G6)

### Implementation (working copy, not root)

The measurement source
`output/cross_dataset/oxford_spires/integration/source/repo` stays read-only.
`cross_dataset/oxford_spires/oxf_gate/` holds the deterministic builder, the
patch (`oxf_gate.patch`) and the working copy:

* `workcopy/scene/__init__.py` — one opt-in branch
  (`split == 'train' and self._oxf_gate is not None`) that resolves identity
  locally; with the option off the original identity block, pose block and
  side effects run exactly as before; one hook after the real
  `_append_accepted_camera` return.
* `workcopy/scene/oxf_gate_pose_continuity.py` — CPU state machine (source
  reference, train reference, per-frame cause).
* `workcopy/train_slam.py` — `--oxf_gate_source_continuity`
  `[OXF-GATE, experimental]`, default off, plus the constructor argument.

Thresholds are the approved values, applied literally and never scaled: max
jump 2 m, max rotation 45°, min motion 0.1 m / 5°, rate interval
1.4285714286 s.  No time-based allowance, no automatic reset, no pending
anomaly state.  The source reference is the last source-observed train pose: it
advances when a finite real train frame is within the fixed limits and advances
*before* min-motion/rate, so a training-admission gap cannot freeze it.  A
frame outside the fixed limits is a real source anomaly and advances nothing.
A single spike therefore costs one rejected frame; the next frame is again
within 2 m of the untouched reference and is accepted.  The train reference
(last really admitted camera) still drives min-motion, and only a real append
advances it; the rate limit keeps the existing last accepted train stamp.

Root `train_slam.py` / `scene/__init__.py` are untouched.

### Runnable assembly

`build_workcopy.py --assemble DIR` materialises a **complete importable repo**:
every file is an independent `shutil.copy2` copy (never a hard link to the
read-only source), except the three patched files which are written from the
working copy.  Only repository files are copied — no bag, no model, no output.
The assembler is non-destructive: it refuses any target that already exists in
any form (directory, file or symlink) and any target equal to, inside, or an
ancestor of the read-only source; refused calls leave both paths untouched
(there is no `rmtree` anywhere in the builder).  The fixture test runs against
this assembled copy, so the tests below exercise the full assembly path, not a
partial package.  `--check` reports `workcopy/patch consistent`, and
`patch -p1 --dry-run` applies cleanly to a fresh copy of the read-only source.

### Fixtures (28 checks), legacy control (24 checks), assembler safety (15 checks)

Fixed-threshold fixtures: a 20 Hz source stream with training admissions every
1.4285714286 s (1.5 m/s) shows the legacy 2.0-2.18 m stale-reference rejection
and the permanent lock, while the new source reference advances every frame and
has no outlier; a single `2.20015 m` spike at 20 Hz is rejected, does not
advance the reference, and the next normal frame recovers; an isolated `10 m`
spike behaves the same; a `50°` rotation at 2 m is rejected by the fixed 45°
limit; a non-finite centre is rejected; min-motion is still judged against the
last train-admitted pose; a rate-rejected frame still advances the source
reference; test and malformed identities advance nothing.

Legacy control (`tests/test_legacy_equivalence.py`) runs two independent
processes: the **unpatched read-only build** and the **patched build with the
option at its default (off, kwarg not passed)**.  On four traces
(`clean`, `admission_gap`, `messy`, `test_cache`) accepted cameras,
per-frame causes, `_a6_cache_observation` arguments, probe events and the final
reference are identical — including test frames, cache side effects, low
motion, rate limit, malformed identity and a real outlier.

Assembler safety (`tests/test_assemble_safety.py`, synthetic fixtures): a fresh
target assembles; copied files have independent inodes and equal content; no
bag/model/point-cloud file is copied; an existing directory (content intact),
file or symlink target is refused; the source, an ancestor of the source and a
path inside the source are refused with the source untouched; editing the copy
does not change the source (real and synthetic `copy2` checks).

### Real trace and cutoff

The trace JSON field `source_max_rate_m_s` is a stale descriptive field only; it does not participate in the fixed-threshold state-machine decision and introduces no speed gate.

`trace_global8.csv` / `trace_global8_summary.json`, real 2582 KF replay, frames
used inside the consumed cutoff 137.6984055 s = **2529**.

| | legacy | OXF-GATE |
|---|---|---|
| accepted | 87 | 95 |
| outlier | 181 | 0 |
| low_motion | 143 | 150 |
| rate_limit | 2118 | 2284 |

The frozen log is reproduced: last accepted
`cam0:1710256791.027395847`, first outlier `cam0:1710256792.777376606`,
step = **2.200147 m** (console: `step=2.200`), followed by the monotone
self-lock 3.531 / 4.719 / 5.908 / 7.114 m. The source step at that frame is
`0.429114 m` over `0.35 s` = 1.23 m/s, so this 2.2 m jump is a
**frozen-admission-reference false reject**, not a proven odometry
discontinuity; the new path removes all 181 outlier rejections because the
source reference never freezes.

Discrepancy reported, not tuned: the earlier `cumulative 14.72 m` figure was
not reproduced by any tested definition — rejected-step sum 1544.125 m,
source travel during the lock 13.1039 m, first five rejected steps 23.47 m.
The real 2.20015 m sample and the synthetic 20 Hz anomaly fixture play
different roles and are reported separately.

**Card conclusion:** the CPU fix is shown for its stated scope with the fixed
thresholds. Bounded behaviour remains: a source stream that really moves >2 m
and stays there, or a real frame loss, can still stop the run; no threshold was
raised and no GPU measurement was made, so no PSNR/NVS gain is claimed.

## OXF-DOMAIN (G7) — partial

### Coverage (128 fixed denominator)

127/128 exact source UIDs decoded from the frozen bag; 1 missing,
`cam0:1710257019.724817184` (reported item by item, no neighbour substitution;
the 128-frame table is preserved and the paired n is reported separately).
Output `raw_virtual/` holds the virtual320 decimation of the exact UID frame;
total DOMAIN output 20 MiB (<100 MiB cap).

### Training-input gate FAILED → pairing stopped

The three training UIDs fixed by source order (first / middle / last):

| role | UID | uint8 maxdiff (≤2) | meanabs (≤0.25/255) | pass |
|---|---|---|---|---|
| first | `cam0:1710256665.328850535` | 215 | 0.0231 | no |
| middle | `cam0:1710256734.828078882` | 195 | 0.0263 | no |
| last | `cam0:1710256805.677225184` | 190 | 0.0227 | no |

The RGB/BGR convention was corrected once (meanabs halved) and not tuned
further. Images and 4× difference panels are handed over in
`raw_input_diffs/`. Per the card, pairing attribution is **stopped**: the
raw-vs-processed delta below is diagnostic only and cannot be presented as an
evaluation-domain contribution.

### Processed-domain correspondence

Saved PNG (8-bit) vs official processed GT recomputed on CPU for all 128:
max |ΔPSNR| = **0.01223 dB**, 3/128 exceed the 0.01 dB tolerance
(`cam0:1710256705.678379594`, `cam0:1710256758.627738795`,
`cam0:1710256876.026369737`); strict-SSIM max |Δ| = 0.00632. The tolerance is
missed at the quantisation level; the quantised recomputation is a
correspondence check only and does not replace the frozen score.

### Raw vs processed — `not_measured` / blocked

Machine verdict: `{"verdict": "not_measured", "status": "blocked",
"attributable": false}`. **Both** correspondence gates failed
(`raw_input` false, `processed_correspondence` false: 3/128 exceed 0.01 dB), so
no 3/1 dB band is applied and no weak/supported reading is emitted. n = 127
pairs with a diagnostic median ΔPSNR(raw − processed) = **0.771 dB**; this is
failed-gate diagnostic history only, it carries no domain conclusion, and the
paired CSV is marked `diagnostic_only=1, verdict=not_measured`. Paired SSIM was
not produced and is not reported as complete.

### Near-black proxy (`maxRGB < 8/255`, 76800 px/frame)

Rendered prediction: mean 27.4 % of the frame. The **66.2 %** figure is the
**mean of per-frame SSE shares recomputed on the PNG-quantised prediction**
(numerator = SSE where the render is near-black, denominator = PNG-recomputed
full SSE); it is **not** the exact share of the original float full SSE.
Official processed GT: **0 pixels** below the threshold in all 128 frames. The
near-black mass is therefore on the prediction side, not a property of the
official GT; the proxy is not treated as alpha or sky.

### Gradient-to-test view support (metric world)

Reviewed Sim3 (`official_to_online`, median 0.048 m; rotation
**154.63816195775505°**; online→TLS scale 1.0, so the online gauge is metric)
applied to the official test centres **and axes**. Centres use the full Sim3;
directions use the rotation only (`axis @ R.T`, no scale, no translation), so
the axes live in the same online gauge as the gradient cameras. The uncorrected
median minimum angle would be 38.579°; after the rotation it is 1.855°. 87
gradient cameras → 128 test cameras (recomputed table,
`geometry_per_frame.csv`):

* nearest distance bins (2/5/10 m): 18 / 8 / 17 / 85
* minimum-angle bins (15/30/60°): 123 / 0 / 4 / 1
* **same train j** satisfying d ≤ 10 m and θ ≤ 30°: **17/128 (13.3 %)**
* Spearman PSNR vs nearest distance: ρ = −0.135 (p = 0.128, n = 128);
  PSNR vs minimum angle: ρ = +0.024 (p = 0.789)
* median PSNR: all 8.244 dB, in 11.455 dB, out 7.823 dB

The 23 `in` test frames split by source time (the prereg grouping):
**15 before / 8 after** the consumed cutoff, and **13 before / 10 after** the
last gradient camera; unknown = 0. The cutoff is obtained **only from this
card's frozen inputs**: first replay keyframe source ts 1710256665.3288505 +
the checkpoint `source_watermark_sec` 137.69840550422668 from
`attempts/20261117T_oxf_entry_compensation1/phase_ledger.json` (constructed watermark boundary 1710256803.027256; not an exact last-consumed frame timestamp). It no longer reads any GATE product; if the watermark
were absent the counts would be reported as `unknown`, never as `after`. The
105 `out` frames all start at 1710256877.8, so none is before either cut
(0/0), reported separately and not folded into the in-split counts.

**Card conclusion:** partial. UID coverage, processed-domain recomputation,
near-black and view-support tables are complete on the fixed denominator; the
view-support table is recomputed with the Sim3-rotated axes (R1). The
raw/processed domain separation is `not_measured`/blocked by two failed
correspondence gates and is not claimed.

## Limits

* No GPU, no training, no rendering; fixed predictions only.
* The raw-input mismatch is unresolved: the saved virtual320 training input is
  not reproduced from the bag image with the frozen maps (residual ≈0.023
  normalized mean-abs at best). It may be a different bridge resampling stage
  or frame selection; not investigated further within the card budget.
* Near-black and view support are correlational; colour/projection effects can
  mix, and time outside a source window does not prove absent spatial support.
* The missing test UID is a genuine item, not a decoding failure of the others.

## Code health (Architect checkpoint input)

Root, unchanged by this work: `train_slam.py` 7339 lines, `training()` 3109,
241 flags; `scene/__init__.py` 2201 lines (longest 404); scripts 379, utils 40.

Working copy (different frozen revision than root, used only for this card):
`train_slam.py` 8249 → **8253** lines, 256 → **257** flags (the new flag is
`[OXF-GATE, experimental]`, default off); **`training()` 3958 → 3959 lines**,
i.e. the single necessary wiring line
(`oxf_gate_source_continuity=bool(getattr(...))`) inside the copy only;
`scene/__init__.py` 3062 → **3113** lines (+51: signature, state init, opt-in
branch, accept hook). Root metrics are unchanged. The one-line `training()`
growth exists only in the copy and was **not pre-approved**: the final [Architect checkpoint](../arch/oxf_gate_landing.md) grants a limited waiver for this single necessary wiring line. No waiver was granted before execution; that process deviation remains recorded and is not retroactively pre-approved.
`build_workcopy.py --check` reports `workcopy/patch consistent`, and
`patch -p1 --dry-run` applies cleanly to a fresh copy of the read-only source.

## Deliverables

Repo-internal (durable source, patch, tests):

* `cross_dataset/oxford_spires/oxf_gate/{README.md, oxf_gate_pose_continuity.py,
  build_workcopy.py, oxf_gate.patch, workcopy/, tests/ (incl.
  provider_trace_probe.py and test_legacy_equivalence.py), trace_global8.py}`
* `cross_dataset/oxford_spires/oxf_domain/{README.md, extract_raw_virtual.py,
  oxf_domain_diagnostics.py, tests/}`

Artifacts (`output/cross_dataset/oxford_spires/diagnostics/`):

* `oxf_gate/{trace_global8.csv, trace_global8_summary.json}`
* `oxf_domain/{domain_summary.json, uid_coverage.csv, recompute_per_frame.csv,
  paired_domain.csv, geometry_per_frame.csv, raw_uids.json,
  train_uid_picks.json, raw_extract.log, raw_virtual/ (127+3 npz),
  raw_input_diffs/ (3 panels)}`

Not modified by Coder (closure documentation is maintained separately): `plan.md`, state/progress/review docs, `research/experiments/*`,
frozen A6 `output/stage_sota/gs_a6/source/repo`, existing measurement copies,
dirty submodules, `external_baselines/`, `third_party/`. No git commit.
