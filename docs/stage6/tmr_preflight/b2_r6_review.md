# B2-R6 独立审查（首对 OFF1→ON1）

## 最终裁定（2026-10-29 返修关闭）：通过

唯一实际阻断（对齐截止误用播放相对秒）已由 Revision 1 关闭。Coder 的 `output/s6/tmr_preflight/b2_r6/revision1/fix.patch` 把截止改为首删 `header_seq` 对应 cloud 的源时间减 0.10 s，并用 CPU 重算。本次关闭仅核对截止修复，未重审其他已通过项，未新增回放。

**修复摘要**
- 首删绑定：ON1 首个执行删除 `header_seq=246`，对应 cloud 源时间 `1732437235.782488`，源相对 **6.383 s**；播放相对 7.276 s，两者相差 0.893 s。
- 截止：源相对 **6.283 s**（`pose_cutoff_abs_source_unix=1732437235.682488`）；代码无写死数值。
- 位姿对：两臂各 **120** 个，源相对窗口 0.253–6.250 s；残差 median/p95 **0.008/0.010 mm**（原 0.44/0.99 mm 已废弃）。
- 截止前 242 行原始 LIO 位姿两臂逐位一致；首个分歧在源相对 6.483 s。
- R/ΔR：OFF 24、ON 30、**ΔR=+6**，main 点 64/75，ancestor-only 10/8，plane 29/25，均不变。
- 静态（390 分母，320 有效/70 缺失不变）：平面覆盖 0.05/0.10/0.20 m 为 OFF 99/167/249、ON 99/166/250，与原值一致；支持点覆盖 OFF 25、ON 22（0.10 m）。静态距离 median 0.09511→0.09568 m，p95 0.40643→0.39904 m（ON−OFF：+0.0006 / −0.0074 m），无阈值计数翻转。
- ATE 0.14909/0.14780 m、前端 p95 21.59/20.45 ms 不依赖该截止，逐位不变。

**复核证据**
- Coder：`revision1/check.json`（全部 OK）、`revision1/check_fix.py`、`revision1/analysis_console.log`、`revision1/exit_status.json`（0 次回放、0 次重试）。
- 我的独立 CPU 复核：`review_evidence/recheck_cutoff.json`（截止 6.283 s 下 120 对、0.008 mm、ΔR +6）；`revision1/static_recheck.json`（静态覆盖与分析器逐项一致）。

**可引用数值与路径**
- 报告：`docs/stage6/tmr_preflight/b2_r6_report.md`（含 Revision 1 节）。
- 对齐：`output/s6/tmr_preflight/b2_r6/geometry/alignment.json`（v2，源时间截止）。
- 评分：`output/s6/tmr_preflight/b2_r6/analysis/per_run.csv`。
- 修复 diff：`output/s6/tmr_preflight/b2_r6/revision1/fix.patch`。
- 首版改前快照：`output/s6/tmr_preflight/b2_r6/revision1/before/`。

**边界。** 本裁定仅确认截止修复与其 CPU 重算，只判断当前局部方向筛选（单 bag、30 s、单对）。ΔR=+6 说明本对没有改善方向，不宣称稳定收益、全局静态安全、跨 bag 或阶段解锁。

---

以下为原审查记录（保留审查时的事实，截止相关结论已被上面的修复取代）。

## 结论：需修正（文字与对齐截止口径；不影响首对结论，不需新回放）

首对结果 ΔR=+6 复算一致，停在首对的规则执行正确。但报告关于“删点前对齐”的说明与实际数据不符：对齐截止 7.176 s 在分析器的源时间口径下晚于首次删除约 0.8 s。修正截止后 R/ΔR 不变，因此结论维持“首对无改善方向”。

## 已核验（通过）

- **实际运行与停止逻辑**：`runs.json` 为 `complete`，只有 `off1`、`on1` 两次真实运行，均 `ok`，bag/FAST-LIVO2/D5 退出码均为 0，`bag_timeout=false`，`retries=0`，`replacement_arms=0`，`pairs_not_run=[2,3]`。
- **仅清理开关为变量**：两臂 `commands.json` 差异只涉及 `apply`、端口、run_id 与路径。`WARMUP_SEC=6.0`，两臂 `node_summary.warmup.seconds=6.0`，`suppressed_frames=119` 相同。
- **输入前缀检查**：`started_lidar_stamp`、`last_source_stamp`、`cloud_publish_count=1185`、`bag_sha256`、`core_sha256` 均来自原生 `census.json`（`dyn_cleanup.cpp` 写出），不是 D5 发布日志；两臂 `run_id_session` 不同。`prefix_check.json` 与 `runner_console.log` 一致。
- **R 与 ΔR（独立复算）**：用 `alignment.json` 中的 `rotation_est_to_ref`/`translation` 变换 census main 点，与 M3 181 个 free 格取交，得到 OFF R=24、ON R=30、ΔR=+6；main 点 64→75；ancestor-only 10→8（已排除在 main 外）；plane 覆盖 29→25。与报告一致。
- **删除计数（独立复算，`review_evidence/deletion_recheck.json`）**：
  - 新 ON1：0–6 s main=0，全 30 s main=2782，占比 0%；全 30 s ancestor=366。
  - 旧 b2_r30 ON1/2/3：0–6 s main=523/451/511，全 30 s main=3822/2969/3435，占比 13.68/15.19/14.88%。与报告完全一致。
  - 报告的时间口径（playback-relative，`header_ts − bag_start`）与复算一致。
