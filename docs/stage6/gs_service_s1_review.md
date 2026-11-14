# GS-S1 独立审查（Reviewer，Haiku 5.5）

## 定点关闭（2026-10-30，同轮，只读 CPU）

**裁定：本轮审查关闭（附两处报告措辞待 Coder 修正）。** 修订（`revision1/`、`task.patch`、更新后的 `gs_service_s1_report.md` 与 JSON）关闭了原审查提出的实际口径问题；`revision1/check_revision.py` 17 项断言 PASS。单点 AUX 提案不因此通过，待定。后续用户已选"先补齐主点投影支持，CPU 验证"，不安排渲染或训练。

**以下建议已被更正，不再作为本审查的执行依据：**

1. **旧终点缺 checkpoint（原第 5 节撤回；结论不变）**：`service_runtime_r1` 旧 139.2 s 终点 attempt（`attempt_20261023T073003Z`）下没有 `.pth` 或 `.png`（GS-Q1 复核已确认，`gs_quality_service_q1_review.md` 第 22、32 行）。原第 5 节"输入：`service_runtime_r1/ctl_s0` 现有 checkpoint"不可执行，同 checkpoint 配对渲染计划撤回。
   **更正（两个 attempt 必须区分）**：GS-Q1 新失败 attempt（`docs/stage6/gs_quality_service_q1_report.md` 第 76 行）保存了诊断 checkpoint `terminal_000456.pth`（iteration 456，38,931 Gaussians，131.110 s）。该 checkpoint 仅对水位以下的 36/40 相机做诊断渲染，PSNR mean 14.4281，不是固定 40 终点，不能用于主表或终点初标。它是诊断 checkpoint，但**不是** `service_runtime_r1` 旧 139.2 s 终点的 checkpoint，也不能与 14.58 dB 比较。
2. **18.59 dB 不是严格可达上界（原 §0 第 2 条、§2、§5、review.md 摘要撤回"上界"措辞）**：它只是 GT 与 GT 平移 (4.40, 2.77) px 之间的 PSNR，是图像平移敏感性测量。模型几何与颜色可调整，不能把它当作任意可训练高斯模型的可达上限；也不能算作 14.58 dB 的扣分，更不能单独决定性能与几何的优先级。
3. **投影数字撤回为预测（原 §4.2、§4.3）**：+369/+413、834/878、6.20/6.53 iter/s，以及 timely 上界 19–29/337，只作为算术记录，不作收益估计。B 帧 13/23 只保留为"首次选择落在 0.8/1.0 s 内的帧数"计数。
4. **dynamic_order_live 风险范围（原 §4.4）**：仅在 `--dynamic_order_live` 开启的组合中适用；N0 配置中该键不存在，不是本次实际泄漏。保留为未定候选，本阶段不要求补生产守卫。
5. **服务侧 TB/FPS/抽样占比（原 §4.5）**：撤回，不再引用 29.6%、39.1%、52.60 s、140 s 窗口占比。

**修订关闭情况（F1–F13）：**

| # | 状态 | 依据 |
|---|---|---|
| F1 sync 符号 | 符号关闭，计数措辞待 Coder | 报告已写明 manifest odom−rgb 与训练 rgb−odom 符号相反、数值一致；"3 例双方为 0"应改为 2 例（见剩余问题） |
| F2 四键 K 汇总/产物 | 关闭 | `camera_chain.json` 由当前脚本重生成，`max_abs_intrinsic_4key_diff=0.0`；旧 303.9 为 calib fy 607.835 与 scaled fy 303.918 相减的结果（数值核对一致） |
| F3 主点遗漏 | 关闭（措辞） | 影响未量化，不引用平移 PSNR 作上界或扣分 |
| F4–F6 收益与同代码配对 | 关闭 | 收益预测与上界撤回；候选的验证设计要求同代码、同输入、同预算 OFF/ON 配对 |
| F7 循环非门控耗时 | 关闭 | 59.21 s 写为对应 skip 的循环，含锁等待与通用循环开销，未分离，不称可回收 |
| F8/F10 TB/FPS/抽样占比 | 关闭 | 撤回；`check_revision.py` 断言相关键已不存在 |
| F9 循环序号 | 关闭 | 报告与 `train_slam.py:4333` 一致，标注为循环序号 |
| F11 跨窗计数 | 关闭（事件级） | 唯一周期 `rgb:180`，selected 早于 t0 106.090 ms，完成晚于 t0 15.012 ms；计数 465 = 464 + 1 |
| F12 unknown_provenance 与代码推断 | 关闭 | 事件记录 `unknown_provenance`；`missing bag record provenance` 标注为分类器返回文本的推断 |
| F13 深度消费点 | 降级为候选边界 | 仅 `dynamic_order_live` 开启时适用，N0 未开启，报告已如实说明 |

