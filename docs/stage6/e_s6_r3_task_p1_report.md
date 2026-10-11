# E-S6-R3 Task-P1 结果：位姿链 `--pose_chain` 配对验证

日期：2026-10-11。依据冻结预注册 `e_s6_r3_task_p1_pose_chain_prereg.md`（§9），代码提交 `645e9ba`。汇总 JSON：`docs/stage6/s6_p1_summary.json`。**不改判 H6，不入 `paper_evidence.md`。**

## 1. 有效性核验（R3/R4）

| run | 臂 | slam_cfg `pose_chain` | `[pose_chain]` 日志行 | train 命令 | 结论 |
|---|---|---|---|---|---|
| rb_p1_001 | B | imu_fastlivo，含 `pose_chain_T_imu_lidar` | 有，T=[-0.011,-0.02329,0.04412]，R=I | 基线 + `--pose_chain imu_fastlivo --pose_chain_fastlivo_config …/m3dgr_mid360.yaml` | 有效 |
| rb_p1_002 | A | lidar_legacy，无 T 键 | 无 | 与 rb_diag026 逐字相同 | 有效 |
| rb_p1_003 | B | 同 001 | 有 | 同 001 | 有效 |
| rb_p1_004 | A | 同 002 | 无 | 与 rb_diag026 逐字相同 | 有效 |

4 个 run 都有 iter1000 行，无需 retry。runner 收尾正常：每个 run 都记录 `stopped train rc=1`（与 S1 相同），无 `force_killed`，结束后没有残留进程，6009 端口空闲。

## 2. iter1000 held-out（split=test, partition=all），Δ = B − A

| 对 | ΔPSNR | ΔSSIM | ΔLPIPS | Δlow | Δhigh | Δtrain PSNR | n_cameras B/A |
|---|---|---|---|---|---|---|---|
| 0（001−002） | +0.023 | −0.0035 | +0.0045 | −0.014 | +0.043 | −0.103 | 22/22 |
| 1（003−004） | −0.161 | −0.0093 | +0.0067 | −0.026 | −0.202 | +0.038 | **23/22** |

均值 ΔPSNR = −0.069 dB，两对差 = 0.185 dB；S1 同臂基线差参考值为 0.171 dB。

## 3. 判定（§5）

- 判据 1（两对都 > 0 且超过离散度）：不满足。
- 判据 2（两对都 < 0 且超过离散度）：不满足。
- **结论：无法区分。** 0.051 m 的偏移对 iter1000 held-out PSNR 的影响，在此配置下低于 run 间噪声。不能据此说哪条链更好。
- 对 1 的帧集合不同（B 臂测试帧 23 个，A 臂 22 个），按 §5 前置检查**降级**：只登记，不作有效配对。所以有效证据实际只剩对 0（+0.023 dB），结论仍是无法区分。
- 按 R1：这**不**说明已归档的 run 不受影响，只能说在 iter1000、120 s 窗口内没有测出影响。
- 几何结论不受本实验影响：按 M3DGR 官方标定表，legacy 链确实缺 T_li（§1，文献证据）。

## 4. 局限

1. 每臂 2 个 run，只看单一检查点 iter1000；120 s 窗口内到不了 5000/10000。
2. 绝对 PSNR 只有约 13 dB，模型远未收敛，可能掩盖 5 cm 级的位姿误差。
3. 测试帧数在不同 run 间会变（22/23）。原因没查，可能与关键帧时序有关。
4. 按 §6 停止条件，不追加 run。
