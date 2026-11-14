# OFF-Q1 report: all-train offline 2DGS reference at fixed40

Date: 2026-11-10 (GPU run 01:41:26–01:54:37 UTC; evaluation 01:55 UTC)
Contract: `plan.md` §23, AUDIT-08 approved
Experiment root: `output/stage_sota/off_q1/`
Status: **single arm completed; four-node fixed-protocol evaluation completed; Gemini independent review completed (`docs/stage_sota/off_q1_review.md`); report errata applied; Planner three-way brainstorming pending**
Verdict: **`numeric_potential_supported_visual_partial_target_not_met`** — **数值潜力成立，视觉部分改善，绝对目标未达**. fixed40 full-frame PSNR improved by **+1.579 dB** over TB-1 and strict background SSIM by **+0.054**, but the **≥21 dB target was not reached** (19.441 dB). Visual improvement is partial: low-frequency structure improves on many frames while high-frequency texture is softened; the result is not 40/40 visual wins. The first post-reset densify recorded a **96,011-point opacity prune**, but whether that transient was an erroneous deletion or a cause of the softness is **not established**. This is an offline configuration reference, not an upper bound and not an original-author reproduction.

---

## 1. Contract, scope and guard

- One scientific attempt only, seed 1, from scratch. No extra arm, sweep, GPU smoke test, continuation, or reduced-settings rerun.
- Before launch, `ps`, `screen -ls`, the run tree and guard paths were checked: **no prior OFF-Q1 training process or attempt artifact existed** (`runs/off_q1_seed1/guard/launch.json` records `attempt=1`).
- The only launch was PID 26520; `guard/train_exit_code.txt` is `0`, and `guard/launch.json` now records `state=completed`, `attempts_started=1`, `rerun=false`.
- No bag re-scan, no CPU-gate rerun, no `plan.md` edit, no production online entry-point edit, no agent dispatch by the Coder.
- `opacity_reset_value=0.10` was frozen before training and was **not** changed at runtime. The lower-reset/cull idea remains a future candidate only.

## 2. Reused CPU artifacts

The existing prepared artifacts were reused directly; the bag was not opened again:

| item | value |
|---|---:|
| train split, total | 2,542 |
| selected train identities, source time `[0,140)` and valid RGB/pose | **2,429** |
| test identities excluded (all test, not only fixed40) | 387 total; 368 under 140 s are listed in `inputs/excluded_identities.json` |
| fixed40 evaluation identities | 40 |
| pose source | 2,422 `pair_live` w2c; 7 nearest ATS odom fallback |
| images | 320×240 PNG under `inputs/train_images/` |
| LiDAR union | 17,131,055 raw points → **451,286** after 0.05 m voxel dedup → **200,000** seed1 representatives |
| N1 birth rotation | `lidar_normal`; C=200,000, V=A=170,960, F=zero=29,040, nan=0; adoption **85.48%** |
| camera extent / spatial LR scale | **3.354395774528167** |

The fallback-pose reconstruction validation remains in `inputs/prepare_stats.json`: 7 missing `pair_live` pairs, Δt 0.0101–0.0688 s, translation p95 5.34 cm / max 11.09 cm, rotation p95 0.937° / max 1.848°.

The fixed40 set is disjoint from training; fit40 is a 40-identity subset of the training identities, uniformly sampled in source time, and is a fitting diagnostic, not a generalization set.

## 3. Implementation and source freeze

The offline entry is independent of `train.py` and the online `Scene`:

`output/stage_sota/off_q1/source/repo/scripts/off_q1_train.py`

It reuses the frozen `GaussianModel`, `gaussian_renderer.render`, project `l1_loss`/`ssim`, the frozen project normal/depth terms and the accepted N1 birth-rotation module. It adapts the online-only `scene` package with an import-only ROS stub. It does not run ROS I/O and does not modify the online providers.

Training contract actually used:

- 30,000 effective optimizer updates; one shuffled epoch at a time over all 2,429 identities; numpy `default_rng(1)`.
- `0.8*L1 + 0.2*(1−SSIM)`; normal weight 0.05 for `iteration > 7000`; `lambda_dist=0`.
- SH degree 0→3 at 1000/2000/3000; position LR 1.6e-4→1.6e-6 (× `spatial_lr_scale`), feature 2.5e-3, opacity 0.05, scaling 0.005, rotation 0.001.
- Densify 500–15000 every 100, grad threshold 2e-4, opacity cull 0.05, candidate cap before clone/split 400,000.
- Opacity reset to 0.10 at 3000…27000; no reset at 30,000.
- Snapshots 5k/10k/20k/30k; no test-based selection.