**剩余问题（非阻断，记录即可）：**

- `revision1/fix.patch` 只含 revision1 下 3 个新文件，不包含对报告、JSON 与脚本的修改，因为这些文件相对开工基线是未跟踪文件。修订的权威增量应取 `revision1/before/` 与当前文件的差分，最终状态以 `task.patch` 为准。
- `task.patch` 中 `docs/paper_evidence.md` 的段只有 `---/+++` 头，没有 `diff --git` 行。`git apply` 可接受，格式不规范。
- **报告两处措辞仍待 Coder 修正（未由审查改动，Coder 报告保持原文）**：① F1 处"本运行 7 例均满足 manifest = −training，含 3 例双方为 0"应为 2 例（ordinal 24、34；kf 运行为 25、38）；② §5 中"131.1 s 诊断 checkpoint 也不是 139.2 s 旧终点"的表述本身正确，无需修改。原审查"131.1 s 不是 checkpoint"的说法是错误的，已撤回（见上条更正）。
- `check_revision.py` 的 F1 示例断言恒为真，只是记录，不构成独立校验。
- 仍未知：33/40 身份无训练侧对照；主点遗漏对绝对 PSNR 的影响未量化；0.5 px 像素约定待下一轮 CPU 核实；`sources.sha256` 中两条 npz 目录聚合哈希未重算。

**下一方向（用户已选）：** 仅 CPU 主点投影支持核实，即确认 `ndc2pix` 与 `compute_transmat` 能否消费非对称投影，检查 `tanfovx/tanfovy` 的用途，并确认 0.5 px 约定。不渲染、不训练、不改生产代码，不替 Planner 决定 GPU 新任务。

---

以下为原审查正文，保留原事实；上方更正优先。

日期：2026-10-30。范围：只读复核 `docs/stage6/gs_service_s1_report.md`、`output/s6/gs_service_s1/task.patch` 及其引用的原始证据。未训练、未渲染、未探测 GPU、未访问 ROS/bag；未改生产代码、raw、`plan.md` 或 Coder 报告。

## 0. 结论

**有条件通过：数据与计数可采信，需修订 9 处表述与 1 个产物；单点提案撤回为"待定"，本轮唯一下一方向改为评测几何的同 checkpoint 配对诊断。**

1. **评测相机链**：40 个评测身份对生产 ATS 配对在 w2c、缩放内参四键、图像 MD5、记录号、时间上一致（独立复算 0 差）；训练侧 7 个身份的 R/T/内参/尺寸/RGB 逐字段一致（≤1e-7）。这只证明"同一源记录 → 两侧共用的构造路径"，**不能**证明物理标定正确（见第 2 节）。33/40 身份无训练侧对照，报告已登记。
2. **主点遗漏是训练与评测共有的投影近似，不是已证的评测错误，也不能被"两侧一致"排除。** 纯 (4.40, 2.77) px 平移时，参考图 GT 与平移 GT 的 PSNR 均值为 **18.59 dB**（40 张，min 16.79 / max 21.94）。这是同一投影下的**可达上界**，不是对 14.58 dB 的扣分，也不能据此断言它"解释"了 14.58。
3. **服务归因**：W 内计数（selected 1413、skip 948、完成 465、cycle 表 464+945+3+1）可复算闭合。465 与 464 的差值已在事件级确认：1 个在 W 起点后约 15 ms 完成的周期，其 selected 位于 W 之前（`rgb:180`），报告的解释成立。
4. **单点提案**：`drop_depth_continue_rgb` 的代码路径存在未登记的深度消费点（第 4.4 节），收益数字是冻结时刻上界，且验证设计用的是不同历史运行作对照。本轮不接受其作为下一步定案。

