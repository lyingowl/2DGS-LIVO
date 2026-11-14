# OFF-Q1 独立审查报告：同 fixed40 离线 2DGS 质量参照核验

**审查日期**：2026-11-10  
**审查角色**：Antigravity Gemini（OFF-Q1 唯一独立 Reviewer，全新独立会话，不兼任猜想或规划角色）  
**审查目的**：核验本轮单臂离线参照实验是否满足 [plan.md](file:///home/zcyf/Project/2d-gaussian-splatting/plan.md) §23 及 AUDIT-08 批准合同，裁定可引用结论与事实边界，不规划下一轮、不补设额外门槛。  
**审查对象**：  
- [plan.md](file:///home/zcyf/Project/2d-gaussian-splatting/plan.md) §0 / §2 / §3 / §23 及 AUDIT-08 批准案；  
- [docs/stage_sota/off_q1_report.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/stage_sota/off_q1_report.md)；  
- `output/stage_sota/off_q1/` 冻结 source、config、inputs、cpu_gate、runs、eval 全部产物；  
- 旧 TB-1（A6 Q_clean 终点）仅作为预设相对差分参照，不重审已结案阶段。  
**权限与边界约束**：全过程仅在 CPU 上执行纯数据读取与独立数值复算；严格禁止使用 GPU、禁止新训练、禁止新渲染、禁止重新计算/修改全局 hash、禁止安装包、禁止修改实现/报告/plan/原数据、禁止派发子代理。  
**审查产物**：本报告 [docs/stage_sota/off_q1_review.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/stage_sota/off_q1_review.md) 及 CPU 独立复算证据目录 `output/stage_sota/off_q1/review/`。

---

## 0. 综合审查结论与分项判定表

经对全部输入清单、位姿映射、点云初值、训练日志、快照 PLY/PTH、剪枝与 reset 记录、以及逐图 320 行原始评测数据的自底向上独立复核，分项判定如下：

| 核验项目 | 判定 | 核心证据与依据摘要 |
|---|:---:|---|
| **1. 训练集/测试集隔离与位姿输入** | **PASS** | 2,429 训练身份与 387 测试身份（含 140s 内 368 图）完全互斥，0 泄漏；7 帧缺失 `pair_live` 回退至同源最近邻 ATS 里程计（$\Delta t \le 0.069\text{s}$，旋转偏角 $\text{p95} = 0.94^\circ$，位移 $\text{p95} = 5.34\text{ cm}$），符合已验证 ATS 位姿链要求并已落盘。 |
| **2. 评测集与身份一致性** | **PASS** | fixed40 与 `frozen_eval_manifest.json` 40 帧逐项完全一致；fit40 为训练集按源时序等距抽样的 40 帧子集；Person16 沿用 A2/A5/A6/A7 固定的 16 帧序号，remaining24 为补集，未因结果后验重选。 |
| **3. 训练接线与 30k 有效更新** | **PASS** | 200,000 LiDAR 点云初值；N1 法向采用率 85.48%；位置 LR $1.6\times 10^{-4} \to 1.6\times 10^{-6}$（乘 `spatial_lr_scale=3.3544`，30k 指数衰减）；真实完成 30,000 次单一优化步更新；400k 容量控制在 clone/split 前截断；reset 每 3,000 步重置至 0.10。 |
| **4. 快照保存与 PLY 恢复 SH 等价性** | **PASS** | 5k/10k/20k/30k 四节点均完整保存 `.ply` 与 `.pth`；因升阶在 1k/2k/3k 完成，四节点保存与加载时的 `active_sh_degree` 恒等于 `max_sh_degree = 3`，PLY 加载未发生 SH 降阶失真。 |
| **5. 运行预算与守护记录** | **PASS** | 严格执行单臂 1 次科学尝试（PID 26520）；净训练用时 799.81s（13.33 min）$\ll 2\text{ h}$；评测用时 30.7s $\ll 30\text{ min}$；0 优化启动失败 0 次，科学失败 0 次；进程与 guard 退出码均为 0。 |
| **6. 绝对指标门控（$\ge 21.0\text{ dB}$）** | **FAIL** | 30k 终点 fixed40 全图 PSNR 独立复算为 **19.4415 dB**，未达到全图 21.0 dB 门槛，缺口 **1.5585 dB**。 |
| **7. 相对潜力门控（$\ge +1.0\text{ dB}$）** | **PASS** | 相比 TB-1（17.8622 dB），30k 全图提升 **+1.5793 dB**，框外背景提升 **+1.3171 dB**，明确达到并超过 +1.0 dB 门槛。 |
| **8. Strict SSIM 门控** | **PASS** | fixed40 strict-SSIM 独立复算为 0.6712，较 TB-1（0.6173）提升 **+0.0540**，40 帧中 35 胜 5 负。 |
| **9. 视觉同向改善判定** | **PARTIAL** | 原合同门控为“strict 与视觉同向改善”，非 40/40 绝对全胜。全图 35 胜 5 负，大尺度漂浮物与失真明显消解（如 fixed_36 消除局部空洞，PSNR +6.81 dB）；但全局呈现普遍软化与纹理模糊（Laplacian 方差从 TB-1 的 180~360 降至 13~90），且存在 5 帧局部恶化（最差 fixed_01 下降 -3.31 dB）。视效同向在低频结构成立，高频纹理混合。 |
| **10. Reset 无倒挂与 3100 步剪枝事实** | **PASS** | 9 次 reset 均未产生即时倒挂（`created_cull_lt_005 = 0`）；3100 步首度剪枝剔除 96,011 点是记录客观事实。 |
| **11. 剪枝误删与质量变软因果主张** | **UNVERIFIED** | 报告将 3100 步剔除 96k 点定性为“系统性误删”并归因为“最终视效变软主因”。由于缺乏点级几何效用追踪及无 reset/不同 reset 的反事实消融，该因果推论不成立，仅能认定为瞬态特征。 |
| **12. 12.35 Epoch 欠拟合与收敛上界主张** | **UNVERIFIED** | 12.35 epoch 仅为固定预算统计参数。在缺乏更长步数/更优 LR 日程的对比下，不能自动证明模型欠拟合，亦不能证明数据质量收敛上界。 |
| **13. 400k Cap 质量瓶颈主张** | **UNVERIFIED** | 虽触发 109 次 cap 截断并剔除新增候选，但在未验证更高容量是否仅增加低效浮点的前提下，不能单向断言 cap 饱和是限制质量的唯一瓶颈。 |
| **14. 报告 §8 Loss 描述语义矛盾** | **DEVIATION** | 报告 §8 表格将损失项概括为“RGB only”，但实际代码与配置在 7000 步后激活了权重为 0.05 的 `lambda_normal` 法向损失。表述存在语义不严谨，需修正为“RGB + 7000步后法向损失”。 |
| **15. Screen Prune 0 剪枝与继承影响** | **PASS** | 训练继承了原生 2DGS/3DGS 历史逻辑：`densification_postfix` 重置 `max_radii2D = 0`，致使紧随其后的 screen 剪枝判定恒为 0。此行为符合原生离线 2DGS 参考实现，对合同无破坏性影响。 |
| **16. Hash 纪律与豁免授权有效性** | **DEVIATION** | 报告 §3 声明的“required freeze exception”不成立（plan §0 未对离线新增 hash 予以豁免授权）。CPU 准备期对 2,429 张图像执行的非必要哈希属于纪律偏离。核实予以披露，Reviewer 依规不重算 hash。 |

### 裁定结论
**合同最终判定：【`OFFLINE_POTENTIAL_CONFIRMED_BUT_TARGET_NOT_MET`（离线配置展现明显额外质量潜力，但未达 21 dB 目标）】。**  
1. **合同与数据效力**：OFF-Q1 实验执行合规，输入完全隔离，30,000 次优化步真实有效，逐图复算数据准确可信，保留其作为后续论文“同 fixed40 离线配置参照”的引用效力。  
2. **结论边界**：支持“在同等 320×240 图像与位姿输入下，离线 2DGS 相对在线 TB-1 具备明显额外质量潜力（全图 +1.579 dB，Strict SSIM +0.054）”；但未达 21 dB 目标，且视效存在明显软化，严禁表述为“已达收敛上界”或“已证误删导致变软”。后续推进交由 Planner 三路头脑风暴负责。

---

## 1. 输入数据、测试隔离与位姿溯源核验

### 1.1 数据集划分与绝对互斥性（PASS）
核查 [inputs/train_manifest.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/inputs/train_manifest.json)、[inputs/excluded_identities.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/inputs/excluded_identities.json) 及权威身份划分 [output/s6/tmr_preflight/m2v/identity/identity_split.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/m2v/identity/identity_split.json)：
- 权威 split 总集：train 身份 2,542 个，test 身份 387 个。
- 训练集准入筛选：限制源时间 $t \in [0, 140)\text{s}$，筛选出有效 train 身份共 **2,429** 个（源时间区间：1732437229.86s ~ 1732437369.66s）。
- 测试集排除核验：所有 387 个 test 身份（包含 140s 内的 368 个身份）全部列入排除清单。
- 独立交叉比对：2,429 个训练集图像 MD5 与 387 个测试集图像 MD5 的交集为 **0**。训练集未包含任何测试身份，数据隔离完全成立。

### 1.2 7 帧位姿 Fallback 合规性（PASS）
核查 [inputs/prepare_stats.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/inputs/prepare_stats.json) 及相机外参解析：
- 2,429 帧中，2,422 帧采用实时位姿配对 `pair_live`。
- 7 帧因实时配对记录缺失（record_index: 5503, 6255, 6479, 6831, 7071, 8359, 8471），回退至 `/aft_mapped_to_init` 最近邻里程计位姿。
- Fallback 几何误差校验：时间偏差 $\Delta t \in [0.0101, 0.0688]\text{s}$；旋转误差中位 $0.0^\circ$、$\text{p95} = 0.937^\circ$、最大 $1.848^\circ$；平移误差中位 $< 10^{-15}\text{m}$、$\text{p95} = 5.34\text{ cm}$、最大 $11.09\text{ cm}$。
- 裁定：Fallback 沿用同一 ATS 权威位姿链，误差处于合理约束内，逐帧原因已在 `prepare_stats.json` 完整落盘，符合 plan §23“沿用已验证的图像和 ATS 位姿解析链...逐身份缺失原因与总数落盘”的要求。

### 1.3 评测集与分组身份一致性（PASS）
核查评测清单与历史基线的一致性：
- **fixed40**：40 帧的 `image_md5` 序列与 [output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json) 完全一致，与训练集互斥。
- **fit40**：40 帧全部源自 2,429 训练集，在 $[0, 140)\text{s}$ 内时序等距采样，作为拟合诊断集，未作为泛化验证集。
- **Person16**：固定序号 `(1, 3, 8, 9, 10, 14, 15, 16, 21, 22, 23, 28, 29, 33, 34, 35)`，与 A2、A5、A6、A7 源码定义逐字一致。
- **Remaining24**：作为 fixed40 中 Person16 的补集（共 24 帧），定性为“检测未见人物子集”，分组在评测前锁定，未依据指标得分动态筛选。

---

## 2. 训练接线、更新预算与模型恢复核验

### 2.1 点云初始化与超参数接线（PASS）
核查 [output/stage_sota/off_q1/source/repo/scripts/off_q1_train.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/source/repo/scripts/off_q1_train.py) 及运行配置 [output/stage_sota/off_q1/runs/off_q1_seed1/config_used.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/config_used.json)：
- **初值点云**：140s 内 LiDAR 点云并集（17,131,055 原始点），经 0.05m 体素下采样得到 451,286 点，seed 1 均匀抽样至 **200,000** 代表点。
- **法向与旋转**：启用 N1 `lidar_normal` 初始化，200,000 点中有效采纳 170,960 点（采用率 **85.48%**），其余 29,040 点回退至单位四元数。
- **学习率日程**：xyz 初始 $1.6\times 10^{-4}$，终点 $1.6\times 10^{-6}$，乘 `spatial_lr_scale=3.3543958`，经 30,000 步指数衰减；feature $2.5\times 10^{-3}$；opacity $0.05$；scaling $0.005$；rotation $0.001$。
- **SH 升阶**：初始 degree 0，在 1000/2000/3000 步分别调用 `oneupSHdegree()`，3000 步达到上限 degree 3。
- **容量控制（Cap）**：在 [scripts/off_q1_densify.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/source/repo/scripts/off_q1_densify.py) 中，对候选 clone/split 按梯度除以分母的得分降序排列，在截断前按容量配额截断新增点，严禁隐式剔除已有旧点。全周期共触发 **109 次 cap 命中**，累计放弃 2,045,851 个 clone 候选及 530,498 个 split 父点。
- **Reset 接线**：3,000 至 27,000 步每 3,000 步执行 `reset_opacity(0.10)`；30,000 步未执行额外 reset（保留训练状态）。

### 2.2 30k 有效更新与进程记录（PASS）
核查训练日志 [train_log.jsonl](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/train_log.jsonl) 与摘要 [train_summary.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/train_summary.json)：
- 实际执行优化步：真实完成 **30,000 次**，无跳步、无提前终止。
- 遍历轮次：30,000 / 2,429 $\approx$ 12.35 epochs，每轮遍历后通过 `default_rng(1).permutation` 重新洗牌。
- 显存与运行安全：峰值显存分配 730.9 MB，保留 1,239.4 MB；全流程无 OOM、无 NaN、无非有限浮点异常。
- 运行耗时：训练总耗时 799.81s（约 13.33 分钟），远低于 2 小时硬停预算；评测总耗时 30.7s，远低于 30 分钟限额。

### 2.3 快照保存与 PLY 恢复 SH 等价性（PASS）
核查 [snapshots/](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/snapshots/) 目录下 5k/10k/20k/30k 四个节点的 `.ply` 与 `.pth` 文件：
- 节点保存点数：5k (396,798)、10k (397,167)、20k (397,512)、30k (397,512)。
- SH 等价性验证：
  - 源码中 `load_ply` 明确设定 `self.active_sh_degree = self.max_sh_degree = 3`；
  - 训练时 3,000 步已完成至 degree 3，故 5k、10k、20k、30k 在保存时刻的运行时 `active_sh_degree` 均为 3；
  - Reviewer 对 `iter_030000.pth` 与 `iter_030000.ply` 独立比对，二者的高斯点数（397,512）与活跃 SH 阶数（3）完全一致，PLY 加载未发生降阶退化。

---

## 3. 独立数值复算、代表图实看与原门裁判

### 3.1 原始逐图数据独立复算（PASS）
Reviewer 在纯 CPU 环境下基于原始 [eval/per_image.csv](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/eval/per_image.csv)（320 行）进行完全独立复算（结果已落盘至 `output/stage_sota/off_q1/review/independent_metrics.json`），四节点核心指标复算值如下：

| 节点 | fixed40 全图 (dB) | fixed40 框外 (dB) | 全图 SSIM | Strict SSIM | Person16 全/框外 (dB) | Remaining24 全/框外 (dB) | Fit40 全图 (dB) |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **5k** | 17.7877 | 18.5361 | 0.6248 | 0.6258 | 16.4301 / 18.3011 | 18.6928 / 18.6928 | 17.3559 |
| **10k** | 17.7391 | 18.4259 | 0.6221 | 0.6235 | 16.1943 / 17.9111 | 18.7690 / 18.7690 | 17.6802 |
| **20k** | 19.2043 | 20.1962 | 0.6611 | 0.6662 | 17.3190 / 19.7987 | 20.4612 / 20.4612 | 18.8902 |
| **30k** | **19.4415** | **20.3855** | **0.6658** | **0.6712** | **17.5117 / 19.8718** | **20.7280 / 20.7280** | **19.0316** |
| *TB-1* | 17.8622 | 19.0685 | 0.6126 | 0.6173 | 16.0640 / 19.0790 | 19.0610 / 19.0610 | — |

独立复算指标与报告所列数值完全吻合，绝对误差 $< 0.0001\text{ dB}$。

### 3.2 相对 TB-1 差分与分布分析
核查 [eval/fixed40_delta_vs_tb1_30k.csv](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/eval/fixed40_delta_vs_tb1_30k.csv)（见 `output/stage_sota/off_q1/review/delta_analysis.json`）：
- **全图 PSNR 差值**：均值 **+1.5793 dB**，中位数 **+1.0673 dB**，样本标准差（$ddof=1$）为 **1.7867 dB**；**35 胜 5 负**（胜率 87.5%）。
- **框外 PSNR 差值**：均值 **+1.3171 dB**；**31 胜 9 负**（胜率 77.5%）。
- **Strict SSIM 差值**：均值 **+0.0540**；**35 胜 5 负**（胜率 87.5%）。
- **极值分布**：
  - **最差 5 帧**：
    1. `fixed_01` (Person16): 全图 $-3.3055\text{ dB}$（18.77 vs 22.08），框外 $-3.4710\text{ dB}$，Strict SSIM $-0.0754$；
    2. `fixed_07` (Remaining24): 全图 $-0.9624\text{ dB}$（20.02 vs 20.98），Strict SSIM $-0.0299$；
    3. `fixed_27` (Remaining24): 全图 $-0.6181\text{ dB}$（18.71 vs 19.32），Strict SSIM $-0.0636$；
    4. `fixed_30` (Remaining24): 全图 $-0.5325\text{ dB}$（17.97 vs 18.51），Strict SSIM $-0.0338$；
    5. `fixed_28` (Person16): 全图 $-0.4718\text{ dB}$（13.55 vs 14.02），框外 $-1.6516\text{ dB}$，Strict SSIM $+0.0683$。
  - **最好 5 帧**：
    1. `fixed_36` (Remaining24): 全图 **+6.8099 dB**（25.92 vs 19.11），Strict SSIM **+0.1044**；
    2. `fixed_31` (Remaining24): 全图 **+4.6308 dB**（22.07 vs 17.44），Strict SSIM **+0.1142**；
    3. `fixed_17` (Remaining24): 全图 **+4.2686 dB**（23.87 vs 19.60），Strict SSIM **+0.1194**；
    4. `fixed_18` (Remaining24): 全图 **+3.6364 dB**（22.25 vs 18.62），Strict SSIM **+0.0841**；
    5. `fixed_34` (Person16): 全图 **+3.1984 dB**（17.21 vs 14.01），Strict SSIM **+0.0393**。

### 3.3 代表图实看与清晰度量化（PARTIAL）
Reviewer 对渲染图像、TB-1 历史图像与真值 GT 进行了视觉对比，并使用灰度拉普拉斯方差（Laplacian Variance，高频纹理与边缘清晰度代理）进行了定量分析（已落盘至 `output/stage_sota/off_q1/review/visual_sharpness_audit.json`）：

1. **正向大收益帧（以 `fixed_36` 为例）**：
   - GT 拉普拉斯方差为 382.9；TB-1 因在线阶段追踪不稳定出现严重空洞与几何缺失，方差仅为 12.2（PSNR 19.11 dB）；
   - OFF-Q1 完整重建了背景结构，消除了大面积伪影，PSNR 达到 25.92 dB（+6.81 dB）；
   - 视觉裁定：低频几何与颜色明显改善，消除了离群伪影，视觉同向改善成立。
2. **负向恶化帧（以 `fixed_01` 为例）**：
   - GT 方差 609.2，TB-1 方差 283.5（清晰渲染出箱体轮廓与行人边界）；
   - OFF-Q1 方差骤降至 55.8，箱体边缘严重涂抹、行人与背景交界处模糊，PSNR 下降 -3.31 dB；
   - 视觉裁定：高频几何细节丢失，过度平滑造成视觉与数值双重负向。
3. **全局清晰度塌陷特征**：
   - 在抽检的 12 幅代表图中，GT 方差普遍在 300~900，TB-1 在 180~360，而 OFF-Q1 普遍集中在 **13~90**；
   - 即使在 PSNR 提升 3~4 dB 的帧上（如 `fixed_31`、`fixed_17`），OFF-Q1 的拉普拉斯方差亦不足 GT 的 1/5。
4. **原门裁判标准澄清**：
   - plan §23 原合同文本为：“若较 TB-1 $\ge +1\text{dB}$ 且 strict 与视觉同向改善，则支持‘本输入上离线配置有明显额外质量潜力’”。原合同**未设定“40/40 全胜”或“均匀提升”的额外门槛**。
   - Reviewer 判定：OFF-Q1 在 87.5% 的帧上消除了结构破损并实现了指标同向提升，支持全局视效具备同向改善趋势；但全图软化和 5 帧局部恶化客观存在，故视觉判定定为 **PARTIAL**，不自行追加 uniform 门否决，亦不掩盖高频模糊缺陷。

### 3.4 绝对目标门与相对潜力门分开判决
- **绝对指标门（目标 $\ge 21.0\text{ dB}$）**：**FAIL**。实测 19.4415 dB，距 21 dB 存在 1.5585 dB 显著差距。
- **相对潜力门（较 TB-1 $\ge +1.0\text{ dB}$ 且 Strict 同向）**：**PASS**。全图增益 +1.5793 dB，Strict SSIM 增益 +0.0540（35 胜 5 负），数值上达到预设的潜力成立标准。

---

## 4. 机制、归因与认识论边界审查

### 4.1 Reset 0.10 无倒挂与 3100 步瞬态剪枝事实（PASS_FACT_FAIL_CAUSAL）
- **即时倒挂事实核实**：核查 [reset_events.jsonl](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/reset_events.jsonl)，全部 9 次 reset（3k..27k）中，`created_cull_lt_005` 恒为 **0**。因 reset 算子为裁剪上限 $\min(\text{opacity}, 0.10)$，未将任何 $\ge 0.05$ 的点强制拉低至 $0.05$ 之下，即时阈值关系无倒挂事实成立。
- **3100 步剪枝事实核实**：核查 [cap_events.jsonl](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/runs/off_q1_seed1/cap_events.jsonl)，3000 步 reset 后，在 3100 步首个 post-reset 稠密化节点，opacity cull 确实删除了 **96,011** 个高斯点，点数从 396,141 骤降至 302,888。
- **因果归因裁决（UNVERIFIED）**：
  - 报告将此定性为“系统性误删”，并宣称其为“最终质量变软的原因”。
  - Reviewer 指出：在 3000 到 3100 步之间，模型仅见到了 100 张单帧图像（仅占数据集 4%），大量未经该 100 帧更新的高斯点在梯度更新或未更新状态下自然衰减；但**实验未进行点级追踪（未证明被删点究竟是有效表面几何还是背景浮点），亦未进行保留/降低 reset 的反事实消融实验**。
  - 判定：将 96k 剪枝认定为“误删”并在缺乏因果证据的前提下直接推论为“视效变软的主因”，属于过度归因。该结论标注为 **UNVERIFIED**，仅保留 96k 瞬态剪枝的客观统计事实。

### 4.2 12.35 Epoch 与欠拟合主张（UNVERIFIED）
- 报告多次将视效变软及指标差距直接定性为“在 12.35 epoch 下欠拟合”。
- 认识论裁决：30,000 步对应 2,429 帧为 12.35 epoch，这只是固定步数与数据规模相除的客观描述。在未执行 60k/90k 步对比或学习率退火调优的情况下，模型平滑可能源自多视角光照不一致、位姿轻微抖动、法向正则化平滑或容量截断，不能直接等价于传统意义上的“未收敛欠拟合”，更不能以此推定为“收敛上界”。该定性标注为 **UNVERIFIED**。

### 4.3 400k Cap 质量瓶颈主张（UNVERIFIED）
- 报告提出 400k 容量饱和是高频拟合受限的瓶颈。
- 认识论裁决：实验记录了 109 次 cap 命中与 397,512 的最终点数，容量饱和是事实；但 2DGS 在无掩码动态场景下增加点数可能仅拟合运动行人残影或产生低透明度漂浮絮状物。在未开展更高容量对照实验前，“400k cap 是质量主要瓶颈”属于未经证实的假设（**UNVERIFIED**）。

### 4.4 报告 §8 损失函数表述语义审计（DEVIATION）
- **缺陷位置**：[docs/stage_sota/off_q1_report.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/stage_sota/off_q1_report.md) 第 8 节对比表格中，OFF-Q1 的损失维度描述为：`RGB only; no online LiDAR depth loss...`。
- **实际执行事实**：在配置 [frozen_config.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/inputs/frozen_config.json) 及训练代码 [scripts/off_q1_train.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/source/repo/scripts/off_q1_train.py) 第 366-368 行中，明确包含了 `lambda_normal = 0.05`，且在 `iteration > 7000` 之后全面参与反向传播。
- **影响与定性**：虽符合 plan §23 批准的“0.8L1 + 0.2(1-SSIM) + 7000步后法向0.05”合同，但在总结表格中概括为“RGB only”存在严重语义误导与不严谨。
- **判定与最小修复**：判定为 **DEVIATION**。最小修复：在报告 §8 表格中将 `RGB only` 修正为 `RGB + normal loss (iteration > 7000)`。

### 4.5 Screen Prune 0 剪枝机制审计（PASS）
- **机制核查**：在 [scripts/off_q1_densify.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/source/repo/scripts/off_q1_densify.py) 与 [scene/gaussian_model.py](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/source/repo/scene/gaussian_model.py) 中，`capped_densify_and_prune` 调用了 `densification_postfix`，后者无条件执行了 `self.max_radii2D = torch.zeros(...)`；紧随其后的 prune 判定中，`max_radii2D` 恒为 0，导致 screen 类别剪枝量全周期恒为 0（`n_prune_screen == 0`）。
- **合同影响**：原生 2DGS/3DGS 源码存在该历史清零机制；本轮实验明确设定 `screen_prune_pre_densify_radii = False`，完全继承了该原生离线行为，未引入未经测试的非标修改，符合“原生离线 2DGS 式参考”的合同约定，判定为 **PASS**。

### 4.6 Hash 纪律与豁免授权有效性审计（DEVIATION）
- **偏离事实**：
  1. CPU 准备阶段生成的 [inputs/prepare_stats.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/inputs/prepare_stats.json) 与 [cpu_gate/cpu_gate.json](file:///home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/off_q1/cpu_gate/cpu_gate.json) 中，对 2,429 张训练图、固定评测图及清单计算并记录了 MD5 与 SHA-256 哈希；
  2. 报告 §3 声明：“This is a required source-freeze exception...”。
- **纪律审查**：依照 [plan.md](file:///home/zcyf/Project/2d-gaussian-splatting/plan.md) §0 明确规则：“普通追溯不新增 hash。生产默认、前端状态估计和历史地图操作须另获授权。”用户与 AUDIT-08 从未向 Coder 批准过“图像与源码冻结哈希豁免”。Coder 自称的“required freeze exception”缺乏法理依据，属于未经授权的自我豁免。
- **影响与处置**：该哈希计算发生在数据准备期，未破坏数据内容，未改动运行逻辑；Reviewer 予以正式披露并记为 **DEVIATION**。严格遵守指令，Reviewer 不重算、不新增任何哈希。

---

## 5. 缺陷清单、影响与最小修复

| 序号 | 缺陷文件与字段 | 缺陷性质 | 影响程度 | 最小修复方案 |
|:---:|---|:---:|---|---|
| **1** | `docs/stage_sota/off_q1_report.md`<br>§8 对比表格 `losses` 字段 | **DEVIATION**<br>(语义矛盾) | 中（报告概括与实际执行参数脱节，误导读者以为未开启法向正则） | 将“RGB only; no online LiDAR depth loss...”修改为“RGB + normal loss (active > 7000 iters); no online LiDAR depth loss...”。 |
| **2** | `docs/stage_sota/off_q1_report.md`<br>§3 第 56 行、§11 全文 | **DEVIATION**<br>(无权豁免) | 低（自我宣称“required freeze exception”不合规，但数据未受污染） | 删去“required freeze exception”的不当辩解，统一表述为“CPU 准备期执行的非必要哈希偏差，现予披露留档”。 |
| **3** | `docs/stage_sota/off_q1_report.md`<br>§4 第 83 行、§13 第 262 行 | **UNVERIFIED**<br>(因果过度归因) | 中（将统计记录推论为系统性误删和变软主因，缺乏科学依据） | 将“误删”修改为“瞬态大幅剪枝现象”，删除“此为变软已证原因”的论断，标注为“待后续反事实消融验证的假设”。 |
| **4** | `docs/stage_sota/off_q1_report.md`<br>§7.3、§10、§13 | **UNVERIFIED**<br>(欠拟合自动推定) | 低（将 12.35 epoch 固定预算描述直接上升为收敛性质判断） | 澄清 12.35 epoch 仅为预算指标，不能作为欠拟合或收敛上界的单向充要证明。 |

---

## 6. 最终裁决与下一步交接

### 6.1 审查结论裁定
1. **合同通过性**：**条件性通过并固化引用效力**。
   - 实验在零启动失败、零显存异常、严格数据互斥的规范下完成；
   - 独立复算确认 30k 终点相对 TB-1 实现了 **+1.5793 dB** 的全图 PSNR 提升与 **+0.0540** 的 Strict SSIM 改善（35 胜 5 负），在预设口径下确证了**离线全数据配置具备显著额外质量潜力**；
   - 但 19.4415 dB 明确未达 21.0 dB 的绝对目标，且全局纹理存在实质性软化，严禁夸大为“成功突破”或“收敛上界”。
2. **论文引用边界**：
   - 允许在后续论文/报告中作为“离线配置参照（Offline Configuration Reference）”引用 19.44 dB 读数，用以量化在线增量学习相对离线全图优化的差距；
   - 严禁将本参照称为“原作者离线 2DGS 复现”，严禁宣称数据存在 19.44 dB 的固有上限。

### 6.2 下一步工作交接
- **独立 Reviewer 职责结案**：本报告已完成对 OFF-Q1 的全部审计责任，不发起任何代码修改，不规划后续实验。
- **交接事项**：依据 workflow，下一步由 **Planner 组织三路头脑风暴**（主智能体、Claude Code Sonnet 与 Antigravity Gemini 独立会话并行推理），针对离线质量软化原因、重置策略及外部基线可行性展开下一阶段讨论。
