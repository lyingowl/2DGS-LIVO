# SVC-A1 最终复核（revision1 / final_run）

复核对象：`final_run/`、`analysis/final_*`、两工作树当前 `dyn_cleanup*`/`voxel_map`/`LIVMapper`/tests、最终报告。只读；未启动 ROS/bag/训练，未修改代码、plan、报告或原日志，未复跑定点测试。首轮 review 保留。

## 结论

**R2/R3 已关闭；最终代码与 final_run 一致；可作为“保守、有限覆盖”的最终版采信。**

- **R2 关闭**：VIO 只使用无子节点主支持节点实际删除的 cell 与节点空间范围的交集；祖先副本不生成 region。同 cell 完整/丢失支持分侧测试通过；final_run 中 VIO-only=0，零 LIO 删点执行中的 VIO 删除=0，9 次 ancestor-only 删除执行的 prune region 均为 0。
- **R3 关闭**：`cut_octo_tree()` 的 leaf `temp_points_` swap 已置 `supports_complete_=false`；新增实际走该路径的测试通过。
- **consume 点安全**：`spinOnce → consume → sync_packages 等待`，单线程，`map_ready` 前不取 pending；session/frame/第 8 项语义保持。final_run consumer replaced=0、unconsumed=0。
- **运行一致性**：14/14 个运行文件 hash 与当前源码一致；源码 mtime 00:29–00:33 < `code_hashes` 00:35:51 < final_run 日志 00:36:26；运行后无源码改动。
- **三项**：第 1 项行为通过（集合级证据、覆盖有限）；第 2 项按生产 confirmed 分母 449/483=**92.96%**，1 条过龄、33 条未收到，**不是 100%**；第 3 项通过。
- **剩余**：33 confirmed 未收到 + 1 candidate + 1 unknown stale_clear 未收到；1 confirmed 过龄；原因未证实。无需再回放。

## R2/R3 复核

### R2：VIO 主支持范围

源码：`LioPruneRegion` 只在 `!ancestor_copy` 时生成；`pruneVisualMap` 要求 `VisualPoint::pos_` 同时命中删除 cell 与主支持节点 cube。祖先副本只删 LIO 支持，不扩大 VIO 范围。

定点测试：

- `testVioSameCellSplit`：同一 0.1 m cell，完整侧 eligible、丢失支持侧 skipped；只生成 1 个 region；VIO 只删完整侧，保留 incomplete 侧；全部 PASS。
- `testVioNoLioNoDelete`：请求 cell 无 LIO 删除时 region 为空、VIO 不删；PASS。

final_run 数据：

| 项 | 值 |
| --- | ---: |
| 执行 / 有 LIO 删除 / 零 LIO / VIO-only / no-op | 449 / 259 / 190 / 0 / 190 |
| 零 LIO 且 VIO>0 | 0 |
| VIO>0 但 regions=0 | 0 |
| ancestor-only 删除执行 / 其中 regions>0 | 9 / 0 |
| VIO VisualPoint 删除 | 110 |
| VIO prune region | 3191 |

结论：R2 关闭。唯一证据缺口是**没有专门的 ancestor-only 单元测试**；该分支由源码和 final_run 的 9/0 数据闭合，保留为 minor。

### R3：第四处支持丢弃

源码：`src/voxel_map.cpp` 中 `cut_octo_tree()` 的 leaf swap 已加 `leaves_[i]->supports_complete_ = false`。定点测试 `testCutDropCompleteness` 的 `cut_drop_plane_was_plane`、`cut_drop_completeness_false`、`cut_drop_path_exercised` 全部 PASS。四条丢弃路径现已覆盖。

## consume 点与运行一致性

`LIVMapper::run()` 当前顺序：

```text
ros::spinOnce()
maybePublishSession()
consume(..., lidar_map_inited)
if (!sync_packages(...)) { rate.sleep(); continue; }
handleFirstFrame()
processImu()
stateEstimationAndMapping()
```

- `consume` 在 `spinOnce` 后、`sync_packages` 等待前；`main.cpp` 没有 AsyncSpinner/MultiThreadedSpinner，callback 与 consume 同一线程。
- `consume` 先 `if (!map_ready) return;`，不取 pending；初始化前不执行。
- session、frame_id、cell_size、空/candidate/unknown/stale 检查仍在执行前；final_run 无 replacement、无 unconsumed、无清图。
- 14 个运行文件 hash 全部匹配当前源码；源码修改时间在 code_hashes 与 final_run 之前；运行后只有 analysis/report/diff/check 文件更新。

## 三项结果

### 1. 帧坐标/实际执行范围：行为通过（集合级）

- 821/821 收到 status 为同一 `online_session`、`camera_init`；source_unknown/source_duplicate 为 0；D5 云 1185 = LIO 593 + VIO 592。
- 2352 个唯一请求 cell，其中 1053 个含负坐标；367 次执行含负坐标，232 次同时有 LIO 删点。
- LIO 支持条目 3554（祖先副本 363，主支持 3191），VIO 110；VIO 只在主支持 region 内删除，R2 已关闭。
- 仍未逐 cell 记录删除 key，负坐标只能给请求集合级证据；skip 为终端节点访问数，不是唯一节点。

### 2. 发布→消费完成：执行子集通过，总体有限 92.96%

| 项 | 值 |
| --- | ---: |
| 生产发布 confirmed | 483 |
| 收到 confirmed | 450 |
| 执行 confirmed | 449（92.96%） |
| 过龄跳过 confirmed | 1（0.21%） |
| 未收到 confirmed | 33（6.83%） |
| 收到 status / executed / skipped | 821 / 449 / 372 |
| consumer replaced / unconsumed | 0 / 0 |

