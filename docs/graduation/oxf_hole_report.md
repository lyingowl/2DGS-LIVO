# OXF-HOLE — CPU attribution report for near-black predictions (G7)

2026-11-18 UTC · approved card: [oxf_hole_prereg.md](oxf_hole_prereg.md) · intake: [oxf_hole_full_intake.md](oxf_hole_full_intake.md)

Status: **complete / `coverage-dominated`** (`status=measured`, `attributable=true`, both correspondence gates passed, sensitivity verdict identical across all 128 and passing-IoU 125 frames). This diagnostic only explains near-black regions of the frozen `OXF-ENTRY` terminal checkpoint (`terminal_004450.pth`); it is not a quality improvement, a GPU run, or a goal PASS.

## Closure and actual sessions

2026-11-18 UTC: [independent review](oxf_hole_review.md) ACCEPT; registry status `closed`. [Architect checkpoint](../arch/oxf_hole_checkpoint.md): `ok`.

Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。

## Execution record

* Role: Coder (interactive session; no subagents, no git commit, no core edits, no new CLI flags in core files, no package installation, no network, no ROS, no CUDA context; executed with `CUDA_VISIBLE_DEVICES=""`).
* Frozen inputs (read-only):
  * Checkpoint (loaded strictly to CPU via `map_location='cpu'`): `terminal_004450.pth` (`iteration=4450`, `N=423,142` surfels, `active_sh_degree=3`).
  * 128 frozen PNG predictions (`320×240`, black background `[0,0,0]`, `eval_o2/renders/{split}_{uid}.png`).
  * Camera manifest, reviewed train-only `official_to_online` Sim3, and 87 admitted training cameras (`eval_prep/{manifest_official_cam0_128.json, references.json, admitted_train.json}`, `eval_o2/admitted_depth/kf_*.npz`).
* Cost pre-estimation (frozen sample before full run):
  * Sample (`3` admitted + `5` test frames): checkpoint load `0.195 s`, mean render `0.313 s/frame`, estimated 128-frame cost `41.18 s` (well inside the 42 min remaining budget).
  * Full 128-frame run wall time: **`41.78 s`** (128 test renders `35.29 s`, mean `0.276 s/frame`).
  * Total new output size under `output/cross_dataset/oxford_spires/diagnostics/oxf_hole/`: **`528 KiB`** (limit `≤ 100 MiB`).

## Commands (reproducible, CPU-only)

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
  cross_dataset/oxford_spires/oxf_hole/tests/test_oxf_hole.py
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
  cross_dataset/oxford_spires/oxf_hole/oxf_hole_diagnostics.py --sample-only
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
  cross_dataset/oxford_spires/oxf_hole/oxf_hole_diagnostics.py --budget-sec 1800