## 1. 已复算、可采信的项

| 项 | 复算结果 | 来源 |
|---|---|---|
| 40 对生产 ATS：w2c / fx,fy,cx,cy / MD5 / 记录号 | max \|Δw2c\| 8.9e-16（逐对最大）；四键缩放内参差均 0.0；0 失配 | `review_evidence/gs_s1_review_recheck.py`，`recheck.json` |
| 训练侧 7 身份 R/T/内参/尺寸 | R ≤2.96e-8，T ≤9.70e-8，cx/cy/fx/fy 差 0.0 | `analysis/camera_chain.json` |
| 缩放比 | calib/scaled 全为 2.0（640→320） | 同上 |
| 主点偏移 | cx−160 = 4.3989，cy−120 = 2.7666 px | 同上 |
| 同窗计数 | W=134.4512 s；selected 1413，skip 948（unknown 945，no_param 3），完成 465（窗口内）；全运行完成 480、窗口前 15 | 独立调用 `tm_service_runtime` |
| 465 vs 464 | 1 个完成周期 selected 在 W 前（`rgb:180`，t0+15 ms）；其余 464 与 cycle 表一致 | 同上 |
| B 帧（215 未完成成熟，205 有选择） | 接收→首次选择中位 2.39 s，p90 约 4.5–4.7 s（分位数定义略有差异） | 同上 |
| 1 s 门的反事实上界 | 若 B 帧首次选择即完成：计入 timely 的上界 13（≤0.8 s）～23（≤1.0 s）帧 | 同上 |
| cloud unknown | `cloud_outcome` reason=`unknown_provenance`，`source_association_status=unknown` 共 1538 条 | `ctl_s0/r4/events.jsonl` |
| bag provenance 重复 header | cloud 5859 条，唯一 header 4113，重复组 1432（3178 条） | `ctl_s0/bag_provenance.jsonl` |
| N0 配置 | `aux_depth_unknown_policy=skip`；`dynamic_order_live` 未出现在配置中 | `ctl_s0/slam_cfg.json` |

## 2. 评测几何：审查结论与未排除项

**已实现检查（代码）**：
- `scene/cameras.py:57` 调用 `utils/graphics_utils.py:getProjectionMatrix`，投影矩阵左右/上下对称，只取 FoVx/FoVy；`scene/cameras.py` 与 `gaussian_renderer/__init__.py` 中不出现 `cx/cy`；`GaussianRasterizationSettings` 无主点字段。
- 训练（`scene/__init__.py` 的 `_keyframe_to_camera`）与评测（`utils/terminal_eval.py:build_cameras`，经 `utils/camera_utils.Camera` → `scene.cameras.Camera`）共用同一投影路径。
- 光栅化器 `compute_transmat` 使用完整 projmatrix 与固定的 ndc→pixel 仿射映射，因此**非对称投影在数学上可在内核中生效**（需 CPU 单点验证，见第 5 节）。

