# B2-R4 比例补充独立审查（Reviewer，2026-10-28）

范围：`b2_r4_report.md`、`b2_r4_ratio_note.md`，以及 `output/s6/tmr_preflight/b2_r4/analysis/ratio_check/` 的 JSON/CSV/两份脚本。只读；未改计划、报告、检测代码、原数据或 paper_evidence；未回放、未 ROS/GPU、未 git 操作。旧 R3 与历史实验未重审。

## 裁定

**通过，需小幅文字修正；不需重跑、不需新标签、不需 hash 冻结或预注册。**

## 已核对

- **(1) 比例口径通过。** 由 `label_check.csv` 与 `confirmed_frames.csv` 独立复算：72 点（12/30/30）中 `static_valid=2`、`person_valid=3`、`unknown=67`；2/72=2.78%，5/72=6.94%，67/72=93.06%；全窗口 161 消息、2634 点，`n_static_near=21` 得 0.80%，2/2634=0.076%。JSON 中 unknown 留在 72 分母、不计入 5 分子，写法正确。
- **(2) 两点几何通过。** 8 s 第一点（u115.69/v117.18，depth 4.8，d−z −0.068 m）距人物多边形 175.4 px、人体可见表面 2.85 m，patch 25/25 有效，位于用户人工 static 掩膜内（`in_static_mask=True`，多边形内余量 116 px），判为“按标签+深度的静态误报”，可信度高。叠加图中该点位于深色泡沫垫堆上，但“泡沫垫”只是图像描述，判定依据仍是人工 static 掩膜加深度一致，未超出已有证据，无需新标签。第二点（u105.92/v421.45，depth 1.715，d−z −0.094 m）距人物多边形 222 px，余量 6 mm，确为深度边界不确定。
- **(2) M3 参考距离通过。** 1.51 m 属于第一点，0.164 m 属于第二点，均来自有限 person 3D 参考，不代表完整当前人体距离。
- **(3) 历史缺失通过。** `single_point_check.json` 的 `has_per_cell_free_occupied_history=false`、`has_full_d5_input_clouds=false`，且列出缺失项；原始 bag 不作为 D5 输入。报告不能宣称确定性单点重放，表述正确。
- **(4) 不外推通过。** 报告未把 unknown 当正确动态，未用低占比宣布整体安全，也未延伸到地图收益。整体严重程度保持未定，R5 交 Planner 决定。
- 时间：`dt` 为 −33.3/−33.6/−33.3 ms，源时间滞后 ≤67 ms 的口径成立。

## 必要修正（文字层）

1. **两份文件对第一点的定性不一致。** `report` 写“较可信”，`ratio_note` 写“是真静态误报”。建议统一为“按标签+深度判定的较可信静态误报”。
2. **“泡沫垫”措辞超出证据。** 建议改为“用户人工 static 掩膜内、深度一致的表面”，删去材质判断。
3. **8 s 两点的 M3 距离需逐点注明。** 报告/note 中“1.51 m/0.164 m”之后应补“分别对应第一/第二点”。

## 其他说明

- `recompute_ratio_check.py` 中 `expected` 常量为硬编码校验值，本次数值与其一致；这不影响结论。
- 未逐行审计 `single_point_check.py` 的投影细节，仅核对输出：反投影重投影误差 0 px，与 `label_check.csv` 的 u/v/z 一致。

产物：本文件；入口已加到 `docs/stage6/tmr_preflight/b2_r4_review.md` 顶部。
