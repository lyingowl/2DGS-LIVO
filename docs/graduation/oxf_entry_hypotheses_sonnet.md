> 主Planner转录前注（2026-11-17 UTC）：实际来源为独立Claude Code会话0cdc3022-690d-499e-bdf0-023e8a5bb6c4，CLI模型别名sonnet，精确后端版本未确认；job_1794905963594_sdfd7g已完成。以下response原文保留。原文test-GT oracle gain与上半黑像素填白数字仅属未预注册探索，不作成绩/已证提升，不纳入下一计划；“绿色一致所以不是建图缺陷”的排他推断不采纳。取舍以待出的主Planner synthesis为准。

---

下面的数字来自我对已存 artifact 做的只读 CPU 预跑（numpy/cv2，未改文件，未碰 GPU/ROS）。它们是预跑读数，不是正式结果。

## 关键观察
- 用已存 renders 和 manifest 的 per-frame PINHOLE K，CPU 重采样 GT 后重算 PSNR，与 per_image.csv 最大差 0.002 dB（128/128）。所以 CPU 分解有可信基准。
- 渲染图整体偏绿。87 张训练 virtual 图均色 RGB 为 (.295,.354,.227)，官方 GT 帧均色约 (.38,.38,.40)。渲染忠实复现了训练输入的色链，这不是建图缺陷。
- 渲染黑底（max(RGB)<8/255，只是 alpha≈0 的代理，不是真 alpha）在 in 帧占 11%，在 out 帧占 31%。这些像素贡献的 SSE 份额分别是 44% 和 71%。alpha_depth 图里天空和远树 alpha≈0，GT 天空接近白色。
- `in`/`out` 是官方 interior/exterior test 标签，与建图时间窗不同。in23 的时间跨度到 876 s，最后一个 admitted keyframe 是 791.03 s。有 10 帧晚于它，按 665.03+137.7≈802.7 s 估算约 9 帧在窗外。窗内 13 帧均值 13.09 dB，窗外 10 帧 11.72 dB。
- 官方位姿经 official→online 变换后，到最近训练相机的视线夹角与 PSNR 的 Spearman 为 −0.63，距离只有 −0.14。105 个 out 帧中，10 m 内有训练相机且夹角<30° 的是 0 帧。夹角<15° 的 17 个帧均值 13.4 dB。

## 三个猜想

**H1：PSNR 的缺口主要来自测量域（色链和未覆盖黑底）。**
- 方法：现有 artifact 足够（renders、manifest、训练 npz）。缺少真 alpha，只能用黑代理；官方色链未知，只能拟合不能反推。
- 预跑上界（用了测试 GT，只是上界，不是成绩）：
  - in 帧：逐帧通道增益 +1.7 dB，上半幅黑像素填白 +2.4 dB，两者合计 +5.0 dB（12.50→17.52）。
  - out 帧：增益 +0.4 dB，填白 +3.2 dB，合计 +3.7 dB（8.85→12.51）。
- 反证：如果只用训练侧拟合的增益，恢复不到 oracle 增益收益的 60%，或结论随黑阈值（4、16、32/255）翻转，则 H1 不成立或不稳。
- 边界：填白只是诊断，不是合法修复。

**H2：out 的差由训练视角覆盖决定，不是时间或距离。**
- 方法：纯位姿分析，现有 artifact 足够。可选的视锥重叠需要点集（checkpoint 高斯中心或 TLS ROI），目前未确认。
- 预期：min-angle 分箱后 PSNR 单调下降；在控制黑比例后偏相关仍显著。
- 反证：控制黑比例后偏 Spearman 的绝对值<0.2。
- 边界：9 点拟合的 official→online 在远处外推，距离可能不准（拟合内 rms 4.2 cm，旋转 p90 1.34°）。≥60° 的夹角结论较稳。

**H3（G5）：TLS completeness 的长尾是“从未被任何训练视锥观测”，而不是“观测到却漏建”。**
- 方法：把每个 TLS 点标成“被≥1 个训练相机视锥且距离≤60 m 观测”或“从未观测”，再看 completeness 误差在两类中的分布。
- 缺口：geometry/ 是否保存逐点距离需确认；当前 python 缺 scipy，需用 gs_env 或确认 CPU KD-tree 可用。
- 反证：已观测点的 completeness 中位数≥0.2 m，则漏建是主因。原 TLS 指标不变。

## 先做 H1
理由：它决定后面所有 PSNR 的含义。预跑里，夹角<15° 的 in 帧只有 13.4 dB，距离和夹角都不能解释这个低值。把测量域因素拆出来之前，H2 和 H3 的结论都会被黑底和色偏混淆。H1 的分析不动模型，也不改旧 128 帧 PSNR/SSIM/LPIPS 的定义。

## Step card：D-PHOTO-1（归属 G7，新增诊断）
- **输入**：
  - eval_o2/renders 的 128 张 PNG；
  - manifest_official_cam0_128.json；
  - per_image.csv；
  - admitted_train.json 里 87 个 replay npz 的训练图；
  - 9 个官方 train 侧匹配帧（图片是否可读，需确认）。
- **Gate**：重算 PSNR 与 per_image.csv 的差 ≤0.01 dB，否则停。
- **唯一分析**：
  - **黑像素统计**：用黑代理 B（max(RGB)<8/255）统计每帧黑像素比例和 SSE 份额。分母是 76800 像素/帧和全帧 SSE。
  - **增益拟合**：只用训练侧数据拟合冻结的通道增益 g，即官方 train 帧均色与训练 npz 均色之比。再把 g 乘到 128 张渲染上，得到 PSNR_cal。
  - **对照项**：B∧上半幅填白，作 exploratory 对照，固定行<120，不调参。另报测试 GT 拟合的 oracle 增益，只当上界。
- **分层**：in 窗内 13 帧 / in 窗外 10 帧 / out 105 帧 / min-angle<15° 的 17 帧。每层报 PSNR_raw、PSNR_nonB、PSNR_cal、SSE_B 份额。另报训练侧 g 与 oracle 增益 (1.52,1.15,2.25) 的偏差。
- **预算与停止**：CPU ≤10 分钟，不用 GPU；gate 失败或官方 train 图缺失则停。若缺官方 train 图，只能报 oracle 上界并标“非成绩”。
- **产物**：eval_o2/diag_photo1/per_frame.csv、strata.json、定义说明。不覆盖 summary.json。
- **Pass**：
  - out 层 SSE_B 份额≥0.5；
  - in 层“训练侧增益+填白”合计上界≥+4 dB；
  - 训练侧 g 恢复≥60% 的 oracle 增益收益。
- **Fail**：训练侧 g 恢复<30% 的 oracle 收益，或结论随黑阈值翻转，则 H1 不成立或不稳。此时对 NVS 与目标 22 dB 的比较要先写“域不可比”。

## 需要调研
- Oxford-Spires 官方 processed 图的 ISP 色链（白平衡、tone mapping、天空曝光）。
- 其他论文是否在同色域报告 NVS PSNR。

在这两项查清前，不能把校准后的 PSNR 当作 SOTA 对比。