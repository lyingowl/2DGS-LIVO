# PF1 修复独立 Review — F2/F3/F4（plan.md §12.8.24.22）

Reviewer：PF1-Fix 独立会话（不继承 Coder 自评）。范围：`utils/tmr_handshake.py`、
`utils/tmr_boundary.py`、`scripts/pf1_handshake.py` 及新增针对性测试，相对
`output/s6/tmr_preflight/pf1_current_bag_fix/baseline/*.before`（= 原 PF1 封包文件）。
实际 bag 不改，沿用已独立核过的 120/140 manifest；未扫 1.5GB bag，未跑 ROS/GPU/训练/录制。
仅新增本报告与 `output/s6/tmr_preflight/pf1_current_bag_fix_review/`，未改 Coder/plan/旧 report 或 artifact。

## 结论

**PASS（三项均关闭）**：F2 超时顺序一致性、F3 真实 R3Probe 目标参数化、F4 流式 payload 三项
在 CPU 层独立复现通过。修复包已封包，patch 与 checks.json 自洽，原 PF1 产物未改。
真实服务/成本未预先跑（本轮不要求），报告已如实保留服务窗不足说明。

## 三项关闭状态

- **F2 关闭**：`on_ready`/`tick` 共用 `_expire_if_timed_out`。独立反例（deadline 5s 与 30s）：
  ready 先于 tick 与 tick 先于 ready，在时刻前/恰好/后三种情形 phase、released、已释放 remaining
  数完全一致；`now > deadline` 两条路径都判 failed 且 remaining=0；`now == deadline` 两条路径都
  released。默认 30s 的原始竞态（30.5s 先处理 ready）现返回 failed、零释放。
- **F3 关闭**：`validate_target_schedule` 取代白名单；独立调用 `validate_target_schedule` 与
  真实 `R3Probe(...)` 构造：[120,140]/[120,150]/[140]/[120] 均接受（targets/ledger.target/manifest 一致），
  空/重复/逆序/NaN/inf/非正/负/非数值全部 `ValueError`。Coder 的 `test_target_schedule_accepts_120_140_and_legacy_120_150`
  真实过两道 barrier（120→140 与旧 120→150），旧回归保留。
- **F4 关闭**：`run_ros` 实际使用 `BagMessageStream`，`_load_messages`/`args._messages` 已删除。
  独立计数 reader 经真实 `PrefixReplayHandshake` 验证：waiting 间只 consume 前缀 8 条；ready 后每
  index 恰好读一次、顺序释放 10 条、EOF 抛错；注入 handshake 异常后 `run_ros` finally 仍 `close()` 到 reader。

## 独立证据（不复用 Coder 测试结论）

- 独立脚本：`output/s6/tmr_preflight/pf1_current_bag_fix_review/{f2,f3,f4}_independent.json`、
  `patch_independent.json`、`independent_checks.json`（含全部源文件 sha256）。
- CPU 复跑：`scripts/test_pf1_handshake.py` → 19 tests OK（原 12 tests 对新源码仍 OK）；
  `scripts/test_tmr_r3b.py` → 16 tests OK，含新增 120/140 + 旧 120/150 两 barrier。
- patch 复现：在 `tempfile.mkdtemp` 内 `git init` + `git apply` pf1_fix.patch 到 baseline，五个文件
  逐字节等于工作树，且 sha256 等于 `checks.json`。
- 原 PF1 产物未改：`pf1.patch` `a9097cf65da4…`、报告 `aa53f684…`、manifest/CSV/baseline 均与旧交付一致；
  修复 baseline 的 `tmr_handshake.py.before=d3d7efcc…`、`pf1_handshake.py.before=732931bc…`、
  `test_pf1_handshake.py.before=c2c44d7c…` 等于旧 checks.json 记录。

## 封包 hash（最终，非中间态）

- `pf1_fix.patch` sha256 `8c53c6cd91c5330a6984b17bc8705831011190df9d2379e73ddc07c390c794fe`
- 源：`tmr_handshake.py b0a77ee7…`、`pf1_handshake.py 4b298b38…`、`tmr_boundary.py 04f31b67…`、
  `test_pf1_handshake.py 1aa9b13b…`、`test_tmr_r3b.py cf28c7e4…`（与 working tree/checks.json 一致）
- 修复报告 `a0b5cb78…`。修复包 tests 19 OK / r3b 16 OK / r4 17 OK（r4 未独立复跑，超出本三项范围）。

## 保留与剩余

- 服务窗不足说明已保留：150s 硬顶、140 末目标下原 ready+145s 窗未被完整覆盖（最大测量约 141.4s），
  不得声称短窗等于完整 145s 服务；本轮未跑真实服务/成本。
- 剩余（非本轮阻断，与交付一致）：R3 真实 source/frame→boundary 映射属 PF2（仅报 join point）；
  末目标/150s wall 终止仍未接线；发布端 run-id/ready-dir 手工对齐为运维检查项。
