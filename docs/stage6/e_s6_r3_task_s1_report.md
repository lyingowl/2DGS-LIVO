# E-S6-R3 Task-S1 结果：`use_masked_adam` 单项消融

日期：2026-10-10。依据冻结预注册 `e_s6_r3_task_s1_masked_adam_prereg.md`（§9 冻结记录）。汇总 JSON：`docs/stage6/s6_s1_summary.json`（`scripts/s6_analyze_s1.py` 生成，exit 0）。**不改判 H6，不入 `paper_evidence.md`。**

## 1. 门槛判定

| 门槛 | 结果 | 证据 |
|---|---|---|
| M1 对拍 | 通过 | `test_masked_adam_parity.py` ALL PASS（全可见 1.788e-07，部分可见 9.637e-07，阈值 1e-6） |
| M1 真实 run 启用核验 | 通过 | 027/029/031 均含 `MaskedAdam 已启用` 1 次、`未生效` 0 次；026/028/030 `use_masked_adam=false` 且无 stats 文件 |
| M2 机制 | 通过（fallback=0），差值已登记 | 三个 masked 臂 `fallback_full_tensor_steps=0`、`empty_mask_steps=0`、`no_mask_steps=0`；optimizer_host 中位 1.07→1.52 ms（+0.45），p90 2.41→3.52 ms（+1.11）；backward 事件中位 12.45→12.78 ms（+0.33） |
| M3 端到端（只登记） | 见 §2 | |
| 质量守卫 | 通过 | iter1000 PSNR 差：对 0 −0.299 dB，对 1 +0.094 dB，均值 −0.103 dB（≤1.0 dB） |

## 2. P 组配对（masked − 基线）

| 指标 | 对 0（026→027） | 对 1（028→029） |
|---|---|---|
| 完整墙钟 | 133.6→133.5 s | 133.5→133.5 s |
| 完成迭代 | 1800→1810（+10） | 1800→1770（−30） |
| 总吞吐 | 13.47→13.56 it/s | 13.48→13.26 it/s |
| 稳态 FPS 中位 | 16.50→16.60 | 16.10→16.30 |
| iter_total 中位 | 42.4→47.5 ms（+5.1） | 47.0→45.8 ms（−1.2） |
| iter_total p90 | 83.7→85.5 ms | 77.5→81.0 ms |
| iter_total p99 | 112.9→101.9 ms | 100.9→106.9 ms |
| PSNR / SSIM | −0.299 dB / −0.0047 | +0.094 dB / +0.0010 |

两对的吞吐与 iter_total 差值**方向不一致**，量级在对间波动之内。

## 3. 结论（按预注册反事实 ④ 原样）

**速度中性、质量守卫通过。** 不得称优化成功，也不得称 masked adam 更优。M 组单次配对显示 masked 路径的 optimizer_host 中位**变慢** 0.45 ms（反事实 ③ 的方向），`nonzero`/索引开销是候选机制，但未经进一步验证，不写成原因；且这只是单对 run，未重复。

## 4. 局限与异常（如实登记）

1. **FPS p10 全为 0.00 无信息量**：`fps_log.csv` 中段有连续 8 行左右 fps=0，旧基线 rb_diag016 同样存在，属该 bag 时段无数据输入，不是本消融引起。p10 不作比较。
2. **rb_diag031 重跑一次**：首次因 rb_diag030 的 train_slam（PID 13526）在 runner 报告结束后未退出、仍占 6009 端口，031 启动报 `OSError: Address already in use`，60 s 超时失败。我对 13526 依次发 INT、TERM 无效，最后 KILL 清理，再单独重跑 031（命令与脚本一致）。失败产物改名保留为 `output/s6/rb_diag031_failed_port_bind/` 与 `docs/stage6/s6_rb_diag031_failed_port_bind_raw_results/`。030 自身产物完整（eval iter1000 1 行、TIMING_DETAIL 1744 行、fps 28 行）。
3. 所有 6 个 run 的 `stopped train rc=1`；旧基线日志里没查到这一项可对比，是否常态**未核实**。
4. 单 seed、每臂 2 次（P 组）与 1 次（M 组），iter1000 单评测点；绝对 PSNR 约 13 dB 量级，受位姿链问题（`e_s6_r3_pose_chain_audit.md`，未裁定）影响时不得作质量结论。
5. 与 O4c 基线跨任务比较不作主对照（预注册 §9 局限 1）。
