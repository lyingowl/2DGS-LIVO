# SVC-A1 独立复核：动态体素反馈 FAST-LIVO2 保守清理

复核对象：`output/s6/tmr_preflight/fast_livo_cleanup_a1/` 第三次成功 30 s 运行、两工作树本轮增量源码、`tm_fast_livo_cleanup_report.md`。只读复核；未启动 ROS/bag/训练，未改代码、plan、报告或原日志；未复跑定点测试，使用现有检查结果并对已有 JSONL 做只读统计。D5/D6 历史不重开，D7/D8 关闭保持。

## 结论（先看）

**这次 30 s 的原始数据、账本和 LIO 精确删点子集可采信；但不能按“三项验收全部通过”采信。**

- **第 1 项：条件通过。** 会话/来源/帧坐标和 LIO 删点落入请求 cell 的证据成立；但 VIO 不是按“LIO 实际成功删点 cell”清理，且跳过覆盖只是 plane 中心命中的子集，不是完整受影响节点覆盖。报告声称 VIO 只在 LIO 实际删点 cell 内删除，与源码和日志不符。
- **第 2 项：整体未达标。** 生产发布 confirmed 483 条中，实际执行 251 条（52.0%）；222 条被替换（45.96%），10 条未到达消费端（2.07%）。执行子集 251/251 ≤100 ms 只是条件结果，不能代表整体。
- **第 3 项：通过（部分路径仅定点）。** candidate/unknown/stale 在实跑中只跳过、不清图；空 confirmed、过龄 confirmed、真实重启/旧会话只有定点测试。

**阻断验收：** 第 2 项总体覆盖；VIO 清理范围声明。  
**有限范围可用：** 若用户接受“仅 LIO 可精确重建子集 + latest-only 替换”，LIO 删点路径本身可采信；需先修正 VIO 范围或把规则明确改写为“confirmed 请求格”，并把覆盖缺口写进验收。  
**未发现：** LIO/VIO 裸指针双重释放、空 plane 非法状态、父副本复活的证据；这些子项通过源码与定点检查。

## 三项验收

### 1. 帧坐标/会话/实际执行范围：条件通过

成立的部分：

- 848/848 条收到的 status 均为 `online_session`、同一 `session_id`，`source_unknown/layout_unknown/source_duplicate` 均为 0；`frame_id=camera_init`。
- D5 实收真实云 1181 条 = LIO 591 + VIO 590；LIO 591 条按实际 `header.seq/stamp` 接纳；`source_unknown` 未放行，不是 sidecar 猜测。
- 两边均使用 `floor(world/0.1)`；负坐标/边界有定点测试。实跑 447 个唯一负坐标请求格，190 次执行含负坐标，其中 97 次同时有 LIO 删点。
- LIO 删点必然落在本次请求 cell 集合内：`lio_points_removed=1256` 个支持条目，其中 146 条祖先副本，主支持条目至多 1110；plane 重建 215、清空 4、退化 0。
- 空节点重置、父/子副本同步过滤、VIO 裸指针释放均通过现有 C++ 定点检查。

不成立或未证明的部分：

- **VIO 范围**：源码把**全部请求 cell**传给 `pruneVisualMap`，不是 LIO 实际删点 cell 集合。251 次执行中 134 次 LIO 删点为 0；其中 19 次仍删除 VIO 共 53 点；另有 12 次含 skipped 节点的执行删除 VIO 34 点。**53/126 VIO 删点明确发生在 LIO 删点为 0 的执行中**，因此报告“VIO 只在 LIO 实际删点 cell 内删除”为错误陈述。
- **跳过覆盖**：47 个 skipped 节点只是“plane 中心落入请求格”的计数；该条件还可能包含支持完整但该 0.1 m 格内没有点的 plane，因此它既不是完整的“支持已丢弃”计数，也不能当作完整受影响节点覆盖。`skipped_incomplete_nodes=0` 只说明没有“仍有目标点且完整性标志为 false”的节点，不能证明没有支持已丢弃的节点。
- **逐 cell 删除 key 未记录**：只能证明删点属于请求集合，不能给出每个负坐标格各自的删除明细。
- **消费端 seq 复核边界**：FAST-LIVO2 侧只校验 session/frame；在线 seq/stamp 的一致性由 D5 的 `OnlineSessionGate` 保证并写入 status，消费端没有再与自身 `cloud_publish` seq 做二次比对。
- **float32→double 边界**：D5 的 cell 由发布 float 点生成，消费端由 LIO 的 double `point_w` 重新 floor；floor 约定和负整数解析有测试，但同一物理点跨表示在 0.1 m 边界上的逐点一致性没有直接证据。

### 2. 发布→消费完成延迟：整体未达标

