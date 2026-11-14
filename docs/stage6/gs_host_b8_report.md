# GS-B8：Arm D 锁外去重接入 R4 + 轻量 R4，两 seed 四跑报告

- 计划：`plan.md` §12.8.57（用户已批准直接实现与四跑；本轮不新增剖析/probe）。
- 范围：B8-1a 独立默认 OFF 的 R4+lockfree 解锁与真实 `cloud_outcome`；B8-1b 独立
  默认 OFF 的轻量 R4；B8-2 同一冻结源码、两 seed 各 ON/OFF 四跑与终点质量。
- 产物根：`output/s6/gs_host_b8/`；进度：`output/s6/gs_host_b8/progress.md`。
- 未改：`plan.md`、`review.md`、`docs/paper_evidence.md`；未 Git 提交/推送/reset；
  未更新子模块；未安装新包；未改生产默认；未改损失/准入/拓扑/SH/reset 日程。

## 1. 实际结论（先给结论）

0. **Sonnet 独立四项审查已完成：数值复算、OFF 等价、数据泄漏、分母检查四项均通过。**
   其中两项口径收窄（非阻断）：在线 ON 的 `extended` 全部 `recheck_n=0`，锁内 epoch/basis
   精确复核只有 CPU 定点证据，不能写成生产分支已触发验证；`_dedup_basis_keys` 的截断
   只对当前 exact/loop 口径有证据，旧 `use_vectorized_dedup=True` 的 `floor` 量化不是同一
   口径（本轮该分支关闭）。审查见 `docs/stage6/gs_host_b8_review.md`，复算见
   `output/s6/gs_host_b8/review/b8_recompute.json`。审查未改源码/门/B1，也未新增实验。
1. **四臂正式在线全部完成（4/4，status=ok，train_rc=0，handshake ok），无重跑。**
2. **速度：两 seed 的共同口径 ON/OFF 均超过 +25% 门。**
   - seed0：18.0304 / 12.6430 = **+42.61%**
   - seed1：17.7388 / 12.5967 = **+40.82%**
   分子/分母、W 秒数见表 5；这是实测，不是 25.43 ms/50% 理论估计。两开关同开，
   **只能证明联合速度**，不能把增益归因于锁等待下降或摘要移除中的任一项（无单开关臂）。
3. **质量：fixed40 的 PSNR 与 SSIM 在两个 seed 都超负门退化。**
   - seed0：PSNR −0.626547 dB（门 0.446203），SSIM −0.038014（门 0.010494）
   - seed1：PSNR −0.446668 dB（门 0.446203，超门 0.000465），SSIM −0.027436（门 0.010494）
   - 末段 98 的四项均在 2s 门内（未检出超门差异，不等于无效应）。
4. **因此不登记“工程提速成立”。** 预注册规则要求“两 seed 速度过门且四指标不超门
   退化”；本轮速度过门但 fixed40 两项退化，结论被阻断。也不能声称任何质量收益：
   没有任何指标超过正门。
5. **ON 机制本身按合同工作**：light 模式显式 `audit_mode=light`、
   `parameter_change_verified=false`，没有伪造 digest 或 `changed=True`；R4/cloud
   账 `errors=0`、`conservation_residual=0`、`cloud_outcome` 每 occurrence
   至多一条（四臂 `duplicate_occurrences=0`）。
6. **副作用可见且未越界**：ON 终点点数约为 OFF 的 2.15×/2.01×，峰值显存 +208/+274 MiB，
   未 OOM；四臂终点 iteration 均 < 3000，**未跨过 3000 重置/尺寸剪枝日程**。
   点膨胀与 fixed40 退化的因果关系**未证**（本轮不做新剖析，也不能写成已证因果）。
7. **数据身份**：fixed40 ∩ `accept_train` = **0**，∩ `accept_test` = **25/40**；
   末段 98 ∩ `accept_train` = **3/98**，且 98 是 §12.7 定义的固定 train 参考集。
   `run_accepted` 只表示本次运行准入（train 或 test），**不能据此报告“25 帧训练暴露/泄漏”，
   也不能把绝对读数写成偏高**。详见 §6。

