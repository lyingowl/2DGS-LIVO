# GS-B6：两 seed、两对四跑（Coder 交付；Haiku 审查完成）

- **状态**：B6-0 冻结/接线、B6-1 四跑与固定端点评测、B6-2 配对分析均已完成；**Haiku 四项限缩审查完成（数值、OFF 本轮等价、泄漏、分母），报告分母/措辞按已核结论同步，裁决“重复支持不足”成立**。两对均完整，但 fixed40 的正向 PSNR 门都未达到；没有把“未过门”改写成“退化”或“通过”。`plan.md`/`review.md`/Haiku 文件未被本任务修改。
- **执行模型/会话**：OpenCode `opencode/deepseek-v4.1-flash-free`，本会话；未委托 Coder/Reviewer，无 B7。
- **任务边界**：只执行 §12.8.55 的四个独立在线 run、每臂一次固定 40/98 终点评测、配对分析与报告；未扫 p/K、未改 split/清单、未加中途评测、未改生产默认值。

## 1. 摘要

主比较为同一 pair 内 **ON − OFF**，沿用 B4 由 R1−B1 单次重复计算的 2s 经验门，不从本轮差值重定：

| pair | seed | fixed40 ΔPSNR（门 > +0.446203） | fixed40 ΔSSIM（门 ≥ −0.010494） | 末段98 ΔPSNR（门 ≥ −1.358365） | 末段98 ΔSSIM（门 ≥ −0.041235） | 尾43 ΔPSNR | 尾43 ΔSSIM | 主门 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| pair0（ON→OFF） | 0 | **+0.368811** | **+0.017056** | **−0.308832** | **−0.006476** | −0.096251 | −0.002557 | 未过 |
| pair1（OFF→ON） | 1 | **+0.207385** | **−0.003741** | **−0.436660** | **−0.017977** | −0.262209 | −0.019320 | 未过 |

两对均满足 4 项条件中的 3 项（fixed40 SSIM 与末段 98 PSNR/SSIM 均未检出超门下降），**唯一未过的是 fixed40 PSNR 必须超过 +0.446203 dB 的正向门**：pair0 +0.369、pair1 +0.207。按预注册规则（两对均不满足 → “重复支持不足”）：

各臂绝对值（同终点一次评测；SSIM 为逐图均值）：

| pair | fixed40 ON / OFF PSNR | fixed40 ON / OFF SSIM | 末段98 ON / OFF PSNR | 末段98 ON / OFF SSIM |
|---|---|---|---|---|
| pair0 | 16.861585 / 16.492774 | 0.580833 / 0.563777 | 15.824783 / 16.133615 | 0.539953 / 0.546429 |
| pair1 | 16.650499 / 16.443114 | 0.560598 / 0.564339 | 15.671352 / 16.108012 | 0.525014 / 0.542990 |

> **结论：本轮两 seed 重复支持不足。** B5 在 seed0/p=0.3 上观察到的 fixed40 增益（ON−OFF +1.043891 dB）没有在两个 seed 对中复现；本轮不把“0.7 帧/s 准入 + K32、p=0.3 回放”设为后续工作基线。

配对方向不是“ON 更差”：fixed40 PSNR 仍为正（pair0 21 改善/19 下降，pair1 21/19），末段 98 略负但均未检出超过经验负门的下降；因此读作“正向增益未稳定复现”，不是已证实的质量退化。2s 是单次重复的经验尺，不是置信区间或显著性检验，不能证明等效或非劣。

## 2. 冻结、入口与实际命令

