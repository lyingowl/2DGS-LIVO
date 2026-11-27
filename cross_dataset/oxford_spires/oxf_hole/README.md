# OXF-HOLE — CPU attribution of near-black predictions (G7)

Approved preregistration: `docs/graduation/oxf_hole_prereg.md` (Card C / `OXF-HOLE`).

## Scope & Constraints

* Read-only CPU diagnostic on the frozen `OXF-ENTRY` terminal checkpoint (`terminal_004450.pth`), 128 frozen PNG predictions (`eval_o2/renders/`), official processed GT & per-frame K (`manifest_official_cam0_128.json`), reviewed Sim3 (`references.json`), and 87 admitted training cameras (`admitted_train.json`, `eval_o2/admitted_depth/`).
* No GPU/CUDA, no ROS, no network/downloads, no package installation, no core repository edits, no parameter/background tuning.

## Files

* `cpu_surfel_rasterizer.cpp` — C++17 + OpenMP CPU mirror of the frozen `submodules/diff-surfel-rasterization/cuda_rasterizer/forward.cu` forward pass (projection, dual-visible normal check, 3-sigma AABB, low-pass filter, `alpha >= 1/255` effective contribution cutoff, front-to-back tile sorting, `test_T < 0.0001` early termination, SH deg-3 view-dependent color with clamping, and compositing).
* `cpu_rasterizer.py` — on-demand `g++` builder + `ctypes` wrapper and CPU-only checkpoint/camera loader.
* `oxf_hole_diagnostics.py` — sample-first cost check (`--sample-only`) and full 128-frame evaluation writing `output/cross_dataset/oxford_spires/diagnostics/oxf_hole/`.
* `tests/test_oxf_hole.py` — analytic rasterizer unit tests and classification/gate/verdict unit tests.

## Commands

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_hole/tests/test_oxf_hole.py
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_hole/oxf_hole_diagnostics.py --sample-only
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_hole/oxf_hole_diagnostics.py --budget-sec 1800
```
