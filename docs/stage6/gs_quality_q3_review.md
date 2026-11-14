# GS-Q3 独立审查（Haiku 5.5 Reviewer，2026-10-31，只读 CPU）

对象：`plan.md` §12.8.46、[GS-Q3 报告](gs_quality_q3_report.md)、`output/s6/gs_quality_q3/`、S4 主运行 `output/s6/gs_service_s4/main/`。
边界：未启动训练、续训、ROS/bag 播放、CUDA/GPU 检查或渲染；未改代码、`plan.md`、Coder 报告、旧 manifest/清单。仅新增本文件、CPU 复算证据 [recompute_q3.json](gs_quality_q3_review_evidence/recompute_q3.json)（脚本 `recompute_q3.py`），并修改 S4 审查与 `review.md` 摘要的勘误状态。未重审 S3/S4 已通过部分。

## 0. 裁定

| 项 | 裁定 |
|---|---|
| 同一 checkpoint 与证据链（sha256、配置、清单） | **通过**：`terminal_002359.pth`、`slam_cfg.json`、固定40清单、per_image.csv、S4 报告 hash 均与记录逐一一致 |
| 40 图 PSNR/SSIM 复算 | **通过**：mean 14.592371 dB、median 13.871974、min 10.796527（#32）、max 21.559242（#36）、pooled 14.072287；SSIM mean 0.542857、median 0.543836。与 Coder 报告和 `summary.json` 逐项一致（差 0.0） |
| PSNR/SSIM 公式标注 | PSNR 公式已独立验证（逐图 PSNR = −10·log10(MSE)，MSE = SSE/n，n=230400=320×240×3，最大误差 0.0；pooled = −10·log10(ΣSSE/Σn)）。**SSIM 仅确认了标注名称，未逐像素重算**（无 GPU/渲染，按本轮边界不做） |
| 最差 5 张与可见类型 | **基本通过**：我已逐张查看 `worst5/` 5 张 compare 图（左 GT、右渲染）。模糊与结构缺失可见；“缺块/漂浮/动态残影”的标签与报告一致，其中漂浮、残影仍不能由单帧确认（见 §4） |
| 报告的“配置”描述 | **需修正**：报告 §2.2 未写明动态 mask 实际为开启，且没有说明它们不排除 RGB/深度/法线监督。不得称“纯 photometric 基线”（见 §3） |
| 新发现：40 张固定帧的在线接纳状态 | **需写入报告**：清单 40 张中仅 12 张在 S4 在线流水线中作为 test holdout 被接纳，28 张在到达时被 `low_motion` 门丢弃，从未进入训练或测试流。最差 5 张全部属于这 28 张（见 §5） |
| 下一质量候选是否有图像/学习记录支持 | **不能定主因，需要调研/需要定位**。现有证据支持“全局模糊、结构缺失”，但不能区分欠拟合、覆盖不足、几何错误和遗忘；“旧视图 revisit 不足”仅有混杂相关，不能直接采用（见 §6） |
| 质量通过 | **未判定**：本轮不预设 dB 门槛；旧 terminal `quality_adopt=false` 保持不变，不宣称旧 TMR 正式通过，也不是离线全量训练上限 |

## 1. 证据可用性（CPU 核对）

- checkpoint：`output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth`，sha256 `0bf04911…c5521` 与报告一致；iteration 2359，68476 Gaussians（报告一致）。
- 实际配置：`ctl_s0/slam_cfg.json` sha256 `9135d2aa…`，`window_size=32`、`opacity_reset_value=0.1`、`aux_depth_unknown_policy=skip`、`provider_new_frame_priority_n=1`、`use_exact_vectorized_dedup=true`、`lockfree_dedup=false`、`publish_dynamic_voxels=false`、`prune_dynamic_gaussians=false`、`depth_ratio=0.0`，与报告 §2.2 一致。
- 清单：`fixed40_eval_manifest.json` sha256 `eb9b196a…d6e1` 与 `frozen_baseline.json` 一致。
- 复用：`output/s6/gs_quality_q3/reuse/per_image.csv` 与 S4 原文件 sha256 `5bd1a6ce…`相同，未重新渲染。
- S4 报告 hash 索引已按 Coder 勘误更新：`output/s6/gs_service_s4/SHA256SUMS.txt` 中 `docs/stage6/gs_service_s4_report.md` 为 `cd99a48b…`，与当前文件一致。
- `output/s6/gs_quality_q3/SHA256SUMS.txt` 中的 `docs/stage6/gs_quality_q3_report.md`（`26577e9b…`）与当前文件一致。

