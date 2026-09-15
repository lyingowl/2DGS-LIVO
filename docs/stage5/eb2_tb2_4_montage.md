# T-B2-4 Ghost 残留人工评估蒙太奇（Arm-0 vs Arm-1，阶段 5 E-B2）

**日期**：2026-09-14
**来源**：plan.md §11.4 T-B2-4（Planner 2026-09-14 裁定二路范围，commit `61ea233`）；判定规则 §11.5
**状态**：**Arm-0 vs Arm-1 二路蒙太奇与空标注模板已交付**。用户随后对**被取代的四臂蒙太奇集**
完成了标注（见 `docs/stage5/eb2_tb2_4_annotation_results.md`）；当前二路模板 `annotation_template.csv`
仍为空，未由 Coder 转录。本文件不包含任何 ghost 结论、不代填 label；H2 的最终判定由 Planner 依据
标注计票（Arm-1 = 中间状态）与 T-B2-3 质量数据裁定。

## 0. 范围变更说明（可溯源）

- 本任务首次交付（commit `d1abb09`）按 T-B2-4 旧版做了四臂（Arm-0/1/2/3）4×2 蒙太奇 + 54 行
  模板。随后 Planner commit `61ea233` 依据 T-B2-3 分层证据裁定：**T-B2-4 范围限定为 Arm-1 vs
  Arm-0 二路对比**，Arm-2/3 排除（−2.5/−4.4 dB 远超失败线、代价全局性、纳入无决策价值）。
- 旧四臂产物已移出评审目录，保留在 `output/eb2/floater_review_superseded_4arm/`（不作为本轮判据）；
  评审目录 `output/eb2/floater_review/` 现仅含二路产物。

## 1. 实现与 provenance

| 项 | 值 |
|----|----|
| 脚本 | 扩展 `scripts/eval_floater_montage.py`（保留原 `--on/--off` 两臂模式；`--groups` 支持 N 臂，本任务用 2 臂；二路时标注模板为每帧一行） |
| 训练 commit | `7752c02`（T-B2-2）+ `a20d22a`（T-B2-3）；本任务不改训练/保护代码 |
| 帧集合 | held-out 全集 `test_every=8`，18 帧 [157,165,173,181,189,197,205,213,221,229,237,245,253,261,269,277,285,293]（**不允许**结果后挑选"ghost 明显帧"） |
| 比较对象 | Arm-0 `output/S3_D01_train`（基线） vs Arm-1 `output/eb2/arm1_loss_mask`（loss-mask） |
| 面板顺序 | 每帧左右顺序用固定 seed=0 随机（`random.Random(0)` 按帧序消费）；映射记录在 `panel_order.csv`，面板左上角也标注 arm 名 |
| 图像布局 | 2 列 × 2 行：上排 RGB（render clamp [0,1]），下排 depth（`surf_depth`，两臂共享 1%--99% 分位色标）；每帧 640×502 PNG |
| 渲染口径 | 与 T-B2-2 训练一致：320×240、`pinhole_m3dgr.yaml`、`gaussian_renderer.render`、`depth_ratio=0.0` |
| 标注模板 | `annotation_template.csv`：`frame_id, label, notes`，18 行（每帧一行），**label 列 100% 留空**；label 指 Arm-1 相对 Arm-0 的 ghost/floater 表现 |

命令（gs_env / RTX 3060 6GB）：

```bash
conda run --no-capture-output -n gs_env python -B scripts/eval_floater_montage.py \
  --groups arm0=output/S3_D01_train,arm1=output/eb2/arm1_loss_mask \
  --reference_arm arm0 --seed 0 \
  --replay_dir output/record_run_v3/recordings/run_003 \
  --out_dir output/eb2/floater_review
```

最小可行性测试：先以 `--limit 2` 生成 2 帧并人工目检（面板可读、标签清晰、左右顺序随机、模板为空），
再执行全量 18 帧；同时用 `--on/--off` 跑 2 帧回归确认旧模式未被破坏。

## 2. 产物与机器校验

| 产物 | 数量/内容 | 校验 |
|------|-----------|------|
| `output/eb2/floater_review/montage_{frame_id:06d}.png` | 18 张（`montage_000157.png` … `montage_000293.png`） | 全部存在、尺寸 640×502、非空 |
| `output/eb2/floater_review/annotation_template.csv` | 18 行，字段 `frame_id,label,notes` | label 全空；frame_id 覆盖 18 held-out 帧且无重复 |
| `output/eb2/floater_review/panel_order.csv` | 18 行（`frame_id,panel_order_seed,order,panel_A,panel_B`） | 每帧 `panel_A/panel_B` 恰为 arm0/arm1 的某种顺序 |
| `output/eb2/floater_review/README_annotation.md` | 用户标注说明 | 含帧集合、左右随机、判定规则、缺失处理、ghost/空洞区分提示 |

脚本内断言（运行通过）：montage 覆盖 == held-out 帧数、标注行数 == 18、label 全空、每个 PNG 非空。
**未生成任何自动 better/worse 分数**。

## 3. 预冻结判定规则（plan §11.5，用户标注时执行）

- 用户逐帧在 `label` 列填 `better` / `same` / `worse` / `inconclusive`（Arm-1 相对 Arm-0）。
- **ghost 改善**：Arm-1 better 帧数 + same 帧数 > worse 帧数；**未改善**：worse ≥ better+same。
- **无结论**：inconclusive（含留空）帧数 >30% held-out 总数（18 帧的 30% = 5.4，即 ≥6 帧）。
- **缺失处理**：无法辨别的帧可留空或标 `inconclusive`，该帧从分母排除。
- **禁止**：Coder/Reviewer 不得代填 label、不得用 T-B2-R 代理指标或任何自动分数替代用户标注
  （[[feedback_visual_confirmation]]）。
