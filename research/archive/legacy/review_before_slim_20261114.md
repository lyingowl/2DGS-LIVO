# Review.md — 当前有效审查结论

## GS-B8 独立审查：Arm D 解锁 + 轻量 R4，两 seed 四跑（2026-11-03，只读 CPU，四项，无算法阻断）

完整裁定见 [GS-B8 审查](../../../docs/stage6/gs_host_b8_review.md)，复算证据见 `output/s6/gs_host_b8/review/b8_recompute.json`。审查模型 `claude-sonnet-5-5`（Claude Code safe mode）；会话因 CLI 工具轮数上限中断一次后续审，未重开审查、未重跑实验。仅审四项；未查 CUDA、未训练/渲染/ROS/bag、未读 checkpoint、未改报告/plan/代码/原始数据/`paper_evidence`、未联网、无 Git 操作。

**裁定：①数值复算通过；②OFF 等价通过（两处口径收窄）；③数据泄漏通过（fixed40∩accept_train=0）；④分母通过。速度 +42.61%/+40.82% 复算成立，但 fixed40 PSNR/SSIM 两 seed 全超负门，按预注册规则不登记“工程提速成立”，亦无任何质量收益；B1 不改、不启下一轮。** 复算一致：W 秒 154.738448/154.551930/154.632796/154.643823，W 内唯一完成 2790/1954/2743/1948，iter/s 18.030425/12.643000/17.738798/12.596688；fixed40 ΔPSNR/ΔSSIM −0.626547/−0.038014 与 −0.446668/−0.027436（门 0.446203/0.010494），末段 98 −0.150789/−0.018561 与 +0.126290/−0.008967（门 1.358365/0.041235，均门内）。四臂 step_token 重复 0；40/98 身份与 B6 manifest 逐项相等、互不相交；四臂 11 文件源哈希两两相同。

**两处收窄（不阻断，但不得写成已验证）。** ①ON 四跑 `extended` 的 `recheck_n` 全为 0（1986/1992），而 1969 个窗口内确有完整训练步；差异来自 `cloud_outcome` 在锁退出后发射、窗口被高估，因此**无法判别“无并发”与“复核被跳过”**，锁内 epoch/basis 复核只有 CPU 单测覆盖，在线未被证据触及；最小修法是持锁处只读输出 `recheck_reason`/`epoch0`/`epoch_now`，零行为影响。②`_dedup_basis_keys` 用 `astype(np.int32)` 截断，而 `use_vectorized_dedup` 分支用 `np.floor`（`scene/__init__.py:2019`）；B1 走 exact 截断路径故本轮结论成立，但 `scene/__init__.py:1835` 注释“two dedup paths 同为截断”对 floor 路径不成立，应改注释或按路径取量化。

**OFF 等价细节。** OFF 无任何新云理由，2048/2043 严格 digest receipt 保留，15 次 `no_parameter_change` skip 全部 `effective_gradient=false` 且均在 W 内，故共同计数与旧 byte 计数同值对称；light 的 2903/2857 receipt 全为 `audit_mode=light`、`parameter_change_verified=false`、`changed=None`、无 digest，未伪造。云账每 occurrence 至多一条（重复 0），未出 outcome 的 2162/3120 中 2099/2751 是既有 `drop_full`，非本轮漏账。`status=partial` 与 B6 同源，只作自洽性检查。

**泄漏。** 事件级 join 判定：fixed40 ∩ `accept_train` = **0**（四臂一致），B6 合同保持；`per_image.csv` 的 28 条 `run_accepted=True` 是 fixed40 的 25 条 **accept_test** + 98 的 3 条 accept_train，而 `run_accepted` 只表示 `decision=='accepted'`、**不含 train/test 区分**（`scripts/gs_b1_eval_render.py:164`）。末段 98 的 3/98 训练参与是 §12.7 “train 参考集”定义的既有设计，四臂身份相同。上一版审查把布尔字段当训练参与，25/40 属误读，已撤回并更正。**归因。** 摘要节流与锁等待在本设计不可分离，锁等待是否下降未知；点数 2.15×/2.01× 与 fixed40 退化的因果未证，只能记猜想。

## GS-B6 独立审查：两 seed、两对四跑（2026-11-03，只读 CPU，四项限缩，无算法阻断）

完整裁定见 [GS-B6 审查](../../../docs/stage6/gs_budget_b6_review.md)，复算证据见 `docs/stage6/gs_budget_b6_review_evidence/haiku_review_evidence.json`。审查模型 `claude-haiku-5-5`，会话 `af9c8f43-ed69-45c8-ab39-358c95757834`；起 2026-11-03T02:01:33Z，止 02:16Z。仅审四项；未查 CUDA、未训练/渲染/ROS/bag、未读 checkpoint、未改报告/plan/代码/原数据。

**裁定：四项 ①数值复算通过、②OFF 等价通过（限缩于 seed 差分/入口快照/argv）、③未发现泄漏、④分母通过但报告需改；两对 fixed40 PSNR 均未过 +0.446203 正门 → “重复支持不足”，不设工作基线，不解锁 H6/阶段 7/8。** 复算一致：pair0 fixed40 +0.368811/+0.017056、末段98 −0.308832/−0.006476、尾43 −0.096251/−0.002557；pair1 +0.207385/−0.003741、−0.436660/−0.017977、−0.262209/−0.019320。门取 B4 原件未重定。fixed40 ∩ accepted train=0（四臂），四臂 accepted train 两两 82/82；pair0 缺 uid275 属固定 40，剔除后 +0.393686 仍不过门，不构成泄漏。W 内有效完成 1,951/2,002/1,975/2,009（全程 2,032/2,081/2,057/2,090），iter/s 用前者，报告表混列不可直接相除；回放占比以 320/2,047、359/2,106 为准。

**最小集中修正（不新增实验/不重封包）：** ①§3 表拆分全程与 W 内计数并补 window_complete；②回放占比统一日志口径；③“非劣”改“未检出超门下降”（单次重复 2s 不证明非劣）。启动计数按既有记录引用（4 次零步失败含入口守卫，超容许 3 次），由 Planner 裁定，不作第五项审计。

## GS-B5 独立审查：在线 32 代表视角回放与 B1 重复对照（2026-11-02，只读 CPU，无算法阻断；四项文档返修已定点关闭）

完整裁定见 [GS-B5 审查](../../../docs/stage6/gs_budget_b5_review.md)（含 §8 定点关闭），复算证据见 `output/s6/gs_budget_b5/analysis/haiku_review_evidence.json`。审查模型 `claude-haiku-5-5`，会话 `3ac1353a-6fe7-407e-ba6d-daf81c503fbb`。仅审 §12.8.54 本轮差分；未查询/初始化 CUDA、未训练/渲染/ROS/bag、未读 checkpoint 张量、未改生产代码/报告/plan/原始数据、未 commit。

**裁定：实现与读数可信；无算法阻断；质量结论按预注册限缩为“本轮主比较支持，跨重复稳健性未定”；四项文档返修已全部定点关闭，无残余返修项，不要求新 GPU 或源码重构。** 主比较 ON−本轮 OFF 独立复算一致：fixed40 +1.043891 dB / +0.031606（29/11、36/4）、末段 98 +0.166645 / +0.010231（54/44、71/27）、尾 43 +0.102565 / +0.011722（24/19、33/10）。尾 43 只能从 98 集合内部按 `[125,140)` 派生（得 43）；对 fixed40+98 并集筛选会错得 47，报告口径正确。门取自 B4 原件（与 `output/s6/gs_budget_b4/noise/b4_noise_gate.json` 字节相同）未重定。OFF−旧 B1 的 fixed40 SSIM −0.012966 超 0.010494 负门，是“跨重复稳健性未定”的唯一来源。

**实现核对。** 池模块只做 offer/sample 与 CPU 位姿距离；`offer` 仅在 train 分支真实淘汰后调用，位于原 append 提交之后；选择链移入 `_choose_viewpoint_camera` 后除 3 行回放分支外逐句与 baseline 相同，7 个既有选择/记账方法实现未变；OFF 日志 0 条 `[B5]`、无池/日志/summary，CPU 41/41 覆盖池规则、独立随机流与 OFF 选择链可执行等价；ON 日志 2,067 行 p/u 逐位等于 `Random(0)`/`Random(1)`，`floor(u·size)` 与窗口/未来/容量违规均为 0；18 次满池事件独立重算受害者 0 不符，11 次删新、7 次按 `(source_time,uid)` 删旧；`slam_cfg` 两臂 257 键仅 run id/输出路径/候选开关 15 处不同；baseline + `revision1.patch` 重建与候选哈希完全一致，`task.diff=task.patch`、SHA 716/716。

**命中率口径更正。** 报告“非空池命中比例 330/330 = 1.0”实为非空命中后的采样成功率（`sample_calls=330`、`sample_empty=0`），不是 `P(hit|池非空)`；正确口径为 `P(hit|池非空)=330/1175=0.2809`、全程 `P(hit)=596/2067=0.2883`、空池命中 266/892，实际回放 330/2,067=15.97%，池首次非空在 iter 893。

**启动偏离。** 训练前失败 2 次（135802Z 未 source ROS；135859Z_retry1 为 Coder runner env 缺陷），另有 ON 135806Z 仅 prepare、不计启动；有效 OFF/ON 各 1 次，结果产生后无重跑。按“最多一次训练前故障重试”多出 1 次，且第 2 次属 Coder 代码缺陷、不能借用基础设施额度，不因 0 优化步豁免；读数可信性与流程合规分开登记，不因此否决质量读数。

**未决（不写通过）。** runner `scripts/gs_b5_runner.py` 无逐臂哈希，mtime 处于两臂之间且无逐臂快照，故无法证明两臂 runner 字节一致（argv 与 `slam_cfg` 已核对，训练语义在归档候选中，主读数不受影响）；OFF 导入解析为事后重跑，只能限缩为“执行脚本为 candidate 副本且 OFF 路径未执行回放代码”，不能回溯历史导入闭包；未测 ATE/前端 p95/覆盖，K=32 不证明总内存有界，单次重复 2s 不是显著性检验。

**可接受窄结论。** 前 140 s、单 seed、单次重复、固定预算下，候选在 fixed40 超正门且末段未检出超门下降；因 OFF 自身漂移超门，只能记“本轮主比较支持，跨重复稳健性未定”，不得推广为通过、在线方法有效或解冻 H6/阶段 7/8。

**集中最小文档返修（不新增 GPU、不涉算法）。** ① 澄清 330/330 为采样成功率并补 `P(hit|池非空)`；② “主比较四项均在门内”需写明 fixed40 PSNR 是超正门；③ “其余旧参照均在门内”需剔除 ON−B1 fixed40 PSNR 超正门；④ 补记 runner 无逐臂哈希、OFF 导入探针限缩、第 2 次失败非基础设施且多 1 次启动。由 Coder 一次完成。

**返修关闭（§8，2026-11-02）。** 四项均已关闭：报告 `e9a23b60…7b80fb7` 已把 330/330 标为采样成功率并补全程 `P(hit|池非空)=330/1175=0.280851`、`P(hit)=596/2067=0.288341`、`P(hit|池空)=266/892=0.298206`（W 为 330/1175、580/1986、250/811）；`b5_analysis.json` `c87f1d8e…2e6acd` 的 `nonempty_hit_ratio` 由 1.0 改为 0.280851 并新增两个区分字段；fixed40 已写“PSNR 与 SSIM 均超正向门”；旧参照已完整分类（ON−B1、ON−R1 的 fixed40 双指标超正门，OFF−B1 fixed40 SSIM 超负门，余项门内）；runner 无逐臂 hash/mtime 仅作线索、`runner_postrun` 为 postrun 快照、OFF 事后探针不反推历史闭包、4 次启动多 1 次且第 2 次为 Coder 代码缺陷，均已入报告/`paper_evidence` §19/`RECOVERY`/`script_versions.json`。`original_data_integrity.json`：674/674 无改动、无缺失，4 个 service/cpu/integrity JSON 不变；`task.diff=task.patch` `296ef046…0bb05b`，manifest `54f88a16…2055f94`。原数值、算法、门、追溯限缩与窄结论不变；报告/paper 中“待定点关闭”字样由 Coder 按本裁定机械同步，无需再开审查。

---

本文件只保留当前有效裁定。完整逐轮记录见 [research/archive/legacy/review_history.md](review_history.md)，最新审查见 [GS-B5（在线 32 代表视角回放）独立审查](../../../docs/stage6/gs_budget_b5_review.md)；此前 GS-B3 见 [该节](../../../docs/stage6/gs_budget_b3_review.md)，GS-B2 + D2-A′ 见 [该节](../../../docs/stage6/gs_budget_b2_review.md)，GS-B1 见 [该节](../../../docs/stage6/gs_budget_b1_review.md)，GS-Q6-D 见 [该节](../../../docs/stage6/gs_quality_speed_d_review.md)。此前证据按各节日期追溯，已被后续修复覆盖的历史意见不再作为现行阻塞。

## GS-B4 独立审查：噪声修正 + 全历史/代表池离线回放（2026-11-02，只读 CPU，条件通过 → 同会话返修关闭）

完整裁定见 [GS-B4 审查](../../../docs/stage6/gs_budget_b4_review.md)（含 §8 同会话定点关闭），复算证据见 [haiku_review_evidence.json](../../../output/s6/gs_budget_b4/analysis/haiku_review_evidence.json)。**裁定：实现与读数可信、噪声修正条件通过、回放方向在离线协议下成立；3 项文档级返修已于同会话定点关闭，无阻断残余、不要求新 GPU。** 仅审 §12.8.53；未查询/初始化 CUDA、未训练/渲染/ROS/bag、未读 checkpoint 张量、未改生产代码/报告/plan/原始数据、未 commit。审查模型 `claude-haiku-5-5`，会话 `795e5889-e293-4671-99da-5c753722f969`。

**返修关闭（§8）。** 报告 §3.3 标题已改为"比较名中前项−后项"，与 `H−R2`/`K−R2`/`H−K` 行名一致；与归档旧版比对 **73 行表格逐字不变**，数值/符号未动，正文非表格改动仅 §3.3 标题与 §5 勘误 2 行。`shared_streams` 旧交错文案已在报告 §5 与 `b4_frozen_config_text_note.md` 写成伴随勘误（p seed0 / u seed1，指回 `p_ref_exact`/`u_ref_exact` 与执行源 `3167ee6b…dd51`），不重 freeze、冻结输入与执行源未改。`aborted_interleaved_audit/NOTE.md` 已改述 #2 Planner 调度交错（H 3000、K 1500），`run/` 产物未动。最终哈希：报告 `43c5fd16…d17a3a`、`task.diff`=`task.patch` `a9c52b9e…49e9`、`SHA256SUMS.txt` `0626ba25…5812`、**171/171 OK**、0 失败。原 164 条扩为 171 条系新增归档目录与勘误说明文件；原始 run/inputs/noise/invalid 未改由清单通过支持，本次未逐文件做旧↔新反查。初轮字节与 #1 执行源的既有限定保持不变。Reviewer 新增审查文件未纳入 Coder manifest/diff，不要求重新打包。

- **证据链**：`task.diff`=`task.patch` `614b9c9e…f90175d`（21 文件，无生产源码）；`SHA256SUMS.txt` **164/164 OK**、0 缺失；执行源 `3167ee6b…dd51` 三处一致且清单写于作业启动前 0.88 s；R2 冻结时钟哈希相符；B1/R1/S4/B2/R3 旧原始表未改。
- **执行记录**：#1 `p_draw==u_draw` 全 3000 行作废（`invalid_correlated_rng/`，`archive/attempt1_invalid_rng/` 同字节）；#2 因 Planner 在 Coder 运行中追加调用造成**调度交错**而中止（H 3000、K 1500，`aborted_interleaved_audit/`），属 Planner 错误、未伪称基础设施故障；#3 `run_corrected/`+`inputs_corrected/` 为唯一有效轮。三次均如实登记，无混用；有效轮后无新 GPU。
- **噪声修正**：按 `d=R1−B1`、`D=|mean d|`、`SE=SD(ddof=1)/√n`、`s=max(D,SE)`、门 `2s` 独立复算，24 个门行与 JSON 逐项一致。fixed-40 `2s=0.446203 dB / 0.010494`、last-98 `1.358365 / 0.041235`、tail-43 `0.698864 / 0.033281`；72 条比较行**全部沿用 R1−B1 自身门**，0 条用候选差重定；24 条 `n<2` 记不可检验且未填零。B1−S4 fixed-40 超门改善、last-98 无结论、tail-43 超门下降；B2 三集合仍不保留；R3 fixed-40 对 B1 PSNR 无结论/SSIM 改善、对 R1 两指标改善；P1 未写成整体无收益。
- **有效轮实现**：p/u 分别逐值等于 seed0/seed1 参考、0 步相同；`sample_time`/`window_size`/`n_arrived` 对 R2 全 0 差异，未替换步 0 例外；命中 903、池空 74、实际回放 829=27.63%；H 无当前窗/未来回放，K 回放全在当步池快照内、上限 32、无重复；330 次 33 候选淘汰按 33 候选最近邻距离复算（最大差 5.6e-13）0 违背，平局删新帧 237/按源序 93；几何 30°≈1 m、180°→6 m、3-4-5→5 m 通过。两臂初始张量/Adam 相同且等于 checkpoint；step0 对 R2 434 行 |Δ|=0；各 3000/3000 更新、0 skip、68,476 点、λ_depth 640/2360 完整日程。
- **读数**：H eval 17.6876 / K 17.7373，对 R2 恢复 +1.0514/+1.1011 dB = **0.5257/0.5506**（半门 0.99992 dB，两臂过线）；首段回退 H −1.013/K −1.315（R2 −2.506）、中段 −1.025/−0.861（R2 −2.339）。**下限如实保留**：last-98 H −0.3229/K −0.2975、tail-43 −0.0895/−0.0176 dB，末段 105–140 配对约 −0.3 dB，K 的 train 恢复比例 0.4282 未过半（H 0.5631）。未以峰值替代终点。
- **返修（已关闭）**：① 报告 §3.3 标题已改为"比较名前项−后项"，数值与符号不变；② `frozen_config.json` 的 `shared_streams` 旧交错文字已在报告 §5 与文本说明中补伴随勘误，未重 freeze、未改原始输入；③ `aborted_interleaved_audit/NOTE.md` 已改述 #2 交错中止，`run/` 产物未动。三项均于同会话定点关闭，无阻断残余。
- **限定与分支**：单次重复 SE 只作经验参照，非 σ/CI/显著性；离线 ≠ 在线，K=32 仅候选池上限、不证明显存有界。两臂均达用户 eval 支持条件 → 允许 Planner 制定 §12.8.54 在线 K=32、p=0.3 + B1 重复对照计划并**等待用户反馈**，本轮不执行在线、不扫 p/K、不追加实验，**不启动 B5**。

