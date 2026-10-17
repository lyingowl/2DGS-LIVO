# PF0 只读盘点独立复核报告（TMR preflight，2026-10-18）

范围：依 `plan.md` §12.8.24.17/.18，独立复核 PF0 盘点可信度；不重审已通过实现，不读生产源码，不训练/ROS/GPU/新录制，不联网/委派，不重算大 bag。本会话与 PF0 Coder 会话分离，但同为 `opencode/deepseek-v4.1-flash-free` 路由，**不声称跨模型复验**。只读核验，未改 Coder 报告/JSON/manifest/patch/plan/review/旧文件。

## 结论

**PF0 盘点 = partial（needs_revision，仅判盘点）**。核心事实可信且可保留：文件 hash、补丁边界、冻结清单长度、fixture 边界、命令退出码基本如实；**未见为凑结论新造数据**。但存在需 Coder 修订的证据定位错误、一处未回答的兼容性问题、以及“未证明”被写成“不存在”的过强措辞。均为可定点修正的文档问题，非伪造证据，故不判 fail、也暂不判 pass。

## 1. 独立复算与可保留事实

- 仓库身份复现：HEAD=`630f0f9ca334084647d4ec5207d41896f2e9f18a`，分支 `code-advice-priority-implementation`（`git rev-parse` exit 0）。
- 工作树计数：本轮测得 porcelain=`186`。PF0 记 185 为“预先存在”，`output/` 被 `.gitignore` 忽略，PF0 新增的 `docs/stage6/tmr_preflight/`（未跟踪目录）即 +1，**两数一致，非矛盾**。
- 交付文件 hash 与 `delivery_manifest.json` **逐一吻合**（report `4819a122…`、inventory `016310fb…`、commands `45b0fba2…`、baseline `1f5560bd…`、raw log `9ba6dae0…`）。
- 补丁独立校验：`pf0.patch` sha256=`74f4583a…` 与 `delivery_manifest` 及 `plan.md` §12.8.24.18 一致；在空 git 树中 `git apply --check --whitespace=error-all` exit 0，实际 apply exit 0；仅新建 5 个允许文件、不含自身；apply 后副本 hash 与交付件**完全相同**。补丁**不等于**工作树 `git diff HEAD`。→ 补丁真实性/边界 PASS。
- 输入 hash（未重算字节，按任务用既有 CLI/归档佐证）：
  - 源 bag `a32001be…` size 2296577132，归档于 `docs/stage6/s6_iso_w1_raw_results/bag_sha256.txt`（exit 0 读取）。
  - 派生 bag `e2934eac…` size 1501674370，归档于 `docs/stage6/s6_r3q0_ctl001_raw_results/bag_sha256.txt`（并记 `source_bag`）与同目录 `s6_run_meta.json`（`bag_sha256` + `derived_bag_duration_sec=146.0`）。
  - checkpoint `4ee700bd…`、PLY `c0192f02…` 与 `output/s6/tmr_r4_delivery/a2_gpu_approved/render_sidecar.json` 记录一致；`a2_results.json` 报 sidecar sha `e65e8684…`。
- 冻结清单长度/列：`sampling_manifest.json` train40=40、frozen_holdout_md5s=21、hist60=60；`docs/stage6/s6_tm1_uid_freeze.json` 为 `HIST-FROZEN`，`pool_size=427`、`uids` 60、`subset_rule` 明确；`s6_r3q1_calibration_pack/export_meta.json` uids 7..487 步长 24（21），`frames/` 实到 21 PNG。→ 长度与来源可保留。
- fixture 边界：`artifact_index.json` `fixture_scope='CPU redirected device only … no real ROS publication metadata'`；coverage `train40 n_measured=1/2`，cal21/hist60/recent/cumulative 全 0，与报告 C7 吻合。→ 不得当真实来源，PF0 界定正确。
- `flow_latency_schema.json`：`source_published` 标 `"external evidence only, unavailable in real bridge input in this delivery"`，与 C5 一致；`schema.json` `holdout_support_status`/`limitations` 与 C11/C15 一致。

## 2. 需 Coder 修订的问题（附证据定位）

