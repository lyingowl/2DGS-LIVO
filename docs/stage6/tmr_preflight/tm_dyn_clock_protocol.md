# DYN-C 发布时钟协议设计

日期：2026-10-22  
Revision1：修正源域 age 归一，明确“普通乱序≠seek”。
范围：plan.md §12.8.25.3 DYN-C。只做协议/验收设计，不做生产接线、不运行 GPU。  
输入事实：DEPTH-D 已接受的“recv 查询混源时间”根因；N5 报告中 `source_to_publish_latency_sec≈6.02×10^7 s` 的错误延迟；当前动态发布均为 empty clear cloud。该数值是既有记录，不是本批新测量。

## 1. 问题边界

当前发布侧把“源时间戳”与“当前墙钟”直接相减，导致历史 bag 时间（2023）与主机墙钟（2026）相差约 6.02×10⁷ s。该数值只能说明**混用了两个时钟域**，不能说明真实处理延迟，也不能用负年龄/截断把证据伪装成新鲜。

本协议把四类时间分开：

1. **源域**：ROS header stamp、bag progress、回放水位；
2. **主机单调域**：接收、决策、发布；
3. **播放纪元**：回放方向/水位重置；
4. **外部排队域**：接收前在 ROS/播放器队列中的时间，**未知**，不得用 stamp 差冒充。

## 2. 字段表

| 字段 | 时钟域 | 产生点 | 语义 | 缺失/异常 |
|---|---|---|---|---|
| `source_stamp_sec` | 源（绝对） | 消息 header | 传感器/包内绝对时间 | 非有限 → unknown |
| `bag_progress_sec` | 源（相对冻结 origin） | publisher/sidecar | 当前记录进度；**不能直接与绝对 stamp 相减** | 缺 sidecar → unknown |
| `epoch_source_origin_sec` | 源（绝对） | 播放 epoch 建立点 | 当前 epoch 的绝对源时间原点 | 缺失 → 不计算 age |
| `replay_watermark_relative_sec` | 源（相对） | 当前回放水位 | 相对 epoch origin 的进度 | 与 origin 缺失 → unknown |
| `replay_watermark_source_sec` | 源（绝对） | 计算 | `epoch_source_origin_sec + replay_watermark_relative_sec`；若 publisher 只给相对进度，必须在此归一 | 不得把相对水位当绝对 stamp |
| `receive_monotonic_ns` | 主机单调 | 接收回调 | 进入处理链 | 必填 |
| `decision_monotonic_ns` | 主机单调 | 运动/确认决策 | 证据被接受/拒绝 | 必填 |
| `publish_monotonic_ns` | 主机单调 | 发布点 | 消息实际发出 | 必填 |
| `processing_latency_sec` | 主机单调 | 计算 | `(publish - receive)/1e9` | 仅此项用于 0.1 s 门 |
| `evidence_age_sec` | 源（绝对） | 计算 | `replay_watermark_source_sec - source_stamp_sec`；仅同 epoch | 不得用 `bag_progress_sec - source_stamp_sec` |
| `watchdog_age_sec` | 主机单调 | 看门狗 | 距最近一次**新观测**的单调时间 | 与源 TTL 独立记录 |
| `epoch_id` | 播放纪元 | 回放控制 | 真正 seek/回退时递增 | 普通乱序不递增 |
| `replay_direction` | 源 | 回放控制 | forward/backward/paused | 未知 → 不发布确认 |
| `out_of_order` | 源 | 接收/回放 | 单条 stamp 旧于上一条，但水位未回退 | 只标乱序，不当作 seek |
| `seek_evidence` | 源 | 回放控制 | 水位回退或显式 seek/backward 控制 | 只有此项开新 epoch |
| `out_of_order_count` | 源 | 接收/回放 | 普通乱序次数 | 不清状态 |
| `duplicate_stamp_count` | 源 | 接收/回放 | 同 epoch 内 source_stamp 相等/重复次数 | 不算新观测，不刷新看门狗 |
| `seek_count` | 源 | 回放控制 | 真正 seek/回退次数 | 每次清状态并递增 epoch_id |
| `queue_delay_sec` | 外部 | 不可观测 | 接收前排队 | **unknown**，不得填 0 |
| `lidar_bind_dt_sec` | 源 | 深度绑定 | 相机帧与 LiDAR 云源时间差 | 独立门 ≤0.1 s |

## 3. 三个门限的精确定义

| 门限 | 值 | 时钟域 | 作用 | 失败动作 |
|---|---:|---|---|---|
| 处理延迟上限 | 0.1 s | 主机单调 | `processing_latency > 0.1` 即超时；`<= 0.1` 接受 | 不发布“新鲜”证据；发空/撤销消息并记录 `processing_timeout` |
| 证据 TTL | 0.5 s | 源（绝对） | `evidence_age > 0.5` 即过期；`<= 0.5` 新鲜 | 证据过期；撤销对应体素/发布空清云 |
| 无新观测看门狗 | 0.5 s | 主机单调 | `watchdog_age > 0.5` 触发；`<= 0.5` 不触发 | 暂停/停流时清理发布状态；不把旧证据当当前 |
| LiDAR 绑定 | 0.1 s | 源（绝对） | `lidar_bind_dt <= 0.1` 绑定；`> 0.1` 不绑定 | 不绑定深度，标 unknown |

