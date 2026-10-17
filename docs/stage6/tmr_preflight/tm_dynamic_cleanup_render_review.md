# SVC-D7 独立复核（D7_RENDER_REVIEW_20261025）

**裁定：`paired_render_valid=true`（仅指同一快照只切真实 mask 的成对）；`snapshot_coverage_complete=false`；`visual_benefit_observed=false`；`edge_issue_proven=false`；`cumulative_on_off_comparison_available=false`；`resource_measured=true`；`d7_status=closed_with_negative_selected_batch_evidence__cumulative_unproven`。** D6 仍按工程通过关闭，本复核不重开 1%/p95/区域判据，不新增训练、ROS、bag 回放或性能对照，不改生产源、Coder 报告与 plan。

## 1 成对有效性与日志一致性

唯一真实运行 `attempt_20261025T133428Z` 为 30 s、1× 开启清理，资源在同一次运行采齐；离线 7 个渲染 pass 不计训练次数。只有两份完整 Gauss 快照：uid31 v677（iter45、bag 8.522 s、n=16513、mask=1）与 roi_out_max v1541（iter109、bag 19.320 s、n=19629、mask=14）。日志中两批 `n_match/n_deleted` 分别为 1/1、14/14；`state.npz` 行数 16513/19629 与 `n_total` 一致，mask 求和 1/14；`prune_points()` 使用的正是同一 mask。OFF 保留全部行，ON 只做 `~mask` 切片，行序不变，参数、SH、背景、相机、内参、分辨率均取自同一状态；因此两对“本批清理前/后”成对成立。它们是单批 mask 对照，不是 30 s 累计 ON/OFF 训练臂，也没有完整关闭清理训练臂。

uid79 复核为 **N/A**：24–27 s 日志只有 `unknown/candidate`，没有 confirmed 被消费，也没有形成零 mask 回退；未用其他时刻快照冒充，这一处理正确。`snapshot_coverage_complete=false`。

## 2 重载与相机

对 NPZ 原始参数复核：`exp(raw_scaling)`、`sigmoid(raw_opacity)`、`normalize(raw_rotation)` 与 `GaussianModel` 激活值 allclose；`active_sh_degree=0`，`features_rest` 全零。raw scaling 最大值 1.9856/2.8192 是 log 值，激活后为 **7.28 m/16.76 m**；报告没有把 log 值直接叫米，单位表述可接受。相机使用 `lidar_legacy`：`w2c=T_lidar_camera·inv(T_world_lidar)`；实际训练配置为 320×240、fx=303.8989、fy=303.9176、cx=164.3989、cy=122.7666，与 `load_calib()` 的 640×480 半尺度一致，背景黑、SH/分辨率一致。未发现本地重载的 exp/sigmoid/内外参错误；重建糊不能归因于加载错误。

但时间对齐需分清：roi_out 相机时间 1732437249.073 与快照 19.320 s 仅差约 10 ms；uid31 相机时间 1732437239.342 比快照 8.522 s **晚约 1.08 s**，仍是近似同视角，不是删除时刻的严格同帧。4 对 cross 是补充固定视角，模型时间与相机时间不同，不能当作该时刻的“同视角”重建；尤其 roi_out_max×uid79 模型 19.32 s、相机 24.98 s，相差 5.66 s，参考图是人物腿部，渲染几乎是均匀灰面，人物未重建出来，不能替代缺失的 uid79 时间窗证据。

## 3 图像结论

**uid31（v677，删 1）**：唯一删除中心在所选参考相机后方（in-frame 0/1）；before/after 逐像素完全一致，diff max/mean=0，alpha 差=0。结论只能是“该参考视角无可见变化”，不能说明人物残影被消除；边缘与背景均无法据此判断，背景也无可见损坏。uid31 原 crop 的 bbox 落在 `[0,0,180,226]`，并未围绕人物 ROI，人物判断主要依赖 panel。

**roi_out_max（v1541，删 14）**：14 个删除中心均不在画面内（11 左、2 右、1 后）；diff max=0.00651、mean=1.96e-5，超过 0.05 的像素为 0；before/after 肉眼一致，背景无可见变化，人物残影**不变**。ROI 外删除点在该参考相机没有可见贡献，边缘是否残留无法判断。

**cross 补充（roi_out_max×uid31 / ×uid79）**：前者中心 3/14 在画面、6/14 通过 renderer 可见，diff max=9.83e-5；后者中心 7/14、raster 11/14，deleted-only alpha>0.05 共 11841 像素、max 0.352，但 full RGB diff max 仅 6.28e-4、无像素>0.05。事实是“中心画外不等于 surfel 不影响画内，被删 footprint 确实可以进入画面”；但最终颜色几乎不变，可能是遮挡、低不透明度、alpha 饱和或与其他保留 surfel 重叠，现有数据**不能唯一归因**为“被其他 Gaussian 遮挡”。报告把该解释写成结论略强。

另外，两份快照均出现明显巨大保留 surfel：roi_out_max 中 3181/19629 个 surfel 的激活尺度>1 m、275 个>3 m，最大 16.76 m；全帧 alpha 均值约 0.996，uid79 cross 中 >0.99 的像素约 98.3%。这既是画面大面积糊的原因，也会天然压低单点删除的可见贡献；本轮只把它作为事实和后续判图限制，不据此泛推唯一根因，也不重审旧训练阶段。

## 4 证据缺口与旧投影

6 对图只支持“所选单批删除没有产生肉眼可见的残影减轻”，不能回答用户最终关心的“完整清理开启/关闭的累计地图渲染效果”。`visual_benefit_observed=false` 仅限这些批次；不能反推算法无收益，也不能以生成 PNG、工程跑通冒充视觉改善。原始 D7 的累计收益问题仍**尚未证明**。

旧 D6 投影 `roi_out_max_version_1605.png`：该批 deleted=6、ROI-out=6，红点是对应 confirmed cell/point 覆盖（confirmed 14、可见 11），不是逐 deleted Gaussian 的精确 xyz；旧日志没有点级位置。红点只能作覆盖位置参考，不能把所有红点当误删点或人物点。

## 5 结论与下一步

D7 本轮可收口为：成对渲染机制有效，选定批次无可确认视觉收益，uid79 窗口缺失，累计 ON/OFF 目标未证明；D6 工程通过状态保持不变，不伪造完全通过。图像结论为负是允许的，但负结论的边界必须写清。

1. 下次合法取数前，把“相机时间与快照时间对齐、删除 footprint 实际落入人物 ROI、非全帧 alpha 饱和”作为快照/相机选择的硬条件，并记录保留 surfel 的投影 ID 与 alpha 贡献；本轮不补跑、不换视角迁就。
2. 累计收益只能由真正的同图 ON/OFF 两臂或冻结地图对照回答；现有 6 对单批图不能替代，保留为未完成项，不据此设计新的性能实验。