## 2. 路由、环境与范围

| 项 | 记录 |
|---|---|
| 首选路由 | `opencode/deepseek-v4.1-flash-free` 返回 `provider.free-limit 429`（`retryAfterMs=41820000`），未执行任何工具/实验 |
| 实际路由 | `opencode-go/deepseek-v4.1-flash`，完成实现、四次在线、评测、分析、报告 |
| 训练解释器 | `/home/zcyf/anaconda3/envs/gs_env/bin/python` |
| publisher | `/usr/bin/python3` + `/opt/ros/noetic`；task-local master 先启动，再传 ROS 环境给子进程 |
| 输入 | `output/s6_iso/derived_w1.bag`，sha256 `e2934eac…`，四臂同一份 |
| 预算 | 140 s 输入；ready+160 s deadline；hard 170 s；stop margin 0.5 s |
| 在线预算 | 4 次正式在线；**0 次 profile/probe**；优化前失败 0，已优化失败臂 0 |

## 3. 实现与默认 OFF 合同

| 文件 | 改动 | 默认/OFF 影响 |
|---|---|---|
| `scene/gaussian_model.py` | `OptimizerStepReceipt` 增加 `audit_mode='strict'`、`parameter_change_verified=True` 缺省字段；新增 `_r4_light_audit=False`；light 时跳过每步全参数 D2H + SHA256，保留 step token/参与者/选择身份、真实 `optimizer.step`、每步保守 `map_epoch += 1`，显式 `changed=None`、空 digest、`parameter_change_verified=False` | 不传开关时行为与旧 strict 路径逐字段一致 |
| `utils/tmr_flow.py` | light 完成路径在真实 `cuda.Event.record+synchronize` 后才计数；`claim_optimizer_receipt` 仍做对象身份/一次性/选择-参与者精确匹配；strict 的 `no_parameter_change` skip 增加 finite/effective 标记（仅为共同口径计数，不改原 skip 语义）；`flow_integrity` 对 light 显式要求“无 digest、无 changed=True、parameter_change_verified=false”，伪造即 invalid；cloud 完成理由集合增加 `extended/dedup_no_novel/recheck_no_novel` | strict 的 receipt/摘要/事件字段全部保留；既有 OFF 入口合同不变 |
| `scene/__init__.py` | 复用 Arm D 锁外去重核心，不重写 `_deduplicate`；相位 3 在锁内同时检查 `map_epoch` 与**量化体素基**（截断 int32 key）；基不变才复用快照，否则对当前地图重做逐点等价去重（覆盖 in-place xyz 移动、追加、结构性更新）；相位 2/3 抽为 `_commit_lockfree_batch`；锁外路径返回真实 outcome，由调用方一次性写 `cloud_outcome` | lockfree 仍默认 OFF；原 in-lock 路径不变。精确复核只有 CPU 定点证据，在线 `recheck_n=0`，不称生产已验证 |
| `train_slam.py` | 新增 `--b8_unlock_lockfree_r4`、`--b8_light_r4_audit`（均默认 False）；只有解锁开关 ON 时才允许 `--lockfree_dedup`+R4，否则保留原 `ValueError`；light 必须显式 `--tmr_r4_dir` | 默认生产路径不变 |
| `scripts/gs_b8_runner.py` | 复用 B6 OFF `commands.json`；ON 仅增加 `--lockfree_dedup` 与两开关；OFF 三者全 absent；强制 `--b7_profile`/`--b7_defer_readbacks`/history replay 关；保留 B6 参数检查并追加 B8 断言 | 新入口；不改 B6 runner 原检查 |
| `scripts/gs_b8_analyze.py` | 只读分析共同完成口径、OFF 严格 byte 计数、W 分子/分母、每帧更新、cloud outcome、固定 40/98 门判定 | 离线分析，训练不导入 |
| `scripts/test_gs_b8.py` | 12 个定点 CPU 测试 | 新测试 |

关键合同：