- 标注时请在 `notes` 列区分"ghost 残留"与"删除后未及时重建的空洞"（plan §11.6）。

## 4. 标注结果汇总脚本（只读，规则机械执行）

`scripts/eb2_summarize_annotation.py` 支持二路（`frame_id,label,notes`）与多臂（含 `arm_id`）两种
schema：逐帧计数 better/same/worse/inconclusive、计算分母与 inconclusive 比例，输出
`improved` / `not_improved` / `no_conclusion` 并写 `annotation_summary.json`。脚本**不做视觉判断**。

用合成数据（`/tmp/opencode/ann2/`，**非真实标注**）验证四种路径：

| 合成场景 | 结果 |
|----------|------|
| 空模板 | `no_conclusion`（inconclusive 100%），rc=2 |
| 10 better / 5 same / 3 worse | `improved`，rc=0 |
| 2 better / 3 same / 13 worse | `not_improved`，rc=0 |
| 8 inconclusive + 10 worse（44.4% >30%） | `no_conclusion`（分母 10），rc=2 |

用户标注完成后运行：

```bash
conda run --no-capture-output -n gs_env python -B scripts/eb2_summarize_annotation.py \
  --csv output/eb2/floater_review/annotation_template.csv \
  --out output/eb2/floater_review/annotation_summary.json
```

## 5. 与 T-B2-3 的关系（供判定参考，不干预用户视觉判断）

T-B2-3（`docs/stage5/eb2_quality_analysis.md`）：Arm-1 held-out ΔPSNR −0.485 dB（0.3--0.6 dB 中间
档），GT 静态 PSNR +0.149（SSIM −0.021）、动态区 −1.410、未被掩膜覆盖的动态像素 −4.257。用户标注
只回答"ghost 是否改善"；H2 最终判定由 Planner 结合该质量权衡与本次标注按 §11.5 给出。面板左右顺序
已逐帧随机化，请按画面本身判断，勿按 arm 身份预期推断。

## 6. 用户操作请求

请打开 `output/eb2/floater_review/montage_*.png`（18 张），对照 `panel_order.csv` 确认左右面板身份，
在 `annotation_template.csv` 中逐帧填写 `label`（better/same/worse/inconclusive）与 `notes` 后回传
（保持 CSV 路径不变即可）。填写期间无需运行其他脚本；完成后汇总脚本会按 §11.5 规则输出 Arm-1 结论。

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-4（ghost 人工评估蒙太奇；Planner 裁定二路 Arm-0 vs Arm-1）
代码修改：扩展 scripts/eval_floater_montage.py（--groups 支持 N 臂；二路模式 2x2 RGB+共享色标
  depth、左右顺序 seed=0 逐帧随机、panel_order/README、模板 frame_id,label,notes）；新增只读汇总
  脚本 scripts/eb2_summarize_annotation.py（支持二路/多臂 schema）；不改训练/保护代码
实验命令与输入：§1 命令（--limit 2 smoke + 旧 --on/--off 回归 + 全量 18 帧）；输入 Arm-0/Arm-1
  iter1000 PLY + held-out 18 帧
产物路径：output/eb2/floater_review/montage_{000157..000293}.png（18 张）、annotation_template.csv
  （18 行空 label）、panel_order.csv、README_annotation.md；旧四臂产物移至
  output/eb2/floater_review_superseded_4arm/；本文件
实际结果（含失败样本）：
  18/18 帧覆盖、640×502 可读；模板 18 行 label 全空；panel_order 每帧为 arm0/arm1 随机顺序；
  首次四臂交付因 Planner commit 61ea233 范围收窄被二路版本取代（旧产物保留可溯源）
验收门槛：T-B2-4 的 Coder 交付验收通过（覆盖完整、模板格式正确、label 全空、无自动分数）；
  H2 仍待用户标注回传后由 Planner 判定
边界条件与剩余风险：单 seed/跨 commit 限制沿用 T-B2-3；标注主观性；inconclusive >30%（≥6 帧）触发
  无结论；用户需在 notes 区分 ghost 残留与遮挡空洞（plan §11.6）
阶段性结论：二路蒙太奇材料就绪，等待用户标注；当前无 ghost 改善/未改善结论
建议下一步：用户完成 18 帧标注 → 运行 eb2_summarize_annotation.py → Planner 按 §11.5 判定
论文证据更新：无（用户标注未完成，H2 未判定）
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §11.4 T-B2-4、§11.5（Planner `61ea233` 二路裁定）；review.md §AR/§AS |
| 脚本 | `scripts/eval_floater_montage.py`（本提交扩展）、`scripts/eb2_summarize_annotation.py`（本提交新增） |
| 产物 | `output/eb2/floater_review/`（18 PNG + annotation_template.csv + panel_order.csv + README_annotation.md）；旧四臂产物 `output/eb2/floater_review_superseded_4arm/` |
| 被取代交付 | commit `d1abb09`（四臂蒙太奇，范围收窄后不再作为判据） |
| 四臂产物 | `output/S3_D01_train/`、`output/eb2/arm1_loss_mask/`（T-B2-2 提交 `7752c02`） |
| 环境 | gs_env / RTX 3060 Laptop 6GB；无新增依赖 |
