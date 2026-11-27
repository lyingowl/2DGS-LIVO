# Experiment dossier: OXF-RAM-OBS

- Goal (research/goal_tree.md row): G6 (supports G7)
- Step card: Single controlled CPU/ROS run with 1 Hz read-only `/proc` numerical sampling (`<= 10 MiB` log) from pre-launch baseline to completion or `MemAvailable < 1 GiB` stop, aligning host meminfo, per-process experimental tree PSS/anon/swap, source time, and FAST-LIVO2 `Sparse Map Size`.
- Architect: landing note [oxf_ram_obs_landing.md](../../../../docs/arch/oxf_ram_obs_landing.md) · close checkpoint [oxf_ram_obs_checkpoint.md](../../../../docs/arch/oxf_ram_obs_checkpoint.md) (`ok`)
- Status: closed_limited
- Opened / closed (UTC): 2026-11-18 / 2026-11-18
- Plan section: `plan.md` `#oxf-ram-obs` · Snapshot before: [plan_history_oxf_ram_obs_before_20261118.md](../../../archive/plan_history/plan_history_oxf_ram_obs_before_20261118.md) · Snapshot close: [plan_history_oxf_ram_obs_close_20261118.md](../../../archive/plan_history/plan_history_oxf_ram_obs_close_20261118.md)
- Resource class: CPU/ROS · Budget / stop rule: single derivation `361` source s / `600 s` controller wall / `<= 45 min` package; `--max-gib 1.8171 --total-cap-gib 17.1`; `MemAvailable < 1 GiB` hard stop unchanged; no GPU/CUDA, no re-derivation.

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner / Coder / Architect | Antigravity `Gemini 4 Hydrogen (High)` (current session `afee8435-edc5-46d5-beef-4b2676d7bc6a`) |
| Reviewer | Independent Antigravity `Gemini 4 Hydrogen (High)` read-only subagent (`f31e0fb3-6101-4432-8fcb-cf94f4be86fc`, `ACCEPT WITH ERRATA` -> 4 errata resolved in report) |

## Links

- Prereg: [oxf_ram_obs_prereg.md](../../../../docs/graduation/oxf_ram_obs_prereg.md)
- Interface (docs/arch): [oxf_ram_obs_landing.md](../../../../docs/arch/oxf_ram_obs_landing.md) · [oxf_ram_obs_checkpoint.md](../../../../docs/arch/oxf_ram_obs_checkpoint.md)
- Report: [oxf_ram_obs_report.md](../../../../docs/graduation/oxf_ram_obs_report.md)
- Review: [oxf_ram_obs_review.md](../../../../docs/graduation/oxf_ram_obs_review.md)
- Origin proposal: [oxf_ram_planner_synthesis.md](../../../../docs/graduation/oxf_ram_planner_synthesis.md)
- Scripts: `cross_dataset/oxford_spires/oxf_ram_obs/{observe_ram_obs.py,run_ram_obs_host.sh,analyze_ram_obs.py}`
- Raw output: `output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/` (`ram_obs_samples.jsonl` `1,634,785 B`, `ram_analysis/ram_obs_analysis.json`, `ram_analysis/ram_obs_timeseries.csv`)

## Facts / interpretation / unknowns

- **Facts**: Run hit `MemAvailable < 1 GiB` at `349.014 s` wall (`287.097 s` bridge source / `287.447 s` launch header, `exit 1`). `354` 1 Hz samples (`0` missed ticks, `3,453` `smaps_rollup` ok, `1` status fallback, `1` exited mid-read, `0` unreadable). At trigger (`idx=347`, `wall=344.004 s`, `source=287.147 s`): `MemAvailable` dropped `-10,924.676 MiB` (`11,965.324 → 1,040.648 MiB`), `Cached` reclaimed `-3,277.074 MiB`, `Dirty+Writeback` `0.758 MiB`, `SwapUsed` `+672.582 MiB` (`177.184 MiB` in tree). Experimental tree `Pss = 11,558.697 MiB` (`Pss_Anon = 11,452.582 MiB`), of which **`fast_livo` (`fastlivo_mapping`) = `11,210.132 MiB` `Pss` (`97.0%`), `11,199.883 MiB` `Anonymous` (`97.8%`)**. All other processes (`consumer` `248.186`/`420.856`, `rosbag` `67.181`/`75.645`, `republish_cam0` `22.702`/`49.709`, others `< 33 MiB` peak) remained bounded. Post-exit `MemAvailable` jumped `+11,446.832 MiB` in 2 s. `fast_livo` grew at `+32.61 MiB/s` (`0–150 s` source) and `+33.01 MiB/s` (`150–287.15 s` source) wall while `Sparse Map Size` slowed `4.5×` (`+397.39 → +87.86` buckets/s wall).
- **Interpretation**: Physical RAM exhaustion is conclusively attributed to `fastlivo_mapping` linear anonymous heap growth (~`33 MiB/s` wall), not bridge queues, page cache/dirty pages, or external host processes. However, `Sparse Map Size` slowing `4.5×` while RAM stayed linear decouples bucket count from total heap growth.
- **Unknown / not measured**: C++ container inside `fastlivo_mapping` responsible for the `~33 MiB/s` linear anonymous growth; behavior past `287.45 s` source (short of `last_out` `354.50–354.80 s`); full-window `b0_derivation`, `b0_legacy_vs_gate_trace`, end-to-end isolation, and B1/GPU remain blocked.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | `2026-11-18T13:08:39Z → 13:14:28Z` | `bash cross_dataset/oxford_spires/oxf_ram_obs/run_ram_obs_host.sh` (`--max-gib 1.8171 --total-cap-gib 17.1 --duration-sec 361 --wall-timeout-sec 600`) | `false` (`CUDA_VISIBLE_DEVICES=""`) | `exit 1` (`MemAvailable < 1 GiB` at `349.014 s` wall / `287.097 s` source; `354` 1 Hz samples, `0` missed ticks; `fast_livo` `11,210.132 MiB` `Pss`) |