两个 0.5 s 必须分别出现在日志/消息中（`evidence_ttl_sec`、`watchdog_age_sec`），不能合并成一个“0.5 s 新鲜度”。

**“新观测”定义：** 同 epoch 内只有 `source_stamp` **严格前进**（`source_stamp > last_source_stamp`）才算新观测。`source_stamp` 相等视为重复 stamp：计入 `duplicate_stamp_count`，不刷新 `watchdog_age`，不延长 TTL，不产生新的确认/发布。单条 stamp 回退但 watermark 不回退仍只算普通乱序（`out_of_order_count`），不算 seek。

**边界语义：** 处理延迟 `<=0.1` 接受、`>0.1` 超时；源 TTL `<=0.5` 新鲜、`>0.5` 过期；看门狗 `<=0.5` 不触发、`>0.5` 触发；LiDAR 绑定 `<=0.1` 接受、`>0.1` 标 unknown。实现和验收不得使用未写明的 `>=` 变体。

`queue_delay_sec` 在接收前不可观测，报告中必须写 `unknown`；`processing_latency_sec` 不是传感器端到端延迟。

**绝对不能**用 `bag_progress_sec - source_stamp_sec` 或 `replay_watermark_relative_sec - source_stamp_sec` 计算 age：前者是相对冻结 origin 的进度，后者是 epoch 相对进度，与绝对 stamp 不同域。必须先通过 `epoch_source_origin_sec` 归一到绝对源域，再相减。

## 4. 状态机

```
epoch E (origin_abs = epoch_source_origin_sec), state=EMPTY
  │
  ├─ 新观测 (source_stamp 前进, 同 epoch, watermark_source 不倒退)
  │     ├─ evidence_age <= 0.5 且 processing_latency <= 0.1
  │     │     → 接受证据，更新 confirmed/publish
  │     └─ 超时
  │           → 拒绝为当前证据；若已有确认证据则按 TTL 撤销
  │
  ├─ 普通乱序 (source_stamp < 上一条, 但 watermark_source 未回退)
  │     → out_of_order=true；out_of_order_count+1
  │     → 不递增 epoch、不清状态、不把旧观测当 seek
  │
  ├─ 源水位不动 (paused)
  │     ├─ evidence_age 随源域不变
  │     └─ watchdog_age > 0.5 → 清空发布状态/发空清云
  │
  ├─ 真正 seek / backward 回放
  │     （watermark_source 回退，或 replay_direction=backward/显式 seek）
  │     → epoch += 1；清 pending/confirmed；seek_count += 1
  │     → 以新 origin 重新归一 absolute watermark
  │     → 不夹断负年龄、不沿用旧 epoch 的 TTL
  │
  └─ 空云/撤销消息
        → 携带 epoch、reason、source watermark；不算一次“新观测”
```

## 5. CPU 验收设计（本批不实现生产接线）

用可注入的 `clock()`（主机单调）与可控 `replay_watermark` 构造合成证据，不要求真实云非空作为时钟修复通过条件。

| 场景 | 注入 | 期望 |
|---|---|---|
| 历史时间正常回放 | source_stamp=2023，watermark_source 同域同步前进 | 只用源域 `watermark_source - source_stamp` 判定；不被墙钟差拒绝 |
| 相对水位归一 | publisher 只给 `replay_watermark_relative` | 先加 `epoch_source_origin_sec` 再算 age；禁止相对减绝对 |
| 暂停 | watermark_source 停住，主机时钟前进 | `evidence_age` 不增长；`watchdog_age` 0.5 s 后清空 |
| 倍速 | watermark_source 2× 前进 | `processing_latency` 只用主机单调；不因源速度快而误判 |
| 普通乱序 | 单条 source_stamp 回退，watermark_source 不回退 | `out_of_order=true`；epoch 不变；状态不清；不记 seek |
| 重复 stamp | source_stamp 与上一条相等 | `duplicate_stamp_count+1`；不算新观测；不刷新看门狗/不延长 TTL |
| 真正 seek/backward | watermark_source 回退或显式 seek/backward | 新 epoch，清状态，`seek_count+1`，不产生负年龄 |
| 处理超时 | publish−receive >0.1 s | 拒绝为新鲜证据，记录 `processing_timeout` |
| 空云撤销 | TTL 到期/看门狗触发 | 发一次带 epoch 的 clear；重复 clear 幂等 |
| 接收前排队 | 不可观测 | 输出 `queue_delay_sec=null/unknown`，不填 0 |

验收输出至少包含：`epoch_id`、`source_stamp`、`replay_watermark`、`processing_latency_sec`、`evidence_age_sec`、`watchdog_age_sec`、`queue_delay_sec=unknown`、决策（accept/reject/clear）与原因。

## 6. 与 DYN-P 的接口边界

- 本协议只修“时间判定/发布清理”，不制造运动证据；确认体素仍稀少不能靠放宽 TTL/min_hits 解决。
- 0.5 s TTL 是**证据有效期**，不是“静止判据”；没有检测到运动不等于已证实静止。
- 前端硬删、历史删点不在本批；发布空清云只撤销当前证据，不恢复已删除历史点。
- 接线实现须按用户后续授权；本批只交设计与 CPU 验收表。
