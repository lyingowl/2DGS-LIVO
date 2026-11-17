> 存储引用恢复补注（2026-11-17 UTC）：原文所述当时5处历史output引用，现已按真实外接归档清单恢复；当前new_broken=0，未改checker/knownbroken或审查正文。见[DEC-011](../../research/decisions.md#dec-011-先恢复外接归档引用再提交git)，本补注不改变科学受限裁定。

> 转录说明（2026-11-17 UTC）：以下为独立Codex定点关闭原文，替代因Go月额度耗尽无法继续的Gemini点闭，不冒称Gemini复审。原Gemini初审保留；此文是返修/解释更正后的最终受限裁定。

---

# OXF-ENTRY 初审返修定点关闭意见

## 裁定：`accept_with_limits`

Gemini 初审提出的最小 CPU 修复、账本更正和报告降格条件已关闭；两处解释性错误也已明确纠正。现有证据支持接收本轮**受限测量结果**，未发现需要继续阻断该接收的最小问题。该裁定不等于训练正常退出、全系统验收通过或原科学质量目标达标。

本次由独立 Codex 执行定点复核，未参与本轮设计、实现或头脑风暴。Go 月额度耗尽后，未能继续原 Gemini 会话，因此本意见是如实记录的替代复核，不冒称 Gemini 复审。范围限于初审返修条件及两处解释澄清，不重做完整科学独审，也不重开历史封板。本次只读检查源码、报告、既有 CPU 证据和少量原始事件，未修改文件，未运行训练、ROS、前端、CUDA、重渲染或指标重评测，未计算 hash。

以下 `ATT` 指：

`output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1`

## R4 收尾修复成立，历史归属仍为 unknown

root 与实际 traceback 所在实验副本的 `utils/tmr_flow.py` 已过滤缺失 occurrence，避免将 `[null]` 作为同一个输入实体进入字符串拼接。collector 另行保留缺身份计数并标记 unknown。抽查真实 event 31、45239 可见，首末完成事件仍分别是 `rgb_update_seq=1`、`4435`，参与者均为 `[null]`；旧 SQLite 首条完成事件也仍保留缺身份事实。修复没有为历史事件补造 occurrence 或使用 source UID 代替接收发生 ID。

`ATT/derived/r4_ledger_recount.json` 和报告 §10.3、§10.7 已正确区分：补偿阶段 `optimizer_completed=4435`、`skip=14`、`cancelled=1`，checkpoint iteration 为 4450；旧中断阶段完成数为 2139、skip 为 6，raw/submitted 为 2145。完成计数可以引用，单步参与者归属及跨阶段 occurrence 守恒仍是 `unknown/insufficient`。派生结果中的 `conservation_residual=0` 已明确限定为局部无错误记账，不能读成缺失输入链的零残差守恒证明；其 `partial` 状态、缺身份记录和“不构成 conservation PASS”的解释须一并保留。

未来 producer 路径也符合 Architect 落点：实验副本 `CausalReplayBridge` 接受可选 `flow=`，只在实际 release 时调用现有 ledger 分配 native occurrence，独立记录 source UID/time，并使用 `rgb_replayed/cloud_replayed` 和 `domain=replay`。真实 `CameraProvider` 原样透传该 ID，实验副本 caller 注入已有 `r4_flow`；没有伪造 live receive 或 ATS synced。未传 flow 的旧调用保持可用。

既有 `flow_attribution_test.py` 5/5、producer 29 项检查及正常 string-ID fixture 前后等价证据足以支持此次限定修复。它们证明 CPU 路径及未来接口行为，不会修复已经发生的历史 NULL 归属，也不证明修后新 GPU 运行成功。

## 预算和测试入口返修已闭合

`ATT/phase_ledger.json` 保留了 `pre_review/phase_ledger_before_review_repair.json`，当前账本将 guard 精确耗时 `169.93316556 s` 与 wrapper 粗墙钟 `171 s` 分列。原 guard 状态支持前者，训练退出码仍为 124。旧阶段 `75.849205 s` 已改为观测活动参考，精确全进程组退出时刻仍为 unknown；此前“76 s 是严格上界”的表述已撤回。

严格保守累计口径为：

`170 + 169.93316556 + 13.237154674 = 353.170320234 s < 430 s`

观测活动参考和约 `259.019525 s` 另列，不冒充精确退出总账。Planner 误中断、用户一次补偿授权和三次前 CUDA 启动失败均未被抹除；原两阶段/350 s 合同也没有被追认为已履行。实际 eval guard 曾设置为 180 s 这一执行事实仍保留，实际消耗 `13.237155 s` 落在更保守的剩余预算内。

测试入口的后续修复仅增加最小 `std_msgs.String` stub 和遗漏的 `Counter` import，未改测试判据或加入生产 silent fallback。已读取 `ATT/derived/cpu_tests.log`、`review_repair_followup.json` 及 ProductionTests 独立日志：ServiceTests 12/12 既有结果保留，ProductionTests 后续纯 CPU 9/9 通过。原先导入失败的记录保留，并由后续结果明确取代。

当前 recount 脚本已停用非必要 SHA 路径，现行派生证据记录 path/size/mtime 和只读打开方式；早先含 hash 的结果作为历史副本保留。本次未重算或比较摘要值。

## 单位与时间覆盖解释已纠正

初审将 `references.official_match.degeneracy.bbox_extent_m` 的 `3.515×5.355×5.633` 直接写成“约 `3.52×5.35×5.63 m` 的覆盖范围”，该句不成立。源码调用明确以官方 NVS `oc_centers` 的原生任意 gauge 求范围，Sim3 尺度 `10.497582970845746` 另存在拟合结果中；COLMAP 对应范围同样属于任意 gauge。只有 online-body 输入的 `gt_match` 范围具有米制口径。

当前 `_degeneracy` 已改为显式 `native_gauge/metre` 元数据，数学拟合与数值门槛未改，冻结 `references.json` 保留历史原值。单位测试 7/7 和源码 diff 支持这一更正。未来若需要米制 world-axis bbox，应在真实米制点集或逐点正确变换后的点集上重新求范围，不能直接缩放或旋转原 extent tuple 冒充该结果。

全部 105 个 `out` 时间戳晚于实际消费源水位 `1710256803.077`，这一时间事实成立；它不足以证明这些视角全部没有空间建图覆盖，也不足以解释低分的主要原因。报告 §10.4 已保留完整 128 帧结果，同时将空间重叠和贡献列为未测。按消费源水位划分，23 个 `in` 为 15/8；按末次实际准入训练相机源时 `1710256791.027396` 划分则为 13/10，两种口径没有混用。初审中把时间晚于训练直接解释成全部空间未建图、并据此直接解释 out 低分的推断，不再作为接收依据。

## 可引用结果与保留限制

沿用 Gemini 已完成的有效数值复核，本轮可引用 seed 1、virtual320、raw 训练图像到 official processed GT、源进度 `137.698/140 s partial` 条件下的 NVS：all **9.508 dB**、in **12.495 dB**、out **8.854 dB**。离线静态 checkpoint 的 CUDA-event **render-only 177.638 FPS** 可引用；独立 TLS expected-depth 表面的 **F1@0.10 m = 0.358736** 可引用。完整分母、ROI、过滤条件和相机域应随对应结果保留。这些读数不支持 SOTA、多 seed 稳定性、法向正则因果收益或在线全流程 FPS 主张。

训练终态仍须写为：有效 checkpoint 保存后，R4 收尾发生 `TypeError`，随后 guard 以 exit 124 收尾。CPU 修复不追认该进程正常退出，也不形成一次新的成功训练。严格 cloud 入口 monotonic 未保存、历史 R4 单步归属未知等限制继续有效。

Architect 新增的 pose-gate 说明应作为已知设计风险保留：比较使用的是正确 world 相机中心，但参考只在准入后更新；约 1.75 s 的连续移动累计约 2.20 m 超过 2 m 门后，可导致持续拒绝。末段约 14.72 m 是相对旧准入点的累计位移，不能称为前端单帧跳变。该风险没有在本轮修改，也尚未被证明是画质主因；它适合由 Planner 另行提交待审批 CPU 卡，不阻断既有冻结 snapshot 的受限测量接收。

全局已有五个历史 output 链接缺失仍是文书可追溯缺口，不能记录成 `new_broken=0`；它们不构成本轮定点关闭的新科学阻断。Planner/Doc 可据本意见记录 `accept_with_limits` 并完成本轮文书结案；任何后续 pose-gate 修复或新运行仍需独立授权。