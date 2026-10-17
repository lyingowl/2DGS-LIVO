# SVC-D2 revision1 定点复核

- 日期：2026-10-23
- 范围：仅 `tm_dynamic_order_live_review.md/json` 的 D2-B1..B4、报告/审计勘误及直接回归；未重开 D1/SVC-F/STOP/fixed40/旧 unknown 根因，未启动 ROS/GPU/bag，未改源码、`plan.md` 或旧交付。
- 输入：`tm_dynamic_order_live_revision1_report.md`、`dynamic_order_live/revision1/delivery.md`、`hash_manifest.json`、最小/完整 patch 与 replay。
- 证据：`output/s6/tmr_preflight/dynamic_order_live_revision1_review/`
- 结论：**production_wiring_ready=false；cpu_contracts_ready=false；report_usable=false（须与勘误合读，且不能当验收）；real_gpu_budget_validated=false**

B2、B3、B4 按 revision1 要求关闭；B1 的“commit 后立即发布”位置正确，但 revision1 同时取消了 live 模式旧尾部发布，且只在 `commit_accepted` 调用发布，导致源停顿或空候选后没有新 commit 时，已非空发布的陈旧动态组无法从生产主循环清除。这是 B1 的直接回归，仍构成阻断。

## 1. 阻断：D2-B1 陈旧输出清除不可达

**生产控制流（实际源码）。** `train_slam.py:4242` 调 `poll()`；`4251-4265` 的 `if reason == 'commit_accepted'` 内才在 `4252` 调用 `_publish_dynamic_voxel_snapshot`。该调用确实在无相机 `continue`（`4290`）和 AUX `continue`（`4445`/`4460`）之前；`5272-5303` 的 live 尾部不再发布，旧 `iteration % interval` 发布只在 legacy 分支 `5290`。

**独立复现（CPU，真实 commit/dispatch）。** `independent_checks.py` 用 AST 取出上述 `4251-4265` 生产分支并原样执行，不是手工调 helper：
1. 3 个不同 header/evidence 的真实 train 接纳 → 3 次真实 `DynamicVoxelMap` controlled commit；第 3 次 `confirmed_cells=300`，生产分支本地发布 300 点。
2. 源停顿，在最后一条原 cloud recv + 120 ms 调 `poll()`：返回 `no_pending`；生产分支条件为假，`publisher_messages` 仍为 3，**无 clear**。
3. 随后接纳一条新证据但候选为空：`poll()` 返回 `no_candidates`；生产分支仍为假，仍 **无 clear**。
4. 补充核对 gate 本身：同一时刻单独调用 helper 会以 `clock_unbound`（reference age 0.12 s）清空；另造“旧 A 组已确认、最新 B 组仍新鲜”的 6 次 commit 地图，在 200 ms 调用 helper 得到 `publish_late`、`publish_age=0.115 s`、`published_cells=0`。故 gate 能过龄清除，缺的是**生产可达性**。

**影响。** 最后一次非空发布后，只要源暂停或候选持续为空，消费者会一直保留旧动态云直到下一次 commit；这违反 SVC-F2 的陈旧输出清除合同。它是 revision1 禁止 live 旧定期发布后引入的直接回归，不是措辞问题。

**最小修复范围。** 仍只改现有 live 循环：`poll()` 未返回 `commit_accepted` 时，若上一轮已发布非空组且其最新证据 recv 年龄已超过 0.1 s，就在同一循环调用现有 snapshot/gate/clear helper 一次，并标记已清除直至下一次 commit。不要求新线程、新固定频率或 OS 硬实时。提交的 B1 测试在 `scripts/test_dynamic_order_live_revision1.py:250-261` 直接调 `_publish(...)` 证明 helper 可清，但没有证明生产分支会到达，不能作为关闭证据。

## 2. B2/B3/B4 复核（通过）

