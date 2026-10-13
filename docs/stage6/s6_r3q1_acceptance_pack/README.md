# 轴二 acceptance 标注包（uid 对位）

本包由 `scripts/s6_calibration_annotation.py export --role acceptance` 生成，
仅含 **acceptance** 子集（与 21 帧 calibration 包无重叠，W-4）。
人工标注是轴二动态质量的唯一口径（plan §12.8.19），请仅在 `frames/` 上做人工视觉标注。

## 工作流（labelme，用户执行，与 calibration 包相同）

1. 打开 `frames/`：`labelme frames/`
2. 每帧只画**动态物体**区域：多边形/矩形均可，标签名必须是 `dynamic`
   （`dynamic_human` 同样接受）。
3. 无法判定的像素（严重遮挡/无深度等）可画 `unknown`；未画的区域一律视为静态。
4. 没有动态物体的帧也必须**保存空 JSON**。
5. JSON 存到本包 `labelme/`，文件名保持 `kf{uid:06d}.json`。
6. 回传后由 agent 运行 `convert` 与 `validate`。

## 规则

- 掩膜只允许 {0=静态, 1=动态, 2=未知}；`unknown` 不计入 PSNR_static 分母。
- 标注口径须与 calibration 包一致（同一标注者、同一标签规则）；
  若标注过程中改了规则，请在 `annotation_record_template.csv` 的 notes 写明。
- acceptance 帧**不得**用于调参，只用于最终验收指标。
- 标注记录请填 `annotation_record_template.csv`（annotator/时间/备注）。
