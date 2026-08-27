# T3 后续：run_003 用户视觉核验交接说明

日期：2026-08-27 ｜ 生成者：Coder ｜ 依据：plan.md §7.11.6 T2 / T3 / §7.11.8

## 为什么还要标一遍

T2 已回传 run_002 的 kf0--49。四门控扫描结果：**最长连续静止只有 30 帧（kf13--42）**，凑不出 32 帧、0 帧 `dynamic` 的窗口。W-A（kf374--405）仍是唯一已登记合格窗。

run_003 是同 bag 重录，**关键帧编号与 run_002 不对齐**，不得平移复用旧标注。LiDAR 时间/并集/depth 门控下有 578 个 32 帧候选，但视觉门控未做，不能登记。

## 请您做的事

填写 `output/S1_1_static_baseline/s03_visual_audit_template.csv`：

- `label` **必须**是 `static` / `dynamic` / `ambiguous` 三选一（不要写 `stable`）
- `reason`：可见人/车、遮挡范围、判定依据
- 标注人与日期写在回传消息里即可

对照 `output/S1_1_static_baseline/s03_contact_sheet_kf*.png`（每 32 帧一块）。

## 标注策略（省时间）

不必先把 609 帧全部标完才有用。优先找 **连续 ≥32 帧全 static** 的段；一旦标出这样一段即可回头做 T3 第二窗登记。其余段可后补。

`residual_zscore` 只是辅助列，**不能**当标签。
