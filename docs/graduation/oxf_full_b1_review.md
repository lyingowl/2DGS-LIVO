# OXF-FULL-B1 独立初审与补审原文

2026-11-19 UTC。实际Coder独立Hydrogen：12485权限无产出exit0，10185重试exit0并交CPU脚本/报告。独审66320 exit0初审；10296资格校验EOF exit1无稿；87069补审exit0。Architect landing早已交付，初审随附输入未含landing及来源抽样，补审已覆盖；不将初审材料缺失写成未做landing。额外猜想未外派，Planner依据Architect与独审取舍。无后台、0 CUDA。

## Planner采纳范围与澄清

OXF-FULL-B1 closed_limited / CPU_NO_GO，未启动训练，不是训练失败。1x/360源秒计划释放READY+416.807294s，原420s仅余3.192706s，缺可靠初始化/收尾余量；10.592s为CPU索引实测参考，非物理下界。正式420+180≤600s/2阶段不改，候选450+180未批且不保证完成。 隔离证据仅真实bridge全量加载10,468事件与官方128 UID零交集＋合成provider/cache反例，不是全链PASS。来源27/27精确像素匹配为分层抽样；14云中2个尾部偏差未归因，1帧publication stamp缺失未闭环；这些异常不直接证明泄漏，unknown不得升级PASS。 两次独审的NO-GO裁定采纳；其“数学绝对不可能/全链PASS”等表述按上述证据范围解释。下文原文保留，初审缺landing是输入范围，不是工程未交付。

## 初审原文

# OXF-FULL-B1 独立审查意见（CPU 预放行门）

- **审查对象**：`OXF-FULL-B1`（别名 `OXF-FULL/B1`，归属 `G7`）GPU 放行申请
- **审查依据**（严格限定）：
  1. `OXF-FULL-B1 — approved preregistration`（2026-11-19 UTC）
  2. `OXF-FULL-B1 · FIX 到达时序预检`（Planner 原时序实测，2026-11-19 UTC）
  3. CPU 候选产物 JSON（`schema: "oxf-full-b1-cpu-gate-v1"`，`utc: "2026-11-19T08:28:17Z"`）
- **审查结论**：**NO-GO（不予放行 GPU）**

---

## 1. 放行裁决摘要

当前同时存在**四类独立阻断**，任何一类均足以阻止进入 CUDA 阶段；在全部前置门完成并经复审通过前，不得启动 GPU 训练或评测：

| 审查维度 | 当前状态 | 是否阻断 GPU | 核心依据 |
|---|---|---|---|
| **A. 墙钟预算可行性（420 s 训练上限）** | **FAIL（实测超限）** | **是** | FIX replay `1x` 仅加载+回放到 360 源秒最低需 `427.389 s`，未计推理/训练/排空/保存；`feasible_360s_within_420s_hard_limit_at_1x: false`。 |
| **B. 物理与科学来源独立性（Source Provenance）** | **UNVERIFIED（缺独立证据）** | **是** | 仅见真实 FIX 事件 UID 零交集，无 `source UID → 实际图像 / 位姿 / 点云颜色来源` 链路证据；不得由 UID 零交集反推科学来源干净。 |
| **C. 隔离与反例门（CPU Isolation & Bypass Boundaries）** | **PARTIAL / BOUNDED（未闭环）** | **是** | 真实 FIX 仅运行 `__init__` 加载检查；端到端隔离仅由 6 事件 CPU stub 支撑；直连旁路反例暴露 `CameraProvider` 允许 `test` 进入 `test_cameras`/`history_test` 且 `PointCloudProvider` 无内部 Oxford 门。 |
| **D. Architect 与配置/工作副本验收** | **MISSING（未提交）** | **是** | 审批卡注明 `docs/arch/oxf_full_b1_landing.md` 尚在准备中；候选 JSON 仅给出 `/tmp/.../repo` 路径，缺入口、`140/160/170` 残留清除、run 目录及冻结 A6 完好核验。 |

---

