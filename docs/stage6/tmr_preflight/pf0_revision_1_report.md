# PF0 盘点复审后修订报告 R1（TMR preflight，2026-10-18）

范围：依 `plan.md` §12.8.24.19，对首轮 PF0 只读盘点（`docs/stage6/tmr_preflight/pf0_evidence_report.md` + `output/s6/tmr_preflight/pf0/`）按独立复核 F1–F6 定点修订。首轮报告/JSON/manifest/patch 与 Reviewer 报告全部冻结保留，本包只新增 `docs/stage6/tmr_preflight/pf0_revision_1_report.md` 与 `output/s6/tmr_preflight/pf0_revision_1/`。开工记录：HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，分支 `code-advice-priority-implementation`，未改 plan/review/生产/旧文件，未训练/ROS/GPU/新录制/网络/委派，未重算大 bag。首轮全部文件 hash 已记录并复核未变（见 `baseline_manifest.json`、`_raw_commands.log`）。

本报告只修订文档与机器盘点，**不把盘点通过改名为严格输入通过，也不判定 pilot/阶段**。结论仅限盘点可信度与已知输入限制。

## 1. F1–F6 落实情况

| 项 | 问题（Reviewer 定位） | 修订 | 残余限制 |
|---|---|---|---|
| F1 | 派生 bag hash 归档被指向 `s6_iso_w1_raw_results/bag_sha256.txt`（该文件只含源 bag） | `PF0-C2` 改指 `s6_r3q0_ctl001_raw_results/bag_sha256.txt` + `s6_run_meta.json`；`s6_iso_w1` 归档标注 source-only，仅用于 C1。hash 值不变 | 无（定位类） |
| F2 | 只记“约 146.0 s”，未说明与 120/150 目标关系 | 新增 `PF0-C17` 与 C2 的 `budget_compatibility`：bag 进度目标 `[120,150]`、`target_progress_sec=120` 与 wall 预算 `wall_budget_sec=150` 分列；乐观假设原点=0 时最多 146.0 s，**150 s 目标本 bag 不可达**；原点未知则不证兼容。保留 120/150，未造 140 终点 | 发布原点仍未知（C3） |
| F3 | “无发布器/不可恢复”过强 | C4 及总体结论降级为“当前证据内未建立/未证实”；来源只支持“未证明/尚无”（r4 report:47、r4 review:35）；`unrecoverable` 改为“从当前证据不可恢复/未建立”并逐项给依据，不以未检出推不存在 | C4 状态仍 `insufficient`，仅改措辞 |
| F4 | `verified` 混淆存在/长度与逐值核验 | C8/C9/C10 增加 `verification_layers`：存在与长度已确认；逐列身份值与 `train_pool_sha256` 标 `not_independently_recomputed`；仅做跨文件列表一致对照，未读图像字节凑 `verified` | 逐值未独立核，已明示 |
| F5 | 行号 39 偏差 | C15 改用稳定定位 `artifact_index.json checkpoints[*].information_boundary.strict_sensor_boundary` 与稳定节名 `仍为partial的证据与下一步` | 无（定位类） |
| F6 | 开工前路径不存在声明缺原始证据 | 从 `/tmp/tmr_pf0_initial_events.jsonl` 提取真实首个工具事件（`call_01_5btozetpz3z7fzubdj1qa58a`，exit 0，输出为空=两路径均不存在）；修订 `commands.json` 删除 exit-2 合并 `ls` 记法并注明保存范围（首轮 21 条命令 vs 事件日志 35 条 bash） | 不追造其余探索命令退出码 |

逐项细节与依据见 `findings_resolution.json`；真实片段见 `evidence_fragments.md`。

## 2. F2 预算口径（不擅改终点）

两套预算彼此独立，不可混用：**bag 进度目标**为 `checkpoint_targets_sec=[120.0,150.0]`、`target_progress_sec=120.0`，以派生 bag 进度原点计；**wall/monotonic 预算**为 `wall_budget_sec=150.0`。本派生 bag 时长为 146.0 s，故即便最乐观假设首记录即原点 0，`146.0 < 150.0`，**150 s bag 目标无法由本 bag 达成**；发布原点未知时映射未证，兼容性不能宣称。120/150 目标保留，`derived_w1.bag` 仅作工具/离线诊断输入。

## 3. 信任等级分层（F4）

| 清单 | 存在 | 长度 | 逐身份值 | 跨文件一致 |
|---|---|---|---|---|
| train40 | 是 | 40 | 未独立重算 | 单文件 |
| CAL21 | 是（21 PNG） | 21 | 未独立重算（未读图像） | 列表一致 |
| HIST60 | 是 | 60 | 未独立重算 | 列表一致 |

`verified` 现仅指存在与长度，逐列值级核验状态明确为未独立复算。

## 4. next_action 澄清：PF3 不要求先有真实 run

首轮 `PF0-C7` 的 next_action“PF3 must produce real coverage from a real run”易被读成须先有 pilot。修订明确：**PF3 可用现有冻结身份与 CPU 工具完成事前完整清单与控制验证，真实覆盖分子分母是未来 pilot/live 输出，不是 PF3 完成的前提**；CPU fixture 的覆盖数字仍不得当真实来源（`fixture_not_real`）。

## 5. 盘点结论（仅盘点范围）

现有材料仅足以支撑**有界的离线/回放（发布进度边界）诊断**，不足以支撑严格在线测量：当前证据内未建立外部 ready 握手、冻结发布原点、source→receive 账本，亦无完整近期/累计留出支持域，且派生 bag 无法满足 150 s bag 目标。以上记录的是盘点可信度与已知输入限制，凡未检出者一律保留 unknown/未建立，不推为“不存在”。本包不改任何生产代码、不新增超参数、不判 pilot 或阶段。

## 6. 交付与补丁

本包新增：本报告、`evidence_inventory.json`（v2，标注 supersede 解释）、`findings_resolution.json`、`commands.json`、`baseline_manifest.json`、`delivery_manifest.json`、`evidence_fragments.md`、`new_files.patch`、`_raw_commands.log`。补丁仅含本轮新文件，不含自身与 `delivery_manifest.json`（自指）；不把 dirty 工作树 `git diff HEAD` 当本轮补丁。命令与退出码真实落盘，JSON 与报告一致，首轮 hash 复核未变。
