# PF0 修订包 R1 独立复核报告（TMR preflight，2026-10-18）

范围：依 `plan.md` §12.8.24.19，对修订包（`docs/stage6/tmr_preflight/pf0_revision_1_report.md` + `output/s6/tmr_preflight/pf0_revision_1/`）就原独立复核 F1–F6 的落实情况与交付边界做只读复核。本会话与 R1 Coder 分离，但同为 `opencode/deepseek-v4.1-flash-free` 路由，**不声称跨模型复验**。未读生产源码，未训练/ROS/GPU/新录制/网络/委派，未重算大 bag；只读核验，未改 Coder 包、plan、旧报告或旧 review。

机器结果见 `output/s6/tmr_preflight/pf0_revision_1_review/review_result.json`，命令与退出码见 `_raw_commands.log`。

## 结论

**PF0 修订包 R1 = 限定接受（limited_acceptance）**。F1–F5 已关闭且有独立证据；F6 已关闭原复核所指缺口（原始 `_raw_commands.log` 无该命令、首轮 commands.json 记了未经证据支持的合并 `ls` exit 2），并明示了“commands 归档仅部分”，但保留一处**非关键措辞过强**：修订把事件日志的空输出称为“证明两路径开工前均不存在”。该点不改变盘点可信度、不构成关键证据假结论（事实另有旁证且无矛盾），故按任务口径限定接受，不新增无必要回合。**此裁定仅指盘点可信且正确保留不足，不指输入合格/pilot/阶段通过。**

## 1. 独立复算与可保留事实

- 交付件 hash 与我本地复算、`delivery_manifest.json` 逐一吻合：report `03060d8f…`、inventory `dcafe453…`、findings `97d3d10f…`、commands `2e1fe782…`、baseline `3599f718…`、fragments `038491dc…`、_raw_commands `592331f9…`、patch `6ea31534…`；`delivery_manifest.json` 自身 `714fb862…`（不入补丁，自指规避）。
- **原包未变**：首轮 7 文件 + 旧独立报告 hash 与 `baseline_manifest.json`、`delivery_manifest.json.frozen_first_round_package_unchanged` 完全一致（report `4819a122…`、inventory `016310fb…`、commands `45b0fba2…`、baseline `1f5560bd…`、delivery `52089639…`、patch `74f4583a…`、raw log `9ba6dae0…`、旧 review `0cd4e16f…`）。修订未改 plan/旧 review（plan mtime 20:38、hash `738be688…`）。
- **补丁边界独立校验**：空 git 树中 `git apply --check --whitespace=error-all` exit 0，实际 apply exit 0，apply 副本 hash 与交付件逐一相同；补丁仅含 7 个新文件（报告 + 6 个 output 文件），不含自身与 `delivery_manifest.json`。补丁**不等于**工作树 `git diff HEAD`。
- 仅新增允许文件：`docs/stage6/tmr_preflight/pf0_revision_1_report.md` 与 `output/s6/tmr_preflight/pf0_revision_1/` 8 文件（报告除外）；无越界新增/改动。

## 2. F1–F6 逐项裁定

| 项 | 裁定 | 复核要点与独立证据 | 残留 |
|---|---|---|---|
| F1 | 关闭 | 派生 hash 归档改指 `docs/stage6/s6_r3q0_ctl001_raw_results/bag_sha256.txt`（`e2934eac… output/s6_iso/derived_w1.bag, size=1501674370, source_bag=Dynamic01.bag`）+ `s6_run_meta.json`（`derived_bag_duration_sec=146.0`）；`s6_iso_w1_raw_results/bag_sha256.txt` 仅含源 bag，已标注 source-only。hash 值不变 | 无（定位类） |
| F2 | 关闭 | `manifest_template_unknown.json`：`target_progress_sec=120.0`、`checkpoint_targets_sec=[120,150]`、`wall_budget_sec=150.0`、`publication_origin_sec=null`；新增 `PF0-C2.budget_compatibility` 与 `PF0-C17` 明确：乐观原点=0 时最多 146.0 s < 150.0 s，**150 s bag 目标本 bag 不可达**；原点未知则兼容未证；保留 120/150，未造 140 终点 | 发布原点仍 unknown（C3） |
| F3 | 关闭 | `PF0-C4` 及总体结论由“无发布器/不可恢复”降级为“当前证据内未建立/未证实”；来源仅支持未证明（`tmr_r4_measurement_readiness_report.md:47` 未证明；`tmr_r4_independent_review_20261018.md:35` 尚无握手），不从未检出推不存在 | 状态仍 `insufficient`，仅改措辞 |
| F4 | 关闭 | `PF0-C8/C9/C10` 增加 `verification_layers`（存在/长度已确认；逐身份值 `not_independently_recomputed`）；独立核对长度 train40=40、cal21=21、holdout_md5s=21、hist60=60、pool=427、frames=21 PNG，均吻合 | 逐值未独立复算，已明示 |
| F5 | 关闭 | 改用稳定定位 `artifact_index.json checkpoints[*].information_boundary.strict_sensor_boundary='unverified: …'`（两 checkpoint 均如此）与稳定节名，替代脆弱行号（原文实际在 line 41） | 无 |
| F6 | 关闭（含非关键残留） | 首轮冻结 commands.json 含未经 raw log 支持的合并 `ls` exit 2；raw log 实际只有 `ls …/pf0_evidence_report.md`(2) 与 `ls -d output/…/pf0`(0)。修订删除该 exit-2 记法，改引事件日志首个真实 bash 事件（`call_01_5btozetpz3z7fzubdj1qa58a`，exit 0），并明示“首轮 21 条命令 vs 事件日志 35 条 bash”即归档仅部分 | 见下 §3 |

