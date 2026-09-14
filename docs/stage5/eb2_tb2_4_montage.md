# T-B2-4 Ghost 残留人工评估蒙太奇（阶段 5 E-B2）

**日期**：2026-09-14
**来源**：plan.md §11.4 T-B2-4；判定规则 §11.5（预冻结）
**状态**：**蒙太奇与空标注模板已交付，等待用户手工标注**。本文件不包含任何 ghost 结论、不代填
label；H2 在用户标注回传前保持未判定。T-B2-4 由用户于 2026-09-14 在 T-B2-3 交付后授权启动
（对应 §11.4 T-B2-4 前置条件的 Planner 决定）。

## 1. 实现与 provenance

| 项 | 值 |
|----|----|
| 脚本 | 扩展 `scripts/eval_floater_montage.py`（保留原 `--on/--off` 两臂模式，新增 `--groups` 四臂模式） |
| 训练 commit | `7752c02`（T-B2-2 三臂训练）+ `a20d22a`（T-B2-3 评估）；本任务不改训练/保护代码 |
| 帧集合 | held-out 全集 `test_every=8`，18 帧 [157,165,173,181,189,197,205,213,221,229,237,245,253,261,269,277,285,293]（**不允许**结果后挑选"ghost 明显帧"） |
| 面板顺序 | 每帧用固定 seed=0 随机排列 4 臂（`random.Random(0)` 按帧序消费），避免位置偏好；映射记录在 `panel_order.csv`，面板左上角也标注 arm 名 |
| 图像布局 | 4 臂 × 2 行：上排 RGB（render clamp [0,1]），下排 depth（`surf_depth`，四臂共享 1%--99% 分位色标，便于跨臂比较）；每帧 1280×502 PNG |
| 渲染口径 | 与 T-B2-2 训练一致：320×240、`pinhole_m3dgr.yaml`、`gaussian_renderer.render`、`depth_ratio=0.0` |
| 标注模板 | `annotation_template.csv`：`frame_id, arm_id, label, notes`，每帧每臂一行（3×18=54 行，不含 Arm-0），**label 列 100% 留空** |

命令（gs_env / RTX 3060 6GB）：

```bash
conda run --no-capture-output -n gs_env python -B scripts/eval_floater_montage.py \
  --groups arm0=output/S3_D01_train,arm1=output/eb2/arm1_loss_mask,arm2=output/eb2/arm2_soft_decay,arm3=output/eb2/arm3_hard_prune \
  --reference_arm arm0 --seed 0 \
  --replay_dir output/record_run_v3/recordings/run_003 \
  --out_dir output/eb2/floater_review
```

最小可行性测试：先以 `--limit 2` 生成 2 帧（`/tmp/opencode/floater_smoke/`）并人工目检确认面板可读、
标签清晰、顺序随机、模板为空，再执行全量 18 帧。

## 2. 产物与机器校验

| 产物 | 数量/内容 | 校验 |
|------|-----------|------|
| `output/eb2/floater_review/montage_{frame_id:06d}.png` | 18 张（`montage_000157.png` … `montage_000293.png`） | 全部存在、尺寸 1280×502、非空 |
| `output/eb2/floater_review/annotation_template.csv` | 54 行（18 帧 × arm1/2/3） | 表头 `frame_id,arm_id,label,notes`；label 全空；(frame,arm) 无重复；arm_id 仅 arm1/2/3 |
| `output/eb2/floater_review/panel_order.csv` | 18 行（每帧 `panel_A..panel_D` + seed） | 每帧 4 臂恰好各出现一次（排列校验通过） |
| `output/eb2/floater_review/README_annotation.md` | 用户标注说明 | 含帧集合、判定规则、缺失处理 |

脚本内断言（运行通过）：montage 覆盖 == held-out 帧数、标注行数 == (臂数−1)×帧数、label 全空、
每个 PNG 非空。**未生成任何自动 better/worse 分数**。

## 3. 预冻结判定规则（plan §11.5，用户标注时执行）

- 每帧每臂（Arm-1/2/3）对比 Arm-0，在 `label` 列填 `better` / `same` / `worse` / `inconclusive`
  （模糊或不确定）。
- **判定**：某臂 better 帧数 + same 帧数 > worse 帧数 → 该臂 ghost 改善；inconclusive 帧不计入
  分子分母。
- **缺失处理**：某帧无法辨别可留空或标 `inconclusive`，该帧从该臂分母排除；若某臂 inconclusive
  帧数 >30% held-out 总数（18 帧的 30% = 5.4 帧，即 ≥6 帧）→ 该臂触发**无结论**，不得强行按剩余
  帧判定。
- **禁止**：Coder/Reviewer 不得代填 label、不得用 T-B2-R 代理指标或任何自动分数替代用户标注
  （[[feedback_visual_confirmation]]）。

