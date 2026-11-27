# Architect Checkpoint — DENS-G1

- **Task / Experiment ID**: `DENS-G1` (Phase 2 Round 3, `G16` / Module G standalone implementation & 5-arm frozen Oxford/D01 benchmark)
- **Landing Note**: [dens_g1_landing.md](dens_g1_landing.md)
- **Pre-registration**: [dens_g1_prereg.md](../graduation/dens_g1_prereg.md)
- **Report**: [dens_g1_report.md](../graduation/dens_g1_report.md)
- **Verdict**: **`ok`** (zero core SLAM edits; `train_slam.py` net growth `0`; AST max function length in `utils/dens_adaptive.py` = `61` lines `<= 150`; `0` new CLI flags; test script named strictly `scripts/dens_g1_test.py`)

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 382, 'tests': 92, 'runners': 19} utils modules 43
```

| File / Metric | Landing Baseline (`2026-11-24`) | Close Checkpoint | Delta | Budget Rule Status |
| --- | --- | --- | ---: | --- |
| `train_slam.py` lines / longest fn / flags | `7339` / `3109` / `241` | `7339` / `3109` / `241` | `0` / `0` / `0` | PASS (0 net growth) |
| `ros_bridge.py` lines | `1319` | `1319` | `0` | PASS |
| `replay_bridge.py` lines | `967` | `967` | `0` | PASS |
| `scene/__init__.py` lines | `2201` | `2201` | `0` | PASS |
| `scene/gaussian_model.py` lines | `1285` | `1285` | `0` | PASS |
| `gaussian_renderer/__init__.py` lines | `286` | `286` | `0` | PASS |
| `output/stage_sota/gs_a6/source/repo` | frozen TB-1 | untouched | `0` | PASS |
| `utils/*.py` modules | `42` | `43` (`+utils/dens_adaptive.py`) | `+1` | Longest fn = `61` lines (`<= 150`) |
| `scripts/` entries | `381` | `382` (`+scripts/dens_g1_test.py`) | `+1` | `<id>_*` rule compliant |

## 2. New CLI Flags & Lifecycle

- **New CLI flags**: `None` (`flags = 241 -> 241`).

## 3. Dead / Duplicated Code Audit & Design Notes

- [utils/dens_adaptive.py](../../utils/dens_adaptive.py) uses SciPy `cKDTree` (`workers=4`) and vectorized `einsum`/`eigh` for local geometry/curvature estimation (`max_fn_len = 61`), preserves strict `RLock` thread safety on `DelayedFusionBuffer` and `OcclusionReleaseTracker`, and keeps `torch.load` strictly confined to the read-only benchmark script `run_dens_g1_bench.py`.
- For `DENS-G2` online GPU integration: map CUDA tensors (`_xyz`, `_scaling`, `_opacity`, gradients, camera matrices) to existing `scene/gaussian_model.py` `extend_xyz`, `densify_and_prune`, and `_merge_close_points_impl` behind explicit `[DENS-G2, experimental]` flags (`total_n` budget cap / visibility counter maintenance will require a dedicated `DENS-G2` Architect landing note).

## 4. `REV-DENS-G1` Errata & Pre-Wiring Action Items (`DENS-G2`)

All 4 non-blocking errata from independent audit [dens_g1_review.md](../graduation/dens_g1_review.md) (`54068810-5696-4c64-9bbf-7895163dfb4b`, `ACCEPT WITH ERRATA`) are closed or gated prior to `DENS-G2`:
1. **Unoriented PCA normals in 20k merge audit (`utils/dens_adaptive.py:94-96, 372-378`, `run_dens_g1_bench.py:320`)**: Disclosed in `dens_g1_report.md` §3.3 alongside sign-aligned sensitivity (`D01`: `325 (34) / 1,154 / 298`; `OXF`: `18 (5) / 613 / 214`); `DENS-G2` wiring must supply quaternion-oriented surfel normals from `GaussianModel` or sign-align normals per group.
2. **Borderline-credibility triggers (`3,983` triggers with `0.55 <= mean_cred < 0.65`)**: Disclosed exact `66,005 = 2,579 out_fov + 1,624 dyn_cone (<0.55) + 3,983 borderline [0.55, 0.65) + 57,819 admitted (>=0.65)` partition (`93.56%` of `61,802` static-FoV triggers retained) in `dens_g1_report.md` §1 & §3.3.
3. **Exact rounding & latency notes**: Updated Oxford `E_bound` reduction in `dens_g1_report.md` to exact float `-12.0944%` (`-12.09%`), renamed table column header `k16 r>=0.15m` -> `k16 r>=0.1499m`, and noted `init_scales_2k` `mean = 10.06 ms, P95 = 15.013 ms`.
4. **Pre-`DENS-G2` edge-case & concurrency hardening (`utils/dens_adaptive.py:72-75, 307-343, 429-441`)**:
   - Guard `n == 1` in `estimate_local_geometry_knn` (`if n <= 1: return fallback` before calling `kd.query(k=k_eff+1)`);
   - Deduplicate per-frame voxel increments inside `DelayedFusionBuffer.step` and compute `buf_size = len(self._entries)` inside `with self._lock:`;
   - Index `OcclusionReleaseTracker` by warp-aligned pixels or persistent spatial voxels/surfel IDs under camera motion.
