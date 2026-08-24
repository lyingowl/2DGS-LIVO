# T1 用户视觉核验交接说明（kf0--49）

日期：2026-08-24 ｜ 生成者：Coder ｜ 依据：plan.md §7.11.6 T1 / T2

## 请您做的事

对 run_002 的 **kf0--49（共 50 帧）** 逐帧给出视觉标签，回传填写好的
`output/S1_1_static_baseline/s00_visual_audit_template.csv`：

- `label` ∈ {`static`, `dynamic`, `ambiguous`}（三选一，逐帧必填）
- `reason`：可见人/车、遮挡范围、判定依据（简短文字）
- 并注明 **标注人姓名与日期**（可写在回传邮件/消息中，或 CSV 末尾追加一行说明）

## 素材

| 文件 | 内容 |
|---|---|
| `output/S1_1_static_baseline/s00_contact_sheet_kf000_031.png` | kf0--31 缩略图墙 |
| `output/S1_1_static_baseline/s00_contact_sheet_kf032_049.png` | kf32--49 缩略图墙 |
| `output/S1_1_static_baseline/s00_visual_audit_template.csv` | 50 行标注模板 |

若需要看大图，每帧原图在
`output/record_run_v2/recordings/run_002/keyframes/0000XX.npz` 的 `image` 字段。

## 已知边界（机械预检结果，标注前请知悉）

1. **优先标注 kf14--49 即可**：kf0--13 因关键帧时间跳变（kf1→2 差 1.31 s、kf2→3 差 3.52 s、kf12→13 差 3.24 s）与 depth 缺失（kf0/1/13 无 `lidar_depth`）大概率不能进入任何窗口；在注定不合格的帧上不必花标注精力。
2. **LiDAR 时间门控的两种口径（重要）**：
   - 按**录制点云文件**计算，`nearest_pc_dt_s > 0.3 s` 的帧为 kf18--26（最大 1.73 s @kf21），因此 kf0--49 内**没有任何 32 帧窗口能通过录制口径的时间门控**（各窗最多 23/32 达标）；
   - 但这些帧的 `has_lidar_depth` 全部为 True——即录制当时深度绑定实际拿到了新鲜 LiDAR 深度。这是因为 run_002 录制端饱和丢弃了约 3/4 到达点云（见 `docs/stage1/run002_cloud_truncation_rootcause.md`），录制集只是到达流的子采样。
   - 两个口径的取舍（录制口径从严还是采信 live-depth 证据）属窗口登记规则，由 Planner 在 T3 裁定；请您照常标注，不受此影响。
3. `residual_zscore` 为自动辅助参考列，**不用于判定**；`pc_union_points_32f` 为该行锚定的 32 帧窗口 ±0.2 s 内点云点数拼接总和（不足 32 帧留空）。
4. 本轮素材生成**未做任何训练**，未改动 S-01/S-02 既有标注。

## 回传后流程

Planner 按 §7.11.6 T3 结合四重门控（视觉 + LiDAR 时间 + 密度 + depth）做第二窗登记；
若 kf0--49 无法产出第二个合格窗口且 run_003（重录）不可用，按 §7.11.7 记"无结论出口"。