## 2. 各自独立判定：UID/路由隔离 vs. 物理/科学来源

依审批卡与审查原则，**代码路由/UID 过滤隔离**与**物理/科学数据来源干净**属于两条完全独立的判定，必须分别举证、各自签收，严禁以其中一项替代另一项：

### 2.1 判定一：UID 与运行时路由隔离（当前仅部分元数据/stub 覆盖，未达全链放行）
- **已观测事实**：在真实 FIX replay（`replay_dir: .../20261119T_oxf_ram_fix/replay`）上，测量版 `CausalReplayBridge` 初始化加载 `10,468` 个事件（`keyframes_total: 6725`、`clouds_total: 3743`），`official_in_total: 23` 与 `official_out_total: 105` 在已加载事件中的交集均为 `0`，`skipped_test: 0`、`skipped_unknown: 0`。
- **尚未闭合的隔离环节**：`CausalReplayBridge` 在真实 FIX 上未调用 `start()`，因此真实 FIX 载荷在 `CameraProvider`（训练窗口、`test_cameras`、`history_train`/`history_test`）、`a3_obs` 缓存、`PointCloudProvider` 与采色 UID 记录上的实际留存状态仍无实测核对。

### 2.2 判定二：物理与科学来源独立性（当前无独立证据，**缺证阻断**）
- **为何不得从 UID 零交集推断**：`official_in_in_loaded_events == 0` 与 `official_out_in_loaded_events == 0` 仅证明 replay manifest/事件列表中的字符串 UID 与官方 128 评测 UID 无重名交集，**不能证明**：
  1. FIX replay 中 `6,725` 帧关键帧图像像素与位姿在物理生成链路上完全未借用官方 128 帧（`in23`/`out105`）或 GT/TLS 评测真值；
  2. FIX replay 中 `3,743` 帧点云的 RGB 颜色究竟来自哪一个相机 `source_uid`、该采色图像是否严格属于 train-only 帧、是否存在“训练时段 UID 点云携带由留出视角着色产生的颜色”；
  3. 上一轮 `b0_isolation_audit=PARTIAL_METADATA_ONLY` 的缺口在本轮是否已补齐。
- **独立裁决**：科学/物理来源当前为 **UNVERIFIED（未验证）**，在提供可审计的 `source UID → 实际图像 / 点云颜色来源` 链路记录前，禁止放行 GPU。

---

## 3. CPU 反例与候选产物证据边界分析

候选 JSON（`oxf-full-b1-cpu-gate-v1`，`cuda_initialized: false`）提供了三组对象：`real_fix_replay`、`causal_e2e_counterexample` 与 `direct_bypass_counterexamples`。按保守审查口径，其证明边界如下：

### 3.1 `real_fix_replay` 的证据边界
- **能证明**：FIX replay 在静态加载阶段可被 `CausalReplayBridge.__init__` 读取（耗时 `10.592 s`），`split_index=None` 默认路由至 `train`（`split_index_none_defaults_to_train_confirmed: true`），且加载事件 UID 与官方 128 UID 无字符交集。
- **不能证明**：未进入消息发布、未触发 `CameraProvider` / `a3_obs` / `PointCloudProvider`、未记录实际进入训练窗口与采色链路的 UID，也未验证图像/点云颜色的物理来源。