Source was frozen before launch in `source/frozen_source_sha256.json`: **71 source files plus the config hash**, combined SHA-256 `d9a7068cfeb04b0c09127f00e69faacb7bc4ce35d128b2d32015db3759b2c6d3`. The same freeze was checked after training/evaluation (`POSTRUN_SOURCE_FREEZE_OK`, same combined value). No user or AUDIT-08 authorization exempted this source/config hashing; it is disclosed in §11 as one of the unauthorized new-hash additions, retained as evidence, and not claimed as authorized. No new image/manifest hash pass was added this round.

## 4. CPU gate and the reset caveat

The existing CPU gate is `cpu_gate/cpu_gate.json`: **15/15 checks passed**. It covers exact config, 2,429 image/manifest checks, train/test/fixed40 disjointness, fit40 subset, fixed40 images/poses, LiDAR/N1, reset threshold, prune categories, cap policy, schedule, LR and deterministic epoch order.

For reset 0.10 the gate reported:

- `reset_value=0.10 > min_opacity_cull=0.05`;
- immediate `reset_created_cull_new=0` on a 1,000,001-point grid and on the actual `GaussianModel.reset_opacity` state;
- the old 0.01 would create **950,001 / 1,000,001** culls on the grid; the actual model check would create 7.

That immediate check is correct, but it is **not sufficient** to claim the first post-reset opacity prune leaves the old map mass intact. The actual run shows:

| event | value |
|---|---:|
| reset 3000, before → after count | 396,141 → 396,141 (no count change) |
| reset 3000, post p5/p50/p95 | 0.07485 / 0.10000 / 0.10000 |
| first post-reset densify 3100, before | 396,141 |
| inserted to cap | 400,000 |
| opacity-pruned | **96,011** |
| world-pruned | 563 |
| union-pruned | **96,543** |
| after prune | **302,888** |
| p5/p50 before prune at 3100 | 0.01185 / 0.12598 |
| p5/p50 after prune at 3100 | 0.06725 / 0.25222 |

So the narrow statement “reset 0.10 does not immediately invert the threshold” holds (all nine reset rows report `created_cull_lt_005=0`), but the stronger statement “the first post-reset opacity prune does not prune mass” **is not established by this run**. The reset put a large fraction of points at the 0.10 cap; 100 updates later, p5 had fallen to 0.0119 and the cull removed 96k points. The 96,011-point deletion is a **recorded transient-pruning fact**. Whether those points were useful surface geometry, and whether this transient caused the final softness, requires point-level utility tracking or a reset/retention counterfactual and is **not established here**; treat it as a hypothesis for later work. This round did not change the frozen 0.10.

## 5. Training result

`runs/off_q1_seed1/train_summary.json`; raw logs: `train_log.jsonl`, `cap_events.jsonl`, `reset_events.jsonl`.

| metric | value |
|---|---:|
| requested / completed iterations | 30,000 / **30,000** |
| effective optimizer updates | **30,000** |
| completed | **true** |
| hard-stop hit | **false** |
| wall time | **799.81 s (13.33 min)** |
| initial points | 200,000 |
| final points | **397,512** (99.38% of 400k) |
| max observed point count | 398,231 |
| densify events | 146 |
| cap-hit events | **109** (first at 2000; last at 15000) |
| omitted clone candidates | 2,045,851 |
| omitted split parents | 530,498 (≈1.06M inserted points if uncapped) |
| prune totals (opacity / world / union) | 1,047,864 / 2,033 / 1,049,862 |
| screen prunes | **0** (frozen postfix clears radii before the screen test) |
| resets | 9 (3000…27000), value 0.10, all `created_cull_lt_005=0` |
| peak PyTorch allocated / reserved | **730.9 / 1,239.4 MB** |
| last-1000 mean loss | 0.12434 |
| N1 final adoption | 85.48% |