- **F1（正式，必改）派生 bag hash 定位错误**：报告 §1 表与 `evidence_inventory.json` PF0-C2 `evidence_locator` 把派生 hash 归档指向 `docs/stage6/s6_iso_w1_raw_results/bag_sha256.txt`；该文件**只含源 bag** 行。派生 hash 实际归档在 `docs/stage6/s6_r3q0_ctl001_raw_results/bag_sha256.txt`（+ `s6_run_meta.json`）。hash 值本身正确，但引用文件错，应更正。
- **F2（正式，必改）146s 与 150s 目标兼容性未回答**：报告仅在 C2 记 “约 146.0 s”，**未**说明 `manifest_template_unknown.json` 的 `wall_budget_sec=150`/`checkpoint_targets_sec=[120,150]` 与该 bag 的关系。未定发布原点下，即便乐观假设首记录即原点 0，`146.0 < 150`，**无法从本 bag 到达 150s 目标**。应显式记录此协议兼容性缺口，且不得替 Planner 新造 140s 终点。此为 `plan.md` §12.8.24.18 点名要求 Reviewer 核查的项。
- **F3（措辞，建议改）“未证明”写成“不存在”**：PF0-C4 reason “no external pre-ready barrier exists”、报告“无外部发布器在 ready 前等待”。来源 `docs/stage6/tmr_r4_measurement_readiness_report.md:47`（“未证明外部发布器在 ready 前等待”）与 `docs/stage6/tmr_r4_independent_review_20261018.md:34`（“尚无…握手”）均只支持“未建立/未证实”。应降级为 not established/unverified，限定于当前证据；`insufficient` 状态本身合适。
- **F4（清晰度，建议改）`verified` 的语义需限定**：C8/C9/C10 本次以“列表存在/长度/来源”判 verified，但 `hash_method=inherited_from_report_not_recomputed`，**未逐列复算身份值**（train40 MD5、CAL21 逐行 `image_md5`/`png_sha256`、HIST60 uid 映射）。应注明 verified 仅指存在性与长度，不代表列值级独立核验。
- **F5（次要）引用行号轻微偏差**：PF0-C15 定位 `tmr_r3b_independent_review_20261018.md:39`，`strict_sensor_boundary … unverified` 实际在近 line 41。
- **F6（次要）命令原始证据不齐**：`commands.json` 记“两路径开工前均不存在”对应一条合并 `ls -la` exit 2，但 `_raw_commands.log` 无该命令，只有 `ls .../pf0_evidence_report.md`(2) 与 `ls -d output/.../pf0`(0)。开工前“双路径均不存在”在 raw log 中证据薄弱，应补记或改述。

## 3. 覆盖判断（对应任务要点）

- 要点3：C3/C5/C11/C15 的主要结论已用 unknown/insufficient 并限定“existing artifacts/history”，`overall_conclusion` 亦限定“in the current evidence”，**基本合规**；唯 F3 处措辞越界。
- 要点5：PF0 未要求 PF3 先有真实 run，明确“实测覆盖是未来 pilot 输出”，正确。
- 要点6：见 F2，兼容性缺口未被显式记录，需补。
- 要点7：命令退出码基本如实，补丁写入范围正确；F6 为唯一命令层瑕疵。

## 4. 本会话实际命令与退出码（只读/CPU）

| 命令 | 退出码 |
|---|---|
| `git rev-parse HEAD` / `--abbrev-ref HEAD` / `git status --porcelain=v1 \| wc -l` | 0（得 630f0f9…／code-advice-priority-implementation／186） |
| `sha256sum` 交付 5 文件 + `pf0.patch` | 0（与 manifest 一致） |
| `git init` + `git apply --check --whitespace=error-all pf0.patch` | 0 |
| `git apply --whitespace=error-all pf0.patch` + 复算 apply 副本 hash | 0（副本与交付件一致） |
| `git check-ignore -v output/.../evidence_inventory.json` | 0（`output` 被忽略） |
| 读取源/派生 bag 归档、run_meta、freeze、sampling/schema/artifact_index、cal export_meta、a2 结果 | 0 |
| `grep -n plan.md` / R4/R3 报告定位 | 0 |

未运行：训练/ROS/GPU/新录制/网络/委派；未重算大 bag 字节。

## 5. 裁定

- **可保留**：F0 全部文件 hash、补丁边界与 apply、清单长度/来源、fixture 边界、C1–C16 主体状态分级与 `unrecoverable_from_history` 的限定表述。
- **需修订**：F1、F2、F3 为必改/降级项；F4–F6 为清晰度/一致性次要项。
- **PF0 盘点 = partial（needs_revision）**：不判 pass；因结论正确、无新造数据、核心证据可复算，也不判 fail。修订 F1–F3 后可按 pass 复核。不涉及 pilot/阶段推进裁定。