- **共同完成口径（ON/OFF 相同）**：W 内唯一 `step_token`；有限 loss；有效梯度；
  真实 optimizer 调用；GPU `cuda_event_synchronize` 实际完成。OFF 的 byte-nochange
  也按该口径参与判定，但本轮 15 次 nochange 均无有效梯度，故不计入；另列 OFF
  严格 byte 验证计数。
- **light 不证明逐步参数变化**：`audit_mode=light`、`parameter_change_verified=false`、
  `changed=None`、无 before/after digest；`map_epoch` 每完成步保守推进，供并发去重。
- **lockfree 精确复核（证据边界）**：代码不再以 topology epoch 代替 xyz 复核；量化体素基
  变化（in-place 优化移动导致）会触发锁内对当前地图的逐点重做。但**在线四臂 ON 的
  `extended` 全部 `recheck_n=0`**，该字段只记录“发生重做”，不记录“比较过且未触发”，
  因此无法区分“窗口天然无并发”与“复核被跳过”。目前只有 CPU 定点单测证据（同/跨体素、
  epoch 追加、跨 provider 追加），**不能写成生产分支已触发验证**。本轮不追加日志、不重跑；
  未来若需在线证明，在相位 3 持锁处附只读字段（如 `recheck_reason`、`basis_compared_n`、
  `epoch0/epoch_now`）随 outcome 输出即可，零行为影响。
- **`_dedup_basis_keys` 量化口径**：basis 比较用 `astype(np.int32)` 截断，只对当前
  exact/loop 路径有逐点证据；旧 `use_vectorized_dedup=True` 分支使用 `np.floor`，
  **不是同一量化**。本轮 B1 配置为 exact=True/vectorized=False，旧分支关闭，故本轮
  结论成立；报告不把 floor 分支纳入等价声明，也不改训练代码。
- **cloud_outcome**：在锁内原子提交处构造真实结果，每 occurrence 至多一条；
  截止/停止后的 occurrence 记为 `r4_common_deadline`/`stop_gate_*`，不伪报 `extended`。

## 4. 必要单测

| 命令 | 结果 | 日志 |
|---|---|---|
| `python scripts/test_gs_b8.py` | **12/12 OK** | `output/s6/gs_host_b8/analysis/test_gs_b8.log` |
| `python scripts/test_tmr_r4_zero_change.py`（临时 scratch OUT，避免旧目录残留） | **6/6 OK** | `analysis/test_tmr_r4_zero_change.log` |
| `python scripts/test_exact_vectorized_dedup.py` | **ALL PASSED**（loop/exact 逐点一致，真实点云 18×） | `analysis/test_exact_vectorized_dedup.log` |
| `python scripts/test_tmr_r4.py`（兼容性参考） | 20/21；1 个**既有**测试缺陷 `NameError: Counter`（缺 import），与 B8 无关 | `analysis/test_tmr_r4_legacy.log` |

B8 测试覆盖：
- 默认 OFF strict receipt 的 digest/changed/字段不变；OFF nochange skip 带共同口径标记；
- light 无 digest、无 changed=True、epoch 每步推进、零梯度不计完成、receipt 不可重放；
- 伪造 light changed/digest 被 `flow_integrity` 判 invalid；
- lockfree outcome 一次性真实原因、deadline 终止不伪报成功；
- epoch/追加、同体素 xyz 移动、跨体素 xyz 移动后的逐点等价。

## 5. 速度：真实 W 分子/分母

W = ready+5 s 至 min(deadline, run_end, measurement_stop)；不使用 tqdm/循环计数。
四臂 W 均在 stop margin 处结束，实际约 154.55–154.74 s（不是外推的 155 s）。

| seed | 臂 | 共同完成（W 内） | W 秒数 | iter/s | OFF 严格 byte credited（W 内） | 总完成 |
|---|---|---:|---:|---:|---:|---:|
| 0 | ON | 2790 | 154.738448 | 18.0304 | —（light） | 2879 |
| 0 | OFF | 1954 | 154.551930 | 12.6430 | 1954 | 2033 |
| 1 | ON | 2743 | 154.632796 | 17.7388 | —（light） | 2834 |
| 1 | OFF | 1948 | 154.643823 | 12.5967 | 1948 | 2028 |