## GS-B3 R1/R2/R3 独立审查（2026-11-02，只读 CPU）

完整裁定见 [GS-B3 审查](../../../docs/stage6/gs_budget_b3_review.md)，复算与核对证据见 [haiku_review_evidence.json](../../../output/s6/gs_budget_b3/analysis/haiku_review_evidence.json)。**裁定：实现与关键读数可接受；R1 同口径、R2 采样合法性与遗忘方向、R3 池/身份/抽签三项判断成立；完成 3 项文档修正后关闭（条件通过）。** 仅审 §12.8.52；未查询/初始化 CUDA、未用 GPU、未训练/渲染/ROS/bag、未读 checkpoint 张量、未重跑原测试、未新增实验、未改 plan/报告/paper_evidence/代码、未 commit。审查模型 `claude-haiku-5-5`，会话 `c53a410a-06ad-4cc3-9f48-f76da1fe3d34`。（同会话返修已关闭，见本节末条。）

- **证据链**：`task.diff`=`task.patch` `f5363f81…`（15 文件，含 runtime fork，不含生产工作树改动）；包级 `SHA256SUMS.txt` **681/681 OK**。R1 三项依赖哈希**逐字等于** B1 自身 `runtime_source_sha.json` 与 B1 归档执行副本（`5b0c7e7c…`/`bb3bb8b7…`/`ef389e4f…`）；train argv 除输出路径/run-id 外无差异；`slam_cfg` 13 个差异键全为路径。R4 `accept_train`/`accept_test` uid 集合 B1==R1==R3（82/236），无 test 进训练池。R1/R3 各 1 次在线 + 1 次终点评测；R2 一次 3000/3000、7 次 434 行评测，summary 仅由既有 CSV 重建、未重复前向。
- **R1 噪声 N**：逐图绝对差均值，独立复算与报告逐位一致——fixed-40 `N_PSNR 1.06212536`/`N_SSIM 0.02485804`；last-98 `0.94485494`/`0.02323231`；首段 (10 张) `0.98868592`。全局均值差 R1 16.3785/15.5201 对 B1 16.5057/16.1993 为 −0.127/−0.679，均落 2N 内。身份 `image_md5+source_time` 0 缺失/0 重复、两集合键交集 0、分段真实分母 10/10/9/11。单次重复不宣称 σ/CI；`2N ≈ 2.26σ` 仅作量级参照。
- **R2**：3000/3000；未来帧违规 0、窗外选中 0、`window != min(32,n_arrived)` 0、采样时刻单调、首末恰为 394 帧 min/max；每帧尝试 min 0/p10 4/median 7/mean 7.614/max 21，4 帧 0 尝试（uid 393/467/469/470，源进度 118.91–139.92 s），末尾不补步。第 0 步对 A′/Q4 434 行 max|Δ|=0；终点 eval 16.636 / train 16.530 对 A′ 18.636 / 18.056（−2.000/−1.525 dB）。**遗忘以固定里程碑为主证据**：首段 1000→3000 `17.914→15.408`、中段 1500→3000 `18.649→16.310`，末段同期仍升（14.793→17.567）；尾段每帧 6.18 次 vs 首段 8.55 次，故只支持"重访/遗忘是重要方向"，不称唯一主因、不换算在线收益。
- **R3**：抽签 1,983 / 命中 575 / 池空 250 / 实际 history 325（16.39%）；窗外实际 351/1,983（17.70%），非 history 路径另 26/1,658（1.57%）选中刚离窗帧，报告未伪称严格 70%。history uid 去重 44 全属本轮 `accept_train`、0 属 test、0 落窗内；`history_draws` 每行恰 +1；250 次池空**全部**在 `pool_size == window_size` 时发生。代码侧独立 `Random(0)` 先于 provider 优先返回，三运行 `provider_priority` 均为 82，**无 phantom**。按 2N 门：对 B1 fixed-40 +0.387/last-98 −0.368、对 R1 +0.515/+0.311 **全部无结论**；首段对 B1 +2.065 超 1.977、对 R1 +1.770 未超——**同一正向差，是否超 2N 取决于基线**，只登记不推广。B2 重分类：PSNR 三集合落 2N 内（不再称"PSNR 已证明下降"），SSIM 三集合仍超噪声下降；历史"不保留 B2"裁定保留。
- **速度/点数（只用 R4 有效完成）**：R1 2,003/159.658 s = **12.546**，R3 1,969/159.653 s = **12.333**（B1 历史 12.911 的窗口长度不同，跨运行只作描述）；每帧统计分母为有效完成而非 `selected`。终点点数 R1 147,008、R3 159,145。不把 PSNR 噪声跨单位套用，不凭小速度差称显著。
- **需 Coder 一次性文档修正（不重跑、不改结论）**：① 报告 §3 把首段"方向不一致"改为"同一正向差、是否超 2N 取决于基线"；② §4 以固定里程碑为主证据，"峰后回落 >0.5 dB"计数降为描述列、不得作验收阈值；③ `r1_runtime/README.md` 改写为"仅归档被哈希的两份 `scene/` 文件，其余兄弟模块由工作树提供"——该目录实有 2 个文件，与 README"两个字节副本已归档"及 `__init__.py` 的兄弟导入不符，属打包/说明问题，已记录哈希与读数不受影响。
- **需 Coder CPU 一次性澄清（不阻断）**：① 三次运行只记录了 3 个文件的哈希，`gaussian_model.py`/`cameras.py`/`utils/*` 等**完整导入闭包三次均未记录**；请说明 R1 运行时 `import scene` 实际解析目录并可补记闭包哈希，**不得用现有哈希反推**——这是复现限制，不改读数、不要求重跑。② R1 `token_reuse_odom=1`（B1 为 0）：已核 2,704 条共同相机配对记录 odom payload 哈希差异 0、未观察到训练输入/GT 配对改变，请用一句说明用途限定；不另立修复任务、不追加 run。
- **未确定**：单次重复只给经验 N，不是方差/CI；B1 的 `low_motion 1,611` 取自 B1 报告，本轮未回取 B1 原始日志复核（不影响结论）；R3 history 占比 16.4% 受早期池空影响，不等于 30%，不推广、不调参；1.2 帧/s 未执行，下一计划由 Planner 定。

- **同会话返修关闭（2026-11-02，定点核对，非新审查轮次）**：Coder 三项文档修正与 W 口径统一已核，**返修关闭，无阻断残余**。报告 `32102307…89b`；`task.diff`=`task.patch` `b43ec114…e1`；`SHA256SUMS.txt` **693/693 OK**；`provenance.json` 38 条；旧包归档 `archive/original_20261102_review1/`；核对的是写回前包状态，本关闭记录不属 Coder 包级产物、不要求重打。① 报告 §3 首段改为"两个基线方向均为正（B1 +2.065 / R1 +1.770），PSNR 是否超 2N 依赖基线"，准确；② §4 以固定里程碑（17.914→15.408、18.649→16.310，末段 14.793→17.567）为主证据，`>0.5 dB` 峰后计数降为描述列，准确；③ `module_resolution.json` 说明 R1 运行日 `r1_runtime/` 下无 `scene/` 包（副本运行后归档），`import scene` 落到 `ROOT/scene`，即首轮读数对应工作树 `bb3bb8b7…`，自洽。**W 口径首轮混分母已改正**：统一 `ready+5 s → min(deadline, run_end, measurement_stop)`——S4 2,270/154.626844=**14.6805**、B1 1,996/154.602685=**12.9105**、R1 1,923/154.658185=**12.4339**、R3 1,895/154.652721=**12.2533**，与 `w_service` 逐位一致；每帧更新仍全程分母 82，全程 iter/s 仅作描述。首轮 §2 的假设高斯 σ 换算已删除，用户选定的经验 N 不需要分布假设。**限制保留**：三次运行仍只记录 3 个文件哈希，兄弟模块完整闭包不能反推、不补；`token_reuse_odom=1` 是否进入具体训练步未逐事件闭合，但 2,704 条共同 pair 的 odom payload 变化为 0，"不并入 N"仅指不把未核实输入变化归咎噪声，N 仍用全部冻结逐图质量行、不删行。**新规则下的旧标签**：按当前 2N，旧 B1 相对 S4 的 fixed-40/last-98 PSNR **+1.913 / +0.977**（2N 2.124 / 1.890）亦落门内，属标签变更非新实验；Planner 已在 plan 记无结论，旧读数保留、不重审。P1 整体未证不推广；B4 仍在等待反馈、未执行；1.2 帧/s 未执行。审查模型 `claude-haiku-5-5`，会话 `c53a410a-06ad-4cc3-9f48-f76da1fe3d34`。

## GS-B2 + D2-A′ 独立审查（2026-11-02，只读 CPU）

完整裁定见 [GS-B2 + D2-A′ 审查](../../../docs/stage6/gs_budget_b2_review.md)，CPU 复算见 [recompute_b2.json](../../../docs/stage6/gs_budget_b2_review_evidence/recompute_b2.json)。**裁定：B2 不保留为候选（fixed-40 −1.3871 dB、last-98 −1.0109 dB vs B1，未达本轮“相对 B1 无明显退化”判据）；A′ 读数通过且无几何压制，但不独立证明唯一步数因果；实现无阻断缺陷；不新增 GPU/重跑，不执行下一分支。** 仅审 §12.8.51；未查询 CUDA 可用性、未做 GPU 初始化、未训练/渲染/ROS/bag、未加载 checkpoint 张量、未追加实验、未改 plan/报告/paper_evidence、未 commit。

- **证据链**：HEAD `ffda461d…`；`SHA256SUMS.txt` **1108/1108 OK**；`task.diff`=`task.patch` `610f40f9…`，只含 2 份生产源码 + 7 个本轮脚本 + 3 份文档。baseline `train_slam.py.before` 加生产 hunk（+93/−0）与 `scene/train_budget_priority.py`（+161/−0）复现 `68fccdb5…`/`8e83ff5f…`，与 `runtime_source_sha.json` 及工作树一致，patch 闭合。唯一在线 `attempt_20261102T053422Z`，rc 0/0、handshake 11,190/11,190；`startup_retry` 的首次启动在自检阶段中止且 publisher/train 未启动。
- **实现**：接点位置正确（provider 优先 → 补预算 → 原栈），`_take_stack_camera` 唯一移除路径，有效计数只读 R4 `optimizer_completed` 三项同时为真，`selected`/attempt 不入账，三开关默认关闭且 B1 行为不变；R4 on/lockfree off/exact on/interval `1.4285714286`/window 32/priority 1/原 loss 与拓扑日程未变；CPU 26 项与代码逐条对应。**真实缺陷**：`underbudget_candidate()` 每轮先于 provider 优先调用，provider 优先获胜的 82 轮各多记一次 attempt，同时给被选 uid 记一次 `_stalled`——模块 `selected=1652` 与 R4 `budget_tag=underbudget` 1570 之差**恰为 82**（= provider_priority 获胜数），3 次退出闸门被幽灵 attempt 喂数。`exit_events=0` 只说明本轮无帧被踢出，**不能**推出实现无缺陷；关键数值全部取自 R4 独立统计故不受影响。修法限于 CPU/调度接点（移到返回 None 之后或选中后记账），不补跑，运行版与修后版分开。
- **读数（独立复算一致）**：W 154.6448 s、W 内唯一有效 2,214、总 2,293、**14.3167 iter/s**；82 个 admitted train 每帧 min 22/p10 23/median 26/mean 27.96、**82/82 ≥20**，模块 attempt 中位 20；**首更 ≤1 s = 82/82**（min 0.041/p50 0.105/max 0.229 s）；真实准入年龄 min 20.908 s、median 92.188、`[0,10]` 层 **0 帧**；终点 2,312 iter、135,091 GS、ckpt `52844c81…`。质量按 `image_md5+source_time` 与 B1 自身 per_image.csv 配对（98/98）：fixed-40 **15.1186（vs B1 −1.3871，9/31）**、last-98 **15.1884（−1.0109，15/83）**、tail-43 **15.6623（−0.7321）**；fixed-40 与 Q4 md5 交集 0，无泄漏。A′ 同 ckpt `0bf04911…`/68,476 点/序列 `ace3324b…`，3000 步全为有效更新、skip 0；λ 0.1 走 640 步、0.05 走 2,360 步（全局 2360–5359 连续），normal 因 7000 起为 0、dist 0；第 0 步 434 行对 Q4/D2-A 逐图差 **0**；终点 eval **18.6361**/train 18.0555，对 A（18.5236/18.0931）**+0.1125/−0.0376**。
- **解释**：B2 机制生效（更新分布压到 22–57 全 ≥20，14.32 iter/s 回到 S4 附近、高于 B1 12.91），但未达保留判据，**不保留、不推广**。tail-43 降幅小于整体，支持“整体失败不能只归 tail”，但不构成豁免。冻结 98 中仅 3 帧准入 train（+4.37），93 帧未训练；B1/B2 unknown 重叠 88/98 而同批身份在 B1 为 +0.98 dB，故“未训练身份”高度相关但**因果未分离**，不得写成唯一原因。A′ 证明补几何项不压制拟合，支持预算/训练机会方向，但离线全 394 帧、无窗口淘汰/动态地图、深度为重建值，**不证明在线差距仅缺步数**，18.6 dB 不是正式通过线；按分支不自动派几何 loss 优化。
- **需同轮修正（集中一次，后续只核返修点/哈希；均不新增实验）**：① **§5.1 B1 分箱错数**——报告 +2.348/+1.682，B1 自身 CSV 与 B1 报告均为 **+3.912/+1.942**，按窗口/截尾/决定过滤等口径均无法复现 2.348/1.682，须以同 98 集合逐图配对改正（B2 侧 +1.872/+1.214 正确）。② **§3.2 `fps_log.points` 来源写错**——实际写入为 `train_slam.py:5903` 的 `int(gaussians.get_xyz.shape[0])`，是**高斯数**不是 provider 点计数；三运行末行 135,091/144,202/68,476 与终点 GS 一致；报告正文与 `analysis.json:fps_vs_points.points_note` 同改，不需为新混淆图重跑。③ **首更 ≤1 s 分子/分母缺项**——计划要求但报告未给，B2 为 82/82，B1 应同法重算并列。④ **`unknown` 语义**——rate_limit/low_motion 等已知拒绝应从 `unknown` 拆出或注明，勿与身份缺失混写。⑤ **A′ 汇总字段**——`total_wall_sec=98.54 s` 是 ckpt mtime 减 `started_unix` 的估计（尝试级起止跨度 **260.83 s**），`peak_gpu_bytes`/`eval_sec` 因收尾 bug 为 null，三处须标“估计/未持久化”。⑥ **A′ 运行版脚本字节未留存**——记录执行哈希 `18e92c5b…` 与当前/patch 的 `48fa4ad9…` 不同且无归档副本，“执行时训练路径逐字节相同”**本轮无法证明**；要求 Coder 补可核来源或声明不可得，**不得用现有 hash 反推伪造**；此为复现限制，不推翻读数、不要求重跑。⑦ phantom 82 已列于实现项。
- **深度与 D1**：深度按用户已批准“精确绑定重建”口径接受，不因未存原 tensor 补跑或否决；已核 394 帧全绑定、0 帧零有效、dt 最大 0.0302 ≤ 门 0.1、266/394 stamp 多候选（726 个文件）取先入队 canonical、可比 175 条有效像素 **175/175** 一致且 uid 无重复；这只证明有效像素支持与 cloud 身份一致，**不是**逐像素等价。D1 维持用户最新登记“同包存在质量回退（时间协议未完全对齐）”：14.5349 对 17.1405/17.2534 dB，原因沿更新次数与 loss 构成，不另立任务、不虚构误差上界。
- **收口与方向**：本轮审查关闭，未改动 Coder 报告/实现/原始产物，未写 plan/paper_evidence，未 commit（本次仅新增本审查、证据 JSON 与本节）。下一轮**不再沿同一 hard-20 配额加跑**——B2 已证明把每帧压到 ≥20 不能保住 B1 收益；B1 仍是已观察到的质量候选但带速度/尾段代价，不设生产默认。下一 GS-B3 仅由 Planner 提方案并等用户反馈，本轮不审、不执行、不新增要求。

- **同轮返修关闭（2026-11-02，定点核对，非新审查轮次）**：① B1 分箱已改为 +3.912/+1.942 并注明初版 +2.348/+1.682 有误；② `fps_log.points` 已改标为 `int(get_xyz.shape[0])` 高斯数，正文/`analysis.json` note/图轴三处一致，图仅从既有原始表重画；③ 首更补 §3.4，W 与全程分母分列且注明不可互比——**B2 W 79/79（全程 82/82）、B1 W 77/79（全程 80/82）**，与 `first_update_1s.json` 逐项吻合；④ 身份分类拆为 `train`/`test`/`not_admitted_known`(保留 rate_limit/low_motion)/`unknown`(仅 `identity_not_seen` 或时间不一致)，B2 last-98 = 3/93(43+50)/2；⑤ 因果措辞降为“与未准入身份**高度相关**”，并写明同批身份在 B1 为 +0.97 dB、地图/队列/稠密化差异未分离；⑥ A′ 时间三分为 **67.69 s 步耗时 / 98.54 s mtime 下界 / 260.83 s attempt 跨度（含重建）**，`eval_sec`、`peak_gpu_bytes` 明写未持久化，184.5/896.0 MB 注明为当前内存采样；⑦ A′ 执行版字节已由原会话 write（`msg_19ac2c89…`/`call_00_z3m3r…`）恢复，独立哈希 **`18e92c5b…1a94b`** 等于预运行 `runtime_source_sha.json`，**复现限制解除**，非由现文件反推；⑧ phantom 仅 CPU 修：`runtime/train_slam.running.py` `68fccdb5…` 与 helper `8e83ff5f…` 原样归档，`runtime/phantom_fix.diff` 与运行版全文只差 `and _provider_cam is None` 一处（含 3 行注释），`runtime/train_slam.cpu_fixed.py` `fadeb44c…`，`phantom_fix_check.json` **14/14**、`cpu_check_fix_round.json` **26/26**，**修后版未 GPU 实跑、未用于读数**。当前 `task.diff`=`task.patch` `482f6257…440d09b21`、报告 `0c2514e5…`、`SHA256SUMS` `49ce0e6c…1740f5ac`、`provenance` `f61b0992…cc5ef39b` 均已核对；初版归档于 `archive/original_20261102_review1/`，原始 R4/CSV/PNG map/checkpoint/深度/attempt 未改。残余仅 `executed.provenance` 中 “run started after the session ended” 一句按导出快照理解（同 session 后由 Go 续办），因 write tool call 与预运行 hash 已完全匹配，不构成证据缺口，不要求改包。**关闭：未发现新的实质错误，无需再返修。** 维持首轮结论——B2 不保留、A′ 读数可用且不下调几何 loss、D1 保持用户现行登记（14.5349 对 17.1405/17.2534，同包存在质量回退、时间协议未完全对齐）。下一 GS-B3 仅由 Planner 提方案并等用户反馈，未授权执行。审查会话 `3f8b66ca-2d65-4938-9c12-e232c9ecddc7`，CLI 记录模型 `claude-haiku-5-5`。

