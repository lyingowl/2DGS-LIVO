# Architect checkpoint — OXF-B1-CPU-FIX — 2026-11-19

- **Pre-round landing**: [`docs/arch/oxf_b1_cpu_fix_landing.md`](oxf_b1_cpu_fix_landing.md)
- **Root repository metrics (`python3 research/tools/code_metrics.py`)**:
  - `train_slam.py`: `7339 → 7339` lines, `longest fn training`: `3109 → 3109`, `flags`: `241 → 241`
  - `ros_bridge.py`: `1319 → 1319`, `replay_bridge.py`: `967 → 967`
  - `scene/__init__.py`: `2201 → 2201`, `longest fn _ingest_loop_impl`: `404 → 404`
  - `scripts/` entries: `379 → 379`, `utils` modules: `40 → 40`
- **Isolated workcopy metrics** (built only via [`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py), zero modifications to root repo, frozen `A6`, `integration/source/repo`, or `OXF-GATE`):
  - `oxf_gate` workcopy: `train_slam.py` `8253 → 8253`, `flags` `257 → 257`, `scene/__init__.py` `3113 → 3113` (untouched; `--check` consistent, all 3 suites pass)
  - `oxf_b1` workcopy: `train_slam.py` `8253 → 8253` (+0 lines over `OXF-GATE`), `flags` `257 → 257` (+0 CLI flags over `OXF-GATE`), `scene/__init__.py` `3113 → 3159` (+46 lines for strictly opt-in bypass rejection in `CameraProvider._ingest_loop_impl` and `PointCloudProvider.__init__` / `_oxford_cloud_allowed` / `_process_cloud` / `_process_a4_batch`), `scene/oxf_gate_pose_continuity.py` +5 lines (`bypass_rejected` counter)
- **new flags**: `none` (zero new CLI flags introduced; opt-in gating strictly reuses existing `--oxf_gate_source_continuity [OXF-GATE, experimental]` + `--oxford_split_manifest`)
- **dead/duplicated code found**: none in root repo; `build_b1_workcopy.py` composes cleanly on top of `oxf_gate.build_workcopy.build()` without duplicating the `OXF-GATE` diff rules, and `oxf_b1_workcopy.patch` is verified consistent (`--check` exit `0`). Default-OFF backward compatibility verified against both `test_oxf_gate_continuity.py` (28 checks) and `test_legacy_equivalence.py` (24 checks) with `OXF_GATE_WORKCOPY` explicitly pointed at the assembled B1 workcopy (`verify_b1_cpu_fix.py` + `OXF_GATE_WORKCOPY` direct check, plus `pcp_off._oxford_split_index is None`).
- **verdict**: **`ok`** (zero core root edits, zero `training()` growth, zero new CLI flags, all frozen baselines untouched, all pre-landing safety invariants satisfied)