账本：`483 = 449 + 1 + 33`；`821 = 449 + 371 not_confirmed + 1 stale`。33 条 confirmed 缺失是生产分母缺口；另有 1 candidate、1 unknown stale_clear 缺失，共 35 条未到达。原因只记“无回调记录、无传输计数”，**未证实**，不写成 queue drop。

延迟（执行 449 条，全部 ≤100 ms）：

| 口径 | n | p50 | p95 | max |
| --- | ---: | ---: | ---: | ---: |
| status 发送 call→return | 821 | 0.099 ms | 0.169 ms | 0.584 ms |
| status 发布→消费接收（全部） | 821 | 0.804 ms | 16.860 ms | 30.027 ms |
| status 发布→消费接收（confirmed） | 450 | 1.084 ms | 6.873 ms | 23.465 ms |
| status 发布→动作完成（执行） | 449 | 1.499 ms | 7.485 ms | 23.824 ms |
| 原 cloud recv→动作完成（执行） | 449 | 55.324 ms | 89.060 ms | 97.559 ms |
| 清理动作本身 | 449 | 0.196 ms | 0.416 ms | 0.695 ms |

不能用 449/450 替代 449/483；449/450 只是收到 confirmed 的条件比例，不是生产总体。

### 3. 空/candidate/unknown/过龄：通过

- candidate 69、unknown 302 全部跳过；unknown = 267 stale_output + 30 no_dynamic_evidence + 5 stale_drop。
- 1 条 confirmed 在接收时年龄 100.26 ms，按第 8 项过龄跳过；没有清图。
- 821/821 session/frame 匹配；consumer replacement/unconsumed 均为 0。
- 空 confirmed、session/frame mismatch、真实重启/旧会话迟到 cloud 仍只有定点/在线来源测试覆盖，未在本运行自然出现。

## 覆盖定义

| 项 | 值 |
| --- | ---: |
| 请求 cell 实例 / 唯一请求 cell | 4804 / 2352 |
| 精确删除 cell 实例（主支持，求和） | 803（全局唯一 ≤803） |
| 803 / 4804（请求实例） | 16.7% |
| 803 / 2352（实际收到请求唯一 cell） | 34.1%（已知收到分母的保守上界） |
| 803 / 2581（重建发布唯一 cell） | 31.1%（基于重建分母的条件估算，非严格总体上界） |
| 发布 / 收到 / 缺失 confirmed 唯一 cell | 2581 / 2352 / 320（发布与缺失为重建估计） |
| eligible / skipped terminal / skipped incomplete | 843 / 5129 / 0 |
| plane 重建 / 清空 / 退化 | 593 / 2 / 13 |

- 2581 由 `node_frames` 的 `confirmed_points`（4 位小数）重建；取整可使 0.1 m 边界 cell 迁移，故 2581 不是权威发布 cell 全集。收到 2352 来自实际 status 整数 cell。
- 320 是 33 条缺失 confirmed status 的**重建** cell 并集；`2581-2352=229` 只是重建计数的算术差，不是精确集合差，也不能把 320 与 229 当作严格的集合分解。
- 5129 是终端节点空间相交的**访问数**，重复、非唯一节点，也不是“支持已丢弃”的精确计数。
- 803 只计主支持 cell，且是各次执行的求和、全局唯一 ≤803；祖先副本条目 363 不包含在 803 中。2352 是实际收到的请求 cell，发布全集包含它，因此 803/2352=34.1% 是使用已知收到分母的保守上界；803/2581=31.1% 仅是基于重建分母的条件估算。
- 13 个 degenerate plane（1–2 点、非平面）为合法状态；空 plane 2 个，未调用空 vector 的 `init_plane`。

首次确认等待（单独统计，非传递延迟）：2581 个 confirmed cell（取整日志重建估计，非权威 cell 全集），2577 个可匹配前置 candidate；p50 0.293 s、p95 0.495 s、max 2.207 s；4 个不可得。口径为同 cell、严格前置 candidate、连续 gap ≤0.5 s、最后 candidate 距首次 confirmed ≤0.5 s；只是观测估计，cell 复用/重入造成长尾，不是物体真实运动起点。

## 报告的小修正（不阻断采信）

1. 34.1% 可作为“已知收到请求集合分母”的保守上界（发布全集包含收到集合）；31.1% / 2581 只能作为基于重建分母的条件估算，**不能称为严格原始 published cell 覆盖上界**。报告中不要把 31.1% 写成总体上界。
2. 2581/320 及首次确认等待的 cell 计数需标注为 4 位小数日志重建估计；2352 来自实际收到 status 整数 cell；320 是重建缺失并集；`2581-2352=229` 只是重建计数的算术差，不是精确集合差。
3. 803 应标为“主支持 cell 实例”，与含 363 祖先副本的 LIO 3554 区分。
4. 可选：在 plane 表补 13 个 degenerate（合法）。

## 最终判断

- **可采信范围**：保守 LIO 精确删点 + VIO 主支持节点空间范围；final_run 数据、账本、hash 和 R2/R3 行为可采信。
- **不可宣称**：三项全 100%。第 2 项按生产 confirmed 分母为 92.96%，剩余 33 条未收到和 1 条过龄；覆盖方面，34.1% 是已知收到分母的保守上界，31.1% 仅为重建分母条件估算。
- **无需再回放**：33+1 已如实记录，原因未证实；继续重复回放不会补足证据。
