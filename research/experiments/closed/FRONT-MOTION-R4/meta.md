# FRONT-MOTION-R4 · closed_limited

- 目标：`G10`（纯 CPU 前端观测门验证，无核心 SLAM 修改、无新 ATE；未满足全部冻结晋级门，阻断 `FRONT-DYN-R2`）
- 预注册：[front_motion_r4_prereg.md](../../../../docs/graduation/front_motion_r4_prereg.md)
- Architect 落点：[front_motion_r4_landing.md](../../../../docs/arch/front_motion_r4_landing.md)
- 报告：[front_motion_r4_report.md](../../../../docs/graduation/front_motion_r4_report.md)
- 独立复核：[front_motion_r4_review.md](../../../../docs/graduation/front_motion_r4_review.md)
- 汇总数据：[summary.json](summary.json)
- 开启 / 结案时间（UTC）：2026-12-03 / 2026-12-03
- 资源约束：纯 CPU 离线脚本与隔离 `front_replay Dboth` 回放，0 GPU，0 核心 SLAM 编辑，单函数最长 `80 <= 120` 行。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-03 | Preregistration & Architect landing | `planned` |
| 2 | 2026-12-03 | `prepare_r4.py backfill_known` & `select_val4` (`0` context overlaps: 48/48/37 frames) | `exit 0` |
| 3 | 2026-12-03 | Isolated `front_replay Dboth` (`d03_val4`, `d01_val4`, `d02_val4`) + LR-ASPP masks + `blind.py` | `exit 0` (`PGREP_CLEAN`) |
| 4 | 2026-12-03 | 3 blind `research` subagents -> `*_val4_labels.csv` + SHA-256 `label_lock.json` (`03:31:51Z`) | `locked` |
| 5 | 2026-12-03 | `test_r4.py` (`8/8 OK`), `192/192` known parity, `2^4` factorial, locked `val4` evaluation | `qualifies=False` (`closed_limited`) |
| 6 | 2026-12-03 | Independent Codex review (`codex_ask`, `read-only`) + Gate 4b `two_h1` baseline fix & re-run | `closed_limited` |