### 3.2 `causal_e2e_counterexample`（CPU stub 性质显著，保守降级为“局部逻辑烟雾检查”）
该段存在多处明确的 **CPU stub / 合成测试夹具特征**，不能外推为真实运行时与 CUDA 阶段已获保证：
1. **极小合成事件集**：仅 `6` 个已加载事件（`4` 关键帧 + `2` 点云），UID 为人工整十小数时间戳（`1710256665.1`、`.6`、`1710256667.0`、`1710256668.2`），非真实 FIX 数据分布或序列长度。
2. **单调时钟被桩替换导致畸变指标**：`a3_obs_summary` 中 `last_callback_mono_ns` 为 `100300000000`（约 `100.3 s`），而 `last_arrival_mono_ns` / `last_ready_mono_ns` 为 `117584748207217`（约 `117,584.7 s`），导致 `callback_ready_ms_mean` 高达 `117484603.93675625 ms`（约 `32.6 小时`）。这说明回调时间戳由合成桩注入、而接收端读取了宿主机单调钟，真实的异步时序与回调延迟未被测到。
3. **位姿与准入分支未走真实路径**：`a3_obs_summary` 显示 `offered_valid_pose: 0`、`admitted_valid_pose: 0`，同时 `offered_valid: 3`、`admitted_valid: 3`、`admitted_low_motion: 1`，表明真实位姿有效判据与训练动态准入条件在 CPU 探测中并未以真实分布触发。
4. **`PointCloudProvider` 与 `GaussianModel` 属 CPU stub**：`cuda_initialized: false`、`pc_prov_stats.extend_lock_hold_n: 0`（`extend_lock_hold_ms: 0.0`）、`saved_to_recorder: 0`。真实依赖 CUDA 的 `GaussianModel` bootstrap/extend 锁竞争、采色点云写入及 recorder 落盘链路均**未**被真实执行。
5. **`skipped_test: 4` / `skipped_unknown: 4` 未区分模态**：未能单独证明点云与关键帧各自在 bridge 入口的拦截数量，且未展示针对“假定在写缓存前被拒”的完整前后对比快照。

### 3.3 `direct_bypass_counterexamples` 的证据边界与暴露出的防御缺口
该组直连反例不仅有合成特征，更**直接揭示了两处真实的架构边界风险**：
1. **`CameraProvider` 自身不拦截旁路 `test` 帧（`bypassed_pose_valid_test_enters_test_list_and_history: true`）**：
   - 当绕过 `CausalReplayBridge` 直接向 `CameraProvider` 注入探测帧时，两条 `test` 帧（`cam0:1710256678.878687494`、`cam0:1710256877.826350137`）虽被 `a3_obs` 缓存拒绝（`a3_obs_rejected_bypassed_test_and_unknown: true`，`a3_obs_summary.stored: 1`），但**仍然成功进入了 `test_cameras_uids`（2 条）与 `history_test_count`（`2`）**。
   - 这意味着 `CameraProvider` 的防泄漏完全依赖上游 `CausalReplayBridge` 拦截以及下游训练消费端不读取 `test_cameras`/`history_test`，而非 `CameraProvider` 在入口写历史前拒绝 `test`。
2. **`PointCloudProvider` 在旁路上完全没有 Oxford split 门控（`pointcloud_provider_has_no_internal_oxford_gate_on_bypass: true`）**：
   - 任何旁路或携带未净化来源的点云一旦送入 `PointCloudProvider`，内部无 split/UID 阻断机制。
3. **`unknown` 反例边界过窄**：
   - 探测中触发 `unknown_rejected_before_cache_and_append: true` 的两条输入仅覆盖格式错误（`identity_malformed_source_uid`）与缺失字段（`identity_missing_source_uid`），**未测试“格式合法但既不在官方 train manifest 也不在官方 test split 的未知 `cam0:<ts>` UID”**。
4. **内部时间戳不一致的合成夹具痕迹**：
   - 旁路探针中 `a3_obs_summary.max_arrived_source_ts` 为 `1710256665.0`，而 `train_cameras_uids` 为 `["cam0:1710256665.100000000"]`，且 `callback_ready_n_sum: 0`。

---

## 4. 预算审查：按实测不可行（而非数学绝对不可能）

### 4.1 为何不是“数学上绝对不可能”
- 从纯数值比较看，目标跨度为 `360` 源秒，批准的 GPU 训练墙钟上限为 `420 s`，`360 < 420`；
- 即使按 FIX 录制时的 `recv_ts` 节奏，自 READY 锚点起至覆盖 `360` 源秒的首张图像（`cam0:1710257025.324755484`）计划释放时间为 `416.807294 s`（或 JSON `first_ge_after_boot_recv_sec: 416.7970552444458 s`），理论上仍比 `420 s` 少 `3.192706 s`。因此，在“零加载、零启动、零优化排空与零保存开销”的抽象下，它**并非数学绝对不可能**。