逐 seed 相对增益：seed0 **+42.61%**、seed1 **+40.82%**，均 ≥25%。
OFF 的 15 次 byte-nochange（每个 seed，均在 W 内）**全部 effective_gradient=false**，
按共同定义（要求有效梯度）不计入；因此 OFF 共同计数与严格 byte credited 在 W 内同值
（1954/1948），不是“OFF 排除而 ON 计入”。**OFF 原严格 byte receipt（带 digest 的
`optimizer_step_verified`）全程为 2048/2043（review 复算）**；其中 credited
（changed=True 且完成）为 W 内 1954/1948，15 次 nochange 只验证未 credited。
共同完成全程 2033/2028 与 W 内 1954/1948 分列，差 79/80 为 W 外完成。
ON 的 24/23 次未计完成来自 `nonfinite_or_no_effective_gradient` skip；
没有把 light 的 2879/2834 次写成“严格 byte 验证”。

## 6. 质量：固定 40 / 末段 98 终点

身份：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；门：B4 全精度 JSON
（fixed40 0.446203/0.010494，末段98 1.358365/0.041235）。逐图 clamp[0,1]、
RGB 全元素 MSE→PSNR，再集合均值；SSIM 沿既有实现。40/98 均完整（无 missing）。

| seed | 集合 | ON | OFF | ON−OFF | 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 15.619419 | 16.245966 | **−0.626547** | 0.446203 | **退化** |
| 0 | fixed40 SSIM | 0.525857 | 0.563871 | **−0.038014** | 0.010494 | **退化** |
| 0 | 末段98 PSNR | 15.740472 | 15.891261 | −0.150789 | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.519399 | 0.537960 | −0.018561 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 15.980447 | 16.427115 | **−0.446668** | 0.446203 | **退化** |
| 1 | fixed40 SSIM | 0.538054 | 0.565490 | **−0.027436** | 0.010494 | **退化** |
| 1 | 末段98 PSNR | 15.951628 | 15.825338 | +0.126290 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.527556 | 0.536523 | −0.008967 | 0.041235 | 门内 |

- 无指标超正门：**不能登记质量收益**。
- fixed40 两个 seed 的 PSNR/SSIM 均超负门：**不能登记工程提速成立**；速度读数本身
  成立，但与质量退化分开记录。
- seed1 fixed40 PSNR 仅超负门 0.000465 dB，仍按全精度判退化，不四舍五入改判。
- 末段 98 是固定 train 参考集，不是泛化集；其中包含未准入帧。尾 43 未作为主判据。
- **评测帧的运行内角色（事件级 join，不按布尔字段命名推断）**：
  - fixed40 ∩ `accept_train` = **0**（四臂一致）；fixed40 ∩ `accept_test` = **25/40**。
  - 末段 98 ∩ `accept_train` = **3/98**；98 ∩ `accept_test` = 0。3/98 是 §12.7 设计内的
    固定 train 参考集参与，不是泛化泄漏。
  - `run_accepted` 仅表示该帧在本次运行中被准入（train 或 test），**不含 train/test 区分**；
    不能把 25/40 写成“训练暴露”，也不能据此把 fixed40 绝对读数说成偏高。
  - 训练/评测时间流重叠不等于身份泄漏；未按接纳结果重选 40/98。

## 7. 每帧更新、源覆盖、点数、显存、3000 日程

| 指标 | seed0 ON | seed0 OFF | seed1 ON | seed1 OFF |
|---|---:|---:|---:|---:|
| 接纳 train（含 0 更新分母） | 82 | 82 | 82 | 82 |
| W 内接纳 | 79 | 79 | 79 | 79 |
| 每帧更新均值 | 35.110 | 24.793 | 34.561 | 24.732 |
| 中位 / 最小 / 最大 | 32 / 9 / 129 | 21 / 5 / 110 | 32 / 11 / 127 | 20.5 / 5 / 111 |
| 0 更新帧 | 0 | 0 | 0 | 0 |
| 源进度覆盖 | 0.704–138.831 s | 同 | 同 | 同 |
| 终点点数（checkpoint） | 314,739 | 146,643 | 292,181 | 145,375 |
| 观测点数峰值 | 314,739 | 163,505 | 292,181 | 163,279 |
| 峰值显存 MiB | 2581 | 2373 | 2577 | 2303 |
| 进程峰值 MiB | 1746 | 1532 | 1734 | 1462 |
| 终点 iteration | 2904 | 2048 | 2858 | 2044 |

