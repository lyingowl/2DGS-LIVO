# SCHED-B2-R3 — 2×2 Factorial Completion & `u_floor` Ablation Pre-registration

- **Experiment ID**: `SCHED-B2-R3` (Phase 2 GPU Integration Round 1 Follow-Up 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Architect Landing Note**: [sched_b2_r2_landing.md](../arch/sched_b2_r2_landing.md) (reused with **`0` core SLAM edits** and **`0` new CLI flags**)
- **Dossier**: [SCHED-B2-R3/meta.md](../../research/experiments/closed/SCHED-B2-R3/meta.md)
- **Upstream Runs**: [sched_b2_report.md](sched_b2_report.md) (`b0_r2`, `b1_r2`) · [sched_b2_r2_report.md](sched_b2_r2_report.md) (`b2a`, `b2b`)
- **Date (UTC)**: 2026-11-26
- **Status / Authorization**: **`running`** (user explicitly approved `"选择1"` on 2026-11-26).

---

## 1. Scientific Question & Hypothesis

Across `SCHED-B2` and `SCHED-B2-R2`, we observed:
1. Clipped IS weighting (`B1`, IS ON, `anchor_slots=0`) improved `out105` (`12.634` vs `12.397 dB` in `B2a`) and `all128` (`12.960` vs `12.759 dB`);
2. Dual-subpool anchor protection (`B2b`, `anchor_slots=24`, IS OFF) restored `final_pool min_uid = 13`, cut evicted zero-replay to `1.85%`, cut P90 forgetting to `+2.445 dB`, and lifted `in23` (`14.522` vs `14.413 dB`), while spending `1,494` forced Tier-1 steps (`20%` of total) under `u_floor=6`.

**Hypothesis**:
1. **`Arm B3a (anc24_is_u6)`** completes the exact `2×2` factorial matrix `IS ∈ {OFF, ON} × AnchorSlots ∈ {0, 24}` at `u_floor=6`, testing whether combining `anchor_slots=24` with `--sched_b2_use_is_weights` recovers `in23 >= B0 (14.724 dB)` while retaining `B2b`'s `1.85%` zero-replay and `B1`'s `out105` generalization.
2. **`Arm B3b (anc24_is_u4)`** tests a 1-factor relaxation `u_floor = 6 -> 4`, freeing ~500 forced Tier-1 steps back to Tier-2/Tier-3 priority updates while maintaining window `min_updates >= 4` (vs `1` in `B0`) and zero-replay `< 5%`.

---

## 2. Verified Input & Hardware Lock Profile

Identical to [sched_b2_r2_prereg.md](sched_b2_r2_prereg.md) §2:
- Replay: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` (`10,468` events; `source_bag_run_id = 20261119T_oxf_ram_fix`)
- Split: `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json`
- Hardware & Isolation: Desktop RTX 3060 under active `100.0 W / 1455 MHz` lock + `6144 MiB` process VRAM cap (`utils/gpu_laptop_emu.py`), `seed=1`, `360 s @ 1.0x`, `oxford_guard.py` (`work_sec=419`, `hard_sec=480`), `b1_leak_watchdog.py` (`0` leaks), zero post-replay offline training, TLS skipped in Stage 1.

---

## 3. Experimental Arms (2 New Runs Completing 6-Arm / 2×2 Matrix)

| Arm | Key Flags (`[SCHED-B2*, experimental]`) | Matrix Cell / Isolation Role |
| --- | --- | --- |
| **`Arm B0`** (`b0_r2`) | `--sched_b2_mode off --history_replay_enabled --history_replay_capacity 32 --history_replay_probability 0.3` | Baseline `GS-B5` |
| **`Arm B1`** (`b1_r2`) | `three_tier`, IS ON, `anchor_slots=0`, `u_floor=6` | `2×2` cell `(IS=ON, Anc=0)` |
| **`Arm B2a`** (`b2a`) | `three_tier`, IS OFF, `anchor_slots=0`, `u_floor=6` | `2×2` cell `(IS=OFF, Anc=0)` |
| **`Arm B2b`** (`b2b`) | `three_tier`, IS OFF, `anchor_slots=24`, `u_floor=6` | `2×2` cell `(IS=OFF, Anc=24)` |
| **`Arm B3a (anc24_is_u6)`** *(NEW)* | `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24` | `2×2` cell **`(IS=ON, Anc=24)`** |
| **`Arm B3b (anc24_is_u4)`** *(NEW)* | `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 4 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24` | **1-factor `u_floor=6->4`** vs `B3a` |

---

## 4. Pass Criteria & Hard Stop Rules

- **Pass Criteria**:
  1. Evicted zero-replay rate **`< 5%`** (cf. `51.85%` in `B0`); terminal window `min_updates >= u_floor` (`>= 6` for `B3a`, `>= 4` for `B3b`).
  2. Primary DEC-014 `in23` PSNR **`>= b0_r2 (14.724 dB)`** AND `out105 >= b0_r2 (12.519 dB)` / `all128 >= b0_r2 (12.915 dB)`, zero post-replay offline training.
  3. Online $\Delta_{\mathrm{forget}}$ mean **`<= 1.5 dB`** and improved vs `B1 (-1.170 dB)` with reduced severe/P90 forgetting.
  4. `0` held-out leaks (`b1_leak_watchdog`), `0` OOM under `6144 MiB`, relative median `iter/s` drop `<= 15%` vs `b0_r2` (`16.30`), `torch_cuda_peaks_mib` persisted.
- **Budget & Hard Stop Rules**: `2 × <= 480 s` train + `2 × <= 180 s` NVS eval (`<= 25 min` total). Hard stop on inactive `100 W / 1455 MHz` lock, any leak `> 0`, VRAM `> 4.5 GB`/OOM, or `> 15%` median `iter/s` drop vs `b0_r2`.
