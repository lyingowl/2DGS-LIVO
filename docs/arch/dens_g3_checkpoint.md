# Architect Close Checkpoint — DENS-G3

- **Task / Experiment ID**: `DENS-G3` (Phase A Follow-Up to `DENS-G2`, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Date (UTC)**: 2026-11-27
- **Landing Note**: [dens_g3_landing.md](dens_g3_landing.md)
- **Pre-registration**: [dens_g3_prereg.md](../graduation/dens_g3_prereg.md)
- **Report**: [dens_g3_report.md](../graduation/dens_g3_report.md)
- **Dossier**: [DENS-G3/meta.md](../../research/experiments/closed/DENS-G3/meta.md)
- **Verdict**: **`ok`** (`train_slam.py` shrank **`-29` net lines** `7503 -> 7474` across Phase A joint `CRED-D3`+`DENS-G3`; `training()` untouched at **`3072 <= 3100`** [`0` delta]; `scene/gaussian_model.py` untouched at `1515` / `_merge_close_points_impl=158 <= 169`; `utils/dens_adaptive.py` `max_fn_len=72 <= 150`; `utils/dens_slam_adapter.py` `max_fn_len=85 <= 150`; frozen repos `0` delta). Goal `G16` remains **`open`** (`closed_limited` on Phase A single-seed Oxford).

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

Snapshot verified directly at Phase A close (`2026-11-27`):

```text
train_slam.py                      lines=  7474 flags= 256 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Post-`DENS-G2` (`DEC-055`) | Post-`DENS-G3` (Phase A Close) | Delta | Budget / Invariant | Status |
| --- | ---: | ---: | ---: | --- | --- |
| `train_slam.py` lines | `7503` | **`7474`** | **`-29`** | Net shrinkage (`_build_dens_g2_adapter` `19 -> 7` via `from_args`; `_flush_cred_d2_outputs` `35 -> 14`) | **PASS** |
| `train_slam.py` longest fn `training()` | `3072` | **`3072`** | **`0`** | `<= 3100` (zero growth) | **PASS** |
| `train_slam.py` CLI flags | `254` | **`256`** | `+2` | `+2` default-preserving `[DENS-G3, experimental]` flags (`--dens_g2_r_max_m=0.20`, `--dens_g2_split_grad_ratio=0.0`) | **PASS** |
| `scene/gaussian_model.py` lines / longest fn | `1515` / `158` | **`1515` / `158`** | **`0` / `0`** | `_merge_close_points_impl = 158 <= 169` | **PASS** |
| `ros_bridge.py` / `scene/__init__.py` | `1325` / `2210` | `1325` / `2210` | `0` / `0` | `0` delta | **PASS** |
| `replay_bridge.py` / `gaussian_renderer/__init__.py` | `967` / `286` | `967` / `286` | `0` / `0` | `0` delta | **PASS** |
| Frozen repos (`gs_a6/source/repo`, `oxford_spires/integration/source/repo`, `sched_b2/`) | Frozen | Frozen | `0` | `0` changes (hard invariant) | **PASS** |
| `utils/dens_adaptive.py` max fn length | `72` | **`72`** | `0` | `<= 150`; `0` torch/CUDA/ROS imports | **PASS** |
| `utils/dens_slam_adapter.py` max fn length | `85` | **`85`** | `0` | `<= 150`; `0` torch/CUDA/ROS imports | **PASS** |
| `scripts/dens_g2_test.py` / `scripts/dens_g1_test.py` | `7/7` / `7/7` | **`8/8` / `7/7`** | `+1 test` | Pure-CPU `P95 <= 7.99 ms` (verifier `<= 7.82 ms <= 15.0 ms`) | **PASS** |

---

## 2. Owned Modules & Function-Size Audit

| Path | Phase A Change | Size / Max Fn Length | Verification |
| --- | --- | --- | --- |
| [utils/dens_adaptive.py](../../utils/dens_adaptive.py) | Added `split_require_grad_ratio: float = 0.0` to `DensificationConfig` & gradient-gated `split_trigger` in `select_gated_clone_split_masks` (all existing defaults preserved verbatim) | `max_fn_len = 72 <= 150`; `0` torch/CUDA/ROS imports | `scripts/dens_g1_test.py` **`7/7` PASS** |
| [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) | Added `DensSlamConfig.from_args(args)` reading `dens_g2_r_max_m` & `dens_g2_split_grad_ratio` + positive/non-negative validation | `max_fn_len = 85 <= 150`; `0` torch/CUDA/ROS imports | `scripts/dens_g2_test.py` **`8/8` PASS** |
| [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py) | Added `test_dens_g3_grad_gated_split_and_from_args` pinning `r_max_m=0.50`, `split_require_grad_ratio=0.5`, `from_args` OFF/legacy parity, and negative-value rejection | 8 pure-CPU tests; 4-hook P95 `<= 7.99 ms` | **`8/8` PASS** (`[gate PASS]`) |

---

## 3. CLI Flag Lifecycle Ledger (`[DENS-G3, experimental]`)

Both new flags in `train_slam.py` (`L7411-7414`) preserve exact legacy / `DENS-G2` / `mode='off'` behavior by default and carry `[DENS-G3, experimental]` in `help=`:

1. `--dens_g2_r_max_m` (`type=float`, `default=0.20`, `[DENS-G3, experimental]`) — **`experimental`** (validated at `0.50` on `bg_r2` & `bdg_r2`, recovering `+0.516` to `+0.623 dB` `all128` NVS & `-9.64%` TLS completeness error vs `bg`)
2. `--dens_g2_split_grad_ratio` (`type=float`, `default=0.0`, `[DENS-G3, experimental]`) — **`experimental`** (validated at `0.5`, cutting online splits `-26.0%` on `bg_r2` and `-32.4%` on `bdg_r2` with zero loss of oriented-normal merge protection)

*(All 6 prior `[DENS-G2, experimental]` flags remain default-OFF and `experimental`.)*

---

## 4. Dead / Duplicated Code Audit & Open Technical Debt

- **Dead / duplicated code found**: **Removed** — replacing inline `DensificationConfig`/`DensSlamConfig` boilerplate in `train_slam.py:_build_dens_g2_adapter` with `DensSlamConfig.from_args(slam_args)` eliminated 12 lines of duplicate config parsing (`train_slam.py` net `-29` lines across Phase A).
- **Open items before `G16` graduation**:
  1. **Oxford `in23` mean PSNR gap (`-0.217 dB` `bg_r2`, `-0.367 dB` `bdg_r2` vs `B3a`)**: `bdg_r2` finished `-6.8%` below `593k` cap due to Oxford's `1.43 s` keyframe stride (`q_mean ≈ 0.456` vs `tau_static_densify = 0.55`); calibrating stride-aware `tau_static_densify` (or soft credibility weighting of `grad_base`) is the key remaining lever for `in23` parity.
  2. **Stage 2 M3DGR D01 post-occlusion ghosting (`not_measured`)**: Requires mounting `/media/zcyf/新加卷` or supplying `Dynamic01.bag` to measure dynamic anti-ghosting (`-30%` target).
  3. **Optional `g1_r2` (`B0+G3`) & 3-seed `ABL-DBG` (`G8`/`G17`)**: Deferred to Phase B/C multi-seed factorial matrix.
  4. **Pre-existing `GS-A5` non-RGB `:cloud:` shutdown-drain race**: Still present in frozen `oxf_full_b1_r3` (hit on `bg_r2`; did not hit on `bdg_r2` or `b0_r2_measured`).