## 4. 标注结果汇总脚本（只读，规则机械执行）

新增 `scripts/eb2_summarize_annotation.py`：读取用户填好的 CSV，逐臂统计
better/same/worse/inconclusive、计算分母与 inconclusive 比例，并按上述规则输出
`improved` / `not_improved` / `no_conclusion`，写入 `annotation_summary.json`。脚本**不做视觉判断**，
只做计数与阈值判断；空模板运行时返回码 2 且明确"无结论/未完成"。

用合成数据（`/tmp/opencode/ann_test/`，**非真实标注**）验证三种路径：

| 合成场景 | 结果 |
|----------|------|
| 空模板 | 三臂全部 `no_conclusion`（inconclusive 100%），rc=2 |
| arm1 = 10 better/5 same/3 worse；arm2 = 2/3/13；arm3 = 18 same | arm1 `improved`、arm2 `not_improved`、arm3 `improved`，rc=0 |
| arm1 = 8 inconclusive + 10 worse（44.4% >30%）；arm2/3 正常 | arm1 `no_conclusion`（分母 10）、arm2/3 `improved`，rc=0 |

用户标注完成后运行：

```bash
conda run --no-capture-output -n gs_env python -B scripts/eb2_summarize_annotation.py \
  --csv output/eb2/floater_review/annotation_template.csv \
  --out output/eb2/floater_review/annotation_summary.json
```

## 5. 与 T-B2-3 的关系（供用户标注时参考，不影响盲标）

T-B2-3（`docs/stage5/eb2_quality_analysis.md`）已给出静态质量差值：Arm-1 −0.485 dB（中间档，
静态 PSNR 略正、SSIM 略降、动态区退化）、Arm-2 −2.500 dB、Arm-3 −4.389 dB（失败档）。用户标注
只回答"ghost 是否改善"；H2 的最终判定由 Planner 结合 T-B2-3 质量档位与本次标注按 §11.5 给出。
**标注时请勿参考各臂身份做预期推断**：面板顺序已逐帧随机化，请按画面本身判断 better/same/worse。

## 6. 用户操作请求

请打开 `output/eb2/floater_review/montage_*.png`（18 张），对照 `panel_order.csv` 确认面板身份，
在 `annotation_template.csv` 中逐行填写 label 后回传（保持 CSV 路径不变即可）。填写期间无需运行
其他脚本；完成后本仓库的汇总脚本会按 §11.5 规则输出每臂结论。

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-4（ghost 残留人工评估蒙太奇；用户授权启动）
代码修改：扩展 scripts/eval_floater_montage.py（新增 --groups 四臂模式/固定 seed 随机排列/共享
  depth 色标/空标注模板/panel_order/README，保留 --on/--off 兼容）；新增只读汇总脚本
  scripts/eb2_summarize_annotation.py；不改训练/保护代码
实验命令与输入：§1 命令（--limit 2 smoke 后全量 18 帧）；输入四臂 iter1000 PLY + held-out 18 帧
产物路径：output/eb2/floater_review/montage_{000157..000293}.png（18 张）、
  annotation_template.csv（54 行空 label）、panel_order.csv、README_annotation.md；本文件
实际结果（含失败样本）：
  18/18 帧覆盖、1280×502 可读；模板 54 行 label 全空、(frame,arm) 无重复；panel_order 每帧为
  4 臂排列；smoke 阶段曾修正两处实现问题（无用的 colormap 变量、相机尺寸改从 render 张量读取）
验收门槛：T-B2-4 的 Coder 交付验收通过（覆盖完整、模板格式正确、label 全空、无自动分数）；
  H2 仍待用户标注回传后由 Planner 判定
边界条件与剩余风险：§5/§3（单 seed/跨 commit 限制沿用 T-B2-3；标注主观性；inconclusive >30% 触发
  无结论；遮挡空洞与 ghost 残留需用户在 notes 中区分，plan §11.6）
阶段性结论：蒙太奇材料就绪，等待用户标注；当前无 ghost 改善/未改善结论
建议下一步：用户完成 18 帧 × 3 臂标注 → 运行 eb2_summarize_annotation.py → Planner 按 §11.5 判定
论文证据更新：无（用户标注未完成，H2 未判定）
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §11.4 T-B2-4、§11.5（2026-09-14 版）；review.md §AR/§AS |
| 脚本 | `scripts/eval_floater_montage.py`（本提交扩展）、`scripts/eb2_summarize_annotation.py`（本提交新增） |
| 产物 | `output/eb2/floater_review/`（18 PNG + annotation_template.csv + panel_order.csv + README_annotation.md） |
| 四臂产物 | `output/S3_D01_train/`、`output/eb2/arm{1,2,3}_*/`（T-B2-2 提交 `7752c02`） |
| 环境 | gs_env / RTX 3060 Laptop 6GB；无新增依赖 |
