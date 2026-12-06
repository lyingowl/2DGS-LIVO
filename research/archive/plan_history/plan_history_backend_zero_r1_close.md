# Plan History Snapshot — BACKEND-ZERO-R1 Close (2026-12-06 UTC)

- **Experiment ID**: `BACKEND-ZERO-R1` (`G8 / G10 / G14 / G15 / G16 / G17`)
- **Final Status**: `closed` (Codex Round 4 `PASS WITH ERRATA`, `0` core SLAM edits, `12/12` arms `exit=0`, `0` leaks, `0` residual processes)
- **Canonical Records**:
  - Report: [`docs/graduation/backend_zero_r1_report.md`](../../../docs/graduation/backend_zero_r1_report.md)
  - Review: [`docs/graduation/backend_zero_r1_review.md`](../../../docs/graduation/backend_zero_r1_review.md)
  - Dossier: [`research/experiments/closed/BACKEND-ZERO-R1/meta.md`](../../experiments/closed/BACKEND-ZERO-R1/meta.md)
  - Summary: [`research/experiments/closed/BACKEND-ZERO-R1/summary.json`](../../experiments/closed/BACKEND-ZERO-R1/summary.json), [`summary_table.csv`](../../experiments/closed/BACKEND-ZERO-R1/summary_table.csv)
- **Summary of Approved Execution & Closure**:
  - Stage 0 derived deterministic zero-semantic `F_zero` bag (`derived_dynamic02_zero_r2.bag`, `2,992` RGB/Odom exact `0 ns` pairs, `5,984` clouds, `149.525 s`, `196` unmatched records isolated to `test`, `ATE diff = 0.0057 cm <= 0.15 cm`, `MAD = 0.0 / 255`).
  - Counterbalanced `2 × 2 × 3 = 12` GPU arms completed (`M3DGR Dynamic02`, `140 s @ 1.0x`, `320×240`, `500` pts, `6144 MiB` allocator cap; desktop `170 W / 2100 MHz`):
    - `F_zero` improved `outside_box_psnr` in both backends (`B0`: `18.3634 → 18.5053 dB`, `+0.142 dB`; `BDG`: `18.1638 → 18.3757 dB`, `+0.212 dB`), eliminated foreground ghosting cleanly on visual inspection (`fixed_11`, `fixed_17`), held `100%` admitted LiDAR depth binding & `0.000 ms` sync delta, and lowered cross-lever `ATE` to `4.481 cm` unshifted / `0.665 cm` at calibrated `+0.100 s`.
    - Under `F_zero` and equal-`N` capping (`223,568 <= 236,323`), `BDG` reduced $\Delta_{\mathrm{forget}}$ (`0.8380 → -0.1400 dB`), drove post-window zero-replay to `0.00%` (`0/52` across 3/3 seeds), lifted throughput `+1.88 iter/s` (`22.07 → 23.95`, `CRED P95 = 11.94–14.43 ms <= 20 ms`), retained all `84` keyframes, with minor static NVS trade-off (`PSNR -0.146 dB`, `outside_box_psnr -0.130 dB`).
  - `fixed40` PSNR (`16.728–16.989 dB`) remains below `DEC-014` `22.0 dB` (`-5.011 to -5.272 dB`), keeping `G8/G10/G14/G15/G16/G17` `open`.