- 源码包：`output/s6/gs_budget_b6/source/repo/`，**782 个文件（758 个 `.py`）**，总 hash `c6af2b4455008e3cbbb0dea6f8d22af8577e565092a9ebb7f04624ec3ba210b7`；逐文件 `source/SHA256SUMS.txt`，排除 `.git` 与生成 `output/`。
- 四个有效 run 的 `runtime_source_sha.json` 均与本包 11/11 关键文件一致；训练/评测/分析都从该副本导入，`cwd`/`PYTHONPATH` 指向副本。
- 数据与旧清单留在原绝对路径；评测所需的 `utils.terminal_eval` 默认冻结 40 清单通过一个只读 symlink `source/repo/output -> 原 output` 解析，原因/边界见 `source/DATA_PATH_NOTE.md`；源码文件未改动。
- 四臂实际 argv 在各自 attempt 的 `actual_commands.txt`：均 `--seed 0|1`、window32、pinhole_m3dgr、140 s 输入、ready160/hard170/margin0.5、`--train_accept_min_interval_sec 1.4285714286`、R4 on、lockfree off、exact on；ON 另加 `--history_replay_enabled --history_replay_probability 0.3 --history_replay_capacity 32`。四次均从原起点新建，无共享 checkpoint。
- 全局 seed 在模型/相机构造前同时写入 `random`/`numpy`/`torch`（CPU+CUDA）；回放子流固定为 `(seed, seed+1)`，OFF 不分配回放 RNG。CPU 检查 `analysis/cpu_check.json` **27/27 通过**（含 seed0 对 B5 序列的等价、seed1 `(1,2)`、四路全局 RNG、副本入口、OFF 无 RNG）。

## 3. 执行与服务读数

| 臂 | attempt | UTC 起止 | iteration | 终点 GS | handshake | W (s) | W 内有效完成 | 全程有效完成 | iter/s（W/W） | 回放/历史选择 | 零更新回放 | window_complete / shortfall |
|---|---|---:|---:|---:|---|---:|---:|---:|---|---:|---|---|
| pair0 ON | `attempt_20261103T013900Z_p0_on` | 01:39:41–01:42:32 | 2,047 | 139,239 | 11,190/11,190 | 154.577 | 1,951 | 2,032 | 12.6215 | 320/2,047 = 15.63% | 2 | false / 0.423 s |
| pair0 OFF | `attempt_20261103T013708Z_p0_off` | 01:42:46–01:45:36 | 2,097 | 142,505 | 11,190/11,190 | 154.644 | 2,002 | 2,081 | 12.9459 | — | — | false / 0.356 s |
| pair1 OFF | `attempt_20261103T013708Z_p1_off` | 01:47:31–01:50:21 | 2,072 | 142,165 | 11,190/11,190 | 154.651 | 1,975 | 2,057 | 12.7707 | — | — | false / 0.349 s |
| pair1 ON | `attempt_20261103T013708Z_p1_on` | 01:50:30–01:53:21 | 2,106 | 155,837 | 11,190/11,190 | 154.666 | 2,009 | 2,090 | 12.9893 | 359/2,106 = 17.05% | 4 | false / 0.334 s |

每帧分母：全程 **82**、W 内 **79**；accepted test 为 235/236/236/236（pair0 ON 的 1 帧缺失见 §4）。`iter/s` 只用 W 内有效完成 / W；四臂 `window_complete=false`，窗口比目标短 0.334–0.423 s，这是原服务窗读数说明，不新增门、不据此重算指标。回放正文只采用已独立核过的“历史选择/全部选择”口径：pair0 320/2,047 = 15.63%，pair1 359/2,106 = 17.05%。四臂每帧有效更新 median 15–22 / mean 24.8–25.5（ON 的 median 明显更低）；资源峰值 RSS 1.89–2.12 GB、显存 2.52–2.60 GB，无 OOM；handshake 全部 `phase=complete`、`published_total_matches=true`。

## 4. 一致性与完整性

- 回放日志：两 ON 臂的行数分别等于唯一 selected iteration（2,047 / 2,106）；p、u 全序列逐位等于 `Random(seed)`/`Random(seed+1)`，hit 规则、`floor(u·size)`、池≤32、窗口≤32、回放 UID⊆accepted train、无未来/淘汰/容量违规均通过；OFF 的 history 日志/摘要/`[B5]` 标记均不存在。
- 身份：四臂 accepted train 集合完全相同（82，交集 82），且与 B5 OFF/ON 的 accepted train 集合完全相同；pair0 OFF 的 accepted test 也与 B5 OFF 相同（236）。pair1 两臂 test 均为 236 且相同。
- **一处非门控的流差异**：pair0 ON 的 accepted test 为 235 vs OFF 236；缺的是 test-only 帧 `abb5a95b…`（uid 275，header 1732437351.468），ON 侧 `pair_live` 中根本没有该行（不是 rejected/flushed），属一次投递缺失，不是回放筛选。它不进训练，不改变 fixed40/98/43 的冻结分母；`analysis/integrity_checks.json` 因此对 pair0 记 `accepted_test_equal=false`、`pair0.ok=false`，pair1 为 ok。该差异保留，不修改检查器、不补跑。
- 评测分母：fixed40=40、末段 98=98、尾 43 由 98 按 `source_progress_sec∈[125,140)` 派生=43；四臂均 `missing_other=0`，无删帧/换图/改 split。