## GS-B1 独立审查（2026-11-02，只读 CPU）

完整裁定见 [GS-B1 审查](../../../docs/stage6/gs_budget_b1_review.md)，CPU 复算见 [recompute_b1.json](../../../docs/stage6/gs_budget_b1_review_evidence/recompute_b1.json)。**裁定：同轮返修关闭（2026-11-02，定点核对）；实现与关键读数通过（有限定）；质量方向有支持但本配置不宜直接推广；不新增实验/补跑。** 仅审 §12.8.50；未做 CUDA/GPU/训练/渲染/ROS/bag，未用 `torch.load`。

- **证据链**：HEAD `ffda461d…`，初版 `task.diff`=`task.patch` `37a77910…`、初版 `SHA256SUMS.txt` **361/361 OK**；baseline+生产 hunks 复现 `scene/__init__.py` `bb3bb8b7…`、`train_slam.py` `5b0c7e7c…`、`train_rate_limit.py` `ef389e4f…`，与运行副本一致。唯一在线 attempt `attempt_20261102T031158Z`，rc=0、handshake 11,190/11,190、无在线重试；cfg/argv 相对 S4 `ctl_s0` 的语义差异只有 `train_accept_min_interval_sec=1.4285714286`。返修后 patch/SHA 见末尾“返修关闭”。
- **实现**：门控在原 identity split、pose/outlier、low-motion 之后，仅 `not is_test_frame`；读 `header_ts`，不回退 host time；`_append_accepted_camera` 返回后才推进限频水位；test/原规则拒绝/无效时间不推进；身份键仍 `image_md5+source_time`。未发现实质实现缺陷。`invalid_last_accept` 分支正常不可达、初版报告未枚举（返修已加说明），属非阻断说明项。
- **读数**：accept_train **82**、accept_test **236**、rate_limit **811**（全 `too_soon`）、low_motion **1,611**；接纳间隔 min **1.428695 s**、0 违规；W **154.602685466 s**、W 内有效 **1,996**、**12.9105 iter/s**（S4 14.6805）、总有效 **2,073**、首更 **77/79**。每帧有效更新 median **23**/mean **25.28**/≥20 **53/82**；但 105–140 s 的 19 个接纳 train 仅 mean **10.58**、median 10、**0/19 ≥20**（其中 16 帧不在旧 98，旧 98 仅 3 帧 accepted train），总体均值不代表末段。
- **质量/身份**：fixed-40 **16.506 vs 14.592（+1.913，29/11）**；last-train **16.199 vs 15.222（+0.977，67/31）**；分段 **+3.912/+1.942/−1.219 dB**。fixed-40 40、last-train 98 均为冻结 Q4 身份，0 mismatch；fixed-40 **0 张 accepted train**，无 eval 图训练泄漏。test 236 全在冻结 test 域；相对 S4 丢失 14 个旧 test 身份、新增 173 个（170 个在 S4 为 low_motion），split 未改。test 236 vs 77 是 motion-anchor 中介/实际接纳集合变化，不是 bug。
- **机制/服务**：本轮是单接点配置对照（仅 interval），地图规模、test/low-motion 接纳、每帧更新是同一干预的中介，不是另改参数；不能把质量收益单独归因于每帧更新预算，也不能说没有单变量配置对照。服务只测 GS 有效吞吐；`236 vs 77` 是接纳集合、`144,202 vs 68,476` 是点数/规模，均不是 ATE、前端 p95 或实测地图覆盖；未测前端，不能写“前端服务下降”。
- **结论**：fixed-40 与 last-train 整体改善，125–140 s 尾部下降；点数增加、GS 吞吐 −12.1%、接纳集合变化。整体预算方向有支持，但本配置不宜直接推广；停止，不调低 rate。下一轮由 Planner 制定，本审查不加新实验。
- **同轮文档修正（已关闭，不重跑）**：① 配对差列注明是逐图 Δ 的同名统计量，不是左右分位数相减；② accepted 层写“accepted train（3/98，不含 test）”；③ §7/README/STATUS 把“覆盖/前端服务下降”改为 GS 吞吐下降、点数/规模增加、接纳集合变化，并声明未测 ATE/前端 p95/覆盖；④ 把“不能归因于单一限频参数/不是干净单一变量”改为“单接点配置的观测总效果+中介”；⑤ 补末段 19 帧 mean 10.58/0-19 ≥20 及尾段截断混杂，结论落成“整体预算方向有支持但本配置不宜直接推广，停止不调低 rate”；⑥ 明确失败评测已完成 40 张 fixed-40 前向、成功重跑 40+98=138，是入口 `uid` 修复/重复前向，不是在线重试，也不是整个 GPU 只跑一次；⑦ 补 test 域/14 丢失/173 新增/170 low_motion 证据。
- **返修关闭（2026-11-02，定点核对）**：七项与 §5 `invalid_last_accept` 说明已核；CPU-check helper/static 限定保留为 `analysis/cpu_check.json.limitations` 记录的无碍残余。当前 `task.diff`=`task.patch` `65aeac76…`、报告 `ad5886e0…1036dbc`、`SHA256SUMS` `cbbd532e…cde65`（**368/368 OK**）、`provenance` `a0bb59ca…08c49`；旧 354 个 raw 条目 0 changed/0 missing，生产源码/运行时/attempt/endpoint_eval 原始 CSV/PNG/checkpoint/log 未变；旧版归档 `legacy_v1_20261102/`。无阻断残余，收口；§7 “质量方向有支持/整体质量改善”未逐字写“预算方向”及报告 §7/STATUS “待独立审查”状态标签为无碍措辞残余，不追加往返。
- **收口**：未发现需重跑或修源码的实质缺陷；已核上述文字与相应哈希并关闭，不重复全套审查。旧正式质量 `quality_adopt=false`、阶段 6 关闭未通过、主因未定不变；未写 plan/paper_evidence。

## GS-Q6-D 独立审查（2026-11-02，只读 CPU）

完整裁定见 [GS-Q6-D 审查](../../../docs/stage6/gs_quality_speed_d_review.md)，CPU 复算证据见 [recompute_q6d.json](../../../docs/stage6/gs_quality_speed_d_review_evidence/recompute_q6d.json)。**裁定：实现与读数复算通过（有限定）；机制解释需窄化；D1/D2/D3 报告需同轮文档修正；不新增 GPU/重跑，正式质量与速度结论不变。** 本轮只审 §12.8.49 的 D1/D2/D3 现成结果；未执行结果后的在线优化分支。

- **证据链**：`SHA256SUMS.txt` **382/382 OK**；`task.diff`=`task.patch` sha256 **`ed945f05…7959`**；报告 sha256 **`26b0c421…e2fd`**，三个 task-local 脚本哈希与 `provenance.json` 一致；diff 仅报告/README/STATUS/analysis README + 3 个脚本，无生产源码。D1 1 次前向 exit 0；D2 A/B 完成 + C 第 0 步 `NameError` 后仅重试 C；D3 1 次在线 exit 0、handshake 11,190/11,190。未改原始产物。
- **D1（读数通过，协议差保留）**：40/40 包 PNG 与 replay 像素一致；新旧 40 行 `image_md5`/`ts`、逐 uid 像素数差异均为 **0**；static/dynamic/unknown/total **2,731,183/340,817/0/3,072,000**。新公式与逐图复算最大差 **0**，`full=static+dynamic` 最大差 **7.3e-12**；旧逐帧 PSNR 反推 SSE 后同域相对误差 **4.56e-7/2.88e-7**，旧/新公式同口径。新终点 static/full median **14.535/14.081**，旧 r3q1c **17.140/17.253、16.267/16.192**；static 配对 mean **−2.656/−2.542**、34/31 下降，s0 极值 **−8.28（uid 383）/+4.33（uid 455）**。**旧值是 5,000 iter、reset@3000、120k–248k 点的流式首评（10/40 首评在 reset 后），S4 是 2,359 iter、68,476 点、reset 前单模型**；12/40 同图、20/40 同 uid 不同帧、8/40 缺席，仅 12 个同图帧有 w2c 交叉核对（max **2.36e-7**）。只能登记“同包终点低于旧流式首评、协议不可完全对齐”，不能归因于纯口径或欠拟合/预算，不能称质量回退。
- **D2（实现/读数通过，机制窄化）**：三臂独立恢复同一 checkpoint，序列 hash **`ace3324b…d3827e`** 在 A/B 与 C retry 逐字节相同；step 0 全 434 行对 Q4 的 PSNR/SSE/SSIM 最大差均为 **0.0**。原 checkpoint Adam step **2340**，终点 A **5340**、B/C **5310** → 实际增量 **3000/2970/2970**；终点 iteration 5359、active SH=2、点数 **68,476/760,881/733,892**。A eval **14.592→18.524**（+3.931，37/3），train 18.093；B **14.976**（+0.383，22/18）；C raw **14.859**/corrected **14.939**（+0.0805，仍比 B 低 0.0367）。B 30 次拓扑：clone **511,671**、split **590,812**、split 父点移除 **295,406**、opacity 73,776、world 41,067、screen 0、union prune **114,672**（opacity/world 掩膜有重叠）；C 494,396/570,920/285,460、union 114,440；点数算术闭合。**30 个 densify 步是六组参数张量在 step 前被替换、整步梯度丢失，不是“仅新参数无梯度”；S4 同路径 18 densify + terminal 使 Adam 2340 vs iteration 2359，B/C 2970 是路径一致结果。** `finite_grad`/`grad_present` 只证明存在且有限，不等于每参数真实变化；参数值只有每 500 步 digest。B/C 未开 S4 的 merge（1000/1500/2000）与 reset@3000，extent 固定 **1.0**（S4 1.0–1.1642），394 帧全量采样，不能称完整在线拓扑复刻或纯容量因果。**A 清楚支持固定拓扑追加 RGB 拟合；B/C 不支持本次具体拓扑/曝光方案，但不排除所有拓扑/光度方向。**
- **D3（实现/读数通过，归因与口径修正）**：实际 R4 off、lockfree on、exact on（**exact 在 S4 已开，唯一变化的去重项是 lockfree**）、vectorized off、priority 1、window 32、reset 0.1、size prune 3000；140/160/170/0.5 s，handshake 11,190/11,190。W **155.0 s**（S4 154.627），R3 总 2,063 / W 内 2,012 / unique 2,012 → 代理 **12.9806**；循环 **13.013**。**同窗口 loop-vs-loop 独立复算：D3 2012/154.614=13.0131，S4 2288/154.630=14.7966，差 −1.7836、ratio 0.8795、−12.05%**（首行末=ready+5，首行 `n_iters_total` 51/70 为 warm-up；末行=terminal/run end；5 s 桶、S4 早 0.373 s、S4 含 18 个无 receipt iteration、不同 boot 的近似）。报告“整体慢 1.70/11.6%”是 **S4 有效 receipt vs D3 R3 完成代理**，应降级为生产配置组合差，不称严格同口径回退；loop-vs-loop 支持方向/量级，不拆 R4/lockfree/priority。阶段差 render_loss **+11.93 ms**、iter_total **+11.00 ms**、optimizer_step **−1.01 ms**，D3 201 行 vs S4 228 行、未配对，只是观测差。**pair_live received_rgb=2,797、accepted=471（394 train+77 test）、rejected=2,245、flushed=73；identity frame 471/drop 2,245；lifecycle entry 394 train、selected/optimized 2,063 次更新事件、frame_lifecycle 共 471 帧；471 是接纳侧，不是“received”，`d3_summary.watermarks.rgb_received.n=471` 标签必须改。** 最大源进度 received/selected/optimized 均 139.918805 s。R3 逐事件/stop gate/lifecycle/pair_live/submit ledger 仍在，是“生产参数配置的带 R3 测量运行”，非无插桩生产上限；train.log `provider priority requested without R4` → N=1 lifetime attempt cap/legacy selector（attempted 32、completed 0），S4 为 R4-on，D3 是首次主运行验证 R4-off 分支，保留“旧 R4-off 接线未被 S4 主运行验证”的限制。GPU 1 Hz 为 device-wide 外部采样 max 3,107 MB，不是进程峰值；terminal 2,063/63,065，stop gate valid=true、active_at_cutoff=0、completion_after_d=0、completion_after_c=1。
- **下一候选与阻塞**：A 支持“追加 RGB 优化仍能改善拟合”，预算/准入列首要候选；B/C 不支持本轮具体方案。**对用户已预授权的 ≤0.7 train frame/s 单点准入分支没有实质阻塞**；D1 因旧 run 的 reset/点量/预算/流式协议混杂，不能作正反证据；D3 不是该候选的干净服务基线（R4-off priority fallback、带插桩、无 R4-on 同预算臂），候选须自带固定40/冻结末段 train 与逐帧更新/服务测量。本轮不执行、不替 Planner 设新运行预算，不补 GPU。
- **同轮文档修正**：D1 的 mask 来源、旧 run reset/点量/预算/10-of-40、median vs 配对均值、结论措辞；D2 的 30 步机制、split 父点移除/C exposure 2,996、同次尝试 vs 同更新、merge/reset/extent/394 帧限制、A 非正式通过线、eval uid=ordinal/无泄漏；D3 的 exact 未变、loop-vs-loop/口径降级、471 vs 2,797 分母、插桩列表、R4-off priority fallback、GPU device-wide、阶段差未配对。完整编号清单见审查 §5；Coder 同轮只改报告/README/STATUS 并重算受影响哈希，Reviewer 只核返修点，不重审全轮。**不新增实验；旧正式质量 `quality_adopt=false`、阶段 6 关闭未通过、主因未定不变；未写 paper_evidence。**
- **同轮返修关闭（2026-11-02，定点核对）**：§5 **17/17 已修**，未发现新的实质错误；只核对返修文字/派生标签与当前哈希，未重读原始 CSV/log/checkpoint/PNG、未重跑复算或 CUDA。当前 `SHA256SUMS.txt` **391/391 OK**；报告 `287c1230…6ad2`、README `8463b468…8ef2`、STATUS `d41c3824…cdb3`、analysis README `7351544d…c9d47`、包级 `d3_summary.json` `698a48db…53bf`、provenance `e16fbcde…660a`、`task.diff`=`task.patch` `977450f5…0385`，与 `provenance.json.task_files` 一致；D3 脚本 `92813d91…968d`，D1/D2 脚本未变。`legacy_v1_20261102/` 存旧报告/README/STATUS/patch/provenance/SHA 与旧 `d3_summary.json`。
- **派生标签归档**：包级 `analysis/d3_summary.json` 已将 `watermarks.rgb_received.n=471` 改为 `accepted_identity_frames.n=471`（note：394 train+77 test，非 received），新增 `watermarks.pair_live.received_rgb=2797` 与 `correction`/`provenance`；`correction.original_attempt_summary_unchanged=true`，原 attempt 的 `analysis/summary.json` 未改，旧副本在 `legacy_v1_20261102/analysis/d3_summary.json`。符合“原 attempt 不改、旧标签归档/勘误”的要求。
- **非阻断残余（不要求再开轮）**：① 报告 §1.1 的“40/40 `np.array_equal`”实际入口自检为 RGB md5 相等（40/40，等价于本包逐像素身份，数值/身份结论不变）；② 报告 §2.2 “S4 在线同阶段约 6.8 万”宜写“S4 终点/2,359 iter”（D2 已到 5,359 global），仅措辞歧义；③ README 第 13 行 diff 说明未列 `analysis/README.md` 与包级 `d3_summary.json`，当前 `task.diff` 实际包含它们。均为文字/元数据限定，不影响哈希、读数或关闭。
- **收口状态**：本轮审查关闭；未新增 GPU/训练/渲染/ROS/bag/attempt；A 预算候选“无实质阻塞”不变；下一 GS-B1 不在本轮范围，不要求为未来问题补实验。旧正式质量 `quality_adopt=false`、阶段 6 关闭未通过、主因未定不变。

**GS-Q5（上一轮）裁定保留于下方，其关闭状态与结论不变。**

## GS-Q5 大尺度低 opacity 盘片贡献对照独立审查（2026-11-01，只读 CPU）

完整裁定见 [GS-Q5 审查](../../../docs/stage6/gs_quality_q5_review.md)，复算证据见 [recompute_q5.json](../../../docs/stage6/gs_quality_q5_review_evidence/recompute_q5.json) 与 [scale_trace_limits.json](../../../docs/stage6/gs_quality_q5_review_evidence/scale_trace_limits.json)。**同轮返修关闭（2026-11-01）：前一轮剩余两处文档（patch 哈希自嵌、`opacity_reset` 与拓扑混写）已修，当前 patch `793e17bc…59ed` 与 SHA/provenance 一致；前向读数不变、无新 GPU/重跑。诊断/返修关闭；质量主因未定；下一任务未授权。**