The GPU is an RTX 3060 Laptop 6 GB. The allocator peak above is the tensor peak; `nvidia-smi` at launch showed 883 MiB already used by the desktop and 5,029 MiB free. No OOM, NaN, non-finite parameter or hard stop occurred. The only warning was a harmless non-writable-NumPy-array warning when constructing the uint8 image tensor.

Point-count trajectory at the fixed nodes: 396,798 / 397,167 / 397,512 / 397,512 for 5k/10k/20k/30k. The 400k cap is saturated from early training (a capacity fact); the final set is not a small, selective map. Whether a higher cap would improve quality, rather than add low-contribution or dynamic-residue points, is not tested here.

Node timing relative to a reset also differs: 5k is 2k updates after the 3000 reset, 10k is 1k after 9000, 20k is 2k after 18000, and 30k is 3k after 27000. The 5k/10k dip and the 20k/30k rise therefore partly track reset recovery, not step count alone.

Convergence CSV/PNG: `eval/curves/train_curve.csv` and `eval/curves/train_curve.png`. The single-frame loss is noisy; it is not used for model selection.

## 6. Evaluation protocol

`scripts/off_q1_eval.py` loaded each PLY into the frozen `GaussianModel` and rendered with the frozen renderer, black background, `scaling_modifier=1`, expected-depth setting. All nodes use the same cameras and the same renders for the groups.

- fixed40: 40 held-out identities, authoritative frozen ATS w2c and K; GT from the frozen evaluation images.
- background: `NOT(frozen A2 person mask)`; Person16 is the fixed ordinal list `[1,3,8,9,10,14,15,16,21,22,23,28,29,33,34,35]`; the remaining 24 are fixed40 images without a detected person (“检测未见人物子集”). The groups are not reselected from this round’s scores.
- legacy SSIM: A2/A3 centre-only background operator; strict SSIM: background eroded 5 px so every 11×11 window lies outside the person domain.
- fit40: the frozen 40 uniformly sampled train identities; fitting diagnostic only.
- Outputs: 320 per-image rows (4 nodes × 80), 1,280 PNGs (render/GT/diff/person mask), `per_image.csv`, `summary.json`, `node_table.csv`, `group_table.csv`.

Evaluation wall time was **30.7 s** (internal 29.0 s), well inside the 30-minute limit. No evaluation failure, no extra render beyond fixed40+fit40, no test-based selection.

## 7. Results

All PSNR values are per-image means in dB; pooled values are in `eval/summary.json`. TB-1 is the reviewed `gs_a6` Q_clean endpoint, not a new render.

| node | n Gauss | fixed40 full | fixed40 bg | legacy SSIM | strict SSIM | Person16 full / bg | remaining24 full / bg | fit40 full |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 396,798 | 17.788 | 18.536 | 0.6243 | 0.6258 | 16.430 / 18.301 | 18.693 / 18.693 | 17.356 |
| 10k | 397,167 | 17.739 | 18.426 | 0.6220 | 0.6235 | 16.194 / 17.911 | 18.769 / 18.769 | 17.680 |
| 20k | 397,512 | 19.204 | 20.196 | 0.6647 | 0.6662 | 17.319 / 19.799 | 20.461 / 20.461 | 18.890 |
| **30k** | 397,512 | **19.441** | **20.386** | **0.6695** | **0.6712** | **17.512 / 19.872** | **20.728 / 20.728** | **19.032** |
| TB-1 | — | 17.862 | 19.068 | 0.6163 | 0.6173 | 16.064 / 19.079 | 19.061 / 19.061 | — |

At 30k the pooled fixed40 values are 18.634 full / 19.874 background; TB-1 pooled is 17.218 / 18.788.

### 7.1 Main comparison: 30k − TB-1 fixed40

| metric | 30k OFF-Q1 | TB-1 | delta |
|---|---:|---:|---:|
| full PSNR mean | 19.4415 | 17.8622 | **+1.5793 dB** |
| background PSNR mean | 20.3855 | 19.0685 | **+1.3171 dB** |
| full SSIM mean | 0.6658 | 0.6126 | **+0.0532** |
| legacy background SSIM | 0.6695 | 0.6163 | **+0.0532** |
| strict background SSIM | 0.6712 | 0.6173 | **+0.0540** |
| full pooled PSNR | 18.6337 | 17.2181 | +1.4157 dB |
| background pooled PSNR | 19.8741 | 18.7875 | +1.0866 dB |