## 2. 独立复算结果

| 指标 | 复算值 | 报告值 | 结论 |
|---|---|---|---|
| PSNR mean / median | 14.592371 / 13.871974 | 14.5924 / 13.8720 | 一致 |
| PSNR pooled | 14.072287 | 14.0723 | 一致 |
| PSNR min / max | 10.796527（#32）/ 21.559242（#36） | 同 | 一致 |
| SSIM mean / median / min / max | 0.542857 / 0.543836 / 0.389867（#09）/ 0.710779（#36） | 同 | 一致（SSIM 未重算像素） |
| 最差 5 排序（PSNR 升序） | #32, #18, #06, #21, #33 | 同 | 一致 |
| 最佳 2 | #36, #39 | 报告称“最佳 2 图” #36、#12 | **报告中的 #12 不是最佳 2**（#12 为 17.5255 dB，排名第 35）；应改为 #36、#39 或只称“最佳视图 #36” |
| PSNR 与源进度 Pearson r | 0.3166 | 0.317 | 一致 |
| 前 10 图（按源进度）均值 / 后 4 图均值 | 13.8203 / 20.1275 dB | 13.8203 / 20.1274 | 一致 |
| PSNR 与 SSIM Pearson r | 0.7356 | 未报告 | 仅作补充 |

## 3. 动态 mask 与损失的实际状态（需写入 Q3 报告）

已读取 `train_slam.py` 与 S4 `slam_cfg.json`、`loss_log.csv`（235 条采样行）：

- `dynamic_mask_from_depth=true`、`dynamic_mask_from_residual=true`（与 S3 一致；与“清理关闭”不同，清理关闭仅指 `publish/prune_dynamic_gaussians`）。
- `exclude_dynamic_from_rgb_loss` 未开启，因此 `static_pixel_mask` 全为 True，`static_pixel_ratio` 全部为 1.0；RGB L1+SSIM 为整幅图监督。深度损失的 `static_mask` 同样为 None，不做排除。
- `normal` 正则 `lambda_normal=0.05` 生效，`lambda_dist=0.0`。
- 记录的动态 mask 占比很小：`dynamic_mask_ratio` 均值 0.41%（最大 1.35%），`depth_dynamic_mask_ratio` 均值 0.68%（最大 2.12%）。这些像素只被记录，并未从 RGB 监督中剔除。
- 因此报告不应称“纯 photometric 基线”，应写为：**动态 mask 计算但未参与 RGB/深度/法线的排除；RGB 为整幅图监督；动态 mask 的下游（候选点/voxel 统计）在本轮未复核，不作结论。**

## 4. 最差 5 张：图像可见证据（我的查看结果）

| # | PSNR | 我查看到的可见问题 | 不确定项 |
|---|---:|---|---|
| 32 | 10.7965 | 渲染为接近均匀灰蓝，电视、桌子、艇等主体不可辨，大面积低频缺失；仅少量孤立暗块 | 漂浮（孤立小块无法区分漂浮片与孔洞） |
| 18 | 11.6096 | 整体深灰，电视与桌只剩模糊暗块，结构大面积缺失 | 中心暗带是否为漂浮 |
| 06 | 12.0999 | 接近空白灰场，结构缺失；仅有少量细矩形和暗点 | 漂浮（疑似孤立小片） |
| 21 | 12.3468 | GT 中两名行人、桌、梯子在渲染中未清晰重建；右侧有模糊暗块与斜线 | 残影（单帧不能确认是人的残影、漂浮还是缺失） |
| 33 | 12.4964 | GT 中站立行人的腿部在渲染中缺失；中央有孤立小暗矩形 | 漂浮；行人是缺失还是残影不可区分 |

结论：五张的共同可见问题是**模糊 + 结构缺失/缺块**。漂浮与动态残影**无法由图确认**，应保留为“不确定”。我未在这些图中看到足以确认“少量漂浮点主导”的模式，与报告一致。报告的“缺块”描述应理解为“大面积结构缺失”，不能据此推断 Gaussian 几何不存在。

## 5. 新发现：在线接纳状态（修正 Q3 报告 §2、§6 的解释口径）

本审查为核对 Q3 的“早期视图/revisit”假设，比对了清单与 S4 的 `frame_identity_probe.jsonl`（按 `header_time_sec` 精确对齐，40/40 均可对齐）：

| 组 | n | PSNR mean (dB) | SSIM mean | 在线状态 |
|---|---:|---:|---:|---|
| admitted_test | 12 | 15.574 | 0.572 | 作为 test holdout 被接纳，`n_updates=0` |
| dropped_low_motion | 28 | 14.172 | 0.531 | 到达时被 `low_motion` 门丢弃，从未进入训练或测试流 |

- 最差 5 张（#32、#18、#06、#21、#33）**全部**属于 `dropped_low_motion`。
- 在线 test holdout（`frame_lifecycle.csv`）共 77 行，`n_updates` 之和为 **0**；loss_log 的训练视角（235 条采样行）全部为 `split=train`。因此**没有证据显示在线 test holdout 被训练**。
- 注意：清单 40 张并不等于在线 test holdout；只有 12 张重合。Q3 报告的“原 40 图身份完整”指清单身份，不指在线流水线接纳。这两个口径必须分开写。
- 分组差异（1.4 dB）是**观测性差异，不是因果**：两组样本量不平衡（12 vs 28），且与源进度相关（admitted 组进度均值 78.2 s，dropped 组 65.8 s），低运动门、视角位置、进度三者混杂。

## 6. 下一候选：证据与裁定

Planner 可参考的证据（均为相关性，不作因果）：

1. **旧视图 revisit / 覆盖不足（报告候选 1）**：PSNR 与进度有中等正相关（r≈0.32），且最差组对应低运动被丢弃的视角。但“早期帧 revisit 不足”与“后段视角离最近训练时刻更近”、“低运动视角的覆盖/几何不足”三者都能解释当前数据；**目前没有能区分三者的证据**。不能直接采用为下一计划。
2. **优化充分性（报告候选 2）**：训练视角 PSNR（loss_log `train_psnr`，235 条采样）均值 16.51 dB，按迭代分段为 15.93 → 16.77 → 16.83，后段几乎持平；测试 PSNR 与之同样偏低。这支持“整体细节不足”的图像观察，但**不能区分欠拟合、几何/覆盖问题、或训练窗口效应**。`convergence_status` 为 234 个 `fail` / 1 个 `pending`，不得用作收敛证据。
3. **动态 mask 监督 / 动态残影**：记录的有效 mask 占比约 0.4–0.7%，且未排除 RGB 监督。对“动态残影为主因”没有支持。残影在 #21、#33 中不能确认。
4. **遗忘**：没有证据显示旧视图被训练后遗忘。在线 test holdout 未被训练，而清单中的旧低分帧多为未接纳帧。因此“旧视图遗忘”不能成立，也不应被否定。

**裁定：当前不能选定唯一下一优化方向；应先进入“需要调研/需要定位”阶段。** 最小定位问题建议由 Planner 决定是否开设，例如：（a）40 帧中哪些视角在最终地图中有足够可见 Gaussian 覆盖（需要读既有产物或新的渲染，本轮不做）；（b）同一 checkpoint 下，训练窗口视角与测试视角在相同信息水位下的 PSNR 对比。这些问题需要 Planner 另行授权后再定，本轮不执行。

## 7. 对 Q3 报告的最小勘误要求（交 Coder，本轮不改报告）

1. §2.2 补充：`dynamic_mask_from_depth=true`、`dynamic_mask_from_residual=true`，`exclude_dynamic_from_rgb_loss=false`，RGB/深度/法线不做动态排除；不称“纯 photometric”。
2. §6 增加在线接纳信息：清单 40 张中 12 张为在线 test holdout（`n_updates=0`），28 张被 `low_motion` 丢弃；最差 5 张全部属于后者。“早期 revisit 不足”需注明与进度、接纳状态的混杂，不能单独作为候选依据。
3. §4 修正“最佳 2 图”：应为 #36（21.5592）与 #39（19.8928），不是 #12。
4. §5 SSIM 只标注实现名称，应注明未在本轮重算像素；`worst5` 的漂浮/残影保留“不确定”。
5. 报告 §1 或 §3 应写明“清单身份”与“在线接纳”的区别，避免被读成“40 图均为在线 holdout”。

## 8. S4 审查与报告勘误（非阻断）— 修正状态

