# Architect Checkpoint — DIAG-D

- **Task / Experiment ID**: `DIAG-D` (`G15`, zero-semantic ego-flow residual & $\chi^2$ Mahalanobis diagnostic on D02)
- **Landing Note**: [diag_d_landing.md](diag_d_landing.md)
- **Pre-registration**: [diag_d_prereg.md](../graduation/diag_d_prereg.md)
- **Report**: [diag_d_report.md](../graduation/diag_d_report.md)
- **Gate Verdict**: **PASS — ZERO CORE SLAM MODIFICATIONS**

## 1. Code Health Check (`python3 research/tools/code_metrics.py`)

Measured after `extract_diag_d_fixtures.py` and `run_diag_d.py` (`144.25 s`, exit `0`):

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 379, 'tests': 92, 'runners': 19} utils modules 40
```

| Core File | Landing Baseline | Checkpoint Value | Delta |
| --- | --- | --- | ---: |
| `train_slam.py` | `lines=7339 flags=241 training()=3109` | `lines=7339 flags=241 training()=3109` | `0` |
| `ros_bridge.py` | `lines=1319 flags=0` | `lines=1319 flags=0` | `0` |
| `replay_bridge.py` | `lines=967 flags=0` | `lines=967 flags=0` | `0` |
| `scene/__init__.py` | `lines=2201 flags=0` | `lines=2201 flags=0` | `0` |
| `scene/gaussian_model.py` | `lines=1285 flags=0` | `lines=1285 flags=0` | `0` |
| `gaussian_renderer/__init__.py` | `lines=286 flags=0` | `lines=286 flags=0` | `0` |

## 2. Boundary & Epistemic Verification

- Extraction (`3.778 s`, `/usr/bin/python3`) and evaluation (`144.25 s`, `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python`) ran strictly off-line without ROS master or GPU kernels.
- Zero core SLAM code edits; zero changes to `output/stage_sota/gs_a6/source/repo`; all outputs confined to `output/graduation/diag_d/` (`extract_diag_d_fixtures.py`, `d02_eval_pairs.npz`, `extraction_manifest.json`, `run_diag_d.py`, `diag_d_results.json`, `diag_d_arm_comparison.csv`, `diag_d_frame_metrics.csv`) and `docs/graduation/diag_d_report.md`.
- Strict semantic label isolation enforced by code boundary: `detections.jsonl` `box_masks` / `box_counts` never enter optical flow, ego-projection, Voronoi depth fill, or Mahalanobis covariance computation; only post-hoc evaluation functions touch `box_masks`.
- `detections.jsonl` denominator ambiguity (`160` lines = `84` admitted frames + `76 train_wait` rows) explicitly annotated in `docs/graduation/diag_d_prereg.md` and `docs/graduation/diag_d_report.md`.
