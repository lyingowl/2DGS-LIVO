# KF-OBS-P Revision2 最终有限复核

日期：2026-10-22  
范围：只关闭上一审查 2.1–2.4；不重审 preflight/wrapper/index/生产端点。  
未启动 GPU/ROS；只做 CPU 小反例，未改 source/plan/manifest/旧 review。

## 裁决

**`prepare_ready = false`。** 上一轮四项阻断已基本关闭；剩余一个实际问题：
共同 `ready/deadline` 锚点使用 **1 ms 容差**，CPU 反例显示 R3 ready 相对 R4 ready
偏移 0.5 ms 仍被接受。预算 `deadline-ready` 的 1 ms 容差有实际依据（本次实测比
139.869257 s 少 265 ns，属 release-plan 浮点/取整），但不应套到本应精确共同的
ready/deadline 字段上。**本轮不给新 GPU 授权或 guard。**

## 1. 已关闭项

- `_r4_events` 先存在性检查，使用 `sqlite3.connect(uri + '?mode=ro', uri=True)`；
  缺 DB CPU 反例不再创建文件。
- `analyze` 默认输出到 `attempt.parent.parent/analysis/`，不在原 attempt；pre-reg §9
  的显式 `--out` 也指向 package `analysis/`。该输出是唯一显式产物。
- token 全集：request/acquire/submit/completion/reject/cancel 全部按 token 建表；
  completion-only/submit-only/orphan/acquire-only 有独立状态；主动 reject/cancel 不再
  落 missing_submit；负时长/重复 token 进入 `invalid_records` 并从 paired 分位统计排除。
- 时间字段优先用 payload `request_monotonic_ns/acquire_monotonic_ns/submit_monotonic_ns/
  completion_monotonic_ns`，事件 `monotonic_ns` 只作 fallback。
- `_scope` 使用 `[ready, deadline)`（`<`）；`last20s` 同域；末 20 次按 scope time
  + token 升序；quantile 为 linear；mapqueue 明确 `null/unknown`；map mutation 独立表。
- 测试 `test_tm_kf_submit_pilot.py` **22/22**，真实 wrapper + fake launch/master；
  `test_tm_kf_submit_pilot_analyze.py` **21/21**，包含 mode=ro/缺 DB、默认输出、
  deadline exclusive、active reject、orphan completion、negative duration 等。
- `bad_index` 测试已改用 tempdir；实际包 `inputs/` 只有 normalized index。
- manifest 的 3 个新增脚本、generated runs/bagfacts/commands、index 均列入；旧
  index/reference 未覆盖。task patch 7169f5…，manifest 958256…，report d34873…，
  prereg 2da746…，delivery dbf7f7… 与当前文件一致。

## 2. 真实生产锚点核对

从既有 `attempt_20261022T082053Z` 直接读取：

| 字段 | 值 |
|---|---:|
| R4 `ready.monotonic_ns` | 113956248783872 |
| R3 manifest `ready_monotonic_ns` | 113956248783872 |
| R4 `deadline_bound.common_deadline_ns` | 114096118040607 |
| R3 manifest `common_deadline_monotonic_ns` | 114096118040607 |
| terminal `common_deadline_monotonic_ns` | 114096118040607 |
| 实际 `deadline-ready` | 139869256735 ns |
| 名义 139.869257 s | 139869257000 ns |
| 差额 | -265 ns |

因此：

- R3/R4/terminal 的真实共同 ready/deadline 字段存在且同语义，实际差值为 **0 ns**；
  ready marker 的毫秒级 wall/monotonic 差不是这套共同锚点。
- 预算 1 ms 容差有依据：实际 -265 ns 来自 release-plan 的浮点/取整，不是日志时钟。
- 但当前代码对 ready/deadline 也使用 1 ms：CPU 反例 R3 ready = R4 ready +
  500000 ns 时 `anchor.valid=true`、`ready_delta_ns=500000`、无 reasons。
  这会让不同共同锚点在 1 ms 内被误认为同一锚点。

**最小修法**：R3/R4 ready、R3/R4/terminal deadline 用 **0 ns 精确比较**；
仅保留 `deadline-ready` 对 139.869257 s 的 1 ms rounding tolerance（或从 release
plan 计算期望值），并记录 `budget_offset_ns`。补一个 500 µs common-anchor drift
必须拒绝的 CPU 反例；预算 500 µs offset 可明确按 rounding 规则判断。当前
`anchor_conflict` 测试只用 1 s terminal drift，未覆盖该边界。

## 3. 边界与结论

- `quality_endpoint` 与 `observation_valid` 保持分离；缺锚点/缺 submit/缺 completion
  不可判；质量/95%/guard 未改，也不从 proxy 补造。
- 除上述 1 ms 共同锚点容差外，未发现上一轮四项阻断的残余；测试自报 22/22、21/21
  与新增反例一致。
- 因此 `prepare_ready=false`，唯一剩余具体缺陷为 common ready/deadline tolerance；
  修法与 CPU 反例见上。本项关闭后仍只给准备授权，不给新 GPU 执行。

产物：

- 本审查：`docs/stage6/tmr_preflight/tm_kf_submit_pilot_revision2_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_submit_pilot/review/kf_submit_pilot_revision2_review.json`