ON 点数约为 OFF 终点的 2.15×/2.01×；没有 OOM。四臂终点 iteration 均 < 3000，
因此**本轮没有跨过 3000 的 opacity reset / size prune 日程**；不能把 3000 后行为
外推。每帧更新含 0 更新的分母已保留；源覆盖四臂一致（82 个接纳、同一身份范围）。
表中 ON 更新数按 light 完成口径，OFF 按原 strict byte 口径；两者都满足第 5 节的
共同完成定义（有限 loss/有效梯度/真实调用/GPU 完成/唯一 token）。

## 8. R4 完整性、cloud 账与失败账

- `flow_integrity`：四臂均 `errors=0`、`conservation_residual=0`；`status=partial`
  与 B6 相同，来自未插桩的上游 source publication 等 unknown（各 11207 项），
  不是本轮新增错误。按审查限定：这只是自洽性检查，**不作为行为正确性的证明**。
- `cloud_outcome`：四臂 `duplicate_occurrences=0`；每 occurrence 至多一条。
  ON：`extended` 1986/1992、`pending_aggregate` 1077/1078、`dedup_no_novel` 14/28、
  `bootstrap` 1、tiny/stop_gate 若干；OFF 保持原 `pending_aggregate`/`bootstrap`/
  `loss_gate`/tiny/stop_gate 语义。训练日志 `[EXTEND]` 行数（ON 1986/1992）与
  `extended` outcome 完全一致，未发现漏报。
- 终止：ON/OFF 的 `stop_gate_draining`/`stop_gate_pre_bound` occurrence 均未被写成
  `extended`；deadline 前未准入的 cloud 不会在终止后伪报成功。
- 失败账：优化步前失败 **0**；已优化失败臂 **0**；无重跑、无临时重冻源码、无越权。
- 只清理本轮自启的 ROS/训练进程；未终止无关进程。

## 9. 冻结、argv、模型路由与复算

- 冻结副本：`output/s6/gs_host_b8/source/repo`，四臂均从该副本启动；
  `source/SHA256SUMS.txt` **5892 项**，aggregate
  `796ae0d8b44d27e53c8cd581e06ee9e90621eaabb67a1377675e49e70c1e187e`。
- 包信息：`source/SOURCE_PACKAGE.json`；冻结/argv/扩展/命令 hash：
  `analysis/freeze.json`。四臂 `commands.json` 的 sha256 已登记在 freeze.json。
- 实际加载扩展（未重建）：`diff_surfel_rasterization` `.so` `8362436a…`、
  `__init__.py` `046c1c81…`、`simple_knn/_C…so` `902e2af6…`。
- 训练解释器/ROS/publisher/bag：见 §2；命令行由 B6 OFF 结构化 argv 派生，未手抄展示串。
- 复算：`output/s6/gs_host_b8/commands/reproduce.sh`（prepare/run/eval/analyze/测试）；
  分析脚本位于 worktree，训练不导入。四跑后仅在 worktree 修正了离线分析脚本的
  字段/schema 错误；训练代码仍与冻结副本逐 hash 一致（`analysis/freeze.json`），
  冻结副本的训练文件未重写。运行期生成的 `__pycache__/*.pyc` 不计入冻结 hash。
- 路由：免费路由 429 未执行工具/实验；实际为 `opencode-go/deepseek-v4.1-flash`。

## 10. 审查结论、限制与未完成

