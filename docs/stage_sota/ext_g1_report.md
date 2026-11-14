# EXT-G1 report: official 3DGS same-data external baseline

Date: 2026-11-10 (training 06:56:40–07:15:16 UTC; final evaluation 07:15 UTC)
Contract: `plan.md` §25, AUDIT-10 approved
Experiment root: `output/stage_sota/ext_g1/`
Status: **single official uncapped attempt completed; 30k fixed endpoint; four-node Q1-equivalent evaluation completed; no OOM and no cap fallback; independent review returned `ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`**
Verdict: **`external_reference_obtained_camera_aligned`** — the official 3DGS implementation trained on the frozen OFF-Q1 train split (2,429 frames, all test identities excluded) and reached **20.2259 dB** fixed40 full-frame PSNR, **21.0411 dB** background PSNR and **0.69389** strict background SSIM at 30k. Relative to OFF-Q1 at the same 30k endpoint this is **+0.7844 dB** full-frame, **+0.6555 dB** background and **+0.02268** strict SSIM; 31/40, 32/40 and 31/40 fixed40 frames win respectively. The 21 dB full-frame target was **not** reached (20.2259 dB), although background PSNR exceeded 21 dB. This is an external-implementation reference, not an original-author reproduction, not a controlled architecture ablation, and not a statistical-significance claim.
Review outcome: `docs/stage_sota/ext_g1_review.md` — **`ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`**. The external reference is accepted; DEF-01 (29,999 vs the contract's 30,000 effective updates), DEF-02 (test-scoring wording), DEF-03 (in-memory mask SHA-256), DEF-04 (unverified 20-point fallback test) and the capacity/schedule confounders remain as recorded below. No scientific source change and no rerender were performed for this errata.

---

## 1. Contract, scope and guard

- One scientific attempt only, seed 1, from scratch, the official 30,000-iteration schedule. **DEVIATION DEF-01:** the locked `train.py` performs optimizer steps only for iterations 1..29,999 (`if iteration < opt.iterations`), so the contract's literal 30,000 effective updates were not reached; the effect of the missing terminal step was not measured and must not be described as floating-point noise. No rerun was performed. No extra arm, probe, sweep, continuation, reduced-resolution retry or best-node selection.
- Before launch, `ps` and the run tree were checked: no prior EXT-G1 training process or attempt artifact existed.
- Guard `run/ext_g1_seed1_nocap/guard/launch.json`: `attempt=1`, `cap=0`, `state=completed`, PID 106343, started `2026-11-10T06:56:40Z`, finished `2026-11-10T07:15:16Z`.
- `guard/exit.json`: `exit_code=0`, `oom=false`, `wall_sec=1116.435`, `last_iteration=30000`.
- No CUDA OOM occurred. The approved one-time `cap=400000` fallback was **not started**; no run-B directory or OOM model exists.
- No test evaluation ran during training: `train_stdout_stderr.log` contains **0** occurrences of `Evaluating test` / `Evaluating train`. The effective `--test_iterations` was set beyond 30k.
- Training was not rerun. The first render/score invocation failed on an **adapter mask-indexing bug** (a fixed40 mask dict was iterated as keys); only evaluation was rerun after the fix. The trained model, snapshots and optimizer state were untouched. This is recorded in `eval/eval_exit.json`.
- No `plan.md`, `plan_history*`, `paper_evidence*` or frozen OFF-Q1/Q2 evidence was edited. No subagent and no web-browsing tool was used. Gaussian-LIC was recorded only, not run. OFF-Q2 remains sealed; no OFF-Q3 was started.

## 2. Official source lock, license and environment isolation

| item | value |
|---|---|
| upstream | `https://github.com/graphdeco-inria/gaussian-splatting` |
| locked commit | `54c035f7834b564019656c3e3fcc3646292f727d` (2024-10-30) |
| `submodules/diff-gaussian-rasterization` | `9c5c2028f6fbee2be239bc4c9421ff894fe4fbe0` |
| `submodules/simple-knn` | `86710c2d4b46680c02301765dd79e465819c8f19` |
| `submodules/fused-ssim` | `1272e21a282342e89537159e4bad508b19b34157` (not installed; see §9) |
| `SIBR_viewers` | `d8856f60c5384cc1975439193bb627d77d917d77` (not used) |
| license | `LICENSE.md`, Inria/MPII Gaussian-Splatting License: free for non-commercial research and evaluation use; redistribution requires license/citation; no commercial use without permission |
| source diff | `patches/ext_g1_core.patch` (Python-only; no CUDA source changed) |
| source record | `source/version.json` |

The environment is project-internal and isolated:

```text
/home/zcyf/anaconda3/envs/gs_env/bin/python -m venv --system-site-packages \
    output/stage_sota/ext_g1/env/venv
```

`torch 2.7.1+cu118` (CUDA 11.8, RTX 3060 Laptop 6 GB) is reused from `gs_env`; only `diff-gaussian-rasterization`, `simple-knn`, `ninja`, `setuptools` and `wheel` were installed into the venv. `gs_env` site-packages, the existing `diff-surfel-rasterization` and the project `simple_knn` install were not modified. Module-origin checks confirm `simple_knn._C` and `diff_gaussian_rasterization` resolve inside the venv. No sudo, system setting, or `gs_env` write occurred.

The adapter source diff changes only:

1. `utils/graphics_utils.getProjectionMatrix(..., intrinsics=None)` — full-K projection matrix, original symmetric-FoV path unchanged when `intrinsics=None`;
2. `scene/cameras.Camera` — accepts and stores `intrinsics`, passes it to the projection matrix;
3. `scene/dataset_readers.readColmapCameras` — keeps PINHOLE `cx,cy`; `readColmapSceneInfo` reads the exact-float 200k sidecar;
4. `utils/camera_utils.loadCam` — forwards `intrinsics`;
5. `train.py` — seed from `EXT_G1_SEED` and optional JSONL instrumentation.

No optimisation formula, learning rate, densification, reset or cull rule was edited.

## 3. Data export and CPU gate

Input root: `output/stage_sota/off_q1/inputs/`. Export: `output/stage_sota/ext_g1/dataset/colmap/`.

| item | value |
|---|---:|
| train identities exported | **2,429** |
| fixed40 identities | 40 (not written into the dataset) |
| fit40 identities | 40 (train subset, diagnostic only) |
| test identities excluded | **all 387**; 368 under 140 s explicitly listed |
| image size / background | 320×240 / black |
| initial points | **200,000**, original `lidar_union.npz` order |
| camera model | COLMAP `PINHOLE`, full K `fx=303.89886474609`, `fy=303.917633066405`, `cx=164.39886474609`, `cy=122.76660919189` |
| poses | frozen OFF-Q1 `w2c`, including the 7 recorded nearest-ATS-odom fallbacks; no new SfM, no normalisation |

The official reader was exercised directly (`scene.dataset_readers.readColmapSceneInfo`, `eval=False`): **2,429 train / 0 test**, names exactly equal to the train manifest, no fixed40 image present, and no `test.txt` split.

**CPU gate: 30/30 passed** (`cpu_gate/cpu_gate.json`).

| check | result |
|---|---|
| pose R / t / camera-centre roundtrip | max 4.60e-7 / 0.0 / 2.35e-6 (source `w2c` rotations are float32-derived; tolerance 1e-5) |
| official reader `w2c` reconstruction | max 4.90e-7 |
| full-K centre/edge reprojection | max **2.93e-14 px** (< 1e-4) |
| official torch projection matrix vs full-K matrix | max 4.78e-8 |
| visible-point positive-depth samples | min 28.0%, max 71.75% of the 2,000 sampled points in front of sampled cameras |
| 200k xyz / colour order and float | max **0.0** / **0.0** (< 1e-6) |
| thin scorer vs frozen OFF-Q1 functions | max **0.0** (< 1e-6) |

The exact-float `sparse/0/init_points.npz` sidecar is used because the stock official PLY path stores colours as `uint8` (up to 1/510 quantisation) and would fail the approved `<1e-6` colour gate. `GaussianModel.create_from_pcd` itself is unchanged: RGB2SH colour, simple-knn log-distance scale, identity quaternion, `inverse_sigmoid(0.1)` opacity.

## 4. Principal-point GPU probe (one shot, zero optimisation)

`probe/probe_result.json`, run once in the final environment:

| item | value |
|---|---:|
| points / depths | 9 synthetic single-Gaussian positions; camera-frame Z = 1, 2.5, 5 |
| expected pixel positions | centre `(cx,cy)` and frame-edge/mid positions |
| max projection residual | **0.000394 px** |
| projection matrix max abs error | 4.78e-8 |
| wall | **0.298 s** (limit 60 s) |
| optimiser steps / backward | 0 / 0 |
| fixed40 GT used | no |
| 2D/3D initial RGB comparison | not performed |

The probe uses the official CUDA rasterizer through the patched `Camera`; it measures the rendered intensity centroid, not just the matrix. Because the residual is far below 0.5 px, the **aligned camera protocol** is used. No CUDA principal-point adaptation was needed, and the result is **not** marked `camera_protocol_limited`. The earlier expectation of a 4.9/3.3 px deviation was not assumed and did not occur after the Python full-K injection.

## 5. Official training configuration actually used

Parsed `cfg_args`:

```text
Namespace(sh_degree=3, source_path='.../dataset/colmap', model_path='.../run/ext_g1_seed1_nocap/model',
          images='images', depths='', resolution=-1, white_background=False, train_test_exp=False,
          data_device='cpu', eval=False)
```

Official defaults actually used (all from the locked `arguments/__init__.py` and training loop):

| group | value |
|---|---|
| iterations / SH | 30,000 / degree 3, one-up at every 1000 |
| position LR | 1.6e-4 → 1.6e-6, delay 0.01, max steps 30,000, scaled by scene radius |
| feature / opacity / scaling / rotation LR | 2.5e-3 / **0.025** / 5e-3 / 1e-3 |
| loss | `0.8·L1 + 0.2·(1−SSIM)`; standard `utils.loss_utils.ssim` |
| densify | 500–15,000, every 100, grad threshold 2e-4, `percent_dense=0.01` |
| cull | min opacity **0.005** (official `train.py` hard-coded value) |
| opacity reset | official schedule: 3k, 6k, 9k, 12k only (reset is inside the densification phase and is skipped at/after 15k) |
| optimizer | official default Adam, `eps=1e-15` |
| background | black, `random_background=False` |
| data device | `cpu` |
| snapshots | 5k, 10k, 20k, 30k; fixed 30k delivery |
| seed | 1 |

Optional enhancements disabled: exposure compensation (`train_test_exp=False`, `use_trained_exp=False`), depth regularisation (no depth input), anti-aliasing (`pipe.antialiasing=False`), random/white background, sparse Adam, and the fused-SSIM acceleration package.

**DEVIATION DEF-01 (step count):** the locked official `train.py` performs optimizer steps for iterations 1..29,999 (`if iteration < opt.iterations`); iteration 30,000 is the official snapshot point. The approved contract's literal "30,000 effective updates" is therefore short by one optimizer step. The effect of this single missing step was **not measured**; it is not established as floating-point noise, and no rerun was performed. The delivered model is the official 30k endpoint.

The official reader computed its own `cameras_extent` = 3.354396 from the same 2,429 train camera centres; this is the official 3DGS scaling rule and differs from Q1's frozen 3.35439577 by 7.1e-7.

No custom cap, S1, ROI, LiDAR loss, normal loss or depth-distortion loss was added. The 200k initial points/colours are shared with Q1, but the parameterisation, birth geometry and optimisation are official 3DGS.

## 6. Resource use and exit

| attempt | status | result |
|---|---|---|
| **official no-cap** | completed, exit 0, no OOM | **delivered** (1,070,521 Gaussians, 30k endpoint) |
| cap=400000 fallback | **not started** (trigger condition never occurred) | no 400k result exists and none is claimed |

| item | value |
|---|---:|
| training wall | **1116.44 s (18.61 min)** |
| training exit | **0** |
| OOM | **false** |
| cap used | **0 (none)** |
| peak total GPU used (nvidia-smi, includes desktop) | **3818 MiB** |
| pre-run GPU baseline | 1233 MiB |
| incremental training peak | ≈ 2585 MiB |
| `torch.cuda.max_memory_allocated` | **1667.09 MiB** |
| `torch.cuda.max_memory_reserved` | **2528.0 MiB** |
| final points | **1,070,521** |
| points at 5k / 10k / 20k / 30k | 723,771 / 820,978 / 1,070,521 / 1,070,521 |
| evaluation wall | render 29.79 s + score 13.45 s ≈ **43.2 s** |

Training used 18.6 min of the 2 h net budget; evaluation used 43 s of the 30 min budget. The 6 GB card did **not** hit OOM even at 1.07M Gaussians because the scene is 320×240 and images are kept on CPU. The official no-cap run therefore remains the delivered run; the `cap=400000` fallback is **not applicable and was not started**, and no resource-limited 400k result is reported as if it existed.

The fallback cap logic was exercised once in a temporary 20-point, `cap=25`, zero-optimisation in-session check. **DEF-04 / UNVERIFIED:** no persistent test script, independent run log, or device-allocation record was retained, so whether it actually executed on GPU is **not established**; this report does not assert GPU execution and does not fabricate a device record. The only available evidence is the earlier in-session record summarized here: requested net increase 20, budget 5, kept 5, final count 25. The check produced no persisted model, the official 30k run never triggered the fallback, and the formal model is unaffected.

## 7. Evaluation protocol

- Nodes: 5k / 10k / 20k / 30k. Final delivery is the unique 30k model; no best-node selection.
- fixed40: 40 authoritative holdout poses and images, disjoint from training.
- fit40: 40 train identities, a fitting diagnostic only, not a generalisation set.
- Person16 and the remaining 24 reuse the same fixed40 renders; no separate render pass.
- Background: black. Renders are float CHW arrays scored before PNG quantisation, matching Q1's float-tensor protocol; PNGs are visual evidence only.
- Metrics: per-image full / background / person PSNR from all-RGB-element MSE, full-image SSIM, and background legacy/strict SSIM with the frozen A2 person masks. The thin scorer is numerically identical to the frozen OFF-Q1 helpers (max abs 0.0).
- No test identity participates in training, initialisation, or training camera selection; offline evaluation on the holdout test set (fixed40) is performed post-training as authorized.

## 8. Results

### 8.1 fixed40 and fit40 by node

| node | G1 fixed40 full | Q1 fixed40 full | Δ full | G1 bg | Q1 bg | Δ bg | G1 strict | Q1 strict | Δ strict | G1 fit40 full | Q1 fit40 full | Δ fit40 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 17.8333 | 17.7877 | +0.0456 | 18.3922 | 18.5361 | −0.1439 | 0.62654 | 0.62580 | +0.00075 | 17.4232 | 17.3559 | +0.0673 |
| 10k | 18.4818 | 17.7391 | +0.7427 | 19.2237 | 18.4259 | +0.7978 | 0.64461 | 0.62348 | +0.02113 | 18.3106 | 17.6802 | +0.6303 |
| 20k | 19.4569 | 19.2043 | +0.2526 | 20.2050 | 20.1962 | +0.0088 | 0.67150 | 0.66619 | +0.00531 | 19.3491 | 18.8902 | +0.4589 |
| **30k** | **20.2259** | **19.4415** | **+0.7844** | **21.0411** | **20.3855** | **+0.6555** | **0.69389** | **0.67121** | **+0.02268** | **20.0874** | **19.0316** | **+1.0559** |

At 20k G1 already slightly exceeds the Q1 30k full-frame value (19.4569 vs 19.4415); the fixed 30k endpoint widens the gap.

### 8.2 Per-image Δ at 30k (G1 − Q1)

| split | metric | mean | median | wins | losses | min | max |
|---|---|---:|---:|---:|---:|---:|---:|
| fixed40 | full PSNR | **+0.7844** | +0.6329 | **31/40** | 9/40 | −1.5951 | +3.2727 |
| fixed40 | background PSNR | **+0.6555** | +0.5385 | **32/40** | 8/40 | −1.2345 | +3.2198 |
| fixed40 | strict bg SSIM | **+0.02268** | +0.02074 | **31/40** | 9/40 | −0.05588 | +0.07753 |
| fixed40 | full SSIM | +0.02423 | +0.02485 | 33/40 | 7/40 | −0.05340 | +0.07844 |
| fit40 | full PSNR | **+1.0559** | +0.8905 | **33/40** | 7/40 | −1.8524 | +3.8128 |
| fit40 | strict bg SSIM | +0.03054 | +0.02746 | 36/40 | 4/40 | −0.02358 | +0.08976 |

### 8.3 Group view at 30k

| group | G1 full PSNR | Q1 full PSNR | Δ | G1 bg PSNR | Q1 bg PSNR | G1 strict | Q1 strict |
|---|---:|---:|---:|---:|---:|---:|---:|
| Person16 | 18.7554 | 17.5117 | **+1.2437** | 20.7934 | 19.8718 | 0.66641 | 0.64390 |
| remaining24 | 21.2062 | 20.7280 | **+0.4782** | 21.2062 | 20.7280 | 0.71221 | 0.68942 |
| fit40 | 20.0874 | 19.0316 | **+1.0559** | 21.5384 | 20.7210 | 0.70081 | 0.67027 |

The gain is positive in both Person16 and the remaining 24, so it is not confined to the person-mask subset; fixed40 full-frame remains below 21 dB, while the remaining-24 and Person16 subgroup means are 21.2062 and 18.7554 respectively.

## 9. Deviations, gaps and interpretation limits

1. **fused-SSIM is not installed.** The official `environment.yml` lists `submodules/fused-ssim` as a speed acceleration; the locked standard `utils.loss_utils.ssim` path was used instead. The loss objective is the original `0.8·L1 + 0.2·(1−SSIM)`; this is a speed/deviation note, not a quality-enhancement choice.
2. **Sparse Adam is not exposed** by the built rasterizer. The official default Adam (`optimizer_type=default`) is used, so this does not change the optimisation configuration.
3. **Exposure compensation and depth regularisation are inactive** by construction: `train_test_exp=False`, no depth input; the official exposure parameter exists but is never applied in the render call. Anti-aliasing is off.
4. **Exact-float initial points** are injected through `init_points.npz` to satisfy the approved `<1e-6` colour gate. The stock PLY path would quantise colours to `uint8`; `create_from_pcd` is unchanged.
5. **Camera protocol is aligned, not limited.** The Python full-K injection was validated by the synthetic GPU probe (0.000394 px). No CUDA principal-point adaptation was needed; the official CUDA source is unchanged.
6. **Capacity, schedule and representation are confounded; step count is DEF-01.** 3DGS reached 1,070,521 Gaussians versus Q1's 397,512 surfels. The official reset runs only at 3k/6k/9k/12k (inside the densification phase) whereas Q1 reset at 3k..27k; the official optimizer steps at 1..29,999 whereas Q1 stepped at 1..30,000, which is the literal contract deviation DEF-01 with an untested effect. The result is an external-implementation reference, not a causal attribution to the 3DGS representation alone.
7. **Single seed, one configuration.** No confidence interval, no multi-seed replication, no hyperparameter sweep. A difference below 0.5 dB must not be described as parity; the observed +0.78 dB does not establish a general system ceiling.
8. **Evaluation rerun only.** The first render/score pass failed on an adapter mask bug; training was not rerun and no model evidence changed. See `eval/eval_exit.json`.
9. **DEVIATION DEF-03 — in-memory mask SHA-256.** The report cannot claim "no new hash". `score_renders.py` calls `utils.rgb_metrics.metric_record`, which executes `hashlib.sha256(payload).hexdigest()` on the mask data. Even though the digest is not serialized to disk, the program actively computes a new SHA-256 at runtime, violating the contract's no-new-hash rule; "not written to disk" is not an acceptable defense. The digest does not enter the PSNR/SSIM arithmetic, and no rerender or retest was performed for this errata. The only other persisted hash-like identifiers are the pre-existing `image_md5` identities reused from OFF-Q1. No plan/history/paper_evidence file was modified.
10. **UNVERIFIED DEF-04 — 20-point fallback test.** The 20-point, `cap=25` fallback arithmetic check was a temporary operation: no persistent test script, independent run log, or device-allocation record was retained. The only evidence is the earlier in-session record summarized in §6. Therefore whether it actually executed on GPU is **UNVERIFIED**; this report does not assert GPU execution and does not fabricate a device record. The test produced no persisted model, the 30k run never triggered the fallback, and the formal model is unaffected.

## 10. Artifact index

| artifact | path |
|---|---|
| this report | `docs/stage_sota/ext_g1_report.md` |
| independent review | `docs/stage_sota/ext_g1_review.md` (`ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`) |
| review evidence | `output/stage_sota/ext_g1/review/review_evidence.json` |
| adapter implementation | `external_baselines/` (`export_3dgs.py`, `render_3dgs.py`, `score_renders.py`, `probe_gpu.py`, `train_3dgs.py`, `run_ext_g1.py`, `tests/`) |
| isolated environment | `output/stage_sota/ext_g1/env/venv/` |
| environment record | `output/stage_sota/ext_g1/environment.txt` |
| source lock | `output/stage_sota/ext_g1/source/version.json` |
| adapter source diff | `output/stage_sota/ext_g1/patches/ext_g1_core.patch` |
| official clone | `output/stage_sota/ext_g1/source/gaussian-splatting/` |
| exported dataset | `output/stage_sota/ext_g1/dataset/colmap/` |
| dataset provenance | `output/stage_sota/ext_g1/dataset/colmap/export_manifest.json` |
| frozen/actual config | `output/stage_sota/ext_g1/config/frozen_config.json`, `config/actual_config.json` |
| exact commands | `output/stage_sota/ext_g1/commands.txt` |
| CPU gate | `output/stage_sota/ext_g1/cpu_gate/cpu_gate.json` |
| scorer equivalence | `output/stage_sota/ext_g1/cpu_gate/score_equivalence.json` |
| GPU probe | `output/stage_sota/ext_g1/probe/probe_result.json`, `probe/probe_*.png` |
| guard / exit / resources | `output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/guard/launch.json`, `guard/exit.json` |
| training log | `output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/model/train_log.jsonl` |
| training curve | `output/stage_sota/ext_g1/eval/train_curve.csv` |
| snapshots 5k/10k/20k/30k | `output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/model/point_cloud/iteration_*/point_cloud.ply` |
| evaluation summary | `output/stage_sota/ext_g1/eval/summary.json` |
| per-image metrics | `output/stage_sota/ext_g1/eval/per_image.csv` |
| per-image G1 vs Q1 deltas | `output/stage_sota/ext_g1/eval/per_image_delta_vs_off_q1.csv` |
| render metadata / identity index | `output/stage_sota/ext_g1/eval/render_meta.json`, `eval/identity_index.json` |
| per-node images | `output/stage_sota/ext_g1/eval/renders/node_*/` (render/GT/diff/person-mask PNG + float `.npy`) |
| eval exit record | `output/stage_sota/ext_g1/eval/eval_exit.json` |
| run summary | `output/stage_sota/ext_g1/run/run_ext_g1_summary.json` |
| errata sidecar (current adjudication) | `output/stage_sota/ext_g1/report_errata.json` |

## 11. Handoff

Evidence-boundary note: the six pre-errata records (`config/frozen_config.json`, `config/actual_config.json`, `source/version.json`, `dataset/colmap/export_manifest.json`, `commands.txt`, `cpu_gate/cap_unit_test.json`) were restored to their pre-errata text by reversing only this round's edits. They retain the historical self-assessment, including the blanket "No new hashes or digests were computed" wording; those fields are historical record, not current adjudication. The current adjudication is this report, the derived `run/run_ext_g1_summary.json`, and the independent sidecar `output/stage_sota/ext_g1/report_errata.json`. No scientific value, repository/submodule version ID, timestamp or run event was changed by the restoration.

The independent review (`docs/stage_sota/ext_g1_review.md`) returns **`ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`**: the external reference is accepted, with DEF-01 (29,999 vs the contract's 30,000 effective updates), DEF-02 (test-scoring wording), DEF-03 (in-memory mask SHA-256), DEF-04 (unverified 20-point fallback test) recorded. The +0.78 dB remains an external-implementation reference with capacity/schedule confounders, not pure-representation causality. The official uncapped run completed and is the delivered external reference. No resource-limited 400k version exists and none is claimed. The camera protocol is aligned under the probe, so strict same-camera comparison with Q1 is permitted. No scientific source change, no rerun, and no rerender were performed for this errata. OFF-Q2 remains sealed and no OFF-Q3 was opened. Gaussian-LIC is recorded only and was not run.