## 3. F6 残留限定（非关键）

修订把事件日志空输出直接称为“**证明两路径开工前均不存在**”（见 `findings_resolution.json` F6、`evidence_inventory.json repo.pretask_output_path_state.interpretation`、`baseline_manifest.json pretask_output_path_state`、报告“输出为空=两路径均不存在”）。复核该命令为
`ls -la docs/stage6/tmr_preflight/ 2>/dev/null; echo "---"; ls -la output/s6/tmr_preflight/pf0/ 2>/dev/null; echo "…"`：
其 `ls` 的 stderr 被 `2>/dev/null` 抑制，exit 0 由末尾 `echo` 产生（并非 `ls` 结果），空输出只证明“无输出”，**不能独立证明 ls exit=2，也不能证明相对路径所对应绝对路径不存在**。因此“证明”措辞过强，宜降为“与……一致/指示”。

该残留不影响盘点主结论：开工前两路径缺失有旁证（冻结首轮 commands.json 同样记载缺失、目录 mtime 为当日新建），且无相反证据，非“关键证据假结论”。按任务口径作**非关键措辞差异限定接受**，不因此新增回合。

## 4. next_action 澄清复核

原 JSON `PF0-C7` 的“PF3 must produce real coverage from a real run”易被读成先有 pilot；修订明确 **PF3 用现有冻结身份与 CPU 工具即可完成事前清单与控制验证，真实覆盖分子分母是未来 pilot/live 输出，不是 PF3 完成前提**（`PF0-C7.next_action` 与 `pf_impact_matrix.PF3.note`）。未要求先 pilot 才 PF3 通过，正确。

## 5. 交付边界与一致性

- 报告与机器 JSON 一致：F1–F6 状态、F4 分层表、F2 预算拆分会话内自洽；`delivery_manifest.files` hash 与独立复算一致；`not_a_pass_claim` 明示“仅修订、不构成严格输入通过”。
- 原包 hash 未变；补丁仅新增限定报告与目录；plan/旧 review 未改。

## 6. 本会话实际命令与退出码（只读/CPU）

| 命令 | 退出码 |
|---|---|
| `ls -la output/…/pf0_revision_1/` + `sha256sum` 报告与 8 输出件 | 0 |
| `sha256sum` 首轮 7 文件 + 旧独立报告 | 0 |
| `cat` 源/派生 bag 归档、`grep` run_meta duration | 0 |
| `python3` 读 `manifest_template_unknown.json` 预算 | 0 |
| `grep` 修订文件 echo/`2>/dev/null`/suppress | 0 |
| `python3` 读 sampling/uid_freeze/cal export_meta；`ls frames \| wc -l` | 0 |
| `python3` 读 artifact_index；`grep` r3b review | 0 |
| `cat` 首轮 commands.json；读首轮 _raw_commands.log | 0 |
| `python3` 取 `/tmp/tmr_pf0_initial_events.jsonl` 首个 bash 事件 | 0 |
| `git status --porcelain=v1 \| wc -l`（186） | 0 |
| `git apply --check`/`apply --whitespace=error-all new_files.patch` + 复算副本 hash | 0 |
| `find … -mmin -20` + `sha256sum plan.md 旧 review` | 0 |
| `ls`（复核目录开工前不存在） | 2（预期，不存在） |

未运行：训练/ROS/GPU/新录制/网络/委派；未重算大 bag 字节；未读生产源码。

## 7. 裁定

- **关闭**：F1、F2、F3、F4、F5；F6 关闭（原缺口已修、归档仅部分已明示）。
- **残留（非关键）**：F6“证明两路径不存在”措辞过强，建议降级；不影响主结论。
- **PF0 修订包 R1 = 限定接受**：盘点可信、正确保留不足，原包未变、补丁边界正确、hash 互证一致；不构成输入合格/pilot/阶段通过。无需为上述非关键措辞新增复核回合。