- 仅 1 次 GPU 作业 `attempt_20261101T121601Z`，exit 0、stderr 0 B；3 组 × 434 相机 = 1302 前向、0 error；checkpoint `terminal_002359.pth`（sha256 `0bf04911…`，68476 GS）与模型张量摘要前后不变。当前 `SHA256SUMS` **165/165 OK**，`task.diff/patch` **`793e17bc…59ed`**（含 3 个 Q5 脚本、报告、README、预算 note）；旧报告/旧 patch `d516e3e1…dc79`/旧 SHA 在 `legacy_v1_20261101/`；GPU 轮 tracked diff 为 `0d9d4335…`，返修完成时为 `957620ee…`（本审查随后修改 `review.md`，当前 tracked diff 会变为新值，不影响 Q5 产物哈希）。脚本 `elapsed_sec=14.705 s` 是循环/汇总区间，整命令按 UTC 约 21 s。
- 独立 CPU 复算：`s=(exp(_scaling[:,0])+exp(_scaling[:,1]))/2`、`o=sigmoid(_opacity)`；`mask_2m` **4186**、`mask_0p5m` **17630**（25.746%），三方 ID 对称差 **0**，且 `mask_2m ⊂ mask_0p5m`；未用 max-axis/logit/屏幕 alpha/历史 max-radius。`original` 434 行对 Q4 的 PSNR/SSIM/MSE/SSE 最大差 **0.0**（train 14.3996 / eval 14.5924）。
- 读数：`mask_2m` ΔPSNR **+0.0178/+0.0423 dB**（train/eval，改善 228/166、28/12）；`mask_0p5m` **+0.0700/+0.0851 dB**（225/169、26/14）。1302 行 `alpha<0.5` 最大比例 **0**，单图 alpha 均值最低 0.99956；SSIM 0.5 m 档 train −0.0012、eval +0.0004；RGBstd +0.018/+0.017。分源进度 16 桶、baseline 分层与极值均复算一致（eval #36 −2.00 dB；train 299/300/301 −1.6～−1.9；最好 train 359 +1.39；#32 10.80→11.03 dB）。
- 判读：屏蔽 25.7% 后最差视图结构未恢复、alpha 不打洞、好视图（baseline≥18 dB）反而 −0.47/−0.60 dB，因此**不支持**“这些大盘片主导灰雾/低质量”或“低 opacity 造成屏幕空洞”；只**有限支持**其在低质量视图贡献一小部分灰雾，并**支持**其在好视图有正向可见贡献（不等于几何正确）。小幅 PSNR/RGBstd 变化只是颜色/亮度/对比度变化，不是结构恢复；`radii>0`/历史 max-radius 未被当作贡献。
- **CPU 尺度追踪已修：** `SCALE_SOURCE_TRACE.md`/JSON/脚本不再把 0.05 m 写成尺度/最近邻下限：主分支硬 floor `sqrt(1e-7)=3.16e-4 m`，`n_new==1` 回退 `1e-6 m`，0.05 m 只是采样/去重网格；新点 kNN 仍只含新增批次；稀疏批次可直接产生大尺度，checkpoint 无逐点历史，四类来源均可能且不排序。报告 §5/§6/§7/§9 的残余灰雾、正向可见贡献、组均值 vs 单图、噪声措辞已改；数值表与 raw/attempt/analysis 142 个文件哈希未变。
- **前一轮两项已关闭：** ① 报告/README 已取消当前 patch 字面哈希，改为指向 `SHA256SUMS.txt`/`provenance.json.followup.task_diff`；当前 patch 与 `SHA256SUMS`/`provenance` 中记录的 task hash 均为 `793e17bc…59ed`，旧 patch `d516e3e1…dc79` 归档。② 报告 §8 与预算 note 已拆开：拓扑冻结只直接约束 densify/prune/merge；opacity reset、SH 升阶、LR/正则/深度日程是需单独显式决定的优化/日程条件，不能从拓扑定义强制推出。精度措辞（组均值 vs 最差单图、14.68 iter/s、`model/tmr_r3` 路径）同步。
- 预算 note 核验：S4 LiDAR 损失非零且早期 0.1（loss_log 235 行，`lidar_depth_loss` 0.0038–0.8235，valid 9–2047/ratio >0）；normal/dist 全 0；iter 2359 未到 3000/7000；R3 77 个相机无 `lidar_depth`、`include_depth=False`、`history_replay_every=0`；394×32 仅计算约 14 分钟，损失等价未成立。纯 RGB Q6 是不同目标，不能证明原配置只缺预算，也不等于原训练单变量对照；未审、未执行、未授权。
- 下一计划（未授权）：固定拓扑、每 train 追加 32 次更新的预算对照与本次“不是这两组屏蔽方向”的证据匹配，可作 Planner 候选，由用户反馈决定；不自动开跑，不因本审查补 attempt/nonce 或做尺度抑制/剪枝臂。旧 terminal `quality_adopt=false` 与“质量未通过”状态不变。

## GS-Q4 固定终点全图诊断独立审查（2026-11-01，只读 CPU）

完整裁定见 [GS-Q4 审查](../../../docs/stage6/gs_quality_q4_review.md)，复算证据见 [recompute_q4.json](../../../docs/stage6/gs_quality_q4_review_evidence/recompute_q4.json)。**裁定：证据链/读数通过（有限定），窄结论成立，质量未判定；旧正式协议未通过状态不变；主因未定；不重跑，下一实验未授权。**

- 同一 checkpoint `terminal_002359.pth`（sha256 `0bf04911…`，68476 GS）仅 1 次 `attempt_20261101T012021Z`，exit 0、stderr 0 B、`elapsed_sec` 6.404 s（脚本循环区间；整命令按秒级时间戳约 13 s）、434/434（394 train + 40 eval）；`SHA256SUMS` 514/514 OK；`task.diff` 仅 4 个新脚本 + 报告 + README，无生产代码改动。40 eval 对 Q3 的 PSNR/SSIM/MSE/SSE 逐图差均 **0.0**。
- 独立复算：eval PSNR **14.5924**、train **14.3996**（train 反而低 0.19 dB）；SSIM 0.5429/0.5248；434/434 `alpha<0.5=0`，单图 p10 最低 >0.9991，RGBstd 均值 0.124/0.122。账本 selected 2359 / valid 2340（重复 token 0；18 skipped + 1 terminal；0 零更新相机；每相机 valid 3–14，mean 5.939）；40 个 eval 邻域窗口 valid 合计 2621 ≠ 全局 2340（不可相加）。
- 相关：train Pearson 0.473 / Spearman 0.223（382 ties 由 scipy 平均秩处理），eval 0.422 / 0.311；控制线性源进度后偏相关仍约 0.50/0.47，但分桶内方向不一致（train 35–105 s 为负、末段 0.89；eval 35–70 s −0.40、末段 0.85），仍受视角/覆盖混杂，**不能证明加步数有效**。
- 三类：训练视图拟合低**支持**；“预算不足”**缺证**；“低 opacity 覆盖空洞”**不支持**（alpha 饱和，不证明几何充分）；“train 高/eval 低”**不支持**；“留出泛化主导”**不支持**；几何/姿态/初始化**未排除**。最差 5（#32/#18/#06/#21/#33）均为 `dropped_low_motion`；目视的 5 张最差 eval 与 4 张邻近 train 同为灰雾、alpha 全白，支持“问题不只在 eval”，不支持“仅 heldout 差”或“低覆盖空洞”。
- CPU checkpoint 统计：`get_scaling=exp`，两个面内轴（68476×2）；`capture[0] active_sh_degree=2`（构造上限 `sh_degree=3`，本次前向最多 9 个 SH 系数，数值复现不受影响）；mean-axis >2 m **8.22%**，any/max-axis **8.94%**（报告定义是均值轴，正确）；opacity median 0.284、55.3% <0.5、34.4% 恰好 0.1（run 2359 < reset 3000，不是 reset 后产物）；`max_radii2D` 为历史最大值（median 11、p90 11347、max 1.06e8），不是当前贡献。补充：尺度与 opacity 负相关（Spearman −0.54），>2 m 的盘 74.3% opacity<0.5，全体 6.11% 同时 >2 m 且 <0.5；这使“大尺度低不透明度盘片薄雾”更具体，但仍未做贡献/遮挡消融，不能当根因。
- **定点关闭（2026-11-01，仅文档/哈希核验）：** Coder 只改 report/README/provenance（`followup` 字段）/task.diff/patch/SHA256SUMS（20:11），原始脚本/checkpoint/summary/per_camera/CSV/PNG 与唯一 GPU attempt 不变；§5 #1–#4、#6 已关闭：R3 仅 12 eval、summary/per_camera 为完整表、提取历史/复现命令与 0 新/394 缓存、法线定性、`route`/`followup.route` 历史与补审路由分开；active_sh_degree=2/构造上限 3、6.404 s 循环 vs 约 13 s 整命令已入报告。#5 的服务代价/配对验收保留到下一计划。剩余固有限制：SSIM 像素未重算、train 无独立 R3 NPZ、法线定性、无遮挡/贡献对照。
- 下一计划（未授权）：Planner 的 GS-Q5 草案为固定 checkpoint、原始与两档尺度/opacity 盘片 mask 的纯前向对照，检验大盘片可见贡献；**未获批准，本轮绝不执行**，由用户反馈决定。Q4 不重跑；旧 terminal `quality_adopt=false` 不变。

## GS-Q3 同终点质量读数独立审查（2026-10-31，只读 CPU）

完整裁定见 [docs/stage6/gs_quality_q3_review.md](../../../docs/stage6/gs_quality_q3_review.md)，复算证据见 `docs/stage6/gs_quality_q3_review_evidence/recompute_q3.json`。**裁定：读数与证据链通过，质量未判定，下一候选需调研/定位，不授权自动第三轮。**

- 同一 checkpoint `terminal_002359.pth`（sha256 `0bf04911…`，68476 Gaussians）、实际 cfg、固定40清单与 per_image 均逐项核对一致。CPU 复算 40 图：PSNR mean **14.5924 dB**、median 13.8720、pooled 14.0723、min 10.7965（#32）、max 21.5592（#36）；SSIM mean 0.5429。PSNR 公式已验证；SSIM 只确认标注，未重算像素。与旧 14.58 dB 不作收益对比。
- 最差 5 张（#32、#18、#06、#21、#33）：已逐张查看，共同可见问题为**模糊 + 结构缺失**；漂浮与动态残影不能由单帧确认，保留“不确定”。
- **动态 mask 实际状态**：`dynamic_mask_from_depth/residual=true`，但 `exclude_dynamic_from_rgb_loss=false`，RGB/深度/法线均未排除动态像素；有效动态占比仅约 0.4–0.7%。因此**不能称纯 photometric 基线**。
- **新发现**：清单 40 张中仅 12 张在在线流水线中作为 test holdout 被接纳（`n_updates=0`），28 张被 `low_motion` 门丢弃；最差 5 张全部属于后 28 张。在线 test holdout 未被训练，训练视角全部为 train。
- 下一候选：PSNR 与源进度 r≈0.32、训练视角 PSNR 平台、旧视图 revisit、低运动丢弃等证据互相混杂，**不能定主因**；需要 Planner 先定位（覆盖/几何/训练窗口）后再选方向，不由低 PSNR 直接推断训练不足、收敛、几何错或遗忘。
- Q3 报告勘误已由 Coder 完成并于 2026-10-31 定点关闭（动态 mask 配置、在线接纳分开、#36/#12 仅称补充查看、SSIM 未重算、7 张视觉限定；summary 数值不变，SHA256SUMS 与报告哈希 `609c2a54…` 一致）。剩余：SSIM 像素未重算、主因需定位（GS-Q4 草案未启动）。读数/证据审通过不等于画质通过。未改代码、plan、旧 manifest 或清单。
- **S4 勘误修正状态（2026-10-31）**：S4 报告勘误已核对；S4 审查中“882 vs 956 探针未显示加速”的性能比较与推断已删除（超额探针不作速度对照或有无收益结论）；S4 main 14.68 iter/s、准入 99.47% 与准入通过不变。探针裸属性风险仅登记隔离限制，未验证、未实跑。详见 [S4 审查 §0.1](../../../docs/stage6/gs_service_s4_review.md)。

## GS-S3 同轮返修关闭（2026-10-30，CPU-only）

审查报告见 [GS-S3独立审查](../../../docs/stage6/gs_service_s3_review.md)。首轮裁定：**需修正（报告口径与归因）**。**同轮定点返修已关闭（2026-10-30，CPU 核对）**：R1–R8 全部按状态关闭，其中 S2/Q2 末端恢复原因仍未解释，保留为未解项。功能可通过、性能未达，二者分开判定。

- 最终 patch：`task.patch` sha256 `f2b4d7f5…bb45`（与 `task.diff` 逐字节相同）；`cpu_followup.patch` `87abc4fb…ab602ab7`。v1 实测快照 manifest 9/9 未改。
- 代码：WAL/synchronous=NORMAL、poll 无工作快路径、NVML 全卡采样、legacy 快照惰性化功能审通过；CPU 单测重跑通过（legacy 9/9 含新增非空用例，poll 6/6，NVML 6/6，ledger 5/5）。WAL 正常收尾后主库与 `events.jsonl` 行数一致。
- 问题1：同一 140 s 输入下 RGB 同步持续（最大空隙 0.348 s，S2 为 105.34 s，Q2 为 50.93 s）为实测事实；账本阻塞→ATS 失配仍为中等证据，ATS 内部未直接观测。S2/Q2 恢复点均在输入末端附近，原因未知。
- 问题2：同口径 3.6（5 s 窗口中位）/ 3.85（W）iter/s，未达 >10；旧 14–17 Hz 配置不同质，不可直接比较。循环尾/锁等待与点云扩展在途存在时间重叠，但扩展持锁与 `nvidia-smi` 采样的独占成本均未识别，NVML 收益未测；重叠比例不构成唯一主瓶颈证明。
- 服务与质量：W 内 595 个有效完成（3.8475 iter/s）；启动首更 ready+0.875 s 仅为单样本；`train_timely` 299/346=86.42%（未达 95%）；40/40 子集 PSNR mean 14.5398 复算一致，但无正式 fixed-40 产物且终点 manifest `quality_adopt=false`，不构成正式通过。
- 未解项：ATS 内部队列未观测；S2/Q2 末端恢复原因；扩展持锁临界区未计时；`nvidia-smi`/NVML 独占成本；训练线程账本与 GPU 拆分；`transport_drop` 定义未重算；>10 iter/s 未达，未补跑。
- 下轮候选（仅 Planner，未授权）：完整 v2 修复 + 现有逐元素等价 exact-vectorized 去重，lockfree 保持 False、R4 guard 保留，作单次验证，待用户确认。

## GS-S2 新帧单次首更优先独立审查（2026-10-30）

审查报告见 [GS-S2独立审查](../../../docs/stage6/gs_service_s2_review.md)。首轮裁定：**需修正（报告叙述与 runner 状态适配）**。**同轮定点返修已关闭（2026-10-30，CPU 核对）**：runner 离线子集状态适配（仅 `inrun_terminal_eval=False` 时生效，7/7 CPU 正负例，真实 attempt 判 ok，原始 `run.exit=1` 与 `run_result` 未改写）；报告 37–142 s 观测缺口、尾部最大水位、同轴时间、质量分层、integrity 与 cloud 来源均已修正并核对。服务组合方向有支持（同段匹配人群仍一致），但正式 95% 未达（及时率 80.33%，吞吐 −12.1%）；质量仍为 39/40 诊断子集，不判通过。剩余：patch sha256 已变为 `5a2411d1…`，待 Coder 最终打包后重算核对。唯一 ON attempt `attempt_20261030T124858Z` 的训练 `train_rc=0`、R4 `run_end` 与终点 checkpoint（iteration 500，40959 Gaussians）闭合。CPU 独立复算：有效完成 499（W 内 489，W 154.764 s，3.159648 iter/s）；及时 49/61=80.33%（late 12，uncompleted 0）；accept→首选 p50 0.185 s。按同源进度段（≤28.607 s）匹配人群，Q2 为 2/37=5.4%、p50 6.025 s，方向仍一致，但与 legacy 发布关闭混合，不是单变量因果。吞吐下降 12.1%，正式 95% 门 fail（80.33%）。

需修正：（1）报告把末段停止归因于位姿门，事件显示 synced/enqueued/dequeued/policy_reject 在 ready+37.3–37.6 s 同时断开，142.6 s 才恢复，断开后接收 RGB 全部为 `sync_observation_lost`，原因未知；136.637 s 准入水位来自 142.6 s 之后尾部帧，不代表连续准入，Q2 停滞仍在。（2）质量共同 24 图 +0.36 dB 不显著（符号检验 p=0.84），且主要来自训练光度覆盖段内 8 图（+1.64 dB），段外 16 图为 −0.28 dB。（3）runner `fixed40_invalid` 为 in-run 终点评测关闭后的状态适配缺项（`terminal_fixed40/manifest.json` 按设计不生成），训练与终点正常；原始 `run.exit=1` 不改写，未来判定修法见审查报告 §6。（4）报告未列出 R4 integrity `partial`、`transport_drop` 122/517 fail。未重跑 GPU/训练/渲染，未批准补跑；patch sha256 `76f352c4…cb65c`（审查读取时值，Coder 再次打包后须重算）。

## GS-Q2 修后固定40图质量基线独立审查（2026-10-30）

审查报告见 [GS-Q2独立审查](../../../docs/stage6/gs_quality_q2_review.md)。裁定：**需修正（报告叙述）；质量基线未完成**。入口自检与 CUDA 小分配通过，唯一训练 attempt 在 checkpoint 保存后因冻结水位规则终点评测非零退出（`train_rc=1`），无重试。checkpoint 为 iteration 567、41873 Gaussians（CPU 复核），总有效更新 566、W 内 556 / 154.746 s = 3.593 iter/s、成熟 168 中及时 4（2.381%）。固定40 为 0/40，无正式 PSNR/SSIM；25 图诊断仅供参考（pooled 13.908）。关键修正：终点 92.725 s 是 cloud 驱动的 ledger 混合标量，RGB 最大接纳 82.307 s、最大训练 81.905 s，报告不得写成“训练臂消费到 92.725 s”；`check_arm_watermark` 跨 topic 比较是冻结规则的语义缺陷，留待 Planner 决定。服务接点证据指向 accept→首次选中（中位 7.46 s）的选帧等待，AUX skip=0 不在路径上；82 s 之后 1498 个 RGB 为 sync 观测缺失，原因未知。未重跑 GPU/训练/渲染，复算脚本与输出见 `docs/stage6/gs_quality_q2_review_evidence/`。

