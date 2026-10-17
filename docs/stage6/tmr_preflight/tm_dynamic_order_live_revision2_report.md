# SVC-D2 revision2 报告（仅 D2-B1-REGRESSION）

- 日期：2026-10-23
- 范围：只修 revision1 审查唯一剩余阻断 `D2-B1-REGRESSION`；未重开 B2/B3/B4、D1/SVC-F/STOP/fixed40/旧 unknown，未改 `plan.md`、旧报告、旧交付或旧 review，未启动 ROS/GPU/bag/live，未 commit/push。
- 结论：**源停顿或空候选后的陈旧非空输出清除已在既有主循环中 CPU 可达并端到端复现；仍不是真实 GPU/ROS 预算验证，production 最终结论交独立 Reviewer 定点复核。**

## 1. 工程结果先说：clear 何时触发

- `commit_accepted` 仍然在 poll 后立即走原 snapshot/gate/publish，不分叉、不延迟。
- 非 commit（本轮实测 `no_pending` 与 `no_candidates`）若此前有一次“实际本地返回且非空”的发布组，且当前时刻已到该组**最早** `cell evidence/latest reference` 的 `recv + 100 ms`，同一主循环会再走同一 helper 的 snapshot/gate/clear，一次发布空云。
- 真正本地 `publish()` 返回且 `published_cells == 0` 后解除 armed；同一时刻再次 poll 不会重复 clear。仍新鲜的组不会被提前清；从未有过非空发布时不会发无意义空 clear。
- 该分支仍在旧 no-camera `continue` 和 AUX `continue` 之前；legacy `iteration % interval` 触发条件未改，默认关闭时 N0 路径不变。没有新增线程、固定频率或改检测/来源/窗口阈值。

## 2. 最小修复

文件：`train_slam.py`（主 loop 与共用 helper），以及新增 CPU 回归 `scripts/test_dynamic_order_live_revision2.py`。

- 共用 helper 只多返回紧凑元数据：`expiry_mono_ns = min(所有 confirmed cell evidence recv, latest reference recv) + max_publish_age_ns`，以及 `local_publish_ok`（仅真实本地 `publish()` 返回成功；`external_ack` 始终为 false）。
- 主 loop 新增 `_live_stale_publish_expiry_ns`。commit 非空本地发布成功后 armed；非 commit 且到期才复用同一 helper；本地空 clear 成功后解除。未到期不重发旧非空，未 armed 不 clear。
- 原始 evidence/header/recv 不重写，不刷新旧组 receive；最新单一观测不能给旧组续命。

## 3. CPU 结果（真实生产 dispatcher，非手工调 helper）

测试从 `train_slam.py` 用 AST 抽取并原样执行实际 `if dynamic_order_live is not None` 主循环块；三组真实 evidence 经真实 `CameraProvider`/`BoundaryLedger`/D1 commit 后，第 3 次 `confirmed_cells=300`、本地发布 300 点。

| 场景 | 结果 |
| --- | --- |
| 源停顿 `no_pending` | 原 recv + 50 ms 仍新鲜，clear 0；原 recv + 120 ms 生产 dispatcher 新增 1 条宽 0 空 clear；再次 poll 无重复 clear，armed 解除 |
| 新空候选 `no_candidates` | 原 recv + 120 ms 生产 dispatcher 新增 1 条宽 0 空 clear；再次 poll 无重复 clear，armed 解除 |
| 混龄组 | 旧 A 最后 recv 85 ms、最新 B/reference 145 ms，组到期 185 ms；180 ms 仍不清，200 ms 清；未按最新观测延长到 245 ms |
| 无先前非空 | 非 commit poll 不发 clear，publisher 消息 0 |
| 静态接线 | dispatch 4269–4327、live publish 4296 均早于 no-camera 4347 与 AUX 4502/4517；legacy publish 5347 保持其后 |

- revision2 专项：**5/5**。
- 直接相关旧回归各跑一次：revision1 **4/4**，原 live 套件 **10/10**。
- 结果文件：`revision2/results/cpu_revision2.json`、`cpu_revision2_stdout.txt`、`original_suite_rerun.txt`、`revision1_cpu_rerun.json/txt`。

## 4. 明确不宣称

不宣称真实 GPU 成本、0.1 s 可达、真实 ROS/端到端时延、外部订阅 ACK、动态确认率或 95% 服务；不把本 CPU 结果当作真实 GPU 预算验证。B2/B3/B4 维持关闭，不再返工。

## 5. 交付与重放

- 交付目录：`output/s6/tmr_preflight/dynamic_order_live/revision2/`
- 修改前源码快照/hash：`before_edit/`、`before_edit_hashes.json`
- 增量修复：`minimal_fix.patch`（对 revision2 before_edit，9 文件重放逐字节一致）
- 原 dirty 基线完整增量：`full_patch_vs_original_dirty_baseline.patch`（对保留基线，9 文件重放逐字节一致）
- 重放结果：`replay/replay_check.json`；完整清单：`hash_manifest.json`（含外部本报告 hash）
- 本轮未改旧 revision1 报告/交付/review，旧快照保留。