```

## Correspondence gates

### Gate 1: CPU vs frozen PNG near-black mask (`maxRGB < 8/255`)

| metric | value | threshold / rule | status |
|---|---|---|---|
| Total frozen frames | `128` (`in=23`, `out=105`) | — | — |
| Passing frames (`IoU ≥ 0.80`) | **`125 / 128`** | `≥ 120 / 128` | **PASS** |
| Empty-union frames (excluded, not counted as passing) | `2` (`cam0:1710256714.678258009`, `cam0:1710256876.026369737`) | listed separately | — |
| Non-empty failed frames (`IoU < 0.80`) | `1` (`cam0:1710256705.678379594`: `png_nb=0`, `cpu_nb=1`, `union=1`, `IoU=0.0`) | — | — |
| Non-empty IoU (min / median / mean) | `0.0000` / **`0.9915`** / `0.9758` | — | — |
| Quantised CPU cross-check min non-empty IoU | `0.999931` (`rgb_mean_abs_diff_max = 0.000981`) | auxiliary check | — |

The single non-empty failure (`cam0:1710256705.678379594`) has `0` near-black pixels in the 8-bit PNG and `1` pixel just below `8/255` in float32 CPU output that rounds to `8/255` upon 8-bit quantisation.

### Gate 2: Analytic unit tests & independent admitted-camera alpha cross-check

* Analytic unit tests (`cross_dataset/oxford_spires/oxf_hole/tests/test_oxf_hole.py`): **`8 / 8` PASS** (single-surfel falloff, depth-sorted front-to-back compositing invariance, `α < 1/255` effective contribution cutoff vs tile AABB overlap, `test_T < 0.0001` early stop, `near_n=0.2` cull + `DUAL_VISIABLE` + `rho2d` low-pass filter, SH deg-3 view direction & clamping, off-center `cx=159.5, cy=119.5` pixel centers, and pixel classification / empty-union / verdict rules).
* Admitted training camera alpha cross-check (`A ≥ 0.5` mask IoU vs `eval_o2/admitted_depth/kf_*.npz`, same pose & checkpoint; not substituted for test alpha):

| admitted idx | `uid` | `source_uid` | `ref (A≥0.5) px` | `cpu (A≥0.5) px` | `IoU` (req ≥ 0.90) | `alpha mean |Δ|` | `alpha max |Δ|` | status |
|---|---|---|---|---|---|---|---|---|
| `0` (first) | `0` | `cam0:1710256665.328850535` | `72,408` | `72,408` | **`1.000000`** | `1.07e-7` | `2.96e-5` | **PASS** |
| `43` (middle) | `43` | `cam0:1710256728.528128182` | `76,476` | `76,476` | **`1.000000`** | `2.54e-7` | `5.15e-4` | **PASS** |
| `86` (last) | `86` | `cam0:1710256791.027395847` | `70,053` | `70,053` | **`1.000000`** | `6.86e-7` | `1.38e-3` | **PASS** |

Both Gate 1 and Gate 2 pass; mechanism attribution is therefore **`measured`** (`attributable=true`).

## Main results (pixel-pooled across all 128 frozen PNGs)

Denominator: all `2,690,940` near-black pixels (`maxRGB < 8/255` in frozen PNG, `27.37%` of the `9,830,400` total pixels across 128 frames), partitioned mutually exclusively by the CPU forward pass into:

* **`a`**: no effective projection (`n_eff == 0`, i.e., zero Gaussians pass projection, `depth ≥ 0.2`, and `α ≥ 1/255`)
* **`b`**: effective projection present and `A < 0.5`
* **`c`**: effective projection present and `A ≥ 0.5` (high-opacity near-black proxy)

Note on footprint definition: all `2,092,237` pixels in class `a` still fell inside at least one Gaussian's `16×16` tile 3-sigma AABB (`aabb_overlap_in_class_a_pixels = 2,092,237`), confirming that naive bounding-box overlap would misclassify class `a`; enforcing the rasterizer's actual effective contribution rule (`α ≥ 1/255`) isolates true non-coverage.

### Primary & sensitivity pixel breakdown + SSE vs official processed GT

| group | frames | `nb_png px` (`% area`) | `a` no-proj (`% nb`) | `b` low-A (`% nb`) | `a+b` (`% nb`) | `c` high-A (`% nb`) | `SSE_nb` (`% total SSE`) | `SSE_a` (`% nb SSE`) | `SSE_b` (`% nb SSE`) | `SSE_c` (`% nb SSE`) | rule verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **All 128 (primary)** | `128` | `2,690,940` (`27.37%`) | `2,092,237` (`77.75%`) | `596,723` (`22.18%`) | **`2,688,960` (`99.93%`)** | `1,980` (`0.07%`) | `3,387,120.7` (`80.24%`) | `3,058,609.4` (**`90.30%`**) | `328,032.9` (`9.68%`) | `478.4` (`0.01%`) | **`coverage-dominated`** |
| **Passing-IoU only (sensitivity)** | `125` | `2,690,940` (`28.03%`) | `2,092,237` (`77.75%`) | `596,723` (`22.18%`) | **`2,688,960` (`99.93%`)** | `1,980` (`0.07%`) | `3,387,120.7` (`80.52%`) | `3,058,609.4` (**`90.30%`**) | `328,032.9` (`9.68%`) | `478.4` (`0.01%`) | **`coverage-dominated`** |

* Both "most pixels" (`a+b = 99.93%`, with `a` alone `77.75%`) and "most error" (`SSE_a+b = 99.99%` of near-black SSE, `80.23%` of total 128-frame SSE `4,221,139.0`) belong to missing/low cumulative opacity (`a+b`), not dark opaque surfels (`c = 0.07%` of pixels, `0.01%` of near-black SSE).
* CPU float-RGB SSE cross-check agrees: `SSE_nb_cpu = 3,386,992.3` (`a = 90.30%`, `b = 9.68%`, `c = 0.01%`).
* The 3 excluded frames (`2` empty union, `1` boundary single-pixel failure) contribute `0` near-black PNG pixels, so the primary and Gate-1-passing sensitivity counts on near-black pixels are identical; stability = **stable** (not `mixed/不稳定`).

### Stratification by split (`in23` / `out105`) and nearest admitted training camera distance

| stratum | frames | `nb_png px` (`% area`) | `a` (`% nb`) | `b` (`% nb`) | `a+b` (`% nb`) | `c` (`% nb`) | `SSE_nb` (`% total SSE`) | `SSE_a` (`% nb SSE`) | `SSE_b` (`% nb SSE`) | `SSE_c` (`% nb SSE`) | rule verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `in23` | `23` | `199,434` (`11.29%`) | `161,446` (`80.95%`) | `37,669` (`18.89%`) | `199,115` (`99.84%`) | `319` (`0.16%`) | `279,192.1` (`67.89%`) | `256,788.9` (`91.98%`) | `22,352.2` (`8.01%`) | `51.0` (`0.02%`) | `coverage-dominated` |
| `out105` | `105` | `2,491,506` (`30.90%`) | `1,930,791` (`77.49%`) | `559,054` (`22.44%`) | `2,489,845` (`99.93%`) | `1,661` (`0.07%`) | `3,107,928.7` (`81.58%`) | `2,801,820.5` (`90.15%`) | `305,680.7` (`9.84%`) | `427.4` (`0.01%`) | `coverage-dominated` |
| `d < 2 m` | `18` | `80,669` (`5.84%`) | `72,244` (`89.56%`) | `8,263` (`10.24%`) | `80,507` (`99.80%`) | `162` (`0.20%`) | `217,377.7` (`66.98%`) | `201,709.9` (`92.79%`) | `15,654.1` (`7.20%`) | `13.7` (`0.01%`) | `coverage-dominated` |
| `2 ≤ d < 5 m` | `8` | `105,602` (`17.19%`) | `74,403` (`70.46%`) | `31,186` (`29.53%`) | `105,589` (`99.99%`) | `13` (`0.01%`) | `234,522.9` (`74.61%`) | `187,426.8` (`79.92%`) | `47,093.7` (`20.08%`) | `2.4` (`0.00%`) | `coverage-dominated` |
| `5 ≤ d < 10 m` | `17` | `217,277` (`16.64%`) | `147,793` (`68.02%`) | `68,790` (`31.66%`) | `216,583` (`99.68%`) | `694` (`0.32%`) | `365,968.1` (`68.12%`) | `316,882.7` (`86.59%`) | `48,863.2` (`13.35%`) | `222.2` (`0.06%`) | `coverage-dominated` |
| `d ≥ 10 m` | `85` | `2,287,392` (`35.04%`) | `1,797,797` (`78.60%`) | `488,484` (`21.36%`) | `2,286,281` (`99.95%`) | `1,111` (`0.05%`) | `2,569,252.1` (`84.37%`) | `2,352,590.0` (`91.57%`) | `216,422.0` (`8.42%`) | `240.1` (`0.01%`) | `coverage-dominated` |

Every split (`in23`, `out105`) and every non-empty distance stratum (`<2`, `[2,5)`, `[5,10)`, `>=10` m; no empty groups) is individually `coverage-dominated` (`a+b ≥ 99.68%`), while near-black area grows sharply with distance from the nearest admitted training camera (`5.84%` at `<2 m` to `35.04%` at `≥10 m`, accounting for `84.37%` of total SSE in `≥10 m`).

## Limits

* Explains **only** the near-black regions (`maxRGB < 8/255`) of the frozen checkpoint `terminal_004450.pth` rendered against a black background.
* Non-black pixels (`72.63%` of pixels, `19.76%` of total pooled SSE) and photometric domain differences between raw virtual320 and official processed GT remain outside this card (`OXF-DOMAIN` raw/processed separation remains `not_measured`).
* This result is a diagnostic measurement and does not alter any quality score or training code.

## Code health

`python research/tools/code_metrics.py` confirms core files are untouched: `train_slam.py` `7339` lines / `241` flags (`training()` `3109`), `ros_bridge.py` `1319`, `replay_bridge.py` `967`, `scene/__init__.py` `2201`, `scene/gaussian_model.py` `1285`, `gaussian_renderer/__init__.py` `286`, `scripts/` `379` entries (`92` tests, `19` runners), `utils/` `40` modules.

## Deliverables

* Scripts & tests (`cross_dataset/oxford_spires/oxf_hole/`):
  * `cpu_surfel_rasterizer.cpp`, `cpu_rasterizer.py`, `oxf_hole_diagnostics.py`, `tests/test_oxf_hole.py`, `README.md`
* Outputs (`output/cross_dataset/oxford_spires/diagnostics/oxf_hole/`, total `528 KiB`):
  * `config.json`, `sample_cost.json`, `hole_summary.json`, `correspondence_gate1_per_frame.csv`, `correspondence_gate2_admitted.csv`, `per_frame_counts.csv`, `examples/` (`3` diagnostic strips + `manifest.json`)
* Report: `docs/graduation/oxf_hole_report.md` ([independent review](oxf_hole_review.md) accepted in separate session12764).
