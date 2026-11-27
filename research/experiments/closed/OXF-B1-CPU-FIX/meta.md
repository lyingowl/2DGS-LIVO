# Experiment dossier: OXF-B1-CPU-FIX

- Goal (research/goal_tree.md row): G7 (closes CPU provenance & provider bypass blockers ahead of B1-R1 GPU budget decision)
- Step card: Close FIX replay provenance gaps (full `6,725` KF + `3,743` cloud verification & root-cause attribution of `keyframes/001789.npz` `pub_ns==0` + `pc[340]`/`pc[1021]` color tails), harden B1 opt-in provider bypass gating in an isolated B1 workcopy (zero root/frozen/OXF-GATE edits), verify `10,468`-event real-payload isolation routing & counterexamples, and quantify the `launch->READY->416.807s->save/exit` budget for `B1-R1`.
- Architect: landing note [oxf_b1_cpu_fix_landing.md](../../../../docs/arch/oxf_b1_cpu_fix_landing.md) · close checkpoint [oxf_b1_cpu_fix_checkpoint.md](../../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md) (`ok`)
- Status: closed
- Opened / closed (UTC): 2026-11-19 / 2026-11-19
- Plan section: `plan.md` `#oxf-b1-cpu-fix` · Snapshot before: [plan_history_oxf_b1_cpu_fix_before_20261119.md](../../../archive/plan_history/plan_history_oxf_b1_cpu_fix_before_20261119.md) · Snapshot close: [plan_history_oxf_b1_cpu_fix_close_20261119.md](../../../archive/plan_history/plan_history_oxf_b1_cpu_fix_close_20261119.md)
- Resource class: CPU only (`CUDA_VISIBLE_DEVICES=""`) · Budget / stop rule: `<= 30 min`; zero GPU/CUDA, zero ROS recording, zero edits to core repo / frozen A6 / integration source / OXF-GATE / FIX replay.

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner / Coder / Architect | Antigravity `Gemini 4 Hydrogen (High)` (session `afee8435-edc5-46d5-beef-4b2676d7bc6a`) |
| Reviewer | Independent read-only `research` subagent (`0c6f4c0c-695e-4be9-86fc-3ad23315178c`) |

## Links

- Prereg: [oxf_b1_cpu_fix_prereg.md](../../../../docs/graduation/oxf_b1_cpu_fix_prereg.md)
- Interface (docs/arch): [oxf_b1_cpu_fix_landing.md](../../../../docs/arch/oxf_b1_cpu_fix_landing.md) · [oxf_b1_cpu_fix_checkpoint.md](../../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md)
- Report: [oxf_b1_cpu_fix_report.md](../../../../docs/graduation/oxf_b1_cpu_fix_report.md)
- Review: [oxf_b1_cpu_fix_review.md](../../../../docs/graduation/oxf_b1_cpu_fix_review.md) (`ACCEPT WITH ERRATA` -> 4 errata fixed & re-verified)
- Scripts / patch: [build_b1_workcopy.py](../../../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py), [oxf_b1_workcopy.patch](../../../../cross_dataset/oxford_spires/oxf_full_b1/oxf_b1_workcopy.patch), [verify_fix_full_provenance.py](../../../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py), [verify_b1_cpu_fix.py](../../../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py), [analyze_b1_budget.py](../../../../cross_dataset/oxford_spires/oxf_full_b1/analyze_b1_budget.py)
- Raw output: `output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/` (`full_provenance_summary.json`, `full_provenance_audit.csv`, `tail_clouds_6dof_audit.json`, `b1_cpu_fix_isolation_summary.json`, `b1_budget_breakdown.json`, `candidate_configs/{release_plan_candidate.json,r3_manifest_candidate.json}`)

## Facts / interpretation / unknowns

