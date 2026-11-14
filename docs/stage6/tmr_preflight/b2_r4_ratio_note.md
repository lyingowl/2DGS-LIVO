# B2-R4 补充：静态确认与两点判断

日期：2026-10-28。仅复核已有 R4 数据，未运行 ROS/GPU/bag，未改检测、native、标签或旧 raw。源时间日志滞后≤67ms。

## 复算

72 个 confirmed 点（8/10/12 s 为 12/30/30），`static_valid=2`、`person_valid=3`、`unknown=67`；全窗口 2634 点，`n_static_near=21`。按点次计：

- **2/72 = 2.78%**：三个标图时刻的静态确认，非整体误报率。
- **5/72 = 6.94%**：可判定覆盖（2 static + 3 person）；67 unknown 留在 72 分母，不计入可判定。
- **21/2634 = 0.80%**：静态 3D 邻域候选，含遮挡与人物重叠，未证误报。
- 2/2634 = 0.076% 仅作参考；unknown 不能当作正确动态。

## 8 s 两点

u115.69/v117.18（depth4.8，差−0.068 m）距人工 person 多边形 **175.4 px**、实际人体可见表面 2.85 m；位于人工 static 掩膜内、深度一致的表面，patch 25/25 有效，**首点为按标签与深度判定的较可信静态误报**。u105.92/v421.45（depth1.715，差−0.094 m）距 person 多边形 **222.0 px**、实际人体表面 0.974 m；patch 25/25 有效，但 0.1 m 判定仅余 6 mm，**第二点处于深度边界，不确定**。有限参考 1.51 m/0.164 m 分别对应第一/第二点。

## 历史可恢复性

没有逐格 free/occupied 历史，也没有完整 D5 输入：现有日志只有逐帧聚合、candidate/confirmed 子集、最终 census 和删除审计，缺逐帧 `/cloud_registered` 点云及位姿、顺序、扫描 ID；原始 bag 不是已处理 D5 输入。故不能仅凭现有数据确定性单点重放，整体严重程度也**无法定量**。

## R5

现有低占比不足以证明整体误报已经足够低，不能写成已满足低误报条件。是否进入 R5 由 Planner 决定。

产物：`output/s6/tmr_preflight/b2_r4/analysis/ratio_check/{ratio_check.json,ratio_check.csv,single_point_check.json,recompute_ratio_check.py,single_point_check.py,actual_diff.patch}`。