- S4 报告：开头仅 CPU、时钟/计数/max gap/实际 argv/版本 mtime 推断等勘误，我逐条核对报告正文均已写入（报告 §1.1、§1.3、§3、开头勘误段）。`output/s6/gs_service_s4/SHA256SUMS.txt` 中报告 hash 已更新为 `cd99a48b…`。
- S4 审查（[gs_service_s4_review.md](gs_service_s4_review.md)）内部矛盾已修正：删除“882 vs 956 探针未显示加速”的性能比较与推断；§0、§5.3、§6 第 6 项已改为“超额探针不作速度对照、不用于有无收益结论”。新增 §0.1 逐项登记 7 项勘误的修正状态。S4 main 14.68 iter/s、准入 374/376 = 99.47%、`stop gate` 与准入通过**不变**。
- 探针新代码裸属性风险（`train_slam.py:4361` 裸访问、4331 getattr 回退）**仅登记为隔离限制，未验证、未实跑、未改源码**；超额探针不作为验收、速度或分支依据。
- 未关闭项：selfcheck 未留存 `no_loop_dedup`/`no_lockfree_dedup` 检查项（未来运行项，不影响 S4 结论）；`scene/__init__.py` 持锁计时仍为 `time.time()`、`utils/tmr_flow.py` docstring 与实现不符（源码，不在本轮范围）。

## 9. 限制

- 40 图为既有 partial/diagnostic 产物（`diagnostic_only=true`，终点 139.9188 s），不改变其旧协议状态。
- SSIM 未重算；视觉标签为单帧静态审查，漂浮/动态残影按“不确定”处理。
- 相关性（r≈0.32）、分组差异（1.4 dB）均为观测值，无单变量对照，不能归因于窗口、reset、AUX、去重、P1 或训练预算。
- 本轮 CPU 复算只覆盖既有 loss_log 的 235 条采样行与 frame_identity_probe，不是逐 iteration 的完整记录。

## 10. Q3 文档勘误定点关闭（2026-10-31，仅核对文档与哈希）

范围：只核对 Coder 按 §7 所做的报告勘误、`output/s6/gs_quality_q3/` 的 summary/labels/diff 与 SHA256SUMS；未重读全部 raw、未重看图片、未重算 CPU 套件，未运行任何 GPU/训练/渲染/ROS。

| 核对项 | 结果 |
|---|---|
| 动态 mask：`dynamic_mask_*=true`、`exclude_dynamic_from_rgb_loss=false`，RGB 整图、depth/normal 不做动态排除，不称纯 photometric | **已关闭**（报告 §2.2 与 summary `config` 一致） |
| 清单 40/40 与在线接纳分开：12 为 test holdout（`n_updates=0`），28 为 `low_motion` 丢弃；后者不是训练污染，也不证明几何缺失或遗忘 | **已关闭**（报告 §0、§5、§6、§8，summary `coverage.list_identity_note`） |
| 最差 5 张标签不变：模糊 + 缺块，漂浮/残影保留不确定 | **已关闭**（`worst5_labels.json` 的 `visible_types` 与报告表一致） |
| SSIM 仅汇总既有逐图值，未重算像素 | **已关闭**（报告 §4、§8；summary `metrics` 与 `recompute_match` 全部 true） |
| #36/#12 仅称补充查看，#12 不称最佳两张 | **已关闭**（报告 §5 “并非最高分”；summary `visual_scope`） |
| 视觉观察限已查看 7 张，主因需定位，不直接选 revisit 等为已证优化 | **已关闭**（报告 §6 “主因需要定位”；summary `visual_scope` 明确不外推至其余 33 张） |
| summary 数值不变 | **已核对**：PSNR mean 14.592371、median 13.871974、pooled 14.072287，SSIM mean 0.542857，与 §2 复算一致（`recompute_match` 9/9 true） |
| 哈希一致 | **已核对**：`sha256sum -c output/s6/gs_quality_q3/SHA256SUMS.txt` 全部 OK（路径相对仓库根）；`docs/stage6/gs_quality_q3_report.md` 当前 sha256 `609c2a54…9032ec`，与 SHA256SUMS 登记一致；`output/s6/gs_service_s4/SHA256SUMS.txt` 中 S4 报告条目 OK |

**剩余具体项（非阻断，不在本轮执行）**
1. SSIM 像素级未重算：如需 SSIM 独立复核，需要既有渲染张量或 GPU 路径，本轮不做。
2. 视觉标签仅覆盖 7 张，漂浮/残影仍为不确定；主因需 GS-Q4 草案中的定点对照（固定 checkpoint，最差 5 与时间最近训练相机对照）或其它定位，用户批准后才可执行。
3. 报告 §6 的 revisit 等候选只作待定位线索，不作为已证优化。

**结论：GS-Q3 文档勘误已关闭。** 读数与证据链通过不等于画质通过；旧 terminal `quality_adopt=false` 不变；主因未定位。