**结论**：
- 共有遗漏确实存在：投影把主点固定在图心，相对记录的 cx/cy 有 4.40/2.77 px 偏移（常数像素平移，与深度无关）。
- 它对训练和评测**同向**作用，所以它不会造成评测与训练之间的错位；但它使两侧都偏离真实相机，**是一个真实的共同模型误差**。
- 影响未量化：18.59 dB 是"完美拟合错误几何时的上界"，并非实际扣分。14.58 dB 中有多少来自该遗漏，目前无法判定；不能说它"完全无影响"，也不能说它"解释了 14.58"。
- 0.5 px 约定歧义：光栅化器 ndc2pix 以像素角点坐标映射（图心为 W/2），OpenCV 类 cx 常用像素中心约定。若按中心约定，偏移约为 3.9 px。这需要在诊断中一并确认。
- **是否应优先修评测几何**：不应只改评测。训练与评测共用投影，仅改评测会让评测几何与已训练 checkpoint 的学习几何不一致。正确顺序是：先做同 checkpoint 的**仅评测**配对诊断（第 5 节），量化后再决定是否需要训练侧的相机模型修复（那将是单独的新训练任务）。

**未排除**：33/40 身份的训练侧相机对照；`tanfovx/tanfovy` 在内核中的其他用途（若与对称假设耦合，非对称投影需同步处理）；绝对 PSNR 对主点的敏感度。

## 3. 学习趋势

- 同视图对：4 个 UID 各 2 个点，全部 loss 下降、train PSNR 上升（+0.53/+1.69/+1.75/+0.71 dB）。
- 样本量太小，不足以证明全局收敛；混合随机视角的 loss/PSNR 不能作为趋势依据。
- 报告中写"iter 跨度 ≤60"：loss_log/TB 的 `iteration` 是**循环计数**（`train_slam.py:4333` 在门控之前递增，包括 skip 周期），不是完成更新数。应改写为"循环序号"。
- 14.58 dB 不能被直接判为"未学习"，也不能判为"已达上限"；本轮只说"收敛未验证"。

## 4. 服务归因：修订项

### 4.1 skip 循环 59.21 s / 44%

- 循环切分正确：每个循环 = 相邻 selected 之间；sel→terminal 与 terminal→next sel 两半相加等于循环 wall；各类别加总 + residual 等于 W。
- **sel→skip 半段（34.4 ms 均值）**包含：`selected` 发出（`train_slam.py:4529`）→ `with gaussians_lock:` 获取等待（约 `:4540`）→ 门控 → skip 事件（锁内）。锁等待与门控各自无计时（未开 `enable_render_breakdown`，配置为 false），**不可分离**。
- **skip→next sel 半段（28.2 ms 均值）**包含循环后续开销（`iteration+=1`、poll、resources、deadline 检查等），这些开销在完成周期中同样存在（完成周期的该半段为 58.7 ms）。
- 因此 **不能说 59.21 s 均由门控造成，也不能说可全部回收**。应写为："这些循环对应 skip；其中门控本身的 wall 占比未直接计时，锁等待与循环开销未分离。"

### 4.2 "+350～410 有效完成，3.46→6.1～6.5 iter/s"

- 这是把 skip 周期全部按完成周期成本（mean 160.5 ms 或 p50 143.5 ms）复用的**理论上界**：mean 成本 → +369 次、834 次、6.20/s；p50 成本 → +413 次、878 次、6.53/s。报告的区间 350～410 无法从表格精确复现（下端对应约 169 ms 成本）。
- 该上界忽略：B 帧被替换后采样分布的改变、无深度 RGB 步的实际成本（可能更低或不同）、时序重排。它是**假设上界，不是预测**，应明确标注。

### 4.3 "1 s 首更新门"——原文内部矛盾，需修订

- 原文同时写"不会改善 1 s 首更新门"和"6→22/337"。两者矛盾。
- 复算：按冻结时刻，假设 B 帧首次选择即完成，计入 timely 的上界为 19～29/337（5.6%～8.6%）。
- 修订为："1 s 门会有有限改善（上界约 +13～23 帧），远低于 95% 门（需 321/337），本方案不能单独通过门控。"
- 不得把冻结时刻的首次选择当作新策略的反事实。

### 4.4 单点提案 `drop_depth_continue_rgb`——阻断项