| 口径 | n | p50 | p95 | max |
| --- | ---: | ---: | ---: | ---: |
| status 发送 call→return | 848 | 0.098 ms | 0.148 ms | 0.788 ms |
| status 发布→消费接收（全部收到） | 848 | 0.789 ms | 9.337 ms | 32.753 ms |
| status 发布→消费接收（执行子集） | 251 | 0.814 ms | 13.823 ms | 27.958 ms |
| status 发布→动作完成（执行子集） | 251 | 14.647 ms | 33.710 ms | 43.398 ms |
| 原 cloud recv→动作完成（执行子集） | 251 | 72.678 ms | 89.166 ms | 97.829 ms |
| 清理动作本身（执行子集） | 251 | 0.249 ms | 0.410 ms | 0.482 ms |

- 执行子集 **251/251 ≤100 ms**；动作本身 **max 0.482 ms**。
- 但生产发布 confirmed 483 条中只有 **251 条执行（52.0%）**；**222 条被替换（45.96%）**，**10 条未收到（2.07%）**。按 plan 的“替换/未消费均记未达标”，整体不达标。
- 账本闭合：`483 = 251 + 222 + 10`；`848 = 251 + 117 + 479 + 1`。
- 10 条缺失全部是 confirmed，集中在最后约 2.2 s（seq 1062…1150），无回调记录；**原因未证实**。该突发模式与 subscriber queue_size=1 在单线程消费忙时丢消息一致，但没有 ROS 传输计数/回调间隔证据，不能写成已证明。
- D5 发布侧的 483/483 confirmed timely（以及历史 96.08%）不能替代 A1 端到端 52.0%。

### 3. 空/candidate/unknown/过龄：通过（部分仅定点）

- 实跑 candidate 74 条、unknown 301 条（269 stale_output、29 no_dynamic_evidence、3 stale_drop）均只跳过，未触发地图整片清空。
- 117 条 skipped 均为 `not_confirmed`；1 条 unconsumed 为 shutdown 时的 unknown stale_output。
- 消费端独立按 D5 原始 cloud `recv_mono_ns` 检查 100 ms；本次 confirmed 接收年龄 max 97.32 ms，未出现运行期 confirmed 过龄拒执行。
- 空 confirmed、过龄 confirmed、session mismatch、真实重启/旧会话迟到 cloud 只有定点/在线来源测试；实跑只有单会话，不能把测试覆盖当作运行覆盖。
- 当前源码在成功后增加了 `frame_id == camera_init` 检查；离线复查显示本次 589 帧/848 status 全部 camera_init，行为不变，但未复跑，且没有直接的 frame mismatch 定点测试。
## 覆盖与计数口径

| 项 | 值 |
| --- | ---: |
| 生产发布 confirmed frames | 483 |
| 消费端收到 confirmed | 473 |
| 发布 confirmed 唯一 cell | 2492 |
| 收到 confirmed 唯一 cell | 2443 |
| 执行版本请求唯一 cell | 1077（仅是 executed 版本并集） |
| 执行版本请求 cell 实例 | 1709 |
| 精确删除 cell 实例（各版本求和） | 263（全局唯一 ≤263） |
| 263 / 2492（发布唯一 cell 上界） | ≤10.6% |
| 263 / 1709（请求实例） | 15.4% |
| 263 / 1077（执行版本唯一请求） | 24.4% |
| 有 LIO 删点的执行 / 全部执行 | 117 / 251 = 46.6% |
| LIO 删点为 0 的执行 | 134 / 251 |
| 仅删 VIO、LIO 为 0 的执行 | 19 / 251 |
| 未删任何东西的执行 | 115 / 251 |
| replaced confirmed 唯一 cell | 1924；其中 558 出现在执行请求，1366 从未出现在执行请求 |
| missing 10 唯一 cell | 109；其中 52 出现在执行请求，57 从未出现 |

2492 由 `node_frames.jsonl` 的 `confirmed_points`（4 位小数）重建；收到的 2443 以 status `cleanup_cells` 为准；边界舍入可能造成少量差异。

计数定义：

- `eligible_nodes=301`、`skipped_nodes=47`、`planes_rebuilt=215`、`planes_emptied=4` 都是**按执行版本的节点访问计数**，不是唯一地图节点/plane；`candidate_nodes=301` 只计有目标点的节点，47 个 no-support plane 是额外计数。日志没有 node key，不能计算唯一节点覆盖。
- `lio_points_removed=1256` 是 `temp_points_` 条目数，含 146 条祖先副本；主支持条目至多 1110，不能当作独立物理点数；精确不同物理点数不可由现有日志推出（≤1110）。
- `vio_points_removed=126` 是独立 `VisualPoint` 对象数；其中 53 个在 LIO 删点为 0 的执行中删除，不应表述为“LIO 成功范围内”。
- 47 个 skipped 是 plane-center 命中计数；完整受影响节点覆盖不成立，也不能把它当作“支持已丢弃”的精确计数。