Paired per-image full-frame deltas at 30k: **35/40 wins, 5/40 losses**, mean +1.579 dB, paired sample SD **1.787 dB**, median +1.067 dB. Background wins are 31/40 (9 losses); strict SSIM wins are 35/40.

The gain is not uniform. Worst full-frame deltas: ordinal 1 **−3.305 dB** (18.771 vs 22.076; background −3.471), ordinal 7 −0.962, ordinal 27 −0.618, ordinal 30 −0.532, ordinal 28 −0.472. Best: ordinal 36 **+6.810 dB** (25.920 vs 19.110), ordinal 31 +4.631, 17 +4.269, 18 +3.636, 34 +3.198. `eval/fixed40_delta_vs_tb1_30k.csv` and `eval/compare_tb1.json` contain all rows.

### 7.2 Groups

At 30k:

- Person16: full 17.512 vs TB-1 16.064 (**+1.448**), background 19.872 vs 19.079 (**+0.793**), strict 0.6439 vs 0.5800 (**+0.0639**); 14/16 full wins.
- Remaining 24 (“检测未见人物子集”): full/background 20.728 vs 19.061 (**+1.667**), strict 0.6894 vs 0.6421 (**+0.0473**); 21/24 full wins.

The 24-image group is a fixed descriptive subset, not a strict static ground truth and not a separate ghosting metric.

### 7.3 Visual check

The numeric gains coexist with a clearly soft reconstruction, but the visual direction is mixed rather than uniformly improved:

- Positive low-frequency structure: `eval/renders/node_030000/fixed_36_render.png` has the largest numeric gain (+6.810 dB); the Reviewer’s independent sharpness audit records that TB-1 had a large hole/geometry loss there (Laplacian variance 12.2), while OFF-Q1 reconstructs the background structure (PSNR 25.92), so low-frequency geometry/color improves.
- Negative high-frequency texture: `eval/renders/node_030000/fixed_01_render.png` is visibly blurred and loses the box/person-edge structure present in `fixed_01_gt.png` and in TB-1’s render; it is the worst full-frame loss (−3.305 dB). The Reviewer’s audit records OFF-Q1 Laplacian variance 55.8 vs GT 609.2 and TB-1 283.5 there.
- Global sharpness: the Reviewer’s 12-image sample reports GT variance ~300–900, TB-1 ~180–360, and OFF-Q1 mostly **13–90**; even frames with +3–4 dB have less than about one-fifth of GT’s Laplacian variance.

Thus strict SSIM improves in aggregate on 35/40 frames, but that is **not 40/40 visual success**. The contract’s visual-same-direction clause is best read as **PARTIAL**: low-frequency structure and gross artifacts improve, while high-frequency texture is softened and 5 frames worsen. The result should not be described as a sharper reconstruction merely because PSNR/SSIM are higher. Reviewer evidence: `docs/stage_sota/off_q1_review.md` §3.3 and `output/stage_sota/off_q1/review/visual_sharpness_audit.json`.

## 8. Differences from TB-1

| dimension | TB-1 online | OFF-Q1 |
|---|---|---|
| data | online 140 s admitted stream | all 2,429 valid train identities in `[0,140)` |
| initialization | online first cloud / streamed extension | all-period LiDAR union, 451,286 dedup → 200k seed |
| updates | ~4.5k effective events in the reviewed seed | **30,000** optimizer updates |
| epochs | online stream | 30,000 / 2,429 ≈ **12.35 epochs** |
| losses | production online pipeline | **RGB + normal loss (active `iteration > 7000`, weight 0.05)**; no online LiDAR depth loss, ROI dynamic mask, S1 step-scale limit, or incremental cloud stream |
| reset | online schedule (online reset 4800, not inherited) | 0.10 every 3000, 3000…27000 |
| held-out eval | fixed40 | same fixed40 manifests/K/poses |
| selection | no test selection | no test selection |

The large gain therefore cannot be attributed to step count alone. It also cannot be read as “offline data is the upper bound”. The 12.35-epoch budget is a budget statistic, not proof of underfitting; cap saturation is an observed capacity fact, not proof of a quality bottleneck; pose/exposure error, all-period dynamic residue, normal regularization, and the reset transient are candidate contributors/hypotheses that this arm did not ablate.

## 9. N2 three-seed absolute endpoint context