- **独立审查已完成**：`docs/stage6/gs_host_b8_review.md`（Sonnet 5.5，四项）：
  1. 数值复算通过（速度分子/分母/W 秒数、40/98 集合均值与四条 Δ 全精度一致）；
  2. OFF 等价通过（两处口径收窄：在线精确复核未被触发、basis 截断仅对 exact/loop）；
  3. 数据泄漏通过（fixed40∩accept_train=0，25/40 仅 accept_test；98∩train=3/98 为设计内）；
  4. 分母检查通过（82 帧分母含 0 更新、本轮 0 更新帧=0；W 与全程分列；OFF nochange 15 次无有效梯度）。
  主读数复核一致：W 内 2790/1954 与 2743/1948，iter/s 18.030425/12.6429996 与
  17.738798/12.596688；四条 Δ 与报告逐值一致；`step_token` 四臂重复均为 0。
  审查结论与 §1 一致：速度读数成立但不登记工程提速，质量退化阻断；未改 B1/门。
  审查会话因 CLI 工具轮数上限中断一次，按用户放宽指示续审完成；未重开审查、未重跑实验。
- **未完成/未证**：fixed40 退化原因未定位；两开关同开无法分解锁等待与摘要移除的贡献；
  “更多步→更多点→fixed40 退化”只是自洽链条，**未做受控实验，不能写成已证因果**。
  锁内精确复核在线未被证据触及；未来需在线证明时只在持锁处加只读观测字段，不加行为。
- **限制**：W 在 stop margin 结束（实际约 154.55–154.74 s），不是 155 s 外推；
  `status=partial` 的上游 unknown 与 B6 同源；light 不证明逐步参数变化，不能与 OFF
  严格 byte 计数混算；`_dedup_basis_keys` 截断不等价于旧 vectorized floor 分支（本轮关闭）。
- **理论数字**：25.43 ms 节省 / +50% 吞吐只是计划估计，**本轮未证实**；实测是
  seed0 +42.61%、seed1 +40.82% 的共同口径联合速度，且被 fixed40 质量退化阻断登记。
- **本轮不新增恢复性实验**：未重跑、未加 profile/probe、未改损失/准入/门/B1 默认。
  若未来经用户批准，只可能在新的有界任务中处理质量退化；质量修复后必须两 seed
  ON/OFF 与同一冻结门重判，不能沿用本轮读数。下一轮等待用户批准。

## 11. 证据路径

- 分析汇总：`output/s6/gs_host_b8/analysis/b8_analysis.json`；
  速览派生表：`output/s6/gs_host_b8/analysis/b8_speed_quality.csv`
- 独立审查：`docs/stage6/gs_host_b8_review.md`；
  审查复算：`output/s6/gs_host_b8/review/b8_recompute.json`
- 本轮代码 diff（相对 B7 as-run 副本，B8 增量 21 个 hunk）：
  `output/s6/gs_host_b8/analysis/b8_code_diff.patch`
- 冻结/argv/扩展：`output/s6/gs_host_b8/analysis/freeze.json`；
  `output/s6/gs_host_b8/source/{SOURCE_PACKAGE.json,SHA256SUMS.txt}`
- 单测日志：`output/s6/gs_host_b8/analysis/test_*.log`
- 四臂 attempt：`output/s6/gs_host_b8/runs/<pair>/attempts/attempt_20261103T130143Z_*/`
  （`commands.json`、`actual_commands.txt`、`prepare.json`、`runtime_source_sha.json`、
  `environment.json`、`run_result.json`、`train.log`、`publisher.log`、`resources.csv`、
  `<run_id>/r4/{events.jsonl,integrity_service.json}`）
- 可恢复终点 checkpoint（均保留）：
  - seed0 ON：`terminal_002904.pth`，n=314,739，sha `b35015899374292d…`
  - seed0 OFF：`terminal_002048.pth`，n=146,643，sha `412b6fa256741c26…`
  - seed1 OFF：`terminal_002044.pth`，n=145,375，sha `fb12b0093c81f095…`
  - seed1 ON：`terminal_002858.pth`，n=292,181，sha `dd1705285773605a…`
- 端点评测：`output/s6/gs_host_b8/runs/<pair>/endpoint_eval/{per_image.csv,summary.json}`
- 复算脚本：`output/s6/gs_host_b8/commands/reproduce.sh`
- 进度：`output/s6/gs_host_b8/progress.md`
