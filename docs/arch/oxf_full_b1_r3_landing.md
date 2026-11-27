# OXF-FULL-B1-R3 Architect landing — 2026-11-20 UTC

**范围。** 已批准卡 `docs/graduation/oxf_full_b1_startup_intake.md`：≤20 min，纯 CPU，临时目录；不启动 ROS/GPU、重录或再次训练。保存失败 run。仅独立 R3 工作副本与本卡 CPU 测试/证据可写；原 A6、`integration/source/repo`、已审 CPU-FIX 工作副本和 FIX replay 均只读。训练参数、1x/360 源秒、R3 过滤不变。

**身份接口。** 当前工作副本 `train_slam.py` 将 release plan `run_id` 传给 `CausalReplayBridge.run_id`；该属性既写 READY marker 的训练运行身份，又在 `_provenance()` 写入 `bag_run_id`。最小修改在独立副本 `utils/causal_replay.py` 增可选、明确命名的 `source_bag_run_id` 参数：省略时继续沿用原 `run_id`，保持旧调用及 READY marker 意义；提供时仅 provenance `bag_run_id` 使用该值，`run_id`、R4 occurrence 与输出身份不变。训练侧从 release plan 显式 `source_bag_run_id` 传入，B1 配置为真实 `20261119T_oxf_ram_fix`，R3 `mapping.bag_run_id` 必须匹配该来源；训练 run ID 仍是新运行本身。旧配置无此字段维持原语义，不以 `None` 放开 R3 校验，不把 unknown 当 train。对 B1 显式字段为空、与实际 replay 身份或 R3 mapping 不一致应在 CPU 配置检查中拒绝；不能只改 R3 期望或把 FIX ID 填进训练 run ID。

工作副本 `training()` 中构造 bridge 的最小实参可能净增一行；先复用现有行表达且保持可读，若确需增长，限定一行并于轮末申请 **waiver**、实测独立副本行数；不声称预批。参数是 Python 接口，不新增 CLI flag。root 基线 `train_slam.py` 7339 / training 3109 / flags 241、scene 2201 / 404、scripts 379、utils 40；轮末复测。修改前核现有调用及测试，确保旧 run 的 `_provenance` 与 READY 行为等价。

**实际 CPU 验收。** 从本轮真实生成配置及 FIX 冻结首图、首云走真实 `CausalReplayBridge` → `R3Probe/ledger` → 两个真实 provider 的接收/判定与消费，只有 CUDA 写入/同步及 ROS 运行表面用明示 CPU 替身；记录 source ID、训练 run ID、输入分类、缓存状态、点云 bootstrap、首训练相机及真实 `mark_ready` marker。队列清空本身不证明 provider 接受：须明确两 provider 成功条件后才调用 `mark_ready`，验证 `bootstrap_timeout`、prefix 和 runtime READY，而非人工伪造 marker。正例同时证明 R3 与两 provider 在 FIX 来源 ID 下到达 READY；错 source ID、错 replay、heldout/unknown 必须被拒且不得写训练窗口、history 或 observation cache；缺 source ID 的 B1 配置 fail closed，旧调用无新增字段仍等价。以调用方决策反例核 READY 缺失、R3 `measurement_stopped` 或无可恢复 checkpoint 均不能仅凭 exit 0 放行评测。记录实际命令和正反例账本，无法验证项标 unknown。

**深度边界。** 只读对照原 compensation 基线与本次相关配置、bridge/provider 的深度绑定行为；确认 `--aux_depth_unknown_policy skip` 的实际生效位置与既有告警/结果。该 `skip` 不能概括所有绑定异常；若存在不同异常或训练行为差异，报告并停止，不更改深度路径凑通过。

轮末提交实际 diff、root/副本 code metrics、CPU 正反例与独立审查；本 landing 不授权第二次宿主训练，后续需要新鲜 run 和另批完整 480+180 s 预算。