- **深度消费点未闭合**：训练主路径（`train_slam.py:4749–4756`、`:4904`）正确使用局部视图；但 `_dynamic_order_live_render`（`:3996–4035`）读取**共享** `camera.lidar_depth` 与 `camera.lidar_depth_dt`。该路径在 `--dynamic_order_live` 开启时生效，drop 会在此处消费 unknown 深度。N0 中关闭（配置中无该键），但提案若启用该路径必须：要么在 drop 与 dynamic_order_live 互斥处 fail-fast，要么把该闭包改为使用局部视图。
- **验证设计不合规**：报告的 (d) 把新 ON 与历史 14.58 dB 并列，属于"不同历史窗口/不同代码"的对照。单变量性能与质量判定必须用同代码、同输入、同预算的 OFF/ON 配对（不是新 ON 对旧 N0）。
- **依据链条**：报告说 R4 事件中的 `reason=missing bag record provenance` 是 cloud unknown 的来源。事件中实际记录的是 `unknown_provenance` / `source_association_status=unknown`；`missing bag record provenance` 是 `utils/tmr_boundary.py:_classify_bag_record` 的返回值，未落盘。二者的映射是**代码推断**，应如此标注。
- **身份修复是否改变路径**：工作树中 `utils/tmr_boundary.py` 的未提交改动仅涉及 `deadline_offset_sec`，`_classify_bag_record` 的分类逻辑未变；N0 同样的 unknown 路径仍适用。KF-D 旧数据与"加了 auxiliary_status 字段"的变化仅在代码层面确认，未逐条复核旧运行。

### 4.5 其他计时口径

- `iter_time` TensorBoard 样本 483 个，与整次运行 480 个 `optimizer_completed` 同量级，而窗口内只有 465 个。分子很可能是整次运行，不是 W 内。报告的"39.84 s = 29.6% of W"分子分母口径不一致，应按 step 对齐 W 后重算，或撤回该占比。
- `fps_log` 的 140 s 窗口与 W=134.45 s 不是同一窗口，不能直接比较 57.03/140 与 W 占比。
- `loss_log` 40 行是全运行抽样（每 10 个循环序号，且只在完成后写入），按 464 次放大为 52.60 s 属于外推，报告已标注"抽样"，可保留但不应称为 W 内精确值。

## 5. 唯一下一方向（本轮提案，不运行）

**GS-S2：同 checkpoint 仅评测的主点配对诊断。**

- **输入**：`service_runtime_r1/ctl_s0` 现有 checkpoint（不训练）；固定 40 参考包与 `fixed40_eval_manifest.json`。
- **臂 A（当前）**：现有对称投影的 fixed40 评测结果（已有 14.5808 dB，可直接引用）。
- **臂 B**：同 checkpoint、同 40 视图、同 PSNR/渲染代码，仅把投影改为由 manifest 的 cx/cy 构造的非对称视锥（left/right/top/bottom 按 `cx, cy, fx, fy, W, H` 推导，pixel 约定需在该步确认）。
- **CPU 前置检查（无 GPU）**：用 numpy 对若干随机 3D 点，比较 K 投影与非对称 projmatrix 经 `ndc2pix` 映射的像素坐标，应在 1e-3 px 内一致；并确认 `tanfovx/tanfovy` 在内核中的用途不依赖对称假设。
- **输出**：40 视图逐视图 ΔPSNR（均值与符号计数）。不设通过阈值；报告 Δ 与 18.59 dB 上界的关系。
- **决策规则**：若 Δ 很小，主点遗漏对当前门控不构成主因，服务线可以继续；若 Δ 显著，则训练侧相机模型修复成为独立的前置任务，服务优化推迟。
- **风险**：仅评测改投影会使几何与训练时不一致，因此结果只代表"已学几何在正确相机下的表现"，不是训练收益。该风险必须写入报告。
- **成本**：一次 fixed40 渲染与评测，无训练、无 ROS，需用户批准 GPU 运行。

