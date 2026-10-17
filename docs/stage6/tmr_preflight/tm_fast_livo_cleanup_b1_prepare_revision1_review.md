# SVC-B1-P revision1 最终定点复核：冻结包与启动放行

**审查日期：2026-10-26。角色：独立 Reviewer（与 Coder 分离）。**
**性质：仅对 Coder 最终冻结包做 revision1 定点复核；不重审已通过代码路径，不全面测试，不改源码，不回放，不修改原 review。**
**快照：2026-10-26 03:22 PDT。**

## 结论

**`can_run = true`。当前冻结包一致，放行已获授权的一对 OFF→ON。**

本轮只核对了要求的收口项：最新 prepare report/readiness/prereg addendum、`code_hashes` 与当前文件、构建/测试时间与最后源码修改、两个 task patch 的 reverse-apply、ROI 条件域文字，以及既有失败门和 source 配对闸门。结果均一致；未发现新的具体反例，因此没有追加验证。

保留的结论限制见 §5，不升级成启动阻断。

## 1. 冻结与当前文件

| 项 | 观察 | 判定 |
| --- | --- | --- |
| `code_hashes.json` | 17 个文件，**17/17** 与当前文件 sha256 一致（02:38 生成） | 通过 |
| 最后源码修改 | 最新为 `tm_fast_livo_cleanup_b1_analyze.py` 02:29:23；C++ 最新 02:15:32；runner 02:17:57 | 在构建前 |
| 构建 | `prepare/checks_build.log` 02:32:34，`fastlivo_mapping` 链接成功 | 通过 |
| 定点测试 | `prepare/checks_test_dyn_cleanup.txt` 02:32:34，**70 PASS**，`ALL_CHECKS_PASS failures=0` | 通过 |
| Python 语法 | `prepare/checks_py_compile.txt` 02:32:51，晚于最后脚本修改 | 通过 |
| `final_self_check.json` | 02:40:59；`code_hashes_all_match=true`、`build_ok=true`、`test_ok=true`、`test_pass_lines=70` | 通过 |
| 预注册 | `prereg_hash.json` `33d2ed3a…`，原预注册未改 | 通过 |
| addendum | `prereg_addendum_hash.json` `2275c997…`，与当前 addendum 一致 | 通过 |
| ROI | `rois.json` `99616138…`，与当前文件一致 | 通过 |
| 保护文件 | `final_self_check` 记录 plan/review hash 未变 | 通过 |

`final_self_check` 是在 02:40 之后生成的最后自检，晚于 `code_hashes` 和两个 patch；这与“先冻结、再自检”的顺序一致。

`readiness.json` 的唯一 blocker 是 `independent re-review`（`ready_for_b1_r=false` 来自尚未复核，不是代码缺陷）。本 revision1 就是该独立复核；因此该 pending 项由本文件关闭，不需要 Coder 先改 readiness 才能运行。

## 2. 两个工作树 task patch

| patch | sha256 | reverse-apply |
| --- | --- | --- |
| `diffs/task_2dgs.patch` | `70b977a035358033f2101dec74bef5aadafd1e8f7a33780d99e14cbd451be4c4` | `git apply --check --reverse` **rc=0** |
| `diffs/task_fastlivo.patch` | `1127a0124b92eb8ededba56a9fd06ee195dcf16a81f34792fb5e4798bab1a916` | `git apply --check --reverse` **rc=0** |
| `diffs/diff_stat.json` | `6106ca9ff1e5a133b35e73d46daa693402c67817269e654b6b116e122b3a27f5` | 与 `final_self_check` 一致 |

`readiness.json` 的 patch hash 与 `final_self_check` 也一致；两个 patch 都能从当前工作树反向应用，说明它们对应当前运行代码，而不是旧快照。

## 3. ROI 条件域文字

已核对：

- `tm_fast_livo_cleanup_b1_prepare_report.md` §6.1 明确写 `conditional_human_label_sphere`，并说明“独立于 D5，但不是人物 3D 分割，也不是严格独立真值”；只覆盖 uid31/uid79 两个参考时刻。
- `tm_fast_livo_cleanup_b1_prereg_addendum.md` A1/A2 明确降级、禁止“独立真实人物 3D 真值/精度/完整性”，并定义 B1 OFF 与 r3q0 的 p95≤0.2 m 对齐检查；A3 还固定了 pair_valid 的失败门。
- `prepare/measurement_contract.json` 已写 `conditional_human_label_sphere; human label + r3q0 pose transfer; not real 3D person truth`，并说明主指标是 `main_support_entries`、`unavailable_terminal_nodes` 是保守并集、平面中心不是人物点数。
- `prepare/readiness.json` 的 B5 收口写明条件域、addendum 和 B1 OFF 对齐检查。
- analyzer 已输出 `person_domain_kind=conditional_human_label_sphere`、`person_domain_usable` 和 `roi_alignment`。