- **390 静态分母**：`static_common_valid.json` 为 327 格、320 有效端点；320+70=390，缺 footprint 端点未计入有效距离。
- **ATE 与前端 p95**：`per_run.csv` 数值与报告一致。ATE RMSE 0.14909→0.14780 m（−1.3 mm）；ATE p95 0.23600→0.23730 m（+1.3 mm，约 +0.55%）；前端 p95 21.59→20.45 ms（−1.1 ms）。按报告“不发明新硬阈值”的口径，本对未见明显不利。ATE 由 `ate_run` 在全程独立计算，不依赖对齐截止。
- **任务 diff（相对开工 dirty 基线）**：基线 manifest 中 13 个文件比对后，仅 `docs/paper_evidence.md`（末尾新增第 14 节）与 `scripts/tm_b2_r30_analyze.py`（新增 `deletion_counts`、`--runs`、`validate_run_metrics` 等）相对基线有改动。新增文件 `scripts/tm_b2_r6_run.py`、`scripts/tm_b2_r6_reference.py`、`docs/stage6/tmr_preflight/b2_r6_report.md` 已纳入 `task.patch`。`native_task.patch` 无原生改动。既有 dirty 项（如 D5 脚本、`plan.md`、`review.md` 等）未被本任务引入。
- **R5 ON 未被用作 OFF 反事实**：本轮数据全部来自新 `b2_r6/`。

## 需修正

### 1. 对齐截止的时间口径错误（实际问题）

- 代码：`tm_b2_r30_analyze.py` 中 `cutoff_rel = min(first_deletion_playback_rel) − 0.10 = 7.176`，然后 `cutoff_abs = BAG_START(source) + cutoff_rel`。即把播放相对秒当作源时间秒使用。
- 实际：ON1 首个执行删除对应 `cloud seq=246`（header 1793258616.1028，源时间 1732437235.7825），源相对时间 **6.383 s**（分析器口径）。播放相对约 7.23 s。两者相差约 0.8 s 的常数滞后（header 与 source_stamp 的偏移约 60821380.23–.34 s，与 bag 起点换算相差约 0.8 s）。
- 数据验证：OFF1 与 ON1 的 LIO 输出在源相对 ≤6.45 s 时逐位一致；从源相对 **6.48 s** 起开始分歧，紧随首删对应的源时刻（6.38 s）之后。在 7.176 截止内有 7 个位姿行偏差 >1 mm，最大位置偏差约 5.5 cm。因此报告所说“删点前同源位姿”不成立，ON 的对齐用到了约 0.8 s 的删后位姿。
- 影响：ON 对齐残差 median/p95 0.44/0.99 mm 被污染。以 6.283 s（首删源相对时间 − 0.10 s）截止重算（`review_evidence/recheck_cutoff.py`/`recheck_cutoff.json`）：两臂 120 个位姿对，残差 median 0.008 mm、p95 0.010 mm，R 仍为 24/30，ΔR=+6，main 点 64/75，ancestor-only 10/8，plane 29/25。**R/ΔR 结论不变。**
- 未重算：静态覆盖（0.05/0.10/0.20 m）在修正截止下未重算。静态数值依赖的变换变化约 0.4 mm，本审查未核实其对阈值计数的影响。

### 2. 报告文字需更正

- “对齐截止 7.176 s”与“首次删除 7.276 s”混用了两套时间口径，应分别标注为“播放相对”与“源时间相对”。
- “1× 播放时两者对应”不准确，实际存在约 0.7–0.9 s 的常数处理滞后。
- 残差数值应注明来源于被污染的截止，或改用修正截止后的值（0.008 mm）。

**最小动作**：Coder 将分析器截止改为源时间口径（首删的 `header_seq` 对应 cloud 源时间 − 0.10 s），并在报告中说明；仅做 CPU 重算，不新增回放。R/ΔR/停止结论无需变化。

## 非阻断观察（不作为失败）

- 两臂 D5 计数略有差异（`processed` 591 vs 589、`timely` 589 vs 586、`confirmed_nonempty` 394 vs 386），与 `pending_replaced`、`late`、`stale_drops` 的时序相关。输入身份（cloud 1185、LIO accepted 593、odom 593）完全一致，不构成前缀不一致。
- 全 30 s 删除量从旧 ON 的 2969–3822 降至 2782，与 warm-up 保护后早期删除基本消失一致，不判失败。
- 预期中的 `D5 run id differs from b2r30-<run>` 警告为复用检查器的既知提示，不是数据错误。

## 边界

本审查只判断当前局部方向筛选：单 bag、30 s、单对、固定 181 格区域。它不宣称稳定收益、全局静态安全、跨 bag 结论或阶段解锁。ΔR=+6 说明本对没有改善方向，不能据此判定清理使残留变差。首对后停止存在选择偏差，但按批准规则不补跑。

## 产物

- `output/s6/tmr_preflight/b2_r6/review_evidence/deletion_recheck.py` / `.json`
- `output/s6/tmr_preflight/b2_r6/review_evidence/recheck_cutoff.py` / `.json`
- 本文件：`docs/stage6/tmr_preflight/b2_r6_review.md`
