# FRONT-MOTION-R4 · 独立 Codex 复核

Codex CLI（`codex_ask`，`sandbox="read-only"`，`effort="medium"`，`timeout_s=170`）。首轮全量文件读取在 `3m0s` 超时截止，第二轮聚焦核心实现与锁文件的只读审查于 `57 s` 内完成并返回结论 **`CONCERNS — the negative promotion verdict stands`**。

## 审查要点与闭环处理

1. **Gate 4b 基准口径修正（已修复并补单测）**：
   - *Codex 指出*：初版 `score_r4.py` 将 `reg_u2d` 取自 `U1A0Z0H0.joint_h1`（含 `H1` 轴向剔除），而预注册 `Gate 4b` 规定对照基准为纯 `H1` 无压制二维判定（`two_h1`）。同时指出该偏差不影响 `D03-val4` 两项独立失败导致的 `qualifies=False` 结论。
   - *闭环验证*：已将 `score_r4.py` 中 `c_u2d` 与 `reg_u2d` 修正为 `two_h1`（保留 `u1a0z0h0_h1` 单列参考），并在 `test_r4.py` 新增 `test_gate4b_uses_unblocked_2d_not_h1_joint` 单测。重跑后 `D03-val4` 较 `two_h1` 净增区域更新为 `['F11-R1', 'F20-R1', 'F43-R1']`（`+3` 区），`D01-val4` 净增区域更新为 `7` 区（含 `H1` 轴向 `F15-R1` + `H2` 二维 `6` 区），全局 `qualifies=False` 不变。
2. **时间差异常值保护（已修复）**：
   - *Codex 指出*：`paired_r4.py` 对缺失或 `0` 值 `dt` 会静默回退到标称值 `0.10 / 0.30 s`。
   - *闭环验证*：已改为仅在字段缺省时使用标称值，若存在非正 `dt <= 0` 立即抛出 `ValueError`。
3. **四项机制、窗口隔离与核心代码零改动核验通过**：
   - Codex 核实 `(U, A, Z, H)` 阈值与契约实现一致（`> 2.5 px`、`grid20 → grid10 → ≥5 px PnP`、`≥15` 配对与 `cells_8x6 ≥ 3`、`3 σ_rel max(z,1)²`、`max(0.50, 5Δt)`、三跳正向 `FB ≤ 1.0 px` + 反向闭环 `≤ 1.5 px` + 内点 `cells_8x6 ≥ 4`），`192/192` 已知集一致性断言就位，三段验证窗（`48/48/37` 帧）`context_overlaps == 0` 且深度齐全，`label_lock.json` 分母一致，`git diff --name-only` 确认 **0 核心 SLAM 文件改动**。
   - 修复后复跑 `python3 -m scripts.front_motion_r4.test_r4 -v`（`8/8 OK`）与 `score_r4.py`（退出码 `0`），阻断 `FRONT-DYN-R2` 晋级的裁定稳固成立。