- **B2（关闭）。** 实际 producer/consumer 两线程：12 offer / 12 commit / 12 map updates，`handoff_missing_context=0`，offer 审计身份缺失 0，结束后 admission/evidence 表均 0。Provider `borrow_train_camera` 被阻塞时，offer 仍在 0.26 ms 内完成（交接锁不跨 Provider/Gaussian/GPU）。替换 pending 清旧 token（`offer_replaced=1`，表各 1 项），expiry、missing-context 路径清到 0，`shutdown()` 两表清空。
- **B3（关闭）。** 真实 `ros_bridge` 缓存 A→B 后两次查询分别 A/A/A 与 B/B/B；同 header 两条消息仍由同一 `best` 记录产出 evidence/binding；旧 3 值、4 值返回合同保留。live 预 attach 启动窗口（`dynamic_order_binding=True`、controller=None）用 binding 取得 provenance，且不调用 `get_lidar_provenance`；默认关闭时仍走旧 provenance 查询且不写 `lidar_binding`。
- **B4（关闭）。** 生产调用在 `train_slam.py:3888`，早于 controller 构造（`3954`）和 attach（`3965`）；有效 split 通过，missing/empty split、missing ledger、missing gate、missing stream 五项均 `SystemExit`，split 错误明确提到 `split_not_train`。

## 3. 时序与勘误（通过）

独立重算仍为 **130** 个由 probe source time + 唯一 bag header 可重建的 candidate、**223** 个 header 歧义 candidate、**5** 个 `[t,t+0.5)` 内 ≥3 candidate 的机会窗、其中 **5** 个满足 `min_dt=0.01 s`/`min_span=0.05 s`。脚本明确输出 `[t,t+0.5)`、`[latest-0.5,latest] plus min_dt/minspan`，并标为 candidate 机会，不冒充 actual matched provenance、production unknown 拒绝或同 cell 3-hit。probe 无 `input_provenance`/`evidence_id` 时保留 unknown，口径正确。

报告勘误：`tm_dynamic_order_live_revision1_report.md:12,29-31` 不能写“B1 关闭”及“5 次本地 publish 证明过期/无 cell clear”；其中 2 次是测试直接调 helper。其余 B2/B3/B4 描述与本次独立结果一致。修正文字不改变 B1 代码阻断。

## 4. 交付 hash 与 patch 重放（通过）

- `hash_manifest.json` 52 项 + 1 个外部报告，独立重算 sha256/字节数 0 不一致；`before_edit_hashes.json` 0 不一致。
- 8 个源码/测试/审计文件当前 hash 与 replay 记录一致。
- 在独立临时目录按 `patch -p1` 重放 `minimal_fix.patch`（对 revision1 before）和 `full_patch_vs_original_dirty_baseline.patch`（对旧 dirty baseline），均 8/8 逐字节等于当前树；旧基线只读复制，未修改。

## 5. 机器结果

| 检查 | 结果 |
| --- | ---: |
| revision1 `test_dynamic_order_live_revision1.py` 独立复跑 | 4 / 4 |
| 独立 B1 commit dispatch + stall/empty 回归 | 生产 clear 0 次（gate 单独调用可清） |
| 独立 B2 两线程 + 锁/清理 | 12 commit，0 泄漏，0.26 ms |
| 独立 B3 binding/预 attach/默认关 | 全部通过 |
| 独立 B4 启动前置 | 5 项拒绝 + 有效配置通过 |
| window audit | 130 / 223 / 5 / 5 |
| hash / minimal / full replay | 0 坏项，8/8 + 8/8 |

原 10 场景、D1 48/48、N5 7/7 沿用既有可用证据，未泛化重跑；本次只补 B1 新回归风险。

## 6. 明确不宣称

不宣称真实 GPU 成本、0.1 s 可达、ROS 端到端时延、动态确认率或 95% 服务；不宣称 130/223/5 是实际 matched provenance 或同 cell 命中；不重开旧 D1/SVC-F/STOP/fixed40。B2/B3/B4 与勘误/hash 不需返工；下一步只修 B1 的 live 陈旧输出清除可达性并补生产路径 CPU 正例。