**判定：通过。** 仅 `rois.json`/`roi_qualification.json` 的内部 `kind` 字段仍名 `person_independent`；它是 ROI 选择器的内部字段，不是最终结论文字，addendum/measurement/report 已明确条件域。该项作为命名限制保留，不构成新的运行阻断。

## 4. 失败门与 source 配对闸门

已核对当前 runner/analyzer 的实际接线：

- runner `main()` 在 `--arm both` 下先执行 OFF；OFF 失败写 `pair_stopped.json` 并退出，不启动 ON。
- `archive_old_products()` 在每臂启动前把旧 census/log/runtime 等移入 `attempts/previous_*`，防止旧产物复用。
- runner 等待 bag 自然退出/超时，检查 `bag_exit_code=0`、D5/fastlivo SIGKILL、`census_unix >= started_unix`、精确三个区域名、`cloud_publish_count`/`map_processing_count`、`started_lidar_stamp`/`last_source_stamp`、`census_total_ms`、D5 `core_errors`/`publish_errors`、`runtime.jsonl` 及两进程资源样本。
- analyzer `validate_pair()` 已在 `main()` 调用；`valid=false` 时只写“不可分析”并 `SystemExit(1)`，不生成三项结论表。
- `validate_pair()` 覆盖两臂 `started_lidar_stamp`/`last_source_stamp` 差 ≤0.1 s、`cloud_publish_count`/`map_processing_count` ratio ∈ [0.5, 2.0]、census 新鲜度、D5 错误、资源样本和必需字段。
- `census_map_ms`/`census_total_ms` 与 `post_decision_action_ms` 已在 C++ 中实现；报告 §8 已按新语义描述，旧 `action_ms` 仅作兼容别名。

**判定：通过。** 原有 B1–B5 的失败门/source 配对/条件域文字已闭合。

## 5. 保留的结论限制（不升级为阻断）

- 定位 ATE/漂移仍 **未验证**：只有 `localization_metadata_review.json` 的有限位姿/时基补充，仍缺 UGV→IMU/LiDAR 刚体外参和 `world→camera_init` 对齐；B1-R 只能报告工程轨迹差异，不能称 ATE 或“无定位伤害”。
- 人物域是 `conditional_human_label_sphere`：两个参考时刻、粗球域，不是真实 3D 人物真值；若 B1 OFF 的 r3q0 对齐 p95>0.2 m 或 OFF 支持为 0，只保留 D5 条件域，不重选 ROI。
- 静态哨兵是粗哨兵，不是语义静态分割；D5 条件域是检测器条件域，不是独立真值。
- `unavailable_terminal_nodes` 是保守并集；`plane_centers_in_region` 是节点平面计数；`support_entries` 含祖先/不完整；主指标用 `main_support_entries`。
- 一次 30 s OFF→ON 仅描述性，无统计功效、无长期/暂静复动结论。
- B1-L 的 35 条缺失仍根因未证实；不在 OFF/ON 之间插修复。
- 无专门的 `apply=false` 单元测试；源码早退顺序和 70 项检查已覆盖当前路径，后续可补最小 sentinel 测试，但不是本轮启动阻断。
- `rois.json`/`roi_qualification.json` 的内部 `kind=person_independent` 是选择器命名；addendum/measurement/report 已明确条件域，报告不得把它当独立真值。

## 6. 放行

**允许按已冻结命令启动一次 OFF→ON（`--arm both --duration 30.0 --exit-timeout 30.0`）。**

执行边界：

- 只运行已授权的一对，不补跑、不换段、不延长；任一臂失败按冻结规则停止并保留 attempt。
- 不启动 2DGS/RViz；不改清理/检测策略；不插 B1-L 传输修复。
- 最终报告不得声称三项均验收：第 2 项定位未验证；人物域是条件球域，不是真实 3D 真值。
- 不修改 `plan.md`、`review.md`、原 review 或旧实验；本 revision1 review 为新增文件。

## 7. 复核判定

**`can_run = true`；剩余阻断 = 无。** 只保留上述结论限制。原 `tm_fast_livo_cleanup_b1_prepare_review.md/json` 保留，不被本 revision1 覆盖。
