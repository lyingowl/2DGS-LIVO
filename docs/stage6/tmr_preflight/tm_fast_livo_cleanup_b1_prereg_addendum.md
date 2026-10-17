# SVC-B1-P 预注册 addendum（独立复核 B1–B5 收口，冻结于 B1-R 前）

**日期：2026-10-26。性质：对 `tm_fast_livo_cleanup_b1_prereg.md` 的补充说明，不修改原预注册正文；原预注册 sha256 `33d2ed3a…` 仍有效。本 addendum 在任何 B1-R 新回放前写入并记录 hash。未运行 ROS/rosbag/回放。**

## A1. 人物域降级为条件球域

原预注册 §5.1 的“独立人工人物域”收窄为：

- 名称：`conditional_human_label_sphere`。
- 来源：人工 labelme 矩形（独立于 D5）+ 更早 `r3q0_ctl001` keyframe pose/世界点 lifting。
- 限制：球域是“矩形内点中位数 + 固定半径”的近似，不是人物 3D 分割；只覆盖 `uid31`/`uid79` 两个参考时刻，不是完整轨迹。
- 允许表述：“人工标签导出的、经跨会话坐标核对的参考球域内实际地图支持变化”。
- 禁止表述：“独立真实人物 3D 真值/精度/完整性”或“全时段人物污染改善”。

## A2. B1 专属 ROI 对齐检查（不改变 ROI）

B1-R 后用只读分析做一次对齐核验：

- 固定 `T_cam_imu = T_lidar_camera * T_imu_lidar`，取自 `output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json` 的 calibration。
- 对 `r3q0_ctl001` 前 30 s 的 keyframe，用 `T_world_imu = inv(T_cam_world) * T_cam_imu` 得到 IMU 世界位置。
- 与 B1 OFF 的 `fastlivo_mat_out.txt` 在同一 bag-relative 时间插值比较。
- 判据：p95 ≤ 0.2 m（且不高于最小人物半径 0.9 m 的 1/4）。这是坐标核验门槛，不是效果门槛。
- 通过：人物球域可作“条件参考域”，仍不是真实 3D 真值。
- 不通过：人物球域 `person_domain_usable=false`；只保留 D5 条件域，不把人物计数称为独立参考改善，也不重选 ROI。

## A3. 成对有效性与失败门

B1-R 的 `pair_valid` 需同时满足：

1. 两臂 `exit.json.ok=true`，bag 自然退出且 `bag_exit_code=0`（不靠固定 wall time 强停）。
2. census 是本次 attempt 的新文件：`census_unix >= started_unix`；旧产物在启动前移入 `attempts/previous_*`，不得复用。
3. census 精确包含 `person_uid31`、`person_uid79`、`static_sentinel` 三个区域及必需字段。
4. `cloud_publish_count>0`、`map_processing_count>0`、`totals.nodes>0`、`census_total_ms` 存在。
5. D5 `cloud_messages>0`、`processed>0`、`core_errors=0`、`publish_errors=0`；census session 与 D5 active session 一致。
6. `runtime.jsonl` 非空；FAST-LIVO2 与 D5 的资源样本均存在。
7. 两臂 `started_lidar_stamp` 差 ≤0.1 s，`last_source_stamp` 差 ≤0.1 s。
8. 两臂 `cloud_publish_count`、`map_processing_count` 均 >0，且比值在 `[0.5, 2.0]`。这是输入覆盖 sanity bound，不是效果阈值；超出则 pair invalid。
9. 任一条件不满足：analyzer 写 `valid=false`，不生成三项结论表；runner 在 OFF 失败时立即停止，不启动 ON。

## A4. 计时字段语义

- `post_decision_action_ms`：决策/decode 之后的动作时间。ON 为 LIO/VIO 地图修改；OFF 为 `if (!apply_)` 分支与日志。**不包含** parse/decision/decode。
- `snapshot_age_ms`、`decision_age_ms`、`publish_to_action_ms` 单独报告。
- `census_map_ms`：只包 `mapCensus()`。
- `census_total_ms`：包 `mapCensus()` + `.cells.jsonl` + `.planes.jsonl` + `.vio_cells.jsonl` 写出；报告“末端导出耗时”必须用该字段。
- `action_ms` 保留为兼容别名，语义同 `post_decision_action_ms`。

## A5. Census 语义

- 主指标：`main_support_entries`。
- `support_entries`：含祖先副本和不完整支持的总条目，不得当作主支持删除量。
- `unavailable_terminal_nodes`：终端 cube 与区域相交但没有可证区域内支持的**保守上限并集**，不是“成熟节点数”，也不是 0 点；其上可观测平面单独列。
- `plane_centers_in_region`：节点平面中心落入区域的计数，不是唯一平面对应的人物点数。
- `plane_nodes_intersecting`：AABB 敏感性，不是精确计数。
- 静态哨兵是粗哨兵，不是语义静态分割；D5 条件域是检测器条件域，不是独立真值。

## A6. 冻结

- 原预注册未改。
- 本 addendum 写入后 hash 记录在 `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/prereg_addendum_hash.json`。
- 若需再改判据，必须在 B1-R 前另写 revision 并重新冻结；不得看结果调线。
