# Q1 calibration 标注包（uid 对位）

本包由 `scripts/s6_calibration_annotation.py export` 生成，仅含 **calibration**
子集（W-4 分离；acceptance 帧延后）。请仅在 `frames/` 上做人工视觉标注。

## 工作流（labelme，用户执行）

1. `conda activate labelme`（或使用已有 labelme），打开 `frames/`：
   `labelme frames/`
2. 每帧只画**动态物体**区域：多边形/矩形均可，标签名必须是 `dynamic`
   （`dynamic_human` 同样接受）。
3. 无法判定的像素（严重遮挡/无深度等）可画 `unknown`；未画的区域一律视为静态。
4. 没有动态物体的帧可以不画任何 shape，但必须**保存空 JSON**（双击确认即可）。
5. 把所有 JSON 存到本包 `labelme/` 目录，文件名保持 `kf{uid:06d}.json`
   （labelme 默认会在图片旁生成同名 `.json`，可直接移动/复制过来）。
6. 回传本包后，由 agent 运行：
   `python scripts/s6_calibration_annotation.py convert --pack-dir <本包>`
   生成 `masks/` 与 `converted_records.csv`；
   再运行 `validate` 生成 `validation.json`。

## 规则

- 掩膜只允许 {0=静态, 1=动态, 2=未知}；`unknown` 不计入 PSNR_static 分母。
- calibration 帧仅用于 M-detector 工具链 pilot 与检测器校准；
  **不得**与最终 acceptance 指标混用（W-4）。
- 标注记录请填 `annotation_record_template.csv`（annotator/时间/备注）。