These are the accepted TB-N2 `lidar_normal` endpoints (online 140 s protocol), not paired with OFF-Q1:

| TB-N2 seed | fixed40 full | fixed40 background | strict SSIM |
|---:|---:|---:|---:|
| 1 | 17.588 | 18.784 | 0.6021 |
| 2 | 17.811 | 19.056 | 0.6165 |
| 3 | 17.611 | 18.760 | 0.5965 |

OFF-Q1 30k is +1.63 to +1.85 dB full and +1.33 to +1.63 dB background above these three absolute endpoints, but the protocols differ. This is background context, not a causal estimate of the offline/online difference.

## 10. Verdict against §23 criteria

- **Absolute target full-frame ≥21 dB: FAIL.** 30k = 19.4415 dB; shortfall **1.5585 dB**.
- **Relative potential ≥ +1 dB over TB-1: PASS (numeric).** +1.5793 dB full; +1.3171 dB background.
- **Strict SSIM: PASS (numeric).** +0.0540; 35/40 wins.
- **Visual same-direction: PARTIAL.** Low-frequency structure/gross artifacts improve on many frames, high-frequency texture softens globally, and 5/40 frames are worse (worst −3.305 dB). The original gate did not require 40/40 visual wins; 35/40 is evidence of partial, not uniform, improvement.

Therefore the Planner conclusion is **“数值潜力成立，视觉部分改善，绝对目标未达”**. This does **not** adopt a single `CONFIRMED` label that would override the Reviewer’s visual `PARTIAL` finding. The numeric gain is real under this fixed protocol, but it is not a target-reaching, visually uniform win. No result here identifies a data-inherent upper bound, and no high result can be attributed to step count alone.

## 11. Integrity and hash discipline

**Disclosure of the earlier hash violation:** the earlier CPU preparation/gate performed extra image MD5+SHA-256 checks (2,429 train images, fixed40 images, manifests) beyond the latest “do not add new hashes” instruction. In addition, this round added a source/config freeze hash before training. **No user or AUDIT-08 authorization exempted image, source, or config hashing.** All of these are disclosed as unauthorized new-hash additions. The historical evidence (`inputs/prepare_stats.json`, `cpu_gate/cpu_gate.json`, `source/frozen_source_sha256.json`) was **not deleted or rewritten**; the freeze record remains only as a run-integrity artifact and is not claimed as authorized.

This round:

- did not re-open the bag, did not re-run the CPU gate, and did not add another image/manifest/input hash pass;
- removed the newly proposed manifest/LiDAR and snapshot-file hashes from the run metadata, leaving the already-existing `prepare_stats.json` values as the input record;
- the evaluation script loads images/manifests by path and does not hash them;
- this correction adds no new hash.

The existing source-freeze record was checked after training/evaluation: same 71-file set and same combined SHA-256 as before launch. That check reuses the already-created record; it is not an authorization for the original hashing. No source file changed during the run. The report itself is a new deliverable and is not part of the frozen source.

## 12. Artifacts

| artifact | path |
|---|---|
| training summary | `output/stage_sota/off_q1/runs/off_q1_seed1/train_summary.json` |
| training logs | `.../train_log.jsonl`, `cap_events.jsonl`, `reset_events.jsonl` |
| snapshots (PLY + full capture `.pth`) | `.../snapshots/iter_005000.*`, `010000`, `020000`, `030000` |
| N1 stats | `.../n1_birth_stats.json` |
| source freeze | `output/stage_sota/off_q1/source/frozen_source_sha256.json` |
| CPU gate | `output/stage_sota/off_q1/cpu_gate/cpu_gate.json` |
| prepared inputs | `output/stage_sota/off_q1/inputs/` |
| evaluation summary | `output/stage_sota/off_q1/eval/summary.json` |
| per-image CSV | `output/stage_sota/off_q1/eval/per_image.csv` (320 rows) |
| node/group tables | `.../eval/node_table.csv`, `.../eval/group_table.csv` |
| TB-1 comparison | `.../eval/compare_tb1.json`, `.../eval/fixed40_delta_vs_tb1_30k.csv` |
| renders | `.../eval/renders/node_005000|010000|020000|030000/` (1,280 PNG) |
| curves | `.../eval/curves/train_curve.csv`, `train_curve.png` |
| run guard | `.../runs/off_q1_seed1/guard/launch.json`, `train_exit_code.txt` |

Reproduction commands (already executed; do not rerun this attempt):

```bash
cd output/stage_sota/off_q1/source/repo
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q1_train.py \
  --out-dir /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/off_q1_eval.py \
  --run-dir  /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1 \
  --out-dir  /home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/eval
```

## 13. Limitations and next handoff

- 30,000 updates over 2,429 images is **12.35 epochs**, a fixed-budget statistic. This is consistent with the observed softness but does **not by itself prove underfitting** or a convergence ceiling; a longer-step or LR-schedule control was not run.
- The 400k cap is saturated (397,512 final; 109 cap-hit events; large omitted candidate counts). This is a capacity fact; whether higher capacity would improve quality rather than add low-contribution or dynamic-residue points is **not established**.
- The first post-reset densify at 3100 recorded a **96,011-point opacity prune** after the 0.10 reset. This is a transient-pruning fact, not proof that the removed points were useful geometry or that the prune caused the softness; point-level utility tracking and reset/retention counterfactuals are still needed. Future work may evaluate a paired lower reset/cull (candidate only; not run here).
- The all-period LiDAR prior can contain dynamic residue; RGB training is unmasked and may fit people. These are hypotheses/limitations, not measured causal effects. Person16/remaining24 are descriptive groups, not a strict static truth.
- The 40-image eval set and 320×240 resolution are finite; no external baseline, 640×480, cross-sequence, or original-author reproduction is claimed.

Handoff: **Gemini strict review is complete; return to Planner for the agreed Planner/Sonnet/Gemini three-way brainstorming.** The Coder did not dispatch agents, did not rerun the arm, and did not change code, metrics, plan, or existing raw data during this correction.

## 14. Post-review correction log

Applied after `docs/stage_sota/off_q1_review.md`; this correction changed **report/summary text only**. No GPU run, no new render, no code change, no new test, no new hash, no `plan.md` change, and no raw metric rewrite.

| location | correction |
|---|---|
| header verdict (line 7) | replaced `target_not_met_mixed` with `numeric_potential_supported_visual_partial_target_not_met`; unified wording **“数值潜力成立，视觉部分改善，绝对目标未达”**; stated that 96,011 is a transient-pruning fact with unverified causality |
| header status / §13 handoff | recorded Gemini review as complete; Planner brainstorming is next |
| §3 source-freeze paragraph | removed the unauthorized source-freeze authorization claim; image/source/config hashes are now all disclosed as unauthorized new-hash additions, with evidence retained |
| §4 reset caveat | kept the 96,011-point deletion as a recorded fact; removed “contradicted”/“one reason for softness” causal language; marked erroneous deletion and softness causation as unverified hypotheses |
| §5 point-count paragraph | kept 400k saturation as a capacity fact; added that higher-cap quality benefit is not tested |
| §7.3 visual check | changed from “clearly soft/underfit” to **PARTIAL**: low-frequency structure/gross-artifact improvement plus global high-frequency texture softening; retained 35/40, not 40/40; cited Reviewer Laplacian-variance audit |
| §8 losses row | corrected `RGB only` to **RGB + normal loss (active `iteration > 7000`, weight 0.05)** |
| §8 interpretation paragraph | changed 12.35 epochs / cap saturation from implied causes to budget/capacity facts and unverified hypotheses |
| §10 verdict | separated **absolute target FAIL** from **numeric potential PASS** and **strict PASS**; visual = **PARTIAL**; explicitly did not use a single `CONFIRMED` label to override the Reviewer’s visual `PARTIAL` |
| §11 hash discipline | removed the earlier authorization framing; all image/source/config hashes are disclosed as unauthorized; no evidence deleted; no new hash in this correction |
| §13 limitations | reframed 12.35 epochs, cap 109 hits, and 96k reset prune as facts/hypotheses, not automatic proof of underfitting, quality bottleneck, erroneous deletion, or softening cause |
| `eval/summary.json`, `eval/eval_run.json` | added the same `post_review_conclusion` text/label; numeric metrics, per-image rows, and raw logs were not changed |

The numeric tables and `eval/*.json`/`eval/*.csv` metric values are unchanged; only the conclusion/interpretation text, the added derived-summary conclusion fields, and the §8 loss description were corrected.
