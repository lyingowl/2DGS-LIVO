# B2-R7 独立审查

日期：2026-10-29。审查者：Haiku 5.5 独立 Reviewer。范围：只核本轮 R7 交付（删除审计完整性、181 格重叠表）；未重审 R6 已通过部分；未启动 ROS/GPU/bag 回放；未修改算法、参数、raw、标签、plan.md 或 Coder 报告。

## 裁定

**通过。** 计数可复算，缺失与口径已标明，报告结论未超出数据能支持的范围。仅有两处表述需收紧，不阻断。

## 复算方式

- 直接重跑 `scripts/tm_b2_r7_overlap.py`，输出到 `output/s6/tmr_preflight/b2_r7/review_evidence/`。`overlap_table.csv`、`overlap_summary.json` 与 Coder 产物逐字节一致。脚本内部断言全部通过。
- 另写独立脚本（不 import Coder 脚本）直接读 R6 原始文件，复算全部计数，见 `review_evidence/independent_check.log`、`request_check.log`、`subset_check.log`。

## 核对结果

| 项目 | Coder 报告 | 独立复算 | 结论 |
| --- | --- | --- | --- |
| 最终占据 OFF / ON（181 内） | 24 / 30 | 24 / 30 | 一致 |
| 共同 / 仅 ON / 仅 OFF | 15 / 15 / 9 | 15 / 15 / 9 | 一致 |
| `status_executed` 事件 / 有逐点 / 零记录 | 371 / 220 / 151 | 371 / 220 / 151 | 一致 |
| 零记录事件的请求格 / executed_cells | 871 / 0 | 871 / 0 | 一致 |
| 请求格事件合计 / 去重 | 4237 / 2100 | 4237 / 2100 | 一致 |
| executed_cells 事件和 | 737 | 737 | 一致 |
| 逐点记录 总 / main / ancestor | 3148 / 2782 / 366 | 3148 / 2782 / 366 | 一致，main 与 ancestor 分开 |
| main 删除点唯一坐标 | 2782 | 2782 | 无精确重复 |
| main 删除点在 181 内 / 唯一格 | 156 / 24 | 156 / 24 | 一致 |
| 删除格仍被 ON 占据 | 2 格，14 点 | 2 格，14 点 | 一致 |
| 删除格仍被 OFF 占据 | 10 格，68 点 | 10 格，68 点（共同 11 + 仅 OFF 57） | 一致 |
| 请求格在 181 内 事件 / 唯一 | 123 / 45 | 123 / 45 | 一致（中心近似） |
| 请求格 ON30 / OFF24 / 共同 / 仅ON / 仅OFF | 3/2、24/10、2/1、1/1、22/9 | 同左 | 一致（中心近似） |
| 删除格（181 内 24 格）是否为请求格（181 内 45 格）子集 | 隐含为是 | 是，缺失 0 | 一致 |
| VIO 删除 | 92 点，不在表内 | `vio_points_removed` 求和 92 | 一致 |
| OFF 臂 | 0 执行事件、无删除文件 | 0 / 无 | 一致 |

审计完整性：`removed_audit_records`、`lio_points_removed` 与逐点文件行数均为 3148；每个事件满足“审计记录数 = LIO 删除数 = main + ancestor”；逐 `header_seq` 计数匹配，无孤立序号。main 与 ancestor 分开统计，未相互混入。

变换与口径：R6 分析器与 R7 均采用 `(rot @ P).T + trans` 后 `floor(/0.1)`，方向一致。实际删除点用 XYZ 变换后量化；请求格用格中心 `(key+0.5)*0.1` 变换后量化，表中已单列标注为近似，未与实际删除点混计。删除记录里的 `cell` 字段与未变换的点 XYZ 量化结果一致（2782/2782），即 R7 的 XYZ 路径没有依赖请求格。

## 需收紧的表述（不阻断）

1. 报告“变换”段落中，两臂 `rotation_est_to_ref` 接近单位阵，平移约 1e-5 m。因此 v2 变换对 0.1 m 量化的实际影响极小。建议注明“本轮变换量级很小，结论对变换不敏感”，避免读者误以为变换是主要贡献。
2. 报告“结果说明”中“覆盖 ON 最终 30 个占据格中的 28 个”的“覆盖”应改为“未被删除命中”。“删除命中”与“清理覆盖”在本报告里语义不同，前者仅是 main 删除点落入该格，不代表该格曾被清空。

## 限制（与报告一致，确认无过度宣称）

- 单 bag、30 s、单一固定 181 格区域；不据此宣称全局静态安全、地图收益或阶段解锁。
- 有删除但仍占据只记为重叠现象；本表不能证明曾清空、重插入、新点真实生成或唯一失败原因。
- 请求格为格中心近似，不等同真实 XYZ 删除。
- 未新增通过阈值，未补日志、未补跑后两对、未扩大到第二 bag。

## 证据路径

- `output/s6/tmr_preflight/b2_r7/review_evidence/overlap_table.csv`、`overlap_summary.json`、`rerun_console.log`
- `output/s6/tmr_preflight/b2_r7/review_evidence/independent_check.py` 与 `.log`
- `output/s6/tmr_preflight/b2_r7/review_evidence/request_check.py` 与 `.log`
- `output/s6/tmr_preflight/b2_r7/review_evidence/subset_check.log`