### 4.2 为何按实测不可行（必须阻断当前 420 s 预算）
结合 Planner 原时序实测与 FIX replay 真实载荷，420 s 硬上限在工程实测上明确不可行：
1. **录制接收时间存在约 1.158× 拉伸**：FIX replay 的 `source_span_sec` 为 `361.196 s`，而 `recv_span_sec` 为 `418.067 s`；`speed=1.0` 下释放按 `recv_ts` 推进，导致 READY 后仅回放到 360 源秒就已耗去 `416.807 s`，理论余量仅剩 `3.193 s`。
2. **仅叠加实测 replay 加载时间已超过 420 s**：实测 `load_wall_sec = 10.592 s`，据此得出 `min_wall_load_plus_replay_360s_sec = 427.389 s > 420 s`（`feasible_360s_within_420s_hard_limit_at_1x: false`）。即使按 `target_last_out`（`410.558 s` READY-relative）叠加 `10.592 s` 加载也达 `421.150 s > 420 s`。
3. **仅叠加历史启动到 READY 开销亦已超过 420 s**：历史 compensation guard `launch→READY = 6.355132 s` 叠加 `416.807294 s` 为 `423.162426 s > 420 s`；这还仅是“计划释放时刻”，完全未计入 CUDA/rasterizer 初始化、首帧云图 bootstrap、队列排空、优化迭代收尾以及 checkpoint/渲染/逐事件日志落盘时间。
4. **无自动补跑约束下的失败确定性**：审批卡明确规定总预算含失败且**不自动补跑**；若以 `420 s` 放行，单次 GPU 机会几乎确定在未完成 360 源秒与落盘前被硬超时截断。

**边界原则**：不得通过篡改源事件顺序、提高 `replay speed`（偏离 `1.0`）或收缩窗口来迁就 `420 s` 预算。

---

## 5. 可审核后续门（Re-Submission Gates）

在重新提交独立 Reviewer 复审并申请放行 GPU 前，必须逐项闭合以下五个可审核门禁；**未全部 `PASS` 前维持 `NO-GO`**：

### Gate 1 · Architect 落地与工作副本核验门（对应 `docs/arch/oxf_full_b1_landing.md`）
- **通过标准（全项需有可核查证据）**：
  1. 完成并归档 `docs/arch/oxf_full_b1_landing.md`，明确实际训练/评测入口脚本路径、唯一新建 B1 run 目录（位于 `output/cross_dataset/oxford_spires/runs/` 且不覆盖 FIX 或历史目录）以及已验收 GATE 工作副本（而非未经签名说明的 `/tmp/...` 路径）。
  2. 核验运行时参数与配置中**不存在**原 `global8` 的 `140/160/170` 有效时限残留；明确 `virtual320`、seed1、TB-1 静态参数、Latest-K4、显式 `OXF-GATE` 与 `speed=1.0`。
  3. 核验冻结 `A6` 仓库/目录未被修改。
  4. 若为修补 Gate 3 中的旁路防护而改动核心/接口代码，必须先过 Architect landing 评审，再重跑 CPU 门。

### Gate 2 · 物理与科学来源审计门（独立于 UID 零交集）
- **通过标准（两者各自独立判定，缺一不可）**：
  1. **图像与位姿来源审计**：从真实 FIX replay 中抽样并覆盖首/中/末阶段，核对关键帧实际图像 payload 溯源与前端位姿生成配置，证明生成 FIX replay 的上游输入与配置未引用官方 `in23`/`out105` 图像、GT 位姿或 TLS 真值。
  2. **点云颜色来源全链路审计（`source UID → 实际图像 → 点云颜色`）**：核对 FIX replay 中 `3,743` 帧点云的 `source_uid` 与上游采色图像清单，提供可机检报告证明每帧点云的颜色采自合法 train-only 相机图像，且 `128` 个官方留出 UID 从未参与点云着色或颜色缓存。

