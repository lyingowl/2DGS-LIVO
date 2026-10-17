# PF1 独立 Review — 当前 bag 启动握手（§12.8.24.21）

Reviewer：PF1 独立会话（不继承 Coder 自评）。范围：`utils/tmr_handshake.py`、
`scripts/pf1_bag_manifest.py`、`scripts/pf1_handshake.py`、`scripts/test_pf1_handshake.py`、
`train_slam.py` 相对 `.../baseline/train_slam.py.before` 的 delta，及 R3 必要片段。
输入固定：`output/s6_iso/derived_w1.bag`（146.516s / 11718 记录，prefix 至 index7 / 0.120677s），
不重选 bag、不重算大 hash。

## 结论

**PASS（限定）**：启动握手 helper、实际发布入口与训练 ready 接点在 CPU 层可运行且证据自洽；
12 项新 CPU 测试独立复跑全过。两点须随交付明确报告/修复：
(1) **服务窗超出 bag 长度**——不能声称 145s 完整服务；
(2) **ready 超时存在一个可被绕过顺序竞态**（次要，有最小修复）。
120/140 质量目标接入现有 R3 属后续接线（非握手阻断），按执行影响给限定裁定。
真实运行 `delivery_manifest.json`/`checks`/报告尚未落盘，本报告为 **preliminary**。

## 独立证据（不复用扫描脚本结论）

- **12 项测试独立复跑**：`pytest -q scripts/test_pf1_handshake.py` → `12 passed`；
  `python3 scripts/test_pf1_handshake.py` → `Ran 12 tests OK`（与交付 `tests/test_results.json` 一致）。
- **从既有 `record_coverage.csv` 独立重建记录**（纯 CSV，不读 1.5GB bag）：
  record_count 11718 一致；origin 重算 1732437229.7428529 vs manifest 1732437229.7428532（CSV 6 位舍入）；
  counts rgb/odom/cloud = 2929/2930/5859 与 manifest 一致；prefix chooser 独立返回 end=7/count=8/init_ok=True，
  与 manifest `startup_prefix.end_record_index=7`、progress 0.120677 一致；三通道 last progress 均 146.516，
  120/140 `target_alignment` 均 true。
- **在真实边界上驱动真实状态机**（记录由 CSV 重建，非扫描代码）：
  - 延迟 ready(20s)：ready 前零释放；ready 当刻释放第一条 remaining；+0/+0.5/+1.0 无追赶突发
    （due ≤ 观察时刻）；重复 ready 不二次释放；跑到 EOF 恰好发布全部 11718 index 各一次。
  - 立即 ready：complete，total=11718。超时：failed 且零释放。
- **delta 完整性**：baseline sha 与记录 `train_slam.py.sha256.before=1cab70c1…` 一致；
  `train_slam.pf1.diff` 应用到 baseline 精确复现当前 `train_slam.py`；`git status` 仅 5 个预期文件改动。
- **消息顺序**：发布入口两次独立全扫（`load_bag_records` / `_load_messages`）均为 bag 时间序，
  prefix/remaining 按 manifest index 切分、按 `record.index` 取消息 → 无重复/漏/出序。
- **时钟对应（R4 路径）**：marker `monotonic_ns=time.monotonic_ns()`，`r4_flow.ready_ns` 同为主机
  `time.monotonic_ns` 且 marker 紧接 `bind_r4_ready` 之后写 → 释放锚点与 R3/R4 预算起点对应；
  非 R4 路径 R3 预算起点为 probe 构造时刻（已知偏移）。

## 具体问题 / 反例

### F1（执行影响，必须报告）服务窗 > 输入长度
remaining 跨度 = 146.385s（ready 释放位置到 bag EOF）；协议 warmup 5 + measure 145 = 150s，
**缺口 3.615s**，测量窗实际最多覆盖 **141.385s** bag 输入。若质量检查点最后一个目标为 140，
R3 在 140 freeze 并 `break`（`train_slam.py:3295-3296`），140→146.385 与 ready+150 尾部均不服务。
→ 任何运行报告不得声称 "145s 完整服务"；manifest 数值本身诚实（146.516），
建议在 `limitations`/报告中显式写明 "service window exceeds bag: max measurement ≈141.4s"。
无代码缺陷，属输入确定后须报告的执行事实。

### F2（次要竞态，有最小修复）ready 超时可被顺序绕过
`PrefixReplayHandshake.on_ready` 不复查 deadline，而 `run_until_complete` 是
`poll_ready()` → `on_ready()` → `tick()`。反例：deadline=30s 时于 30.5s 观测到 ready（先于 tick）→
返回 `released`、phase=`replaying`、已发布 4 条，而非 `failed`。仅当先 `tick()` 才正确判失败。
影响：严格有界超时未强制；释放仍以观测时刻锚定，无突发。
最小修复：`on_ready` 开头加 `if now > self._deadline: 置 failed 并 return 'failed'`，
或在 `run_until_complete` 中先 `tick()` 再处理 poll 信号。

### F3（后续接线，非握手阻断）120/140 无法进入现有 R3
`R3Probe.__init__`（`utils/tmr_boundary.py:249`）只接受 `[120.]`/`[150.]`/`[120.,150.]`，
新协议 120/140 会 `ValueError`；`pf1_current_bag/` 下无 R3 manifest。握手入口本身可启动并写 marker，
故此属"新 120/140 质量检查点尚未接线"。最小修复：放宽 R3 允许目标（接受经校验的单调目标对如 `[120,140]`），
或保留 R3=120/150、140 另路派生。按执行影响裁定：不阻断握手脚本，但阻断"用 140 目标跑完整质量检查"的主张。

### F4（执行注意）发布入口内存/双扫
`pf1_handshake.main` 先 `load_bag_records` 全扫，再 `_load_messages` 全扫并把全部
Image/PointCloud2 常驻列表；对 1.5GB bag 即两次全扫 + 多 GB 常驻。`plan()` 文档称"只读到 prefix 附近"
但实现读整包。非正确性缺陷，属真实运行启动延迟/OOM 风险。可选最小修复：单遍建索引或回放时流式读取。

### F5（操作性）run_id / ready-dir 手工耦合
发布端 `--run-id` 必须等于后端 `--tmr_handshake_run_id`（默认 model 目录 basename），
`--ready-dir` 必须等于后端 `--tmr_handshake_dir`；无强校验，但不匹配会经 30s 超时 fail-safe。

## 裁定

- 握手 helper、发布入口 plan、训练 marker 接点：**通过（CPU 证据）**。
- 真实服务/成本非事前通过条件；但 F1 须随交付明确报告截断，F2 建议修复，F3 明确为后续接线。
- 本报告基于当前源码与真实 CSV/manifest 的 CPU 审计，未跑 ROS/GPU/训练/新录制/网络。

## 下一步

1. Coder 交付中显式写明 141.4s 测量上限与 140 目标截断，不得称 145s 完整服务（F1）。
2. 修复 F2 deadline 竞态（一行级）。
3. 运行前确定 120/140 的 R3 接线（F3）。
4. `delivery_manifest.json`/`checks`/报告与 `pf1.patch` 落盘后复核最终 hash（当前 hash 见 `preliminary_checks.json`）。
