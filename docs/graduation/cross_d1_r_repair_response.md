# CROSS-D1-R 独审返修响应（文书/字段勘误）

- 对象：`docs/graduation/cross_d1_r_review_codex.md`（REQUEST CHANGES）
- 范围：仅 r_report、recovery/status、显式 errata、WIP 错误注释；未跑 ROS/回放/clock/构建/GPU/评分/hash，未加第 8 次
- 时间：CPU 准备 11:51:04Z 起、deadline 12:36:04Z 未重置；本返修发生在实验窗口结束后，不伪归 45 min 内

## 逐条落实

1. **撤回 Rate 死锁因果链（P1）**
   - 报告、status、`fe7_closeout_evidence.root_cause`、WIP 源码/补丁中“主线程不 spin→/clock 不消费→Rate 死锁”“proven fix/only place”全部撤回。
   - 加入 Noetic roscpp 反证：`/clock` 使用 internal callback queue 与独立 internal queue 线程，`clockCallback` 调用 `Time::setNow`；FE6 关闭栈也有 `internalCallbackQueueThreadFunc()`。
   - 仅保留观测：主 loop 只观察一轮；monitor 独立线程直接采样本进程 `Time::now()` 停值；kernel host OOM。具体哪层先失去推进未定；`Rate::sleep` 只解释等时钟，不解释时钟为何停；不证 VIO 死锁。

2. **外部 clock 时间轴（P1）**
   - 补：watchdog source 12:24:32 首值 1710256665.254470 后持同值，12:26:50 跳至 1710256803.357533（advance 138.103s），随后 139.042/139.723。
   - probe 仅累计 81、首末摘要，无完整逐条序列；不称 140s 连续健康。
   - watchdog 晚抓栈同时受 source 迟跳与 graph 查询/记录缺陷影响；`clock_pubs=-1` 是解析失败；`candidate_utc` 被 None 覆盖，12:26:50 从 CSV/stacks 以勘误恢复，原文件未改。
   - gdb 父 667508 与 inferior 667510 分开；FE7 无存活期 bt，只有 FE6 关闭 `Rate::sleep` 栈。

3. **OOM 数值与分配（P1/P2）**
   - anon-rss 11919792 KiB = 11.36759949 GiB；total-vm 12582404 KiB = 11.99951553 GiB = 12.884381696 十进制 GB，不是 12.58 GB。
   - host OOM 为内核证实、非 CUDA；2784×1440×1080×3 = 12.09697723 GiB 只是整次裸 payload 量级，不是 OOM 时队列深度/占用；分配构成未测，raw 积压因果未证。

4. **clock 单例协议（P1/P2）**
   - 198/196 是累计 callback，samples 只首 10；不称完整序列。
   - 第二次是加 `-u2` + record 的普通额外复验/条件偏差，不是有证修正；第一次已过未发现问题，不能用 adapter bug 补触发。两次均入账，不追加测试。

5. **冻结/账本/资源/时点（P2）**
   - snapshot 为构建后、FE6 前归档，不是 taken before build；link/build log 11:59:41Z、build_completed 12:02:28Z、tar 12:02:29Z 分列；旧 protocol 文本保留加勘误。
   - 不再否认已算 fixture/source snapshot 额外 SHA；只有最终 binary 是所需完整性，本轮无新 hash。
   - ledger 原 `failed_oom_rate_deadlock` 行保留，追加 `result_erratum`；不抹 start/end。
   - rev3 WallRate/guard 为未构建未验证 WIP，不是已定位修复，不冒充 6/7。
   - 12:32:00Z 状态时点、12:32:56Z artifact、最终回复更晚分列。当前一次盘点 12:50:42Z：output 12.696708 GiB、free 7.398708 GiB，仅证当前。

## 保留

FE6/FE7 均 FAIL；7 次额度耗尽、无第 8 次/LIO-only；GPU/NVS/TLS/FPS 全部 notrun；consumer 执行隔离、真实相机/世界/TLS 门未实现/未测。文书勘误不构成科学 PASS。交原独审定点关闭。

## 定点关闭两处漏项（文书补齐，无新测试）

1. **status.fix_rev3_ready_not_run.change 已改**：不再写“keeps spinOnce draining /clock”。现明确为“未构建、未验证的调度候选；不解释 /clock 停滞、不定位失败层、不是已定位修复”，`built/run/validated=false`。`status.json` 所有 current 字段不再保留 Noetic 已反证的“单线程 spinOnce 是唯一 /clock 路径”因果。
2. **ledger 时间标签勘误已追加**：保留原 `result_erratum` 行不重写；追加 `time_erratum` 引用该行。原 `12:37:00Z` 标签未验证且早于独审文件 mtime `12:41:46`；原 append 的精确时刻 unknown。已观测 ledger file mtime `2026-11-12T12:50:37Z` 仅作为证据边界，不当确切事件时间。新勘误事件时间由运行时 `datetime.now(timezone.utc)` 读取为 **2026-11-12T12:59:31Z**，未手写。该修正不属于 `11:51:04Z–12:36:04Z` 实验准备窗口。

仅改上述当前文字并 append 明示勘误；未跑测试/ROS/回放/构建/GPU/hash/du，无第 8 次。