### Gate 3 · 真实载荷 CPU 隔离与反例闭环门
- **通过标准**：
  1. **去 stub 化真实载荷验证**：以真实 FIX replay（而非 6 事件 `.1/.6` 合成序列或注入 `100.3 s` 伪单调钟的探针）驱动实际 `CausalReplayBridge → CameraProvider → a3_obs → PointCloudProvider` 链路（或完整解析链），输出实际 `train_cameras`、采色 UID、滑动窗口与 `history_train` / `a3_obs` 缓存的 UID 清单与官方 128 UID 的零交集对账，并核实 `test_cameras` / `history_test` 均为空（`0` 条）。
  2. **修复并重测反例边界**：
     - 分别报告 `CausalReplayBridge` 对 **keyframes** 与 **clouds** 的 `skipped_test` 与 `skipped_unknown` 计数，并证明拒绝发生在写 `a3_obs`/窗口/history/点云缓存**之前**；
     - 新增“格式合法但未列入 train manifest 的 `cam0:<ts>` 未知 UID”反例，验证其被 `CausalReplayBridge` 与 `CameraProvider` 共同拒之于缓存和历史列表之外；
     - 针对已暴露的 `CameraProvider` 旁路留存 `test_cameras`/`history_test` 与 `PointCloudProvider` 无内部门问题：要么通过 Architect landing 在两处 provider 入口补齐显式 split/allowed-UID 拒收并在旁路反例中验证 `test_cameras_uids == []`、`history_test_count == 0`、`pointcloud_provider_rejected_on_bypass == true`，要么在 landing 中确立不可旁路的单一入口结构锁并以静态/运行检查证明训练入口无法绕过 `CausalReplayBridge`；
     - 若局部仍须依赖 CPU stub 替代 CUDA `GaussianModel`，须在门禁报告中显式标注“该项仅覆盖 CPU 路由逻辑，CUDA 锁持与 recorder 落盘将在真实训练期事件审计中持续验证”。

### Gate 4 · 实测驱动的预算重批门（用户重批）
- **通过标准**：
  1. 保持 `360` 源秒目标、`speed=1.0`、源事件序与原运行参照不变；
  2. 由 Planner 给出基于实测的细粒度时间分解上界：`FIX load_wall_sec (10.592 s)` + `CUDA/model/provider 初始化与首帧 bootstrap 上界` + `replay_360s_after_boot (416.797 s)` + `队列排空与收敛收尾` + `checkpoint/PLY/逐事件日志落盘`，**严禁仅凭经验将 `420 s` 粗略上调至余量仅约 `22.6 s` 的 `450 s` 而不论证 `22.6 s` 足以容纳启动、bootstrap、排空与落盘**；
  3. 根据上述实测分解向用户提交预算修订申请（例如合理的训练墙钟上限 + `180 s` 评测上限，并保持 `≤ 2` 个触 CUDA 阶段与失败不自动补跑条款）并获用户明确批准。

### Gate 5 · 复审与真实训练期持续守门
- **通过标准**：
  1. 向独立 Reviewer 提交 Gate 1–4 的完整非 stub 产物、JSON 对账表与时间戳对齐检查（不得再出现 `callback_ready_ms` 跨数量级时钟错位或 `.0`/`.1` 夹具错配）；
  2. 在获批放行 GPU 后，仍按审批卡要求在真实训练期全程记录事件级 UID/来源账本；一旦发现任何泄漏或异常写入，**立即中止、不接受该跑成绩**。

---

## 6. 结论

基于当前材料，**不同意放行 GPU**。请依次闭合 **Architect 落地（Gate 1）→ 物理/科学来源与去 stub 隔离门（Gate 2 & Gate 3）→ 基于实测拆解的预算重批（Gate 4）**，再提交完整证据包进行下一次独立审查（Gate 5）。


## 补审原文

# OXF-FULL-B1 独立 Reviewer 补审意见（仅基于随附报告与 Architect Landing，未调用工具）