## 5. 与 B5 的同 seed 参照（只作漂移，不作新门）

- B5 ON−OFF fixed40 为 +1.043891 dB / +0.031606；本轮 pair0（同 seed0/p=0.3/u=1）只有 +0.368811 / +0.017056，pair1 为 +0.207385 / −0.003741。
- 本轮 pair0 ON 相对 B5 ON 的 fixed40 PSNR 为 −0.403940 dB，pair1 ON 为 −0.615027 dB；两 OFF 相对 B5 OFF 为 +0.271140 / +0.221479 dB。即同 seed 的 ON 复跑本身已有明显漂移，不能把 B5 的单次 +1.04 dB 当作可重复上界。
- 旧 B1/R1/B5 只用于参照；主门仍只用冻结的 B4 数值。

## 6. 失败与重试

- **零优化步启动失败累计 4 次（已超过计划上限 3；四项均按允许的启动/入口事件登记，事件本身不据此判为流程违规，原始日志全部保留）**：① `attempt_20261103T013708Z_p0_on` 读副本内 `output/.../manifest.json` 失败；② 同一目标在 shell 重定向时目录尚未创建，`prepare/run` 未启动；③ `attempt_20261103T013832Z_p0_on` 读副本内 `record_coverage.csv` 失败；④ pair1 OFF 首次启动误用 base Python 3.13（CUDA 驱动不匹配），runner 在 CUDA 入口检查处退出，0 子进程/0 帧/0 优化步。四项均 0 optimizer step；原始 stdout、失败 attempt、`FAILED_NOTE.md` 与 `ENTRY_FAILURE_NOTE.md` 均保留。修复只改 `scripts/gs_b6_runner.py`，源码重冻结到 `c6af2b44…`。
- **停止规则执行情况**：按用户统一口径，累计零步失败为 4 项、已超过 3；本应及时触发停止上报，但该条件未及时触发。此处如实记录，不声称完全按停止条件执行。发现后所有后续线上运行已停止，无优化步后重跑，也无结果驱动补跑。

## 7. 结论与边界

- **结论：重复支持不足。** 两对都完整、服务与回放接线正常，但 fixed40 PSNR 的正向增益在两个 seed 对中分别为 +0.369 / +0.207 dB，均低于冻结的 +0.446203 门；末段 98 略负但未检出超过经验负门的下降。2s 经验门不能证明等效或非劣，因此不能据此把回放写进工作基线，也不解锁 H6/阶段 7/8。
- 限缩：每个 seed 对只有一次重复；在线墙钟/投递顺序使同 seed 也不是逐位确定；fixed40 为 Q4 冻结身份，末段 98 含该 run 未必接纳的 train 帧（分母固定 98）；本轮未测 ATE/几何/长期漂移；pair0 的 1 帧 test 投递缺失已单列。
- 后续（若用户/Planner 另批）：优先解释 B5→B6 的同 seed 漂移（ON 的 12.63–12.99 iter/s 与回放 15.6–17.1% 的服务差），而不是继续扫 p/K；本轮不自动开 B7 或新方法。

## 8. 产物

- `output/s6/gs_budget_b6/source/`：冻结副本、`SHA256SUMS.txt`、`SOURCE_PACKAGE.json`、`DATA_PATH_NOTE.md`。
- `output/s6/gs_budget_b6/inputs/`：B5 冻结清单、B4 全精度门、B1 config/commands、`source_inputs.json`。
- `output/s6/gs_budget_b6/runs/<arm>/attempts/<attempt>/`：实际 argv、日志、checkpoint、`resources.csv`、service/handshake；`runs/<arm>/endpoint_eval/`：`per_image.csv`、`summary.json`、worst5。
- `output/s6/gs_budget_b6/analysis/`：`cpu_check.json`、`service_p0_on/off.json`、`service_p1_on/off.json`、`b6_analysis.json`、`b6_paired_rows.csv`、`per_frame_*.csv`、`integrity_checks.json`。
- 本报告：`docs/stage6/gs_budget_b6_report.md`；论文证据条目见 `docs/paper_evidence.md` §20。
