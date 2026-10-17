# SVC-D7 同视角清理前后渲染报告

任务：`D7_RENDER_20261025`。本轮只执行一次 30 s、1×、开启清理的取数运行（`attempt_20261025T133428Z`），没有关闭清理的训练臂、没有第二次训练/回放、没有为资源补跑。快照在同一训练状态内保存，离线只对同一快照做“本批 mask OFF / ON”渲染；图上是**本批清理前/后**，不是整段训练 ON/OFF 两臂对照。未改 `plan.md`、D5 或 1%/100 ms/0.1 m 清理规则，未 commit。

## 1 取数与选择规则

运行前固定：人物窗口 uid31 为 8–12 s、uid79 为 24–27 s，各取窗口内首个成功清理批次；窗口内没有成功批次时，取首个 confirmed 但零匹配的已消费版本作零 mask 回退。第三组按 `deleted − moving_roi − static_roi` 最大选成功批次，平局取更小 bag record index；不按图像好看选。只保存最多 3 组，成功 prune 后才落盘；过龄、1% 拒绝、无匹配不冒充成功删除。

实际捕获：
- `uid31`：version 677、iter 45、bag 8.52 s、n=16513、mask=1、success=true。
- `roi_out_max`：version 1541、iter 109、bag 19.32 s、n=19629、mask=14（moving 5、static 0、ROI 外 9）、success=true。
- `uid79`：**N/A**。24–27 s 内只有 candidate/unknown 状态，没有 confirmed 被消费，因此没有可配对的零 mask 状态；未用其他时刻快照冒充，也未重跑。

本次取数运行清理概况：consumed 161、cleanup events 31、total deleted 90、moving ROI 16、static ROI 6（首次 477，约 1.26%），1% 整批拒绝 0，`stale_before_prune=2`，旧版本 3。按用户最新裁定，D6 已按工程通过关闭；区域约 1% 只作参考、16 点 p95 未定论，本报告不重开 D6 验收，也不沿用旧 review 的 d6_pass=false。此处只记录本次运行统计；静态 6 点仍按原 1% 参考值列出，不因 D7 改分母或阈值。

## 2 离线渲染方法

每个快照保留清理前六类参数（xyz/features_dc/features_rest/opacity/scaling/rotation）与 active SH，以及真实删除 mask。离线构造同一 `GaussianModel`：OFF 保留全部行，ON 只删除成功 mask 的行，行顺序不变，不优化、不压 opacity、不扩半径、不改 rasterizer。相机使用原 bag source 时间/odom 与训练实际 `lidar_legacy` 位姿链（`w2c=T_lidar_camera·inv(T_world_lidar)`），内参按训练 320×240 半尺度，背景黑、SH/分辨率一致。差分固定色标 0–0.25，不做自动增强；图上明确标“本批清理前/后”。

## 3 逐组图像结论

**uid31（v677，删除 1）**：`before` 与 `after` 视觉相同，diff 全零（max=0，mean=0），alpha 前后差 0；唯一 actual deleted center 在相机后方（in-frame 0/1）。因此“残影不变”，没有可观测的清理收益；边缘是否残留无法从该图判断，背景也没有可见损坏，但也不能据此说人物残影被消除。参考 RGB 与重建图整体较糊，人物轮廓不足以做细粒度边缘判断。

**roi_out_max（v1541，删除 14）**：diff max=0.00651、mean=1.96e-5，超过 0.05 的像素为 0，alpha 差约 1.2e-8；14 个 actual deleted centers 全部不在画面内（11 个在左边界外、2 个在右边界外、1 个在相机后方，in-frame 0/14）。因此 before/after 视觉相同，人物残影**不变**；ROI 外删除点在本参考相机中不可见，不能展示其覆盖位置的实际图像影响；背景无可见变化，边缘残留无法评估。

结论：这两个已捕获批次的小量删除没有带来可见的残影减轻；不能以删除数代替视觉收益，也不能外推到整段训练累计效果。若下一轮要判断可见收益，需要选到删除中心实际落入画面的批次/参考相机，或增加真正可见的删除量；本轮不换视角迁就删除点。

图像质量限制：两个离线重建图整体较模糊，人物和桌面轮廓不足以做细粒度边缘判断；固定色标差分图几乎全黑，与 before/after 视觉一致，因此不能把“图像模糊”误读成“残影减少”。可核验的是同一快照、同一相机、同一内参/分辨率/背景/SH 下 only-mask 的差异；uid31 无可见删除，roi_out_max 的 14 个删除中心均在画面外，正是 diff 近零的直接原因。actual-deleted 与 confirmed cell 的关系已在 overlay 标注：uid31 0/1 in-frame，roi_out_max 0/14 in-frame（11 左、2 右、1 后）。这说明仅按 ROI 外删除数挑选批次不足以保证该相机可见，下一轮应把可见性纳入选择；本轮不重选。


## 3b 固定三相机交叉查看（2 快照 × 3 相机）