## 1. 补审总判定：**维持 `NO-GO`（CPU 阶段阻断 · GPU 不放行）**

对照第一次独审缺口，本次已补齐 Architect landing（含 `2026-11-19` 时序定点 checkpoint）、`CausalReplayBridge._load` 真实入口隔离测试与 FIX provenance 分层抽样证据。按原判据评审结果如下：

1. **调度可行性门：`FAIL`（数学硬阻断）** — 在保持 `speed=1.0` 与 `360 s` 源窗口的前提下，到达 `source_first + 360.0 s` 的真实计划释放时刻为 **`READY + 416.807 s`**（精准 `416.807294 s`），在 `420 s` launch 硬上限下仅余 **`3.193 s`** 给全流程启动、bootstrap、末帧消费/优化、checkpoint 保存与退出，明确不可行。
2. **FIX Provenance 新增抽样：`PARTIAL / 未完全闭合`** — 新增抽样已成功证伪 `OXF-DOMAIN` 的 keyframe 重建疑点（`27/27` 逐字节一致），但仍留有 **`2/14` 点云采色偏差未归因**与 **`keyframes/001789.npz` (`publication_ns == 0`) 未单独闭合**两处明确缺口。
3. **隔离与反例门：`PASS（组合链路在 CPU 门下闭合，依赖上游约束）`** — 真实 `CausalReplayBridge._load` + `Cam0SplitIndex` + 工作副本 provider/history/cache/pool 端到端反例闭合，旁路限制亦已按 Architect 要求如实披露。
4. **运行配置与调度产物门：`未执行（因门 1 提前停止）`** — 新 `release_plan.json`、`r3_manifest.json`、stopgate 与可执行 GPU 脚本尚未生成与核验。

---

## 2. 新增抽样与各项门禁闭合确认

### 2.1 来源（Provenance）新增抽样评估：关键链路已定位，但**尚未完全闭合**

- **已闭合部分（大幅收窄风险）**：
  - **构建与前端链路**：`fastlivo_mapping` mtime（`1795054937.88` / `2026-11-18 18:22:17` PST）严格晚于 `vio.cpp`、`LIVMapper.cpp`、`oxford_spires.yaml` 修改且早于 FIX 运行（`18:23:21` PST）；`launch.log` / `consumer.log` 与 `vio.cpp:1881-1882`、`LIVMapper.cpp:1255`（发布未绘点 `img_rgb`）吻合。
  - **Keyframe 物理像素**：全量 `6,725` 帧 `bad_md5 = 0`、`bad_uid_ns = 0`、`bad_domain = 0`；跨 `[0, 361.2 s]` 分层抽取 **`27/27`**（`0.40%`）从 `bag0.bag` 经 `BGR→RGB` + `pinhole_oxford_320x240.yaml` `fisheye_to_pinhole` 重建，与落盘 `npz['image']` **逐字节一致（`max_uint8_diff = 0`）**，明确排除了图像预处理失真。
  - **点云元数据与主体采色**：全量 `3,743` 点云 `oxford_color_source_uid` 100% 命中 `6,725` keyframe（`missing = 0`），`|oxford_reference_ns - kf_ns| <= 119 ns`（`float64` 时间戳 ULP 量级），`cloud_recv - kf_recv` 全负且紧邻（中位 `-0.006156 s`），符合 `handleVIO()` 先点云后图像的发布序；分层 **`14/14`**（`0.37%`）中位差 `0.413–0.534` u8，其中 **`12/14`** 全部点误差 `<= 1.006` u8。
