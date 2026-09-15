# T-B2-4 用户标注结果与机械计票（阶段 5 E-B2）

**日期**：2026-09-14
**来源**：plan.md §11.4 T-B2-4 / §11.5；用户 2026-09-14 完成人工标注
**状态**：用户标注已回传并完成机械计票。**Arm-1 = ghost 改善（better+same 14 > worse 4）+ 静态
质量 −0.485 dB（0.3--0.6 dB 中间档）→ 按 §11.5 属"中间状态"，转 Planner 裁定**。本文件不做
H2 最终判定；Arm-2/3 标注为补充记录（Planner 已将其排除出 T-B2-4 范围）。

## 1. 标注来源与 provenance（含范围偏差说明）

| 项 | 值 |
|----|----|
| 用户标注文件 | `output/eb2/floater_review_superseded_4arm/annotation_template.csv`（54 行 = 18 held-out 帧 × arm1/2/3，全部填写） |
| 对应蒙太奇 | `output/eb2/floater_review_superseded_4arm/montage_{000157..000293}.png`（四臂 4×2，RGB+共享色标 depth，seed=0 逐帧随机顺序，面板标注 arm 名） |
| 范围偏差 | Planner `61ea233` 将 T-B2-4 收窄为二路 Arm-0 vs Arm-1（当前模板 `output/eb2/floater_review/annotation_template.csv` 仍为空）。**用户实际标注的是被取代的四臂蒙太奇集**。两者使用**完全相同的 18 held-out 帧、相同渲染器与模型、相同 seed**，仅拼图布局不同，且四臂面板带 arm 名与 `panel_order.csv` 映射，因此 per-(frame, arm) 标签对 Arm-1 判定有效 |
| Coder 行为 | **未转录/未改写用户标签**到二路模板（避免制造"用户标注了二路蒙太奇"的假记录）；原文件保持用户原始内容，机械计票用只读脚本完成 |
| 计票脚本 | `scripts/eb2_summarize_annotation.py`（只读，标签 strip/lower 后按 §11.5 计数） |
| 计票输出 | `output/eb2/floater_review_superseded_4arm/annotation_summary.json` |

## 2. 机械计票（plan §11.5 冻结规则）

| 臂 | better | same | worse | inconclusive | 分母 | inconclusive 比例 | 机械结论 |
|----|--------|------|-------|--------------|------|-------------------|----------|
| **arm1（决策相关）** | **11** | **3** | **4** | 0 | 18 | 0% | **improved（11+3 > 4）** |
| arm2（补充） | 2 | 1 | 13 | 2 | 16 | 11.1% | not_improved（3 < 13） |
| arm3（补充） | 0 | 2 | 16 | 0 | 18 | 0% | not_improved（2 < 16） |

- 无非法标签；仅 `277/arm1` 的 `better ` 含尾随空格，脚本 strip 后计为 better。
- inconclusive 均 ≤5 帧（≤30%），无"无结论"触发。

### 2.1 Arm-1 逐帧标签（18 帧，供复核）

| kf | label | notes（用户原文，节选） |
|----|-------|------------------------|
| 157 | better | remains part of ghost |
| 165 | better | remains part of ghost |
| 173 | same | ghost almost remains whole, the transparency ascents a little |
| 181 | better | remains part of ghost |
| 189 | better | more cloud points pin to the scene |
| 197 | same | chair in scene is almost ignored |
| 205 | better | both of the depth graph fail to recognize the middle plant, arm0 has a small vacancy |
| 213 | same | both of the depth graph fail to recognize the middle plant and have small vacancy |
| 221 | worse | recognize the black plane as a deep hole |
| 229 | worse | recognize the black plane as a deep hole |
| 237 | worse | recognize the black items as deep holes |
| 245 | worse | recognize the black items as deep holes |
| 253 | better | the still man worn in black is recognized in a properer depth, compared to arm0 |
| 261 | better | less items are recognized as deep hole |
| 269 | better | expire a depth gradient strike |
| 277 | better | less items are recognized as deep hole |
| 285 | better | the depth gradient is more appropriate than arm0, but has some tiny vacancy |
| 293 | better | the depth gradient is more appropriate than arm0, but has some tiny vacancy |

## 3. 用户 notes 的主题（仅辅助解读，不参与机械判定）

- **Arm-1 的 better 多与 depth 伪影减少相关**：4 帧明确写"less items recognized as deep hole / depth
  gradient more appropriate / more cloud points pin to the scene"；同时多帧注明 ghost 只是部分缓解
  （"remains part of ghost"），并非完全消除。
- **Arm-1 的 4 个 worse 集中在 221--245**，均为"recognize the black plane/items as deep hole"，
  与 arm2/3 同期出现的同类深度误判（黑色物体被判为深洞）一致，属共享的深度伪影而非 arm-1 独有。
- **Arm-2**：165/173/181 出现"ghost 几乎消失但场景细节变少/变模糊"，其后大面积 vacancy/blur；
  与 T-B2-3 的 −2.50 dB 一致。