**同轮定点返修（2026-10-30）：报告语义修订已关闭。** 已核对报告与 `analysis/ledger.json` 的水位语义（92.725 s 为 cloud 驱动的跨 topic 标量，RGB 接纳 82.307 s、训练 81.905 s）、accepted 分母说明、`--publish_dynamic_voxels` legacy 配置、时间与延迟分解。task.patch 最终 sha256 `60dff109…49eb`。仍保留：正式质量未完成（0/40）、正式服务门禁不可用（`run_end` 缺失）；跨 topic 冻结规则语义与 82 s 后 RGB sync 观测缺失为已知问题，未批准新运行或采样策略。

## GS-P1 标定主点投影独立审查（2026-10-30）

审查报告见 [GS-P1独立审查](../../../docs/stage6/gs_projection_p1_review.md)。裁定：**通过（几何实现与单点 GPU 验收关闭）**。CPU 重跑 47 项通过（max 1.202e-05 px）；单点 GPU 产物（一次 forward）经独立 CPU 复算峰值 (172,118) 与预期 (171.996,118.208) 一致。同轮报告勘误已关闭（报告 §6 改为 float64 示例、本配置 float32 为 320/240 不截断；旧接口仅投影矩阵数值保持，`point_utils` 半像素修正对无主点相机生效、深度/法线约 0.5 px 变化）。float32 截断风险在约 5.8% 随机 (W,fx) 组合中真实存在，仅影响 backward，不阻碍本轮几何关闭，登记为后续 CUDA 修复项。未重跑 GPU、未修 CUDA、未启动训练，不更新 paper_evidence，不声明 PSNR 收益。

## GS-Q1-R2 CUDA 就绪后单次补齐独立复核（2026-10-30）

审查报告见 [GS-Q1-R2 独立复核](../../../docs/stage6/gs_quality_service_q1_ready_review.md)。裁定：**失败事实可采信，CPU 兼容修复关闭；正式质量仍缺失，160s 未实测**。预检通过，唯一训练 attempt 在 ready 前因 150/160 预算守卫停止，无重试；修复为显式 `deadline_offset_sec` 感知的守卫（无字段保持 150，且 manifest wall 与显式截止一致）。CPU 证据：真实 prepare 的 R3 manifest `deadline/wall=160/160`，输入 11190/11718，hard 170，3 项 CPU 测试通过。质量与两项服务 N/A，不判质量通过。未授权新运行；后续由 Planner 列具体运行单后再等用户反馈。

## GS-Q1-R 160 s 端点补齐独立复核（2026-10-30）

审查报告见 [GS-Q1-R独立复核](../../../docs/stage6/gs_quality_service_q1_complete_review.md) §0。关闭结论：**失败记录可采信，CPU 接线修正关闭；正式质量证据仍未补齐，不判质量通过**。唯一 attempt `attempt_20261030T014400Z` 在首个 CUDA 张量创建时失败（CUDA busy/unavailable），ready 前即停止，无重试；质量与两项服务记 N/A。CUDA 尚无恢复证据，本次未再探测；根因未定。

已修正的接线缺陷：publisher 覆盖 attempt `release_plan.json` 时丢失 `deadline_offset_sec=160`。修正后输入保持 140 s 窗口、发布 11190 条，训练预算独立为 `ready+160 s`，`C=ready+159.5 s`；真实 writer、parser、R3Probe/FlowLedger/StopGate 绑定与 `PrefixReplayHandshake` 释放循环 CPU 复核通过。报告“C 早 0.631 s”已更正为 D/C 各早 0.130743 s。未运行，160 s 实际契约未实测，配置值不作实测。GS-Q1 旧报告已追加勘误：缺 528 为窗外记录与错误期望，不是 140 s 窗口丢消息。

## GS-Q1 独立复核摘要（2026-10-29）

审查报告见 [GS-Q1独立复核](../../../docs/stage6/gs_quality_service_q1_review.md)。裁定：**有限交付可采信，两项修正关闭（退出码、握手缺 528 条文字）；GS-Q1 完整质量验收未完成**。服务两项与固定40 PSNR 为只读复算通过（无新运行）。主表服务分子分母由原始 R4 事件独立复现（465/134.451 s、6/337；交叉 419/134.418 s、7/338）；主终点与交叉 40 图 PSNR 逐图复算一致。SSIM 与同终点渲染缺失，最差5 终点标签为 unknown，131.1 s 诊断子集（36 张）仅作非终点参考，视觉初标需用户确认。失败新跑未补跑；退出码修复（ok=false→1）与握手缺 528 条的报告说明已关闭，CPU mock 测试通过。

## B2-R8 收口摘要（2026-10-29）

审查报告见 [B2-R8独立复核](../../../docs/stage6/tmr_preflight/b2_r8_review.md)。裁定：**通过（只读 CPU 复算，无新回放）**。ON 终图 30 格中 28 格未命中：①从未确认 28、②0、③0；2 格参照为③确认且已清理（有实际 main 删除）。15 个缺接收端 cell 记录的 confirmed 状态，其排除依据由实现保证（格仅由当前点产生、点列表完整、格偏差≤1、变换量级约 1e-5 m），最近距离 14 格，故 28 格不改 unknown。总体固定为：**工程链路打通、收益未证实**，不宣称全局静态安全或稳定地图收益，本支线按 plan §12.8.34 收口。

## B2-R7 最新审查（2026-10-29）

审查报告见 [B2-R7独立审查](../../../docs/stage6/tmr_preflight/b2_r7_review.md)。裁定：**通过（仅 CPU 复算，无新回放）**。main 删除 2782 点与 ancestor 366 点分开且审计闭合；实际删除 156 点落入固定 181 格，对应 24 个唯一格，其中 2 格仍有 ON main 占据。OFF 24、ON 30、共同 15、仅 ON 15、仅 OFF 9 经独立重建一致。请求格为格中心近似，不与实际删除 XYZ 混计。只说明现有清理与评分区域的局部重叠，不证明重插入、曾清空或唯一失败原因，不宣称静态安全或阶段解锁。

## B2-R6 最新审查（2026-10-29，最终）

审查报告见 [B2-R6独立审查](../../../docs/stage6/tmr_preflight/b2_r6_review.md)。裁定：**通过（唯一阻断已关闭，无新回放）**。首对 OFF1→ON1 为 R 24→30、ΔR=+6，按规则停在首对，结论为本局部方向无改善。对齐截止已由播放相对秒改为源时间：首删源相对 6.383 s，截止 6.283 s，两臂 120 个位姿对，残差 0.008/0.010 mm；R/ΔR、静态覆盖与 ATE 不变。只支持单 bag、30 s、单对、固定区域的局部筛选，不宣称稳定收益或阶段解锁。

## B2-R5 最新审查（2026-10-28）

审查报告见 [B2-R5独立审查](../../../docs/stage6/tmr_preflight/b2_r5_review.md)。裁定：**需修正（仅文档，无代码阻断）**。R5-1/2 通用录制与 CPU 重放能力满足：291 帧 confirmed/core/published/warm-up 差异均为 0，参数覆盖与查询来源已复核。需修正报告中的真实采集表述、warm-up 时间范围与示例命令。R5-3 单点未修，按计划可选项不计失败。

## B2-R4 最新审查（2026-10-28）

审查报告见 [B2-R4独立审查](../../../docs/stage6/tmr_preflight/b2_r4_review.md)。裁定：**测量交付通过（无阻断）**。warm-up 退出与清票、人物响应（10 s 人工 person 掩膜内 3 个确认点，深度一致）成立；**已知静态处目标 0 未达成**（8 s 人工 static 掩膜内 2 个 `static_valid` 点，按 0.1 m 规则判定，第二点余量仅 6 mm）。需修正的文档项：source-seq 只能表述为“发布时最近完成的 LIO 源时间，可能滞后一轮”；补列 13.159 s ancestor 静态删除（疑似）；修正 8/10/12 s 掩膜内统计措辞。不需重跑。

## B2-R3 审查（2026-10-28，历史）

审查报告见 [B2-R3独立审查](../../../docs/stage6/tmr_preflight/b2_r3_review.md)。裁定：**通过（无阻断）**。confirmed 发布消息/格 = 0、主支持删除 = 0、有效输入与 free 更新 = 111，均由单次 ON 原始数据与 `node_frames`/`dyn_cleanup` 核实。普通建议为：CPU 检查未经过 `Detector._process/_publish`，报告与 plan 应改为“覆盖 WarmupGate 与 core 绑定层”；“0–6 s 达标”应改为“首个有效输入后 5.52 s 内”；诊断附件需标注来源。收益结论不变，本轮不评价 R3 收益。

## T-M1～T-M4 最新Coder交付复审（2026-10-17）

审查基准为 `7caadbc..630f0f9`、`plan.md` §12.8.23、四份T-M交付报告及原始replay/live数据。本轮独立复算四个分析器，核对8组真实live日志，执行CPU计数、采纳逻辑及生产方法反例。**T-M3将在线入口默认重置值改为0.1的窄范围结论可以接受；T-M2/T-M4继续保持候选默认OFF、不采纳。T-M1的测量验收不能笼统写全部通过，T-M4的充分实时与机制归因需要返工。** 下文10月15日“默认仍为0.01、待裁定”的记录保留其历史时点；当前实现和默认值以本节及T-M3提交为准。详细证据、复算命令和后续动作见 [T-M1～T-M4独立审查报告](../../../docs/stage6/e_s6_tm1_tm4_review_20261017.md)，机器可读证据见 [审查产物](../../../docs/stage6/tm_review_20261017)。

| Coder任务 | 已复算的结果 | 本轮审查裁定 |
|---|---|---|
| T-M1生产测量 | 488帧checkpoint恢复PSNR差0；实际427 train/61 test，留出零更新 | 工程交付可保留；A1事后替代、A2未测PLY、A3验证器可假通过，需分级登记 |
| T-M2统计生命周期 | mergegate相对ctl −0.265/+0.322dB；radiigate −0.348/+0.049dB；屏幕剪枝32549/31833点 | 两门控不采纳；混合无观测组、统计清零周期/resume和离窗回退尚未交齐 |
| T-M3重置复核 | 同21张固定图像post-prune +3.970/+4.146dB，recovery +6.239/+5.982dB；留出同向 | 接受Dynamic01 replay范围内默认0.1；不外推为长期稳定、跨场景或Q1通过 |
| T-M4在线预算 | 8次live；三元同图交集1帧、二元24帧；三个候选均未满足采纳口径 | 暂不采纳合理；主质量指标、实时解释和机制结论存在下述问题 |

**P1：首次与最终PSNR定义混用，影响T-M4主指标。** `prequential_eval.subset_psnr()`先对RGB全体求MSE再取log；`training_report()`调用CHW输入的 `utils.image_utils.psnr(...).mean()`，先按通道取log再平均。分析器把两者直接相减作为入窗增益及二元保持量。CPU反例在预测完全不变、通道MSE=0.01/0.04/0.09时会产生 **+1.502393dB假增益**；偏差随图像和模型变化，不能假设臂间自动抵消。应统一公式并补保存首评误差统计/快照，再重算或重测。T-M2/T-M3同入口两臂比较的数值可保留。

**P1：零queue-full丢弃只说明入队交接，没有证明端到端实时。** 八组测量窗内Provider另主动flush **52–91帧**，还有明确的low_motion选择；不能把它们和queue-full、上游同步丢失、后端完成更新混成同一个计数。记录中的offered约2790实际来自约140s样本跨度，报告除以145称19.2Hz也需更正。p10实现29样本取了第2小值；nearest-rank应第3小，线性分位数介于第3/4，修正后仍只有0～1.08iter/s。评测停滞是真实负载，不能据“无区分度”只保留中位数。现结论应收紧为“queue-full交接门槛满足，端到端实时性未验证”；本轮并未据flush就反判所有臂不实时。

**P1：wall评测不是冻结地图的同批快照，尚缺真正exit评测与固定信息水位。** 单组 `wall30` 中ctl s0点数从25899变为27021，s1从17878变为20583，说明逐相机解锁期间PointCloudProvider持续扩图。最后一个窗内wall分数也可能早于离窗多秒，不能当作离窗分数。应补快照epoch、评测时刻、点云水位及直接exit事件取分；约120s固定进度、近期/累计留出和HIST-FROZEN也应分别交付，不能只以合并后的 `v_final-v_first`替代全部主指标。

**P1：离窗预算和FIFO解释与原始计数不符。** 报告使用的 `n_updates` 是最终累计值，每组有210–350张已离窗图像后来仍被优化。按逐次optimized事件重算，ctl离窗前均值为 **3.602/4.069**，prio5为 **3.725/3.829**，hr10为 **3.019/3.026**，wrefresh为 **3.877/3.863**，不能沿用表中4.27等最终值作为离窗预算。wrefresh逐出序列有 **84/79次相邻UID倒序**，ctl为0；“已退化FIFO”缺少依据。prio5只优先旧缓存栈内的新帧，新到Provider帧尚未入栈时仍不可选，也没有兑现原设想的入窗前5次强制优先。保持不采纳决定，修正机制解释。

**P1：默认关闭测量仍有生产资源回归。** `CameraProvider`无条件 `_train_history.append(cam)`，保存完整相机强引用，滑窗逐出后RGB、深度及设备状态不能释放，内存随累计接受帧数增长；预算计数字典也默认增长。“没有新CSV”不能证明默认OFF路径无新增行为。历史功能应门控并限制缓存大小，保存必要CPU数据，补默认路径长程内存检查；当前未证实OOM，不能把资源风险写成已发生崩溃。

**P1/P2：T-M2与验收器还有可复现实现缺口。** 合并前只删除denom=0候选，未按冻结要求拒绝整个混合体素组；CPU生产方法反例中“两点已观测+一点无观测”仍发生合并。专用统计仅在成功合并append时清零，空/全拒绝组持续累积，capture/restore也不保存新统计。A3先按MD5折叠行再检查train/test交集，注入一条同MD5的冲突test行仍判 `pass=true`；实际原数据本轮未发现泄漏。T-M4的 `adopt`表达式还漏用了triple模式的gain约束：20帧合成反例中候选入窗增益下降9dB、其余门槛满足，仍返回 `adopt=true`。本次pair分支全部拒绝，未因此发生错误采纳，但脚本修复前不能复用验收。

**后续顺序**：先修指标一致性、默认历史缓存、验收假通过和统计周期；随后冻结地图评测、exit计数与信息水位、分层丢弃及端到端延迟，再决定是否新增GPU实验。T-M3当前默认0.1保留。CAL21在本套件全为RGB留出审查帧，应纠正“当前窗口训练拟合”的叫法；静态独立序列和充足新视角泛化仍缺。本轮未重跑ROS/GPU，未改算法、`plan.md`或`paper_evidence.md`；H6、阶段6关闭未通过及阶段7/8不解锁均不变。

## 训练失效归因审查（2026-10-15）

本轮审查基准为 `docs/train_slam_quality_issues_20261015.md`、当前 `plan.md` 的阶段账本与阶段 5/6 的验收协议，代码基准为该审计记录的 `1a744f7`，并复核了 `output/rev_geom/G_ctl_s1`、`G_noopreset_s1`、`G_normfrom0_s1` 及 `output/s6/r3q1b_human_s1` 的原始 CSV、配置和日志。结论是：**应立即把透明度重置/剪枝调度和验收协议修订提交 Planner；本轮不直接修改 `plan.md`，也不改判阶段状态。** 审计文档可以作为 Planner 输入，但提交前必须修正下述几个过强或不准确的表述。

**P0：透明度重置与剪枝阈值的冲突已被代码和对照运行共同证实。** `train_slam.py` 在第 3000 次迭代调用 `reset_opacity()`，实现把每个已有高斯的不透明度压到不超过 `0.01`；第 3100 次 densify/prune 又以 `opacity_cull=0.05` 剪枝。对照运行的点数从 275,681 降到 15,556，另一条同样重置的臂从 277,943 降到 11,001，而将 `opacity_reset_interval` 改为 100000 的臂没有同类坍塌，说明这是当前训练失效的首要候选根因。审计文档把它写成“必然删除全部高斯”过强：重置到剪枝之间仍有约 100 次优化，可见点可能恢复 opacity，增量摄入也可能引入未经历重置的新点；densify 本身复制父点 opacity，不能单凭复制保证存活；实际产物也明确留下了 11,001–15,556 个点。因此应改为“在当前配置下造成近乎全图剪枝/地图坍塌”。

这里还有一个会影响因果归因的隐藏变量：`opacity_reset_interval` 同时控制第 3000 次之后的 `size_threshold=20` 尺度剪枝（同时启用屏幕半径与世界尺度判据）。`G_noopreset_s1` 与默认臂的差异不只是“是否重置透明度”，还改变了尺寸剪枝的启用时点；所以约 13.7 dB 的差异是强烈的失效证据，却不是已经隔离的修复收益。Planner 应先冻结修法方向，先固定尺度剪枝时点，单独验证透明度重置的影响，再预注册一种修法；降低 `opacity_cull` 会改变所有周期的剪枝，提高重置上限也不会抬升原本低于该上限的点，二者均不能仅凭阈值大小就宣称有效，并将透明度剪枝和尺寸剪枝解耦或至少逐点记录两类剪枝原因。验收应包含重置前、重置后首个剪枝周期和恢复期的点数、opacity 分布、保留/删除原因以及固定留出指标，不能只看最终 PSNR。

**P1：留出证据的缺口需要改写，而不是写成完全不存在。** 三个 `prequential_eval.csv` 各有 488 行，其中 116 行的首次评测迭代不小于 3000；接受集掩膜覆盖的 post-reset 行有 10 行，其中 9 行发生在第 3100 次剪枝之后，三臂的 UID 和迭代可对齐。这些行是有限的诊断证据，不能替代固定留出集，但“没有任何一条重置后的留出证据”不准确。另一方面，`eval_log_full.csv` 的第 5000 次结果是固定 5 个训练视角，默认臂 5.399 dB、禁用重置臂 19.119 dB，约 13.7 dB 只能称训练视角收益，不能称独立留出收益。

现有 prequential 评测只在帧首次被选中时评一次，不能回答同一帧在重置前后是否退化；post-reset 的十行还受单 seed、首次选择时刻和地图规模变化影响。Planner 应新增一条预注册的固定 UID 留出协议，在重置前、重置后首个剪枝周期和恢复期分别冻结地图快照，对同一批 UID 重复评测，并固定掩膜有效域与训练信息水位。这样才能区分“重置造成坍塌”与“重置后重新学习不足”，也才能把修复收益从训练集数字中分离出来。

**P1：几何正则的归因可以保留为否证，但范围要收紧。** 将 `lambda_normal_from_iter` 从 7000 改为 0 的臂在同一重置冲突下第 5000 次为 5.405 dB，对照为 5.399 dB，不能解释坍塌；本轮三臂的 `lambda_dist=0.0` 使其加权畸变正则恒为零。因此这组结果只能否定“提前启用 normal regularization 能解释本次重置崩溃”，不能证明该正则在修复透明度调度后没有质量作用。Planner 若保留该问题，应在重置问题隔离后再测，不要用当前坍塌臂对其做正向或负向方法结论。

**P1：在线点云队列的丢弃是真实工程风险，但当前文档把它和地图覆盖损失、具体根因连得过快。** `rb_g4_004` 日志确实记录 `recv=5800`、`enq=2297`、`drop_full=3440`、`invalid=63`，队列长期为 500；这能证明大量点云没有进入队列，不能直接证明地图空间覆盖减少了 59%，也不能只凭该计数确定是训练吞吐、消费线程、采样、loss gate 或写盘中的哪一层造成。应提交 Planner 登记为“观测丢失/覆盖风险”，要求按云帧 UID、点数、时间范围、接收/入队/消费/采样/`loss_gate_skip` 原因和空间覆盖分别统计，再设计背压或丢弃策略的对照实验。相机队列 flush、点云队列满和点云 loss gate 也应分开报告。

**P2：两个测量定义需要改成诊断限制。** `low/high` 是同一残差图按自身 0.8 分位数切分，不能当作静态/动态标签，相关 PSNR 只能描述“残差低/高分区”，不能支持动态物体归因。M-detector 的标签契约则不是读取端错配：源码和接口文档都规定 `0=static、1=dynamic、2=unknown`，无有效投影标为 unknown 是冻结设计。对 488 张 dense mask 的独立统计为 static 2.0516%、dynamic 0.0031%、unknown 97.9453%；真正的问题是有效域极窄、dynamic 几乎没有支持，不能把约 2% 像素上的 static PSNR 外推到整幅图。审计文档应删除“标签约定与读取端不一致”的结论，改成“契约一致但覆盖不足”；坐标链、runner 参数透传和源配对的既有疑点仍应按当前 review/plan 的独立条目处理，不能与此混为标签编码错误。

离线导入问题需要区分解释器与运行环境。本轮默认 `python` 在 `/opt/ros/noetic` 找到 rospy，但因缺少 `rospkg` 失败；使用审计指定的 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，上述 ROS 模块和 rospkg 均可找到，导入越过 rospy 后在 `network_gui` 创建 socket 时遭本次沙箱权限限制。因此当前证据不支持“本机已无 ROS 安装”或“gs_env 全部缺失”的表述，也不能拿沙箱 socket 错误当训练故障。源码确实在离线分支之前硬导入 ROS；`_install_offline_rospy_fallbacks()` 只替换已导入模块的日志等函数，不提供缺失模块。应归为离线环境依赖问题，由 Planner 决定是否正式支持无 ROS 安装，不把函数名称当作已有支持承诺。

复现材料也需要补归档。三臂配置的 commit 相同、参数差异与报告一致，`/tmp/run_geom_gate.sh` 和 `/tmp/rostub` 当前存在，但这些临时文件没有随产物稳定归档，commit 也不能代表 dirty 工作树。旧对照与新对照接近只能支持结果近似复现，不能证明“桩件未改变语义”；一次 0.78 dB 差异也不足以建立通用的 1 dB 噪声门槛。应归档启动脚本、桩件、源码差异/哈希和环境版本，并在冻结方案上做独立重复。

**P2：动态人物与 loss-mask 的结论需要降级为条件性解释。** 前景占比、人工掩膜分层 PSNR 和残差图支持“人物区域会拉低整帧指标并产生 ghost”这一描述，但当前人工矩形标签与检测框不能构成移除动态物体后的反事实训练；动态物体还可能通过遮挡、位姿和鬼影污染标签外区域。由分层中位 PSNR 与平均面积不能直接计算精确的全帧 MSE 贡献，因此“仅影响 1–2 dB、已排除为主因”也应降级为未验证。若要做误差分解，需逐帧在线性 MSE 域按像素数加权，再转换为 dB。`--exclude_dynamic_from_rgb_loss` 的复合改变则确实存在：开启后同时关闭整幅 SSIM 以及 normal/dist 正则，并限制深度损失。计划 §11.4 已登记这一行为，因此不能写成计划完全隐瞒；方法上仍不能把 Arm-1 的结果归因于“仅排除动态像素”，只能称为固定掩膜下的复合 loss intervention。后续若要比较 mask 本身，应保持 loss 项一致或分别报告每个项的消融，否则阶段 5 的条件性结论不得外推为通用方法收益。

对当前项目阶段的解释：`plan.md` §5 仍将阶段 6 标为已关闭未通过，H6 未通过，阶段 7/8 未启动。当前工作属于 §12.8 E-S6-R3 的速度诊断与质量测量补证，目标是明确实际吞吐瓶颈、得到非循环且可解释的后端质量指标。本报告提出的是该诊断工作的基础训练稳定性问题，不代表项目已进入前端过滤或历史地图删除。最新 §12.8.20.14–17 已登记 acceptance、序贯点云和覆盖率分类交付，Q1 是否通过仍待裁定；下文 10 月 9 日的“未启动 acceptance / runner 未透传”等记录应按其历史时点阅读，不覆盖最新计划中的后续交付，本轮也不替这些交付补作独立验收。

后续若利用本次 40 帧 acceptance 结果选择重置阈值、正则权重或其它超参数，就已将该集合用于开发，不能继续把它当作未经选择的最终独立验收。Planner 应先冻结诊断/验收分工和新的验证范围，保留失败臂；固定留出帧还须从 RGB 训练中排除，明确几何与颜色辅助信息的可用截止时间。静态地图面对动态内容本就存在表示限制，同一场景上的调参改善不能证明跨场景有效。

本轮只做了源码、计划、日志和 CSV 的静态复核、现有产物重算及导入检查，没有修改训练代码、没有重跑 ROS/GPU，也没有向 `paper_evidence.md` 写入新的通过结论。Planner 若接收本审查，先处理透明度/尺寸剪枝调度和 post-reset 固定留出验收，再决定是否安排正则、队列与离线导入的独立返工；在这些修订完成前，训练失效的诊断可以提交为“近乎全图坍塌已复现，重置/尺度剪枝耦合为优先归因候选”，不能提交为已完成的在线质量或泛化结论。

## E-S6-R3/T-OR 最新修改独立复审（2026-10-15）

本轮复核基准为 `39deb71` 的冻结计划、`eae9bfb` 的 T-OR-1 代码、`7caadbc` 的 T-OR-2/3 产物，以及最新 `plan.md` §12.8.21、选修法报告和 acceptance 重测报告。结论是：**T-OR-1、T-OR-2、T-OR-3、T-OR-4 可接受为已完成但有限定；训练坍塌修复达到窄范围阶段目标；Q1 和阶段 6 整体目标仍未达成。**

代码层面，`opacity_reset_value` 已参数化，`size_prune_from_iter` 已与透明度重置解耦，`prune_log.csv` 记录了三类剪枝、union 和 opacity 分位数，默认点数轨迹与旧基线一致。计划曾写“`size_prune_from_iter` 默认等于当前 `opacity_reset_interval`”，实现实际固定默认值 3000；这对 R3 的公共前提是必要的，但文案必须同步，否则用户只改 `--opacity_reset_interval` 时会误以为尺寸剪枝时点自动联动。200 iter 默认等价性实验没有执行任何 densify/prune/reset，不能单独证明新剪枝路径等价；该限制已在 Coder 报告中登记，当前只能把 CPU 掩膜等价测试和 620 iter smoke 作为补充证据。

T-OR-2 证明默认配置会在第 3100 次周期后发生严重坍塌，R1/R2/R3 均能避免大部分点被删除。它没有唯一确定机制：R2 与 R3 都解除坍塌，R1 则保留大量 opacity=0.01 的近透明点；`op_p50` 在剪枝后钉在重置上限 0.1，说明滑窗外点可能被冻结。R2 保留了这批点，却没有恢复其可见性或可优化性，因此“机制假设支持成立”应改为“与观测一致并获得支持性证据”。

选修法的判据 1 在看到 R0 两个结果后从点数比改成 post/pre PSNR 下降 5 dB。报告已披露这是事后修订，但这不能再作为严格预注册验收证据。R1 与 R2/R3 的排序贴近 0.5 dB 并列线，仅差 0.043 dB，post 组每个 seed 约 5 帧；R2 是按登记规则作出的工程选择，不能称统计上稳定的最优修法。长程 floater、跨场景表现和更大 post 样本均未验证。

T-OR-3 的 acceptance 重测足以确认 R2 消除了当前 Dynamic01 replay 配置中的 post-reset 低质量地板：pre 层几乎不变，post 层从约 6 dB 提升到 15–17 dB，iter 3100 点数比提高到 0.885/0.890，40 帧 masked 行和 seed 停止条件满足。它不能支持更宽的 Q1 结论：post 层只有 8/9 帧，两 seed 的 post 中位差 2.08 dB；prequential 每个 UID 只在首次选中时评测，不能测同一 UID 在重置前后的变化；`replay_holdout_cloud_mode=exclude` 只排除与评分帧同时刻的部分点云，剩余 bootstrap 点云的未来信息水位仍未完全隔离。

最新交付达到的阶段目标应表述为：“在 Dynamic01 离线 replay、5000 iter、当前滑窗配置下，定位并缓解第一个透明度重置后的地图坍塌；R2 使 acceptance post-reset 质量脱离约 6 dB 地板。”不能表述为训练方法已验证有效、在线动态质量已通过或 Q1 已通过。既有 live 开销对照仍为 `all_budgets_pass=false`，固定 UID 重复评测、冻结点长期影响、跨场景验证和未来辅助信息的严格隔离仍未完成。阶段 6 继续保持已关闭未通过，H6 不变，阶段 7/8 不解锁。

本轮只复核最新提交、配置、剪枝日志、三列 JSON、报告和静态测试记录，没有修改代码或 `plan.md`。

## Q1-R 与遗忘分层最新复审（2026-10-09）

审查基准为 `plan.md` §12.8.14–§12.8.17、Coder 提交 `7b5e6d3`、`3d0e1db`、`b238d19` 及全部新增原始产物。**固定有效域更正、覆盖率数字、开销超线登记和 F 分层“两个检查点均无结论”可以接受；Q1 仍未通过，遗忘因果归因仍未完成。** H6 维持 NOT PASSED，阶段 6 关闭未通过，阶段 7 不解锁，不入 `paper_evidence.md`。

**P1：F 仍是横截面相关，不是遗忘的直接测量。** 同一地图快照、统一统计量和两 seed 相同帧集合消除了部分比较混淆，但近/中/远层仍是不同物理帧，视角难度、遮挡、动态内容、纹理和训练曝光量未控制。远层较低可以由从未学好或场景难度解释，不能直接归因于遗忘；平层也不能证明没有遗忘。F 两检查点的样本不足应保留为“无结论”，不能通过放宽阈值凑出 F-1。

**P1：holdout 隔离仍未消除未来辅助信息。** human 只排除 142/2689 个点云，mdet 排除 2299/2689 个；其余点云仍是全时段一次性 bootstrap。human 隔离前后 dynamic 中位变化为 +0.136/+0.230 dB，报告的“全部小于0.2 dB”不准确；即便变化很小，也只能说明共时排除敏感性，不能证明未来初始化不是驱动因素。

**P1：M-detector 新坐标链仍未闭合。** FAST-LIVO2 的 world 点云已经由 IMU 位姿变换；新版 relay 又施加一次 IMU←LiDAR 外参。实际算式反例仍有 0.051088 m 相机坐标误差。新必填 `--fast-livo2-config` 也没有由 `s6_run_mdetector_replay.py` 透传，官方入口会直接 exit=2，旧 mask 产物不能证明修复已运行。

**P1：uid、源配对和输入边界仍有缺口。** uid verifier 只检查 probe 端 LiDAR 是否有限，不比较映射表的 LiDAR 值；人为将一行改错 100 秒仍得到 `complete=true`。原始 M-detector 流有 cloud_only=5077、78 个空标签且 77 个在内部；非法标签值会被静默转成 static，不能把集合交集称为完整身份证明。

**P1：覆盖率机制结论过强。** 新分析器的摄入顺序 reversal=0，不能覆盖首评选择顺序的 132/126 次倒退；停顿区间内仍有 32/41 个 train 帧后来被评测，因此“停顿期间每帧都被逐出”不成立。停顿是主要机制候选，114/113 个缺口仍需逐帧原因分类。

固定原始共同域的 r=15 结果复算一致：TP=307、FP=13、FN=4989、Recall=0.057968、IoU=0.057826；应称固定原始共同域，不能称所有指标分母恒定。human calibration 仍不是 acceptance，M-detector 982 个动态像素只分布在 90/427 帧。上述工程和负结果可以保留，但不能作为在线动态质量结论。