## 首次确认等待

Coder 报告写“N/A：没有同 cell 的 candidate→confirmed 记录”，但 `node_frames.jsonl` 同时包含 `candidate_points` 和 `confirmed_points`，可按 cell 重建。独立复核口径：对每个 confirmed cell 的首次 confirmed，向前找连续 candidate 观测（最后观测距 confirmed ≤0.5 s，与 D5 `confirm_window=0.5 s` 对齐），取该连续段起点到首次 confirmed 的间隔。

- 2,492 个 confirmed cell 中 2,484 个有有效前置 candidate；8 个不可得。
- **首次确认等待：p50 0.294 s，p95 0.493 s，max 3.70 s**（per-cell，非全局首帧；cell 重入/复用会造成长尾，需保留该 caveat）。
- 该值与“已确认后的发布→消费延迟”完全分开；不能用全局首帧间隔替代。

## 阻断缺陷与有限范围

### 阻断验收

1. **第 2 项整体覆盖**：251/483 = 52.0%，222 replaced、10 missing；不能以执行子集 100% 代替整体。若要求“所有生产发布 confirmed 都按预算完成”，当前 latest-only + 单线程消费结构不满足。
2. **VIO 范围与报告声明**：源码/日志证明 53/126 VIO 删点发生在 LIO 删点为 0 的执行中；报告第 37、100、125 行的“VIO 只在 LIO 实际删点 cell 内删除”为错误。若按用户“VIO 仅清理 LIO 实际成功空间范围”的字面要求，这是阻断；若用户把规则改写为“confirmed 请求格内 VIO 也可精确删除”，则降为文档/范围声明缺陷，但仍需改报告。

### 有限范围（可接受但需写清）

1. **完整性标志缺第四条路径**：`cut_octo_tree()` 在 leaf plane 超过 `max_points_num_` 时 swap `temp_points_`（`src/voxel_map.cpp` 约 199–205 行）但未置 `supports_complete_=false`。当前不会造成误删（支持已空，`removed_here=0`），但“完整性标志覆盖所有原点丢弃路径”的保证不完整；应补标志和定点测试。
2. **覆盖统计不足**：报告只给 251 执行、1077 请求唯一格、263 执行 cell 计数，未给 2492/2443 分母、117/251 有 LIO 删点、134/251 空执行、1366/1924 replaced cell 未进执行请求、57/109 missing cell 未进执行请求。覆盖不足本身是保守首版的合理结果，但必须量化，不能只写“大量”。
3. **首次确认等待**：N/A 不成立；应按上面的 frame-log 口径补上，或明确说明“status-only 不足、frame log 足够”。
4. **10 条缺失原因**：应改为“未收到，原因未证实”；可保留“最后 2.2 s 集中、与 queue_size=1/消费忙一致”作为推断，不能写成已证明。
5. **运行源码与当前源码不完全一致**：成功运行 23:57，`src/dyn_cleanup.cpp` 00:08 又加了 frame_id/ wall 边界检查；报告已说明未复跑，离线复查行为不变。另报告引用的 `baseline/fastlivo_tracked_start.patch` 不存在，需补文件或改引用。

### 可采信的部分

- 账本算术、会话/来源身份、D5 真实云计数、负坐标 floor 测试、LIO 精确删点与 plane 重建/空重置、父子副本同步过滤、VIO 指针所有权、candidate/unknown/stale 只跳过不清图。
- 执行子集的时延与动作开销；但只能作为条件分布，不能作为整体 confirmed 的达标率。
- attempt1/attempt2 失败记录保留且未并入成功样本。

## 收口建议

- **若要求三项全过**：先修 VIO 范围（把 LIO 实际执行 cell 集合传给 VIO，而非请求集合），并改变消费模型以覆盖 replaced/未到达（例如累计 confirmed cell 或提高消费频率），再按同一 30 s 配置复跑一次；第 2 项不能靠解释 251/251 通过。
- **若接受有限范围**：把第 2 项明确记为“整体 52.0%，latest-only 设计限制”，把第 1 项写成“LIO 精确子集通过；VIO 规则待定/已改写”，补覆盖与首次确认等待，修完整性标志；此时 LIO 精确删点子集可用于工程，但不能宣称完整受影响节点覆盖。
- **报告必须修正**：VIO 范围陈述、首次确认 N/A、覆盖分母与 117/134/19/115、缺失 10 原因、节点计数为访问计数、baseline 文件引用。