服务 drop 方案保留为后续候选，但不作为本轮推荐；只有在 4.4 的深度消费守卫与同代码配对设计完成后才可重新提交。

## 6. 必须修订的表述与产物

| # | 位置 | 问题 | 最小修法 |
|---|---|---|---|
| F1 | 报告 §1 表后"位姿时间" | odom−rgb 写成 −0.0201；manifest 为 +0.0201，训练 `sync_delta_sec`（`image header − odom header`，`utils/image_identity.py:95`）为 −0.0201 | 写明符号约定：训练 sync = rgb−odom；数值一致，符号相反 |
| F2 | `analysis/camera_chain.json` | `production_pairs.rows` 的 `max_abs_intrinsic_diff` 为 303.9（旧脚本版本）；当前脚本为 0.0；`max_abs_scaled_intrinsic_diff` 只取 fx | 用当前脚本重新生成，或在报告中注明旧产物；把汇总键改为四键最大值 |
| F3 | 报告 §1 共有近似 | 只说"登记不修"，未给量化 | 加入"纯 4.40/2.77 px 平移的 GT-vs-平移 GT PSNR 均值 18.59 dB（上界，非扣分）"；注明 0.5 px 约定歧义 |
| F4 | 报告 §4 "不会改善 1 s 首更新门" | 与 6→22 矛盾 | 改为冻结时刻上界 19～29/337，远低于 95% 门 |
| F5 | 报告 §4 "+350～410 / 6.1～6.5" | 写成预期 | 改为 mean/p50 两种成本下的理论上界（834/878，6.20/6.53 iter/s），标注"假设上界" |
| F6 | 报告 §4 "同包一次 ON 与旧 N0 并列" | 历史窗口当控制 | 改为同代码、同输入、同预算的 OFF/ON 配对，并以此为唯一服务判据 |
| F7 | 报告 §3 "skip 59.21 s 由门控造成" | 锁等待与循环开销未分离 | 写为"对应 skip 的循环"，门控自身占比未计时 |
| F8 | 报告 §3 "iter_time 29.6% of W" | 分子疑似整次运行 | 撤回或按 step 对齐 W 后重算 |
| F9 | 报告 §2 "iter 跨度 ≤60" | iteration 为循环序号 | 改为"循环序号" |
| F10 | 报告 §3 fps_log | 140 s 窗口 ≠ W | 注明窗口不同，不与 W 占比直接比较 |
| F11 | 报告 §3 "465 vs 464" | 原解释正确，但证据未写到事件级 | 注明事件级验证：`rgb:180`，t0+15 ms，selected 在 W 前 |
| F12 | 报告 §4 "missing bag record provenance" | 事件未落盘该原因 | 注明为代码分类器推断，事件记录为 `unknown_provenance` |
| F13 | 报告 §4 方案 | drop 深度消费点未闭合 | 加入 dynamic_order_live 守卫（fail-fast 或改局部视图） |

## 7. 未覆盖与边界

- 未复核 KF-D 旧运行（254/248、1615 条 skip 无字段）的数字，仅确认代码层面的字段变化。
- 未复核 14.5808 dB 本身（已由 GS-Q1 复核，本轮按要求不重做）。
- 33/40 身份无训练侧对照；sources.sha256 中两条 npz 目录聚合哈希未重算（非文件路径）。
- 未渲染、未运行 GPU；所有结论来自已存产物与 CPU 复算。

## 8. 产物

- 审查报告：本文件。
- 复算脚本与结果：`output/s6/gs_service_s1/review_evidence/gs_s1_review_recheck.py`、`recheck.json`；当前脚本重跑的相机链输出 `camera_chain_rerun_current_script.json`。
- 摘要已追加到 `review.md`。
- task.patch 反向 apply 检查通过（`git apply --check -R`），仅含本轮新增文件及 `docs/paper_evidence.md` 第 18 节增量，未混入开工前脏修改。
