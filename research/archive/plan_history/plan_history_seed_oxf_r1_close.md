# Plan History Snapshot — SEED-OXF-R1 Close (2026-12-06 UTC)

- **Experiment ID**: `SEED-OXF-R1` (`G8 / G5 / G14 / G15 / G16`)
- **Final Status**: `closed` (Codex Round 4 **`PASS`**, `0` core SLAM edits [`7544 / 3059 / 278`], `6/6` arms `exit=0`, `0` leaks, `0` residual processes)
- **Canonical Records**:
  - Prereg: [`docs/graduation/seed_oxf_r1_prereg.md`](../../../docs/graduation/seed_oxf_r1_prereg.md)
  - Landing: [`docs/arch/seed_oxf_r1_landing.md`](../../../docs/arch/seed_oxf_r1_landing.md)
  - Report: [`docs/graduation/seed_oxf_r1_report.md`](../../../docs/graduation/seed_oxf_r1_report.md)
  - Review: [`docs/graduation/seed_oxf_r1_review.md`](../../../docs/graduation/seed_oxf_r1_review.md)
  - Dossier: [`research/experiments/closed/SEED-OXF-R1/meta.md`](../../experiments/closed/SEED-OXF-R1/meta.md)
  - Summary: [`research/experiments/closed/SEED-OXF-R1/summary.json`](../../experiments/closed/SEED-OXF-R1/summary.json), [`summary_table.csv`](../../experiments/closed/SEED-OXF-R1/summary_table.csv)
- **Summary of Approved Execution & Closure**:
  - Serial 6-arm paired execution (`oxf_b0_s1 -> oxf_bdg_s1 -> ... -> oxf_bdg_s3`, Oxford Spires `keble_04` `360 s @ 1.0x`, `--white_background --pose_refine_mode off`, zero semantic flags, `100.00 W / 1455 MHz`, `6,144 MiB` allocator cap + `expandable_segments:True`), with only isolated per-arm `workcopy/scene/__init__.py` `_sample_rng` seed binding (`0` core SLAM source modifications).
  - `6/6` training (`3,035.276 s`) and hardened evaluation (`417.465 s`, including pure-CPU `360 s` Leica TLS; total `3,452.741 s <= 4,500 s`) exited `0`, with `hard_stops=[]`, `leaks=0`, `raw_ledger_closed=True`, `recv_monotonic=True`, `untimed_probe_events=0`, `torch_reserved 1,862–2,062 / 612–732 MiB`, `PID_VRAM <= 2,272 / 1,062 MiB <= 6,144 MiB`, and 2 cold page-cache failures (`attempts_failed/`) preserved.
  - `3/3` seeds passed equal-`N` capping (`terminal_N 586,758 <= 637,750`, `-8.0%`), post-window zero-replay reduction (`54.94% ± 0.71% -> 8.95% ± 2.55%`, `-45.99 ± 3.08 pp`, `6.1×`), and zero-semantic static credibility (`q_mean=0.8818`, `dyn_ratio=4.21%`, `CRED P95=15.07 ms <= 20 ms`); with `--pose_refine_mode off`, `BDG` did not outperform `B0` on $\Delta_{\mathrm{forget}}$ (`1.6015` vs `1.5442 dB`), `all128 PSNR` (`17.2883` vs `17.4667 dB`; `in23 16.8546 / 16.9679 < 22.0 dB`), `raw_virtual_all_psnr` (`20.3251` vs `21.0800 dB`), or `360 s` Leica TLS (`chamfer_mean_m 0.5092` vs `0.4698 m`, `F1@0.10 0.3381` vs `0.4389`).
  - `G8 / G14 / G15 / G16` remain `open` (`G5` remains `closed_limited`).