使用运行前固定的三个参考相机：uid31 原 label source 时间 1732437239.342、uid79 原 label source 时间 1732437254.979、roi_out 原参考相机时间 1732437249.073。两份 snapshot（uid31 v677、roi_out_max v1541）分别与三相机交叉，共 6 对；原 uid31×uid31、roi_out_max×roi_out 两对保留，另外 4 对在图上标“补充固定视角，模型时间 X，相机时间 Y”。未移动相机、未改模型/mask/阈值、未新增训练/ROS/bag；uid79 时间窗快照仍 N/A。

| 模型 × 相机 | 删除 | center in-frame | renderer-visible surfels | deleted-only alpha max / >0.05 px | diff max | diff >0.05 px |
| --- | --- | --- | --- | --- | --- | --- |
| uid31 × uid31 | 1 | 0/1 | 0/1 | 0 / 0 | 0 | 0 |
| uid31 × uid79 | 1 | 0/1 | 0/1 | 0 / 0 | 0 | 0 |
| uid31 × roi_out | 1 | 0/1 | 0/1 | 0 / 0 | 0 | 0 |
| roi_out_max × uid31 | 14 | 3/14 | 6/14 | 0.0288 / 0 | 9.83e-5 | 0 |
| roi_out_max × uid79 | 14 | 7/14 | 11/14 | **0.352 / 11841** | 6.28e-4 | 0 |
| roi_out_max × roi_out | 14 | 0/14 | 5/14 | 0.0266 / 0 | 6.51e-3 | 0 |

关键点：`roi_out_max × uid79` 已有 7 个删除中心落入画面、11 个 deleted Gaussians 通过 renderer visibility_filter/radii，deleted-only alpha 在 11841 个像素上 >0.05（max 0.352），说明 **surfel footprint 确实进入画面**；但同一对 before/after 的 diff max 仅 6.28e-4、没有任何像素 >0.05，视觉上完全一致。这不能用“中心画外所以不可见”解释，实际是这些 footprint 被其他 Gaussian 覆盖/遮挡，删除未改变最终颜色。`roi_out_max × uid31` 同样只有极微弱差异（max 9.83e-5）。uid31 snapshot 在三相机均为 0/1 renderer-visible，纯零变化。故跨视角仍**没有肉眼可确认的残影减轻**；删除点确实存在 footprint，但被遮挡后不产生可见收益。

图像整体很糊不是双重激活：activation check 对两份快照均通过（`get_scaling == exp(raw_scaling)`、`get_opacity == sigmoid(raw_opacity)`、`get_rotation == normalize(raw_rotation)` 全部 allclose；raw rotation norm 0.89–1.09 属正常未归一化输入），raw scaling max 分别 1.986/2.819（激活后约 7.3/16.8 m），说明早期模型本身存在巨大 surfel，导致画面大面积糊；未发现本地重载的 exp/sigmoid 错误，也不在本轮追查训练质量问题。相机单点测试也确认投影/内外参一致。

## 4 已有 D6 离线投影与资源

保留原 D6 日志投影：`offline_projection/roi_out_max_version_1605.png`。选取 version 1605（deleted 6、moving 0、static 0、ROI-out 6），confirmed 覆盖点 14 个、可见 11 个；红点是该版本 confirmed cell/point 覆盖，不是逐 deleted Gaussian 的准确 xyz，旧日志没有该信息。该投影仅说明 ROI 外覆盖位置，不冒充全部删除点。

本次真实运行资源（同一次采集，非事后探针）：detector CPU 峰值 **101.851%**、RSS 峰值 **184208 KB**；train **219.658% / 1406876 KB**；publisher **99.873% / 68780 KB**。detector PID 已在本次运行中挂入 monitor，未补跑。

## 5 交付与限制

- 六对图：原两对 `renders/uid31/`、`renders/roi_out_max/`；四对补充固定视角在 `renders/cross/`（uid31__uid79、uid31__roi_out、roi_out_max__uid31、roi_out_max__uid79）。每对含 `panel.png`（参考 RGB、本批清理前/后、固定色标差分、alpha 前后）、`before/after.png`、`crop_before/after.png`、`diff_colorbar.png`、`alpha_before/after.png`、`deleted_only_alpha.png`、`before/after_overlay.png`（confirmed cell、actual deleted centers、in-frame 数）。
- 快照/mask：`snapshots/<group>/state.npz`、`mask.npy`、`meta.json`；选择清单 `snapshots/manifest.json`。
- 机器结果：`renders/summary.json`、`renders/cross_summary.json`、`renders/conclusions.json`、`offline_projection/projection.json`、`resource.json`、`run_result.json`、`self_check.json`。
- 本轮独立 diff：`round_diff.patch`；baseline/hashes/命令/启动 marker 在 `baseline/`、`source_sha256_after_run.txt`、`commands.json`、`started_marker.json`、`run_count.json`。本轮真实训练运行 **1 次**，离线渲染 pass 不增加训练次数；旧 D6 运行数据未覆盖。
- 限制：uid79 时间窗快照仍 N/A（窗口内只有 candidate/unknown），未用其他时刻冒充。6 对中只有 roi_out_max×uid79 的 deleted surfel footprint 明显进入画面，但被遮挡后 diff < 0.05 像素为 0；不能由单批/单视角外推到累计训练效果。