- **100% keyframe & pointcloud bag provenance closed**: All `6,725/6,725` keyframes match `bag0.bag` byte-for-byte (`max_u8_diff=0`, `heldout_uid_hits=0`); `keyframes/001789.npz` (`cam0:1710256759.177732495`) had `oxford_publication_ns == 0` solely due to C++ publish ordering (`LIVMapper.cpp:1266` before `:1280`) while its UID comes directly from `img_msg.header.stamp`. All `3,743/3,743` pointclouds have `missing_color_source_uid_count=0`, `heldout_color_uid_hits=0`, global median of `median_u8_diff=0.4888 u8`; `pc[340]`, `pc[1021]`, and all `1,385/3,743` tail clouds are explained by `LIVMapper.cpp:439` publishing Pre-VIO odom while `publish_frame_world()` (`:1311-1315`) colors points with Post-VIO `T_f_w_`, with all `1,385/1,385` dropping to `post_median <= 0.519` / `post_p95 <= 0.985` / `post_max <= 1.597 u8` under 6-DoF VIO step fit (median `0.0084 deg / 1.56 mm`, max `0.2999 deg / 15.40 mm`), accounting for all `16` heuristic items in `full_provenance_summary.json`. Neighbor `dk=±1,±2` mismatches (`92.4%–98.0% > 1.1 u8`) refute wrong-frame coloring. Upstream `FAST-LIVO2` VIO still consumes full-bag frames (`vio` history boundary unchanged).
- **Opt-in provider bypass closed (`B1 workcopy`, default OFF, zero new CLI flags)**: `build_b1_workcopy.py` composes on top of `OXF-GATE` without modifying root repo core files, frozen `A6`, `integration/source/repo`, `OXF-GATE`, or `20261119T_oxf_ram_fix/replay/`. `verify_b1_cpu_fix.py` passes `all_passed=true` (`cuda_initialized=false`): real `10,468`-event FIX replay routing through B1 workcopy (`249` admitted train, `32` window, `249` history_train, `32` replay_pool, `6,656` `a3_obs`, `1,882` `pc_color_uids_seen`, all 6 heldout intersections=`0`); separated modal E2E counterexamples (`kf_skipped_test=2`, `kf_skipped_unknown=2`, `pc_skipped_test=2`, `pc_skipped_unknown=2`); direct-bypass closure (`CameraProvider` `4/4` rejected, single-cloud + A5 batch `PointCloudProvider` `4/4` rejected with `0` bootstraps/extends); static single-entry lock + `OXF_GATE_WORKCOPY` continuity (`28`) & legacy equivalence (`24`) regressions on the assembled B1 workcopy.
- **Budget & readiness**: `420 s` hard wall budget is physically infeasible (`-14.064 s` deficit vs `434.064–442.707 s` modeled end-to-end across `1.6152 s` import + `6.9484–10.592 s` `_load` + `~2.0 s` bootstrap + `419.0 s` `work_sec` (`C = READY + 418.5 s`) + `4.5–9.5 s` teardown). Candidate `release_plan_candidate.json` & `r3_manifest_candidate.json` (`140/160/170`-free, marked `DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU`) remain unapproved pending Planner/user selection between `450 + 180 = 630 s` (tight margin `7.29–15.94 s`) and `480 + 180 = 660 s` (safe buffer `37.29–45.94 s`).
- **Remaining unknown (`not_measured` until GPU `B1-R1`)**: Actual CUDA training + GPU `CameraModel` + TSDF/evaluation quality (`in23` >= 22 dB / `out105` generalization) & true GPU launch-to-exit wall clock under `B1-R1`.

## Launch ledger

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-19 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py --write && --check` | No (`0`) | Exit `0`; B1 workcopy & `oxf_b1_workcopy.patch` verified consistent |
| 2 | 2026-11-19 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py` (`+ 6-DoF tail cloud audit`) | No (`0`) | Exit `0`; `6,725/6,725` KF exact + `3,743/3,743` PC + `1,385/1,385` tail clouds 6-DoF resolved |
| 3 | 2026-11-19 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1/analyze_b1_budget.py` | No (`0`) | Exit `0`; `434.06–442.71 s` breakdown & draft candidate configs (`stale_tokens=[]`) |
| 4 | 2026-11-19 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py` (re-run after Reviewer Errata 1 & 4 docstring/OXF_GATE_WORKCOPY fix) | No (`0`) | Exit `0`; `all_passed=true`, `cuda_initialized=false`, `249` train / `0` leaks |
