# KF-OBS-P 最终收口复核

日期：2026-10-22  
范围：只核 revision2 唯一共同锚点缺陷与最终 hash；不重开已通过 preflight/wrapper/
index/生产端点。未启动 GPU/ROS，未改 source/plan/manifest/旧 review。

## 裁决

**`prepare_ready = true`。** 共同 R3/R4 ready 与 R3/R4/terminal deadline 已改为 0 ns
精确比较；500 µs ready/deadline drift 反例已被测试拒绝。仅准备完成，**真实单臂尚未运行**。

## 1. 锚点核对

代码当前：

- R3 `ready_monotonic_ns` 与 R4 `ready.monotonic_ns`：`int(...) != int(...)` 即
  `r3_r4_ready_conflict`，无 1 ms 容差。
- R4 deadline 与 terminal/R3 `common_deadline_monotonic_ns`：
  `int(...) != int(...)` 即冲突，无 1 ms 容差。
- `deadline - ready` 对名义 `139.869257 s` 仍保留 **1 ms** rounding tolerance，
  单独记录 `budget_offset_ns`。
- ready marker 的 wall/monotonic 日志不被当作共同锚点。

实际既有 attempt `attempt_20261022T082053Z`：

| 字段 | 值 |
|---|---:|
| R4/R3 ready | 113956248783872（相同） |
| R4/R3/terminal deadline | 114096118040607（相同） |
| 实际 deadline-ready | 139869256735 ns |
| 名义 139.869257 s | 139869257000 ns |
| offset | -265 ns |

因此实际生产字段存在且同语义；R3/R4/terminal 共同锚点为 0 ns 相等。1 ms 仅用于
release-plan 浮点/取整预算，依据是实际 -265 ns，不是日志时刻差。测试已覆盖：

- `ready_500us_rejected`
- `deadline_500us_rejected`
- analyze **23/23**；编排 **22/22**。

## 2. 最终 hash

| 项 | SHA256 |
|---|---|
| `task_increment.patch` | `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f` |
| `prepare.json` | `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44` |
| `manifest.json` | `df6f6d7f8d6243eeb18dd26d34ff7fb1d18f508742c9ce620d4e8252a902611e` |

manifest 内的 task_patch/prepare 引用与实际文件一致；未发现最终 hash 冲突。

## 3. 边界

- 本结论只是 CPU 准备就绪，不表示真实单臂已执行、不表示质量/服务/实时性通过。
- 无新 GPU/ROS 授权、无 guard band、无新任务或额外循环审查。
- KF-END 已通过项不在本轮重审。

产物：

- 本审查：`docs/stage6/tmr_preflight/tm_kf_submit_pilot_final_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_submit_pilot/review/kf_submit_pilot_final_review.json`