**决策建议**：先修 relay 变换重复、runner 参数透传、uid 两端值比较和非法标签处理，再统一报告/Plan 的撤回口径；随后重新冻结可识别遗忘量和信息水位。不要为了凑够近层 5 帧追加 GPU run，不要据旧 71.5% 或当前 F 形态安装 SAM/推进 acceptance。完整证据见 [research/archive/legacy/review_history.md §BT](review_history.md#bt-q1-r-返工与-t-s6-r3-f-分层诊断独立复审reviewer2026-10-09)。

本轮顺序/唯一性、F 分层和 mask selftest、十文件语法检查通过，并复算了隔离三列、固定域、覆盖率、源配对和坐标反例；未重跑 ROS/GPU。仅修改审查文档。

## E-S6-R3/G1 补充实验独立复审（2026-10-14）

审查基准是最新 `plan.md` §12.8.20.9–§12.8.20.14、实现提交 `61da92a`、结果提交 `846772d`、预注册 `docs/stage6/e_s6_r3_task_g1_supplement_prereg.md`、四个原始 run 和 `s6_g1s_summary.json`。代码 smoke、配置落盘和四个进程均可运行，但补充实验**不能按预注册验收，H-G1s 只能记为未通过/无结论，不能把它升级成在线方法有效性结论**。

代码层面，`ReplayCameraProvider.advance()` 正确返回新进入窗口帧的时间戳，`ReplayPointCloudProvider` 也确实把首帧之后的点云放入 pending 并按 `cloud_ts <= frame_ts` 消费；四个 `slam_cfg.json` 的开关与臂配置一致，日志显示 B 臂从 2 个 bootstrap 点云开始、A 臂一次性读取 626 个点云。这里有两个需要修正的实现风险。第一，预注册声称复用了 `_neighbourhood_novel_mask` 的 3×3×3 语义，但实际 `ReplayPointCloudProvider._simple_deduplicate()` 只比较同一量化体素（`replay_bridge.py:680–707`），与主路径邻域去重不等价；因此 B 臂改变的不只是时间摄入策略，还改变了去重规则和点保留集合。第二，`advance()` 在取得 pending 列表后先从队列移除，再执行采样、锁内快照和 `extend_xyz()`；中途异常会丢失这一批点云，且没有失败计数、重试或非零退出。测试只覆盖了正常路径，未覆盖空点云、NaN 时间戳、扩容异常、非单调相机时间和点云时间戳倒退。另一个边界是 `first_camera_ts` 来自 `_all_cameras[0]`，而真正进入训练窗口还要经过 test holdout/pose filter；因此“首帧前 bootstrap”只是相对全量回放的时间切分，并不等于严格的观测可用性边界。

方法论层面的主要问题更严重。预注册要求每个 run 的 iter1000 测试帧数至少 8，但四个 run 都只有 6 帧；报告已经承认这一失败，却仍计算均值 ΔPSNR 并写出“假设被拒绝”。在实际结果中两对使用同一 6 帧集合，ΔPSNR 为 −0.307 和 −0.058 dB，平均 −0.183 dB，仅比 −0.171 dB 守卫差 0.012 dB，远小于该样本量和单 seed 设计能支持的精度。因此质量结果应为“预注册有效性失败后的描述性负结果”，不能作为可靠拒绝证据。

更关键的是，A/B 不是单因素对照。A 臂把全时间段 626 个点云（1,777,191 原始点、72,356 采样点）在训练前一次性 bootstrap；B 臂只用首帧前 2 个点云（1,841 原始点、533 采样点），后续逐帧加入。两臂从初始化地图、初始高斯数、优化器状态、点云采样批次和地图增长时点都不同；B 臂还因 `_simple_deduplicate()` 的弱化语义得到约 136.7K 高斯，A 臂约 109K。B 慢约 43–48% 很可能主要来自高斯数、反向传播和 `extend_xyz` 扩容次数增加，而不是“序贯摄入”本身；同理 B 的 −0.183 dB 不能区分因果摄入时序、初始化信息量、去重差异、采样随机性或地图规模。实验没有固定同一最终点集、同一 bootstrap 预算或同一地图大小的对照，也没有报告每次扩容失败/丢弃/点数轨迹的可比统计。

存在明确的时间泄漏/评估偏差风险。B 臂在 `advance()` 中按新训练帧时间戳把同一时刻及此前点云加入地图；随后该帧会被加入训练窗口，并在 iter1000 的 test 评估中使用。虽然这比全时段预加载更接近序贯，但测试帧的点云在其后续训练帧进入时可能已经进入地图，且 held-out 只是在窗口中不训练 RGB，不是对几何或颜色信息的独立留出。A 臂则直接把未来点云作为初始化辅助信息。两臂因此比较的是两种信息水位，而不是单纯“是否逐帧摄入”。报告没有对每个测试 uid 的最后训练时间、对应点云摄入截止时间和首次评估时地图 epoch 做审计，不能声称 held-out PSNR 验证了未来预测或在线泛化。

计划与报告的“拒绝”措辞需要降级。可接受的窄结论是：在 `output/s6/r3q0_run001/replay`、50 帧、单 seed、6 帧 test、当前采样和两种不同去重/初始化语义下，序贯臂观察到更高点数、更慢迭代和略低 iter1000 PSNR；预注册质量门槛因测试帧数不足未满足，速度差异也未隔离高斯规模与扩容工作量。不能据此把 `--freeze_map_after_bootstrap` 作为已验证的默认方法，也不能把 live 路径或完整在线系统外推。建议先修复 B/A 的去重语义和共同初始化/点数预算，再按预注册要求生成至少 8 个独立且严格定义的 held-out 帧，记录逐帧信息水位、地图 epoch、点云摄入/丢弃/异常，并把最终结论标为“未通过验收/无因果结论”。H6、阶段 6 和阶段 7状态不应因此改变；本轮不写入 `paper_evidence.md`。

本轮复核了实现 diff、四份配置与原始日志、`eval_log_full.csv`、点云/关键帧时间范围和预注册门槛；未重跑 ROS/GPU。

## Q1-R 之前的审查

Q1 原始交付与 B-1/B-2/B-3 的历史裁定见 [research/archive/legacy/review_history.md §BS](review_history.md#bs-e-s6-r3-q1-最新交付独立复审reviewer2026-10-08)，Q0 W1–W4 见 §BQ。旧的 smoke、未安装 M-detector 等状态已被后续交付覆盖。

## 仍有效的历史边界

速度侧最新有效定位为O4b的 `prep_zeros_alloc_ms` 调用区间，具体allocator/设备等待/调度机制尚未隔离，buffer reuse收益未验证；不能继续把旧host optimizer残差当成主要耗时。见 [research/archive/legacy/review_history.md §BO](review_history.md#bo-e-s6-r2-task-o4b-调用级归因复审reviewer2026-09-30)。阶段三优化运行17.1/17.2 FPS低于18 FPS目标的负结果仍有效，阶段状态不因Q1改变。

## Q0 W1–W4 返工复审（2026-10-07）

W1–W4已接受，旧候选split错位及量化时间称exact等阻塞已由返工覆盖，详见review_history.md §BQ。固定manifest只支持受限后端诊断；calibration与acceptance分离、外部标签和unknown独立报告的要求仍有效。候选脚本CPU-only环境说明不准确的问题见该节P2，不影响已生成产物。

## Q1 序贯评测实现复审（2026-10-07）

历史实现审查见review_history.md §BR。旧B-1/B-2及“尚无正式run、未安装M-detector”的状态由本轮覆盖，当前裁定以2026-10-08和§BS为准。

## 现行方法论底线

代码交付、实验成功和因果假设验证分别判定。必须登记初始化/摄入信息来源、物理帧集合、时间顺序、训练预算、标签有效域、统计分母和配置偏差；共有数据泄漏不会因多seed结果接近而消失。历史性能归因与已关闭返工只按review_history对应章节追溯，不自动恢复为当前阻塞。

## GS-S1 独立审查（2026-10-30，只读 CPU）

完整裁定与定点关闭见 [docs/stage6/gs_service_s1_review.md](../../../docs/stage6/gs_service_s1_review.md)。定点关闭结论：修订关闭了实际口径问题，`check_revision.py` 17 项 PASS。40 对生产 ATS 与 7 个训练侧相机的数据链可采信；主点 cx/cy 未编码进投影是训练与评测共有的模型误差，影响未量化，也不能因两侧一致而排除。纯 4.40/2.77 px 平移的 GT PSNR 约 18.59 dB 只是图像平移敏感性测量，不是可达上界，不能解释或扣减 14.58 dB，也不能单独决定性能与几何优先级。原"同 checkpoint 配对渲染"撤回：`service_runtime_r1` 旧 139.2 s 终点 attempt（`attempt_20261023T073003Z`）无 checkpoint 或 PNG。GS-Q1 新失败 attempt 另存有诊断 checkpoint `terminal_000456.pth`（131.110 s，38,931 Gaussians，仅 36/40 诊断，非固定 40 终点），两者不可混用。服务侧 skip 循环 59.21 s 不能全部归于门控；投影收益数字撤回为算术记录。`drop_depth_continue_rgb` 的 `dynamic_order_live` 路径仅在该组合开启时适用，N0 未开启，候选保持未定。下一方向：用户已选 CPU 主点投影支持核实，不安排渲染或训练。

## GS-S4 独立审查（2026-10-31，只读 CPU）

完整裁定见 [docs/stage6/gs_service_s4_review.md](../../../docs/stage6/gs_service_s4_review.md)，复算证据见 `docs/stage6/gs_service_s4_review_evidence/recompute.json`。主运行 141012Z 独立复算：RGB 同步/出队/准入在 [0,135) 的 5 s 桶均非空，**目标一通过**；W 内 2270 有效完成 / 154.627 s = **14.68 iter/s，目标二通过**；接收→首更 374/376 = 99.47%。主运行配置（exact=True、无 `--loop_dedup`、lockfree=False、R4 开启、预算）与 argv/cfg 一致。

需修正（不阻断主运行结论）：持锁计时用墙钟 `time.time()` 而非 monotonic；NVML 计数含异常查询；`train_slam.py` 主运行字节缺证（仅 hash）；其余“与主运行相同”的文件仅 mtime 推断；包级 `prepare.json` 的 bag index 与 stop gate 记录与实际 argv 不一致。

探针：共四次 attempt，141850Z 与 141916Z 超出授权（前者为 `ready_monotonic_ns` 代码缺陷），后两次不得用于验收、速度上限或分支。~~同前缀对照探针 882 iter 不快于主运行 956 iter~~（2026-10-31 修正：该性能比较与推断已撤销，超额探针不作速度对照）。R4 关闭与 lockfree 同时变化，不能说明瓶颈是否在锁。按 §12.8.45 第一行，主运行条件已满足，由 Planner 激活 GS-Q3；本审查未触发或阻止任何分支。

## GS-B7 独立四项审查（2026-11-03，Claude Sonnet 5.5，只读）

完整裁定见 [docs/stage6/gs_host_b7_review.md](../../../docs/stage6/gs_host_b7_review.md)。本栏接替 Haiku 在 15 min 内超时无产物的委托（超时本身不推断代码正确或错误）。裁定：**B7 诊断可采信，默认 OFF 源码可接受，`b7_defer_readbacks` 候选不可运行、不得进入验收**。

四项分开裁定：（1）**数值复算通过**——从原始 200 行 CSV 重算 cycle 63.332393、select_lock 17.100320、r4 exclusive 11.498445、digest 10.463052、other 14.172522、GPU 5.920433/17.334233 等与报告逐项一致；逐行恒等式 `cycle−Σ(9类+other)=r4_ms` 成立，故 `other` 是按定义减出的残差（`utils/b7_profile.py:171`），只能支撑“分类不完备”，不能支撑“其内部存在可回收开销”。账本 join 200/200 复算锁等待 14.9673、请求→提交 46.2339、提交→完成 11.9654 一致；0.2·T 换算 12.666479/15.625 ms 正确。（2）**OFF 等价**——baseline diff 逐行核对，OFF 下 profiler/defer/渲染计时/摘要钩子全部短路，EMA 与可见点 `.item()` 仍在原位；通过。新增硬依赖 `from utils.b7_profile import ...` 属默认路径新增失败模式，登记不阻断。**候选分支有实际阻断**：`train_slam.py:5963` 在 `iteration % 10 == 0` 的公共日志块对 `dynamic_mask_abs_threshold` 调 `.item()`，而 ON 时该名在 5225 已是 Python float，首次日志周期即 `AttributeError`；同段 5969 的 `float(visible_ratio)` 亦会因 `None` 崩。故微测试 11 项逐量失败之外，该开关在主循环中根本跑不起来，“等价未通过”应升级为“不可运行”。（3）**数据泄漏**——B7 无任何 PSNR/质量产物、日志无评测行，未把 formal 参照当实测；`last_train` 源进度 [105.11,139.92] 与 profile 窗口不相交。既有事实需标注：fixed40 有 17 帧源进度 <60 s，位于训练流内，是 Q4 冻结口径而非本轮泄漏。（4）**分母通过**——200/200 尝试 iteration 341–540 连续无重复，与账本六类事件按 iteration 一对一、`in_window=true`，完成证据为 `cuda_event_synchronize`/`torch_cuda_synchronize` 而非自报计数；`cycle_mono` 与账本请求同为负偏移（−2.137 ms 均值），同窗口配对成立。澄清：窗口 200 次仅覆盖 21 个相机 occurrence（单相机最多 13 次），不是帧吞吐，不能直接对 25% 门。

未测/未知：`other` 构成、C++ workspace、锁持锁逐次配对、正式规模行为；均维持报告分层，不扩测试矩阵。仅报告澄清项：`profile_categories.csv` 的 `optimizer`/`r4` 行混存全跨度与 exclusive 分位数；select_lock 的 2.133 ms 为相减派生。未跑 GPU、未联网、未改实现/原始数据/plan、未提交；P3 未被证伪，B8 仍待用户审批。

## GS-B9 独立四项审查（2026-11-03，Claude Code Haiku 5.5，safe-mode，只读 CPU）

完整裁定见 [docs/stage6/gs_host_b9_review.md](../../../docs/stage6/gs_host_b9_review.md)，逐项复算见 `output/s6/gs_host_b9/review/b9_recompute.json`（含 W 窗口/分子、速度、规模、质量、身份 join、全量 cfg 差、densify/reset/merge、源码同源）。范围严格限于数值复算、OFF 等价/复用、数据泄漏、分母四项；不审旧阶段、不扩测试矩阵。

结论：**速度通过、规模通过、质量未通过，三类逐 seed 全满足不成立**，不登记可用高速候选，B1 与生产默认不变；35%/12–17 万/四项质量门未改。

（1）**数值复算通过**。从四臂原始 `events.jsonl` 独立实现 common 完成定义重算 W=ready+5 s→min(deadline,run_end,measurement_stop)：seed0 ON 2982/154.629033 s=19.284865、OFF 1954/154.551930=12.643000（+52.5339%）；seed1 ON 2952/154.611375=19.093033、OFF 1948/154.643823=12.596688（+51.5718%）。均过 35% 门。质量从 `per_image.csv` 逐图配对重算，8 个 Δ 与报告一致：seed0 fixed40 −0.181877/−0.016129（SSIM 超 −0.010494 门）、末段98 −0.504764/−0.016300；seed1 fixed40 −0.948294/−0.045332（双超门）、末段98 −0.875483/−0.037280（两者门内）；尾43 均诊断门内；无正门收益。规模 135,519/124,358（iter 3089/3058）在 120k–170k。逐图 PSNR 与 `sse/n` 换算零误差，度量链自洽。

（2）**OFF 等价/复用成立**。两 seed ON/OFF `runtime_source_sha.json` 11 文件哈希、`repo_root`、`pythonpath`、`import_resolution` 全同，ON 训练源为 B8 冻结副本且未改；`slam_cfg.json` 全量扁平比对，实质差异只有 `b8_unlock_lockfree_r4`、`b8_light_r4_audit`、`lockfree_dedup`、`densification_interval 100→160`，其余为运行路径/run_id；预算、bag sha、goal 与 GPU 一致。OFF 文件 mtime 均早于本轮，未重跑未改写。据此只新增 2 次 ON、跨轮复用 B8 同 seed OFF，符合 §12.8.58 优先路线，不是同轮四跑。收窄：两轮相隔约 20 h，主机负载未受控，35% 的超额部分不能全归于三开关+间隔。

（3）**无训练泄漏**。按 `accept_train`/`accept_test` 原始事件经 `occurrence_id→rgb_received.source_time` join 冻结清单：四臂 fixed40∩train=0、∩test=25，末段98∩train=3、∩test=0；`run_accepted=True` 仅为 25 test+3 固定 train 参考=28，不表示训练参与。四臂 138 个评测身份键集合相同，40/98 与清单逐条相同且互斥，未按 ON 效果重选；`rgb_received` 2797 条 source_time 无重复。

（4）**分母通过**。四臂 accept_train 均 82、W 内 79、0 更新帧 0；每帧 common 更新均值 37.463/24.793/37.085/24.732、中位 35/21/34/20.5、极值 11–128/5–110/12–128/5–111，与报告 §8 一致；源覆盖同 0.704–138.831 s。ON `step_token` 无重复（3072/3041），未用循环或 tqdm 数冒充完成。OFF 1954/1948（W 内 credited，`changed=True`）与 B8 已审一致；三层计数须分开引用：W 内 credited 1954/1948（rate 分子）、全程 credited `changed=True` 2033/2028（含 W 外）、strict receipt 总 2048/2043（= 全程 credited + 15 次 `no_parameter_change` 的 `changed=False`/`effective_gradient=false`，**不是** `changed=True` 计数，不进 rate 分子）。

未测/无证据：light 下逐步参数 byte 变化未验证（`parameter_change_verified=false`、`changed=None`）；未对 OFF 做事件回放；未做二轮主机负载等价性核对；质量退化根因未定位，点数/拓扑与 Δ 的相关性本轮零剖面。报告澄清项（不阻断、不改结论）：§5 应补"全程分子另计"与 `window_complete=false`（finish=measurement_stop，非 155 s 外推）脚注；OFF 三个计数的角色应显式标注；seed0 ON 少 1 个 `accept_test` 帧（非 40/98 身份）未见说明。未跑 GPU、未训练/渲染、未新增 hash、未改 plan/实现/原始数据/paper_evidence、未 Git、未另派代理、未启动下一轮。

## GS-B10 独立四项审查（2026-11-03，Claude Code Haiku 5.5，只读 CPU）

完整裁定见 [docs/stage6/gs_host_b10_review.md](../../../docs/stage6/gs_host_b10_review.md)，独立复算见 `output/s6/gs_host_b10/review/b10_recompute.json`（从原始 `r4/events.jsonl`/`per_image.csv`/`prune_log.csv`/`pair_live.jsonl` 流式重算，未取值于 `b10_analysis.json`）。本栏接替 Haiku 会话在上轮 ECONNRESET 前已完成的原始事件/质量/同源/身份/预算核对，不重开审查。

结论：**速度与规模通过、质量 seed1 未过，三类逐 seed 全过不成立** → 不登记高速工作基线、B1 与生产默认不变、不启动 B11/P1；35% / 12–18 万 / 四项 2s 门均未改。

四项分裁：（1）**数值复算通过**。独立实现 common 完成定义重算 W=ready+5 s→min(deadline,run_end,measurement_stop)：seed0 ON 2928/154.609905=18.937985、OFF 1954/154.551930=12.643000（+49.790%）；seed1 ON 2917/154.623801=18.865142、OFF 1948/154.643823=12.596688（+49.763%）。8 个质量 Δ 逐位复现：seed0 fixed40 −0.027438/−0.008286、末段98 +0.394371/+0.003640；seed1 fixed40 −0.285138/**−0.016456**（超 −0.010494 门）、末段98 +0.345839/+0.004415；尾43 均诊断门内，无正门收益。规模 160,460/161,930（iter 3033/3025）在 120k–180k。两 ON `window_complete=false`、finish=measurement_stop，与 `min(...)` 一致，未外推 160 s。（2）**OFF 同源复用通过**。两 seed `runtime_source_sha.json` 11 文件与 B8/B9 全同、`repo_root`=B8 冻结副本；`slam_cfg.json` 261 键全量比对，非路径差异恰为 6 项（两 B8 开关、lockfree、interval 100→160、reset/size 3000→4800），报告"完整非路径 diff"成立；正式 argv 三键各一次且无后置覆盖（`train_slam.py:5555/5584`）；OFF `per_image.csv`/`run_result.json` mtime 早于本轮、attempt 路径与 `b8_analysis.json` 一致 → 未重跑未改写。跨轮约 23 h 环境差不可归于配置。（3）**数据泄漏通过**。`occurrence_id→rgb_received.source_time→pair_live` 图像 md5 三级 join，两 ON 与两 OFF 一致：fixed40∩accept_train=**0**、∩accept_test=25；末段98∩train=3（冻结设计）、∩test=0；`run_accepted=True` 的 28 = 25 test + 3 固定 train 参考，不等于训练参与。40/98 在 md5 与 md5+source_time 两层均零交叠，未按 ON 效果重选。（4）**分母/预算通过**。两 ON accept_train=82、W 内 79、0 更新帧 0；全程 mean 36.793/36.695、median 35/34、min 11；末段[105,140) 实际 19 train 帧 mean 19.526、median 19、min 11（不是固定 98 集合）；OFF 末段 median 8/mean 8.37/8.26。3017/3009 `step_token` 唯一无重复，未以循环次数或全程计数除 W 冒充吞吐。OFF 三层计数分开引用：W credited 1954/1948、全程 `changed=True` 2033/2028、receipt 总 2048/2043（+15 次 `no_parameter_change`，不进 rate 分子）。

**报告必须收窄（不改数值与门）**：①两 ON 终点 raw iter **3033/3025 已超过 3000**，"未发生 reset"是因配置 4800，不能写成 raw 步未到 3000；②"尚未到 3040"≠"已实测 3040 尺寸剪枝反事实"，本轮从未观测该节点，B9 的 3040 行（opacity 46,294/world 30,936、n_after 126,889）仅作对照；③"无维护"仅指两处定时节点，densify 内常规 opacity 剪枝（5.6k–12.6k/次）与 3 次 merge（removed 10 万量级）照常；④未跨 4800（距 1767/1775 步），不能外推"可永久移除"；⑤B10−B9 的 +0.154/+0.663 dB 为跨轮参照，不可归因维护延后；⑥light 审计 `parameter_change_verified=false`，不证明 byte 变化。

未核实：seed1 fixed40 SSIM 退化根因、4800 实际事件、逐步 byte 变化、跨轮主机负载等价性、端点点数差与质量差关联（本轮零剖析）。未跑 GPU/训练/渲染、未新增 hash/profile、未改 plan/源码/原始数据/paper_evidence/B8·B9 报告、未 Git、未派代理、未启动下一轮。

## GS-A1 独立审查（2026-11-04，Claude Code Haiku，只读 CPU）

完整裁定见 [docs/stage_sota/gs_a1_review.md](../../../docs/stage_sota/gs_a1_review.md)，复算证据在 `output/stage_sota/gs_a1/review/`。

结论：**数值表可采信，三口径 20/21 dB 门均未通过，无突破登记。** 从原始逐图 CSV 复算的 12 个步 3000 读数与报告一致（≤1e-4 dB），分母 394/40/98 正确（每图 230400 为 RGB 标量元素数，像素数 76800），B0 复用的 25 步证据与代码同构判断成立但不等于 3000 步等价。

需修正的表述（文档级，不需重训）：①未满足 plan 的 3000 有效 GS 更新（实际 3000 循环 / 2991 更新，未超循环预算），本轮不补跑、不追溯重定义预算；②L 的平均 xyz LR 约为 B0 的 1/2.6，L 结论为混合因素、不可归因于几何解锁；③逐图区间未建立图像相关性或跨 seed 随机性，仅作描述，不称显著或稳定，SL 的 SSIM 观测为 train +0.020、fixed40 +0.004；④P 的 +0.087 dB 未分解平移/旋转，先验几乎无作用，旋转 FD 噪声使 δθ 方向不可解释；⑤视觉上 ord003/ord028 无边缘或纹理恢复，ord034 的 SL 有彩色伪影；⑥预算表须列出 25 步探针与失败探针。

未做：GPU、重训、3000 步 B0 重跑、seed 重复、ord015/ord033 逐张视觉核对。未改 plan.md 或实现，未 commit。

## GS-A2 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU）

完整裁定见 [docs/stage_sota/gs_a2_review.md](../../../docs/stage_sota/gs_a2_review.md)，独立复算证据在 `output/stage_sota/gs_a2/review/recompute_a2.json` 及脚本 `recompute_a2.py`、拼图 `contact_sheet_fixed40_person_masks.png`、`contact_sheet_worst5_cross_arm.png`。本栏接替 Claude Code 服务网络中断期间的独审委托，原 Claude 独审均未落盘，不存在已有独审通过。只读 CPU，零 CUDA、零训练、零渲染、未改 plan/代码/数据。

结论：**数值复算与分母服务通过，OFF干预与泄漏时钟受限；S 登记为单 seed 待重复候选（不晋级生产），M 未达门槛，MF 因上下文时序错配导致源过滤欠执行、方向待定。**

四项分开裁定：
（1）**数值复算通过**。从 `results/{C,S,M,MF}/per_image.csv` 全量重算：fixed40 框外 PSNR 依次为 C 17.216592, S 18.484998, M 17.530648, MF 17.365586；全图依次为 16.580385, 17.669208, 16.449038, 16.186247；S−C 框外 +1.268406 dB/+0.049136 SSIM（35/40 更好），全图 +1.088823 dB；末段 98 框外 +1.226636 dB/+0.038831 SSIM；M−C 框外 +0.314056 dB，但 SSIM 仅 +0.001122（未过 +0.005 门），全图 -0.131347 dB；MF−M 框外 -0.165062 dB（原报告正文误标的 +0.149 实际为 MF−C），末段 98 框外 -0.207823 dB。全图标量数 230,400 恒等，背景像素数与分母对齐；`_masked_ssim` 确系在未置零图像上计算 11×11 高斯 valid conv 后仅取背景窗口均值，未采用人区置零全图算。
（2）**OFF与干预受限**。C 训练命令与 B11 对齐且无 A2 开关；S 仅出生尺度 ≤0.15m 与 step 后原地写入 ≤0.25m（未清 Adam 矩）；M 仅 lossmask；MF 仅加点过滤。但跨臂源码版本非逐字节一致（C 用 `f7232c01`，S/M/MF 用 `41f5889b` 扩大摘要写入）；M 首个 attempt 因 CUDA tensor 转 numpy 崩溃后修复重跑；开关 OFF 不等价于完全同二进制。
（3）**泄漏与时钟受限**。四臂 236 帧 test 更新均为 0，训练 mask 仅用到达 train 与当前 map，无未来图或 test 泄漏。但 MF 源过滤 3,343 个点云仅 18 个取得 dt≤0.1s 上下文（仅拒 398 点，0.008%）；根因为训练循环按滑窗/回放抽样陈旧帧发布时间戳，与实时到达点云产生秒级错配。该机制严重欠激活，不能凭 398 点证伪或证成源过滤。
（4）**分母与服务通过**。原始 `events.jsonl` 重算 W 窗口（ready+5s 至 finish）：C 2940/154.621s=19.014275 iter/s, S 2878/154.623s=18.613073, M 2975/154.627s=19.239864, MF 2967/154.637s=19.186890；S/C=0.9789（-2.1%）。全臂 light 审计（`parameter_change_verified=false`），不证明逐字节参数变更；中位 fps 不作合同替换。318 accepted = 82 train + 236 test，更新 train 各 82/82（四臂并集 84）；3079 mask 记录系 82 帧重访（触发率 94.09%）。

视觉核验与补齐交付：
- 40 图 GT 人物排除框中 16 图检测到人体，24 图无检测；YOLO 矩形框+5px 属保守排除，非精确贴合，背景仍含未检出人体与网后物体，不可冒充精确静态 GT。
- Coder 已在 `output/stage_sota/gs_a2/results/fixed_c_worst5/` 补齐 C 固定 worst 5（ord 09, 08, 23, 22, 21）全臂对比（20 次原 ckpt 推理渲染耗时 0.359s，零新训练/零改 CSV），原 4 张跨臂缺口已闭合。撤回此前“需下一轮GPU才能补图”的角色限制表述。
- 视觉核验支持事实：S 在 ord 09/08 上明确恢复了网后货架、纸箱及门框的矩形轮廓，消除了 C 的大面积漫雾与浮空暗斑；在 ord 21/22/23 上工作台立柱/横梁、工具、梯架及网眼纹理界限更收紧，地面大片污斑减少。但尺度硬限使大盘碎化为紧密马赛克，在跳变边缘产生高频碎斑，走动区域残留鬼影轮廓，且在 S 最差图（ord 26/28）可见硬接缝与褐色悬浮色斑。最差 5 图静态恢复与 +1.27 dB 吻合，但不支撑全场景高保真外推。

未测/下一轮界限：多 seed 稳健性、色斑消融、点云与相机历史时序对齐重构；均需下一轮 GPU 边界执行。未改 plan/实现/原始数据，未 Git commit。


## GS-A3 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU）

完整裁定见 [docs/stage_sota/gs_a3_review.md](../../../docs/stage_sota/gs_a3_review.md)，独立复算证据在 `output/stage_sota/gs_a3/review/independent_recompute.json`。本栏在 Claude 服务中断期间由用户临时授权审查，Claude 恢复后再切回。只读 CPU，零 CUDA、零训练、零渲染、未改 plan/代码/原始数据、未 commit/push、无新 hash 矩阵，未另派代理。

结论：**数值算术可比通过但语义受限，功能实现受限，时钟队列受限，协议与预算违规。主验收判定全面 FAIL，S1 效应量不足，MF 掩膜过宽致末段观测下降，源过滤因点云消费严重积压击穿 2s 队列彻底失效（2.70% 匹配、0 拒点）；首 C1 attempt 优化 11 步后重跑违反预算合同。**

四项分开裁定：
（1）**数值复算受限通过 (PASS with limitations)**。从原始 `results/{C1,S1,MF}/per_image.csv` 逐图独立重算（全精度与报告逐位一致）：fixed40 框外 PSNR 依次为 C1 17.8413 dB, S1 18.1815 dB, MF 18.4269 dB；SSIM 依次为 0.57845, 0.59356, 0.59296。S1−C1 框外 +0.3402 ± 0.1965 dB / +0.01511 ± 0.00628 SSIM（胜 23/40、27/40），远未达标（目标 >+1.0 dB / >+0.03）；MF−S1 fixed40 框外 +0.2455 ± 0.1823 dB，但 SSIM −0.00061 ± 0.00490 未达标（目标 ≥+0.005）；末段 98 帧 MF−S1 框外 −0.2607 ± 0.0945 dB / −0.01860 ± 0.00355 SSIM，全图 −0.8280 dB / −0.02440 SSIM，末段观测全面下降。此“数值 PASS”严格限定为 CSV 算术与同 A2 实际算子同口径可比，所附 `± SE` 仅为逐图配对差样本标准误的描述性统计，不作独立帧显著性/跨 seed 证明；SSIM 原整窗背景语义合同受限（见实现项），不要追溯重定义为完整合规；本轮保留原数字不补 GPU，该限制不改变总体 FAIL。分母澄清：MF 掩膜在触发帧均值 19.37%（中位 17.26%，72.46% 帧 >8%），在全部 2570 步中均值 9.11%（含 1361 步 hit_empty 恒 0）；触发帧严重超出 2–8% 目标，框内大量挖空静态背景，不能混淆分母宣称“全帧仅占 9.11%”。
（2）**功能实现受限 (RESTRICTED)**。C1 默认 OFF 参数核验无误；S1 在同一锁内执行截断与动量清零，2863 步 step 命中 66,324 行 / 69,862 轴，清零 69,779 轴 `exp_avg`，清零后 `adam_nonzero_after` 恒为 0，`exp_avg_sq` 与 `step` 保持恒定；终点 checkpoint 0 轴 >0.25m（C1 为 51,769 轴 >0.25m，最大 21.13m）。但出生侧 ≤0.15m 仅记录裁剪前（max 17.896m），无出生后快照直接观测。S1 在本配置单 seed 观测正向，但包含动量清零复合干预，非 A2 S 纯跨 seed 复验，不能判断 moment 清零是否有效。MF 框外掩膜恒为 0、无框恒为 0；已核实 SSIM actual `_masked_ssim` 采用 11×11 valid 卷积 + `background[5:-5]` 中心判定；原背景 mask 是人框先膨胀 5px。故 11×11 窗口确实避开原始人框，但不等于整窗落在“已经膨胀人框以外”的冻结背景域。原整窗背景语义合同受限，不要追溯重定义为完整合规；本轮保留原数字不补 GPU，该限制不改变总体失败。
（3）**时钟与队列受限 (RESTRICTED)**。观测队列在准入限频/采样前接收非 test/fixed40 视图，并维护双水位。但 MF 源过滤 2,740 个点云中仅 74 云匹配（2.70%），render 0 次，拒点 0。**受支持的因果链仅有点云消费严重积压击穿 2s 淘汰链**：点云消费滞后随时间从 0.49s 恶化至 28.59s（终点仅处理到 111s 进度，而相机已收齐 140s）；队列硬编码 2s 淘汰，滞后 >2s 后对应相机帧早已被移出队列；`nearest()` 退化返回队列最旧残留帧导致 `dt` 被迫等于滞后量（0.3s~28.6s），全部超 0.1s 门被拒（2,589 云）；唯一未滞后的前 187 云中，前 76 云预热放行，后 74 云刚好处于空走廊无人物检测时段（22 帧 YOLO `boxes: []`），按规则无框直接放行。待人物出现时点云已严重滞后，源过滤形同虚设。**若采样、体素化或锁等待的具体耗时未单独隔离测量，不能称其各自已证明为独立根因**（仅能确证整链消费严重积压属实）。MF 与 S1 差异绝不能归因于源过滤。
（4）**协议与预算违规 (VIOLATION)**。首 C1 attempt `20261105T115947Z_c1` 正常完成了 11 步迭代优化并落盘 `terminal_000011.pth`，随后因 CLI 外部连接重置终止；紧接着重新启动 `c1_rerun` 从零重跑。明确违反 plan §15 / A3-10 "已优化失败不重跑" 合同，本轮实际存在 **4 次有优化 attempt**，不得隐瞒首跑或称“预算全通过”。MF `20261105T122130Z_mf_rerun` 训练完成后 wrapper 被外部重置杀死，`run_result.json` 缺失，exit code 未观测（标记 null）；MF 的 R4 W 窗口为 136.143s（141.15s after ready），因 bag 发布结束（140.5s）后通信中断提前终止，比 C1/S1（154.6s）缩短约 18s 服务窗保留，不能视作等同完成。Test 帧更新均为 0，无数据泄漏。

视觉核验（8 帧 fixed）：S1 抑制了大尺度浮空片，但背景仍有涂抹；MF 在 ord 08/09/20/23 改善明显，但在 ord 21/22/26/28 出现明显局部伪影与失真（ord21 |MF-GT|=27.24 vs |S1-GT|=19.80，max |MF-S1| 达 198.0）。`mask_samples.jpg` 证实框内大面积墙面/地面被误伤。不能判定 ghosting 一致减少。
裁定：GS-A3 主验收未通过，不升级生产，禁止补跑、补 GPU 或擅改代码。


## GS-A4 独立四项审查（2026-11-06，临时代权：agy Gemini 3.8 Flash，只读 CPU）

完整裁定见 [docs/stage_sota/gs_a4_review.md](../../../docs/stage_sota/gs_a4_review.md)，独立复算证据在 `output/stage_sota/gs_a4/review/`（`independent_recompute.json`、`metric_recompute.json`、`conservation_analysis.json`）。本栏在 Claude 服务故障期由用户临时授权审查，只读 CPU，零 CUDA、零训练、零渲染、未改 plan/代码/原始日志、未 commit/push、无新 hash 矩阵，未另派代理。

结论：**数值算术可比通过但语义受限，功能实现受限，实时因果受限未核，协议与合同违规。主验收判定全面 FAIL：批量消费（Q0）与入队快照（F0）未能消除点云消费滞后（运行期 lag p50 仍高达 20.6–22.1s，停机排空 1.6–1.7s，超 0.5s 门），队列丢弃率高达 36%–38% 严重违反“默认不丢云”合同；F0 快照有效门虽然激活（236 次渲染、16,209 点真实拒止），但 dt≤0.1s 匹配率仅 20.4%（门槛 >80%），框外 PSNR 仅微增 +0.0245 dB、严格 SSIM 仅 +0.0023，净化门全部落空；Q0 运行期就地修改源码并惰性加载新代码，违反运行期代码冻结合同。严禁升级生产默认，严禁第 4 臂补跑、擅改代码或追加 GPU。**

四项分开裁定：
（1）**数值复算通过/受限 (PASS with limitations)**。从原始 `runs/{M0,Q0,F0}/results/<arm>/per_image.csv` 逐图独立重算（全精度逐位一致）：fixed40 框外 PSNR 依次为 M0 18.5246 dB, Q0 18.6653 dB, F0 18.6899 dB；strict SSIM 依次为 0.60445, 0.60035, 0.60263。Q0−M0 框外 +0.1407 ± 0.1774 dB（胜 21/40），strict SSIM −0.0041 ± 0.0063；F0−Q0 框外仅 **+0.0245 ± 0.0947 dB**（胜 26/40，未达 ≥+0.2 dB），strict SSIM 仅 **+0.0023 ± 0.0037**（胜 26/40，未达 ≥+0.005）。末段 98 帧 F0−Q0 框外 +0.0477 dB / +0.00135 SSIM，但全图 PSNR −0.0462 dB、人物域 pooled −0.023 dB，末段发生混合退化。Person-16 与 A2 冻结 16 身份 MD5 逐一精确对齐（无偷重选/重排）；澄清 08/09 专项：YOLO 检出有效人框（4004/4324 像素），报告称“漏框”系承袭旧描述之误，实测两帧大幅下降 3.9/1.7 dB 系全域涂抹所致，Person-16 实际含 08/09（pooled PSNR 11.38/11.48/11.57 dB），非完全动态真值。`strict SSIM` 经背景腐蚀 5px + valid11 中心，恢复整窗背景语义（分母 63,013 像素）；legacy 为旧口径参照（分母 63,926 像素）。数值 PASS 仅限算术与可比性，不作独立帧显著性证明。
（2）**功能实现受限 (RESTRICTED)**。默认 OFF 成立；S1 截断轴（7.2万–12.0万轴）清零 `exp_avg` 且 `exp_avg_sq`/`step` 严格不变通过；K8 批处理最老优先、统一体素与 exact-vectorized 增量复核属实；F0 逐子云快照与源过滤在合批前执行，同时刻共享渲染缓存而非跨时刻共用 mask 属实。但运行期修改源码并惰性加载新代码，实现受限。
（3）**实时因果受限/未核 (RESTRICTED / UNVERIFIED)**。入队前快照仅用已到达非 test/fixed40 相机数值快照（w2c/K/box），未借用未来帧或离线缓存，因果无泄漏通过。F0 触发 236 次当前地图渲染（耗时 6.54s），拒止 16,209 点，有效门非零通过；但 dt≤0.1s 匹配率仅 1126/5532 = 20.4%（远低于 >80% 目标）；因未给 ROS 回调与相机逐帧计时，将失配断言为“相机滞后”属于未测假设；账本 `snapshot_dt` 全列空缺（NaN），剥夺了独立复算 dt 分位数能力；投影显示大 ROI 框在稀薄渲染下伴生前景静态点误删（静态 FP 风险高）。
（4）**协议与合同违规 (VIOLATION)**。① **运行中改代码违约**：Q0 运行期间/F0 启动前修改 `scene/__init__.py`（哈希由 `ee5a1f9d` 变异为 `15b835a9`），旧字节被就地覆盖无快照留盘；`scene/gs_a4_pipeline.py` 未被 runner 哈希跟踪且在 Q0 运行后期被惰性加载；事后 manifest 不能证明历史运行字节。② **队列丢弃违约**：Q0 丢弃 2,016 云（36.0%），F0 丢弃 2,149 云（38.4%），严重违反 plan §16“默认不丢云”合同，不能以“丢弃有记录”偷换为 PASS。③ **点云守恒闭合核实**：报告 §3 表格 `5446/3386/1997` 系抄录中途 WARN 瞬态日志且漏算 `invalid=63`（5446 = 3386 + 1997 + 63）；终态 R4 事件流（同范围/全时段）严格守恒（三臂总接收均为 5,595 云 = enq 3446/3516/3383 + drop_full 2086/2016/2149 + invalid 63；consume = deq 严格守恒）。④ 四个时钟水位严格分列：运行期采样 lag p50 ~21s（FAIL）、停机排空 lag 1.6–1.7s（FAIL）、相机时差 10–13s、到达提交延迟 ~19s；首更 1/82（1.22%）系“首次选中”代理指标（受限）；训练吞吐 W 提升 44.6%（M0 17.55 vs Q0 25.37 W/s）系训练步并发锁中断减少所致，不等于消费改善，未计时因果未证；`added_points` 67.3万/66.3万为累加值，不可混淆为终态点数（37.9万/37.4万）；三臂 attempt=3 且 guard 断线测试通过。

视觉核验：直接查看 `contact_fixed_a4.jpg`、`contact_person16_a4.jpg` 及 `source_projections`：三臂普遍存在大片涂抹与悬浮色斑；GT21/22/23 中走动人物形成的黑衣人残影簇在 Q0/F0 中依然赫然在目，F0 毫无残影消除迹象；静态白色浮空盘片依旧；严禁单凭图像涂抹主观推论“尺度未约束”或“缺种子致模糊”。
裁定：GS-A4 主验收未通过，不升级生产，禁止补跑、补 GPU 或擅改代码。