- **Arm-3**：大面积 vacancy、color blocks、近相机 ghost；与 −4.39 dB 及点数 −46% 一致。
- 深度图上的"黑色平面/物体被判为深洞"是多臂共有的观测，提示该现象可能来自渲染/深度估计本身，
  不是保护机制引入的；供 Planner 解释 Arm-1 的 worse 帧时参考。

## 4. 按 §11.5 的判定映射（机械结论，不做最终裁定）

- **ghost 项**：Arm-1 improved（14 > 4），满足"ghost 改善"的标注条件。
- **静态质量项**：T-B2-3 实测 held-out ΔPSNR −0.485 dB，**超过 0.3 dB 通过线但落在 0.3--0.6 dB
  中间档**（GT 静态 PSNR +0.149、未触静态 +0.336，SSIM −0.021；动态区 −1.410）。
- **§11.5 映射**："Arm-1 有 ghost 收益但静态质量回退在 0.3--0.6 dB 中间档（实测 −0.485 dB）→
  **中间状态，转 Planner 裁定**是否接受该权衡或调参（如 loss 权重分配、逐像素 SSIM/normal/dist
  mask）"。
- **失败项不触发**：Arm-1 观察到 ghost 改善，非"未改善"；最终是否接受 −0.485 dB 的权衡由 Planner
  决定（§11.5 明确把该权衡留给 Planner，Coder/Reviewer 不得代判）。
- Arm-2/3 虽被用户一并标注且均为 not_improved，但 Planner 已将其排除出 T-B2-4 范围，此处仅作
  补充证据；其静态质量（−2.50/−4.39 dB）也早已超过失败线。

## 5. 边界与剩余风险

1. **范围偏差待 Planner 确认**：用户标注来自被取代的四臂蒙太奇集而非二路模板。若 Planner 要求
   严格按 `61ea233` 的二路模板重新标注，需请用户重新填写；但帧集合/渲染/随机种子一致，且四臂
   拼图提供了更完整上下文，本记录按"用户标注有效"处理并显式登记偏差。
2. **主观性与深度伪影**：用户 notes 显示部分 better/worse 由深度图伪影驱动（黑色物体判为深洞），
   不是纯 ghost/floater 判断；冻结规则只按 label 计数，Planner 可在裁定中参考 notes 的这一成分。
3. **单 seed、跨 commit、单窗口**：沿用 T-B2-3 §5 的限制；Arm-1 的 −0.485 dB 无统计检验能力。
4. **不可代填**：本文件不修改任何 label；后续如需二路模板结果，必须由用户本人填写。

## 6. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-4 用户标注回传与机械计票（§11.5 规则）
代码修改：无（仅运行只读计票脚本 scripts/eb2_summarize_annotation.py；未修改用户标注文件）
实验命令与输入：conda run --no-capture-output -n gs_env python -B scripts/eb2_summarize_annotation.py
  --csv output/eb2/floater_review_superseded_4arm/annotation_template.csv
  --out output/eb2/floater_review_superseded_4arm/annotation_summary.json
产物路径：output/eb2/floater_review_superseded_4arm/annotation_template.csv（用户填写，54/54 行）、
  annotation_summary.json；本文件
实际结果（含失败样本）：
  arm1 better11/same3/worse4/inconclusive0 -> improved（分母 18）；
  arm2 2/1/13/2 -> not_improved（分母 16，11.1% inconclusive）；
  arm3 0/2/16/0 -> not_improved；无非法标签；用户 notes 见 §2.1/§3
验收门槛：用户标注已完成且覆盖全部 18 帧；机械计票通过；H2 最终判定转 Planner（中间状态）
边界条件与剩余风险：§5（用户标注的是被取代的四臂蒙太奇集而非二路模板，范围偏差需 Planner 确认；
  深度伪影影响部分标签；单 seed/跨 commit）
阶段性结论：Arm-1 ghost 改善成立（14>4）且静态回退 −0.485 dB 属中间档 → 按 §11.5 为"中间状态"，
  是否接受该权衡或调参由 Planner 裁定；阶段 5 仍未关闭
建议下一步：Planner 裁定 Arm-1 中间状态（接受权衡 / 调参重跑 / 要求二路模板重标）
论文证据更新：无（H2 最终判定未出，不得写入通过/失败结论）
```

## 7. 可溯源

| 项 | 值 |
|----|----|
| 用户标注 | `output/eb2/floater_review_superseded_4arm/annotation_template.csv`（用户原始内容，未修改） |
| 对应蒙太奇 | `output/eb2/floater_review_superseded_4arm/montage_*.png` + `panel_order.csv`（commit `d1abb09` 交付，commit `047ab11` 移入 superseded 目录） |
| 计票脚本 | `scripts/eb2_summarize_annotation.py`（commit `047ab11`） |
| 计票输出 | `output/eb2/floater_review_superseded_4arm/annotation_summary.json` |
| 质量数据 | `docs/stage5/eb2_quality_analysis.md`（T-B2-3，commit `a20d22a`） |
| 范围裁定 | plan.md §11.4 T-B2-4（Planner commit `61ea233`） |