- **尚未闭合部分（按 Architect 原则保留阻断）**：
  1. **`2/14` 抽样点云存在明显离散误差且仅作猜测、未归因**：`idx=340` 有 `20.41%` 点 `> 1.1` u8（`p95 = 1.520`, `max = 6.365` u8），`idx=1021` 有 `15.99%` 点 `> 1.1` u8（`p95 = 1.386`, `max = 11.945` u8）。报告推测“可能来自 `/aft_mapped_to_init` 传回的 `T_cw` 与 VIO 当帧 `T_f_w_` 微差”，但未作验证，不能以未证实假说结案。
  2. **`1/6,725` keyframe 元数据竞态异常未单独像素闭环**：`keyframes/001789.npz`（`cam0:1710256759.177732495`）因 `/rgb_img` 早于 `/slam_2dgs/source_meta` 到达致 `oxford_publication_ns == 0`。报告未说明该帧是否包含在 `27` 个抽样像素对比帧中，也未证实侧车滞后场景下其 `oxford_source_uid` 与像素不存在跨帧错配。
  3. **抽样覆盖率与前端范围边界**：像素重建为 `0.40%` / `0.37%` 分层抽样而非 `100%` 全量解码；同时如双方文档一致声明，FAST-LIVO2 上游 VIO 仍使用全部 `bag0.bag` 帧（隔离证明仅限于后端 replay 输入与点云采色，不可外推为前端未见过 `test` 帧）。

### 2.2 隔离（OXF-GATE）与调度门确认

- **隔离与反例（CPU 门闭合，依赖上游强制参数）**：
  - 真实 `CausalReplayBridge._load` + `Cam0SplitIndex` 载入 FIX replay `10,468` 事件全为 `train`，与 `official_cam0_split.json`（`in=23, out=105`）零交集；实证 `split_index=None` 会退化为全 `train`，证实 `--oxford_split_manifest`、`--causal_replay_dir`、`--oxf_gate_source_continuity` 缺一不可。
  - 端到端反例覆盖了伪造 `split='train'` 的 `in`/`out` KF 与采色点云、畸形/空 UID、正常/低运动 `train` 帧，证明 `_load` 拦截后、`train` 正例可正常走通滑窗、`A3ObservationQueue`、`RepresentativeReplayPool`、`CameraHistory` 与 `PointCloudProvider` `bootstrap`/`extend`。
  - 旁路反例已诚实揭示边界：`CameraProvider._a6_cache_observation` 拒 `test`/`unknown`，但若绕过 `CausalReplayBridge` 且 pose 合格，`_append_accepted_camera` 仍会写入 `_test_cameras` 与 `CameraHistory`；`PointCloudProvider` 内部无 `cloud_source_gate`。
- **调度门（硬阻断）**：
  - 实际调度时刻 **`READY + 416.807 s`** 相对 `420 s` 仅余 **`3.193 s`**，已从纯时间跨度上排除任何在不加速、不裁窗条件下完成 `420 s` 训练的可能。`CPU _load()` 实测 `10.592 s` 虽非物理下界，但即便忽略该实测值，`3.193 s` 亦不足以覆盖进程启动、CUDA 初始化、bootstrap、末帧训练与保存退出。

---

## 3. 剩余最小门清单（GPU 放行前必须闭合）

1. **门 1（用户/Planner 审批新墙钟预算与步卡修订 — 首要前提）**：
   - 在维持 `speed=1.0`、原始 `recv` 顺序与 `360 s` 源窗口的前提下，重新审批 launch 起的训练硬上限（Architect checkpoint 提出 **`450 + 180 = 630 s`** 候选预算，仍 `<= 2` 个 CUDA 阶段，非已授权或保证值；需同步调整 R3 内部 stopgate / deadline 与保存预算）。
2. **门 2（Provenance 残留两项的最小只读核验 — 纯 CPU 可闭合）**：
   - 对 `keyframes/001789.npz`（`oxford_publication_ns == 0`）补做 `bag0.bag` 逐字节重建核验，确认 `max_uint8_diff == 0` 且无侧车错帧；
   - 对 `pc[340]` 与 `pc[1021]` 做最小只读归因（核查该两帧对应时刻 VIO/odom 位姿差异或相邻帧投影对比，排除“采色用错图像帧”的可能性；若确认为采色错帧则直接阻断）。
   - *（若用户/Planner 要求非抽样的 100% bag 来源证书，再另加全量重解码作业，否则上述两项闭合即可覆盖当前已知异常点。）*
3. **门 3（新调度/停止配置与启动前白盒检查 — 当前尚未生成）**：
   - 按真实 FIX replay 生成全新的 B1 `release_plan.json`、`r3_manifest.json`（含新 `work_sec` 与 R3 内部 stopgate/deadline，确保无旧 `140 s / 160 s / 170 s` 残留）与独立启动脚本；
   - 启动前核对：全新 B1 run/model 路径、只读指向 FIX replay、显式同时传入 `--causal_replay_dir` + `--oxford_split_manifest` + `--oxf_gate_source_continuity`、调用组装后的 OXF-GATE 工作副本、`seed=1 / TB-1 / 6 GB`、`code_metrics.py` 与工作副本一致性复核。
4. **门 4（GPU 期与事后运行时监控，放行后执行）**：
   - 按 Architect landing 记录 `READY`、退出、checkpoint、实际 consumed/gradient watermark、持续零 test 泄漏，以及 180 s 独立评测与可恢复 checkpoint（训练与评测不重跑）。

---

## 4. 随附材料书写勘误与口径修正（Errata）

1. **调度时刻与剩余预算口径（Coder §1 / §2.2 / §7 vs 复核值）**：
   - Coder 报告 `READY + 416.706` (`last_le`) / `416.797` (`first_ge`) s（§7 简写作 `416.8 s`），与实核 **`READY + 416.807 s`（`416.807294 s`）** 相差约 `0.010 s`；`420 s` 硬上限实际仅余 **`3.193 s`（`3.192706 s`）**。后续文档应统一采用 `416.807 s` 与 `3.193 s` 并注明离散事件口径。
2. **`_load()` 耗时 `10.592 s` 不应作为物理下界写入算术阻断表（Coder §1 / §2.2）**：
   - Coder §1 写“仅 `_load + 360 s` 调度已达 `427.389 s`”、§2.2 表头直接以 `仅 _load (10.592 s) + 剩余 recv_ts` 判定不可行。应修正表述：**`10.592 s` 只是当前 CPU 索引实测参考，不是物理下界**；真正的硬阻断来自 **`416.807 s` 调度跨度本身已使 `420 s` 仅剩 `3.193 s`**，无法容纳真实启动与退出。
3. **Coder §7 对 `420 s` 覆盖源时的估算缺少扣减说明**：
   - §7 括号写“（`420 s` 仅能覆盖至约 `345–350 s` 源时）”，未注明这是**扣除 launch→READY 与退出保存开销后的净 `READY` 窗（约 `400 s`）**；若不标明前提，易与 §2.2 探针“`READY + 410 s` 达 `353.946 s`”显得前后矛盾。
4. **Coder §3.4 缺单位 & §3.2 宽高轴序混用**：
   - §3.4 “（仅该 1 帧对应处呈 `1.795e9` 差值）”漏写单位 **`s`**（前文区间单位为 `s`，缺单位易误读为 `ns`）。
   - §3.2 将分辨率 `1440×1080`（`W×H`）与数组形状 `1080×1440×3`（`H×W×C`）混写于同一上下文，建议显式标注 `(H, W, C)`。
5. **Coder §4.1 `10/10` 缺少分母说明**：
   - “`split_index=None` 时，默认全标 `train`（`10/10` 通过、`skipped_test = 0`）”未写明 `10/10` 系 10 事件探针切片，易与前文 `10,468` 全量分母混淆。
6. **Coder §7 建议墙钟下限偏紧 & Landing 正文与 Checkpoint 口径同步**：
   - Coder §1 自估端到端耗时为 `430–445 s`，但 §7 建议“新上限 `>= 445–450 s`”，其中 `445 s` 余量过窄；应统一向 Architect checkpoint 的 **`450 + 180 = 630 s` 候选预算**口径对齐，并保留“非已授权、不保证完成”的限定语。此外，Architect landing 正文（checkpoint 之前部分）仍保留原 `420 s / 180 s / ≤600 s` 数字，步卡修订时应同步更新正文以避免双口径。
