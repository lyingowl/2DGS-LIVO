# EXT-G1 独立审查报告：官方 3DGS 同数据外部基线审计

**审查员**：EXT-G1 唯一独立 Reviewer（独立新会话）  
**审查日期**：2026-11-10  
**审查合同**：`plan.md` §0 / §3 / §25（AUDIT-10 批准合同）  
**审查对象**：
- 计划合同：`plan.md` §0, §3, §25
- 实验报告：`docs/stage_sota/ext_g1_report.md`
- 产物目录：`output/stage_sota/ext_g1/`（包含 source, patches, config, commands, cpu_gate, probe, run, eval, logs）
- 适配实现：`external_baselines/` 及相关测试
- 参照基准：OFF-Q1 已审结案数据（仅作外部对比参照，不重审旧阶段）

**审查原则与权限**：只核已完成实验是否满足原合同与引用限制；不进行下一轮研究设计、不事后追加门槛；禁止调用 GPU、禁止发起新训练与新渲染、禁止重新计算任何 hash、禁止修改被审文件/计划/原数据、不派发子代理。

---

## 一、 审查结论总览

| 维度 | 裁定 | 说明 |
|---|:---:|---|
| **数据可信度 (Data Credibility)** | **PASS** | 2429 训练帧严格排除全部 387 个 test 身份；200k LiDAR 初值单精度浮点完全精确复用（误差 0.0）；位姿精确沿用 Q1，无重做 SfM；逐图 float 原始读数与汇总统计完全可复算验证。 |
| **协议符合度 (Protocol Compliance)** | **PARTIAL** | 主点两级适配、单次真实 CUDA 探针、环境完全隔离、无 test 泄露、预算控制均合规；但存在偏离与疑点：① 优化步数为 29,999 步而非合同字面 30,000 步（官方默认跳过终点 step），标字面步数偏离，少 1 步更新影响未测、效应量未知，不补跑；② 评测调用链中仍执行了 `hashlib.sha256` 内存计算（虽未写盘但仍属计算新 hash）；③ 20 点 fallback 测试因代码未持久化且缺乏执行记录，判定为证据缺失 UNVERIFIED，保留是否涉及未授权 GPU 调用的疑点。 |
| **结论强度与可引用性 (Conclusion Strength)** | **PASS (有条件引用)** | 交付结果定性为 `external_reference_obtained_camera_aligned`。基准读数有效，同相机比较成立；但严禁作为“纯几何表征因果”引用（受容量、日程、reset、损失函数多重混杂）；全图 21 dB 未达成（20.2259 dB），框外背景达到 21.0411 dB，两者严格分开陈述。无打赢门，参照成立。 |

**总体审计结论**：**`ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`（接受为外部基线参照，记录偏差）**。无需补跑任何训练或实验。

---

## 二、 逐项审查与分项裁定

### 1. 数据隔离与初值精确复用（2429 训练集、fixed40/fit40/16与24、200k点云、无SfM）
- **审查依据**：`plan.md` §25 G1-0/G1-1；`output/stage_sota/ext_g1/dataset/colmap/`；`cpu_gate/cpu_gate.json`。
- **核验细节**：
  - 训练集导出共 2,429 帧，严格排除全部 387 个 test 身份（包含 140s 内 368 帧及 40 个 fixed40 帧），无 `test.txt` 隐式切分，`readColmapSceneInfo` 读入后 train=2429 / test=0。
  - fixed40（40 个留出测试帧）、fit40（40 个训练拟合诊断帧）、Person16（16 个含人掩码帧）、remaining24（24 个纯静态帧）身份与 OFF-Q1 完全一致。
  - 200k LiDAR 点云（xyz 与颜色）通过 `init_points.npz` 侧车文件绕过官方 PLY 的 `uint8` 截断，核验最大绝对浮点误差为 **0.0**（容差门 `< 1e-6`）。
  - 相机位姿直接使用 OFF-Q1 冻结的 `w2c`（含 7 次 nearest-ATS 回退），位姿旋转/平移 roundtrip 误差 $< 4.60\times 10^{-7}$，无任何重新特征提取或 SfM 优化。
- **分项裁定**：**PASS**

---

### 2. 相机主点两级策略与真实 CUDA 探针验证
- **审查依据**：`plan.md` §25 G1-1/G1-3；`external_baselines/probe_gpu.py`；`output/stage_sota/ext_g1/probe/probe_result.json`。
- **核验细节**：
  - 非中心主点内参：$K$ 保持完整 $(f_x=303.89886, f_y=303.91763, c_x=164.39886, c_y=122.76661)$，相较于中心 $(160.0, 120.0)$ 具有非对称偏移。
  - Python 投影矩阵注入：在 `utils/graphics_utils.py` 中将真实主点融入投影矩阵，使 CUDA 栅格化核函数内的 `ndc2Pix` 直接落入真实像素中心。
  - 真实 CUDA 单高斯探针：审阅 `probe_gpu.py`，其确凿调用了 `gaussian_renderer.render` 真实 CUDA 栅格化器渲染 9 个关键空间位置（中心与边缘）的单高斯球，并实测输出图像的光强质心，**绝非单纯的比对矩阵数学公式**。
  - 探针结果：最大重投影残差为 **0.000394 px**（远低于 0.5 px 阈值），矩阵最大偏差 $4.78\times 10^{-8}$，耗时 **0.298 s**（限制 $\le 60\text{ s}$），0 优化步，0 反向传播，未接触 fixed40 GT。
  - 协议归类：因误差极小，判定为严格同相机的“对齐分支”（`aligned camera protocol`），无需侵入式修改 CUDA 源码，不标记为 `camera_protocol_limited`。
- **分项裁定**：**PASS**

---

### 3. 官方源码锁定、隔离环境与可选增强分支关闭
- **审查依据**：`plan.md` §25 G1-2；`output/stage_sota/ext_g1/source/version.json`；`environment.txt`；`patches/ext_g1_core.patch`。
- **核验细节**：
  - 官方上游锁定 commit 为 `54c035f7834b564019656c3e3fcc3646292f727d`，子模组 commit 均按官方 ID 锁定，无任何第三方不受管修改。
  - 虚拟隔离环境：位于 `output/stage_sota/ext_g1/env/venv/`，采用 `--system-site-packages` 复用 `gs_env` 的 torch 2.7.1+cu118。
  - 环境隔离核验：`diff-gaussian-rasterization` 与编译的 `simple-knn` 仅存在于该 venv 的 site-packages 下。经现场只读核验，主环境 `gs_env` 根目录下并无 `diff_gaussian_rasterization`，原 `gs_env` 内的 `simple_knn` 时间戳为 2026年1月7日，完全未被污染或覆盖。
  - 可选增强分支关闭：
    - 曝光补偿：`train_test_exp=False`, `use_trained_exp=False` 关闭；
    - 深度正则化：`depths=''` 关闭，未加载任何深度图损失；
    - 抗锯齿：`pipe.antialiasing=False` 关闭；
    - 随机/白背景：`white_background=False`, `random_background=False` 关闭；
    - 稀疏 Adam：`optimizer_type="default"` 使用官方标准 Adam；
    - `fused-ssim`：未编译安装，沿用官方原生标准 `loss_utils.ssim`。
- **分项裁定**：**PASS**

---

### 4. 训练看门狗、OOM Fallback 与 30k 优化步数审计
- **审查依据**：`plan.md` §25 G1-3；`output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/guard/`；`output/stage_sota/ext_g1/source/gaussian-splatting/train.py`。
- **核验细节**：
  - 运行守卫与防重入：PID 106343，`launch.json` 记录启动与完备的参数子集，未发现并发或重复启动历史。
  - 内存与显存：训练全过程显存峰值（含桌面环境）为 3,818 MiB，其中训练增量约 2,585 MiB，PyTorch 实际分配峰值 1,667.09 MiB（保留 2,528.0 MiB），未触碰 6 GB 显存上限，**CUDA OOM 未发生**。
  - Fallback 机制：由于未发生真实 OOM，经授权的 `cap=400000` 兜底运行**未启动**，磁盘上不存在任何 400k fallback 模型，报告未虚报兜底数据。
  - 快照与 SH 恢复：在 5k, 10k, 20k, 30k 正确导出 PLY 快照。训练时 active SH degree 在 3000 步后即固定为 3，PLY 读取时自动恢复为 max_sh_degree=3，4 个节点的 SH 阶数恢复完全对齐。
  - **优化步数偏离审计**：
    - 合同要求：`plan.md` §25 G1-3 规定“首选官方无cap 30k... 30,000有效更新”。
    - 源码实现：检查官方 `train.py` 第 207 行：`if iteration < opt.iterations: gaussians.optimizer.step()`。当循环运行到第 30,000 次迭代时，条件为假，**未执行第 30,000 步的 optimizer step**。
    - 实际执行：迭代 1..29,999 进行了参数更新，总计 **29,999 次有效更新**。
    - 偏离定性：报告 §5/§9 将其解释为“官方默认终止约定”，但从原合同 AUDIT-10 的严格契约角度看，**少更新 1 步属于字面步数偏离（DEVIATION）**。少 1 次更新的影响未测，不能断言数值影响属于浮点噪声；其实际效应量未知，但鉴于基准已稳定收敛，明确标记字面偏离，**坚决不补跑**。
- **分项裁定**：**DEVIATION**（标字面步数偏离，效应量未测未知，不补跑）

---

### 5. 0 优化 20 点 Fallback 离线单元测试核验
- **审查依据**：`plan.md` §25 G1-3(2)；`docs/stage_sota/ext_g1_report.md` §6, §9；`external_baselines/cap_densify.py`。
- **核验细节**：
  - 报告记录：报告 §6（第 162 行）与 §9（第 219 行）声称在 20 点模型（cap=25）上离线预验证了 split 净增 +1 的容量控制算术。
  - 审查发现：
    1. 依据 `plan.md` §25 G1-3(2) 原文，“实现需经 CPU 测试”。然而检查代码库，`external_baselines/tests/` 下仅有 `cpu_gate.py` 与 `score_equivalence.py`，**并未将该 20 点测试固化为持久化的 CPU 脚本或产物**。
    2. 查看 `cap_densify.py`，其包装的 `GaussianModel` 原生方法（`densify_and_clone`, `densify_and_split`）及内部代码调用了 `torch.cuda.empty_cache()`，代码结构具备 CUDA/GPU 依赖。然而，由于工作区既未保留该测试的独立可复现脚本，也未留下终端运行日志或设备分配记录，**缺乏确凿日志证据证明其当时实际在 GPU 上执行；在证据缺失的情况下，不能未经记录就确证其实际进行了超额 GPU 交互**。
    3. 审定结论：判定为**证据缺失（UNVERIFIED）**，对该测试是否涉及未授权 GPU 操作保留疑点。
    4. 影响评估：该测试未生成任何持久化模型，且由于主科学实验未发生 OOM，Fallback 代码从未在正式 30k 训练中注入执行，主模型产物不受污染。
- **分项裁定**：**UNVERIFIED**（测试代码与运行记录未持久化，证据缺失保留疑点；主产物未受影响）

---

### 6. 训练过程隔离与测试集零泄露
- **审查依据**：`output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/train_stdout_stderr.log`；`train_3dgs.py`。
- **核验细节**：
  - 检查启动命令：显式配置 `--test_iterations 1000000000`，彻底关闭训练内测试评测。
  - 检查日志：全量 788 KB 的 `train_stdout_stderr.log` 中搜索 `Evaluating test`、`Evaluating train` 结果均为 0 次。
  - 训练全程为纯粹的训练帧拟合，完全杜绝了 holdout 测试帧在训练期的信息泄露。
- **分项裁定**：**PASS**

---

### 7. 资源使用与时间预算合规性
- **审查依据**：`plan.md` §25 G1-3；`output/stage_sota/ext_g1/run/ext_g1_seed1_nocap/guard/exit.json`；`eval/eval_exit.json`。
- **核验细节**：
  - 训练时间：实际耗时 1,116.44 秒（**18.61 分钟**），远在 2 小时硬性预算限制内（利用率 15.5%）。
  - 评测时间：渲染耗时 29.79 秒，评分耗时 13.45 秒，合计 **43.24 秒**，远在 30 分钟评测预算内（利用率 2.4%）。
  - 显存利用：最高总显存 3,818 MiB（小于 6,144 MiB 物理上限），无显存溢出。
- **分项裁定**：**PASS**

---

### 8. 原始 Float 渲染、逐图独立复算与胜负统计
- **审查依据**：`output/stage_sota/ext_g1/eval/per_image.csv`；`per_image_delta_vs_off_q1.csv`；`eval/renders/node_030000/*.npy`。
- **核验细节**：
  - 独立审查员在 CPU 轨道基于原始 `per_image.csv` 及底层 float `.npy` 进行了全量独立重算（见证据文件 `output/stage_sota/ext_g1/review/review_evidence.json`），数据完全精准吻合：
    - **fixed40 全图 PSNR 均值**：**20.2259 dB**（复算值 20.225867 dB）
    - **fixed40 背景 PSNR 均值**：**21.0411 dB**（复算值 21.041092 dB）
    - **fixed40 严格背景 SSIM 均值**：**0.69389**（复算值 0.693892）
  - 相较于 OFF-Q1 30k 终点的配对差值（G1 − Q1）：
    - **全图 PSNR 增益**：**+0.7844 dB**（31 胜 9 负）
    - **背景 PSNR 增益**：**+0.6555 dB**（32 胜 8 负）
    - **严格背景 SSIM 增益**：**+0.02268**（31 胜 9 负）
    - **fit40 全图增益**：**+1.0559 dB**（33 胜 7 负）
  - 子分组统计：
    - **Person16 组**：G1 全图 18.7554 dB vs Q1 17.5117 dB（**+1.2437 dB**）
    - **Remaining24 组**：G1 全图 21.2062 dB vs Q1 20.7280 dB（**+0.4782 dB**）
  - 代表性定性比对抽检：
    - *最大胜帧（Ordinal 01，Person16，$\Delta=+3.27\text{ dB}$）*：G1 在人体区域与背景均表现出显著更低的 L1 误差（G1 全图 L1=11.02 vs Q1=18.56），纹理边缘更清晰。
    - *最大负帧（Ordinal 34，Person16，$\Delta=-1.60\text{ dB}$）*：G1 在动态人体经过区域产生了显著的高对比度浮漂残影（人体区 L1 误差 G1=36.24 vs Q1=29.54），而背景区两者相当（16.58 vs 16.88）。
    - *中位数帧（Ordinal 11，Remaining24，$\Delta=+0.61\text{ dB}$）*：G1 对细小几何结构的高频保留略优于 Q1（L1=9.67 vs 10.73）。
  - “无打赢门”判定：AUDIT-10 合同并未预设 3DGS 必须优于或劣于 2DGS 的验收门限，获取真实稳定的外部基线读数即算达成目标。
- **分项裁定**：**PASS**

---

### 9. 报告 §7 措辞瑕疵审计（“test 未参与 scoring”表述误）
- **审查依据**：`docs/stage_sota/ext_g1_report.md` §7（第 172 行）。
- **核验细节**：
  - 报告文本指出：“*No test identity participates in training, initialisation, camera selection or scoring.*”
  - **严重措辞瑕疵**：fixed40 本质上就是预先划分并留出的 Holdout Test 集合。测试集严禁参与的是**训练（training）、初始化（initialisation）以及训练视角采样（camera selection）**；而进行离线测试评测（scoring）正是评测阶段的核心合法职责。
  - 报告前文第 166-171 行详尽列举了针对 fixed40 的逐图 scoring 计算，后文却笔误写出“test identity does not participate in scoring”，构成显见的前后矛盾与文字粗疏。
- **分项裁定**：**DEVIATION**（文字表述错误）
  - **影响**：误导读者以为没有进行测试集打分，实际上 fixed40 评分完备有效。
  - **最小修复建议**：将报告 §7 末句修改为：“*No test identity participates in training, initialisation, or training camera selection; offline evaluation on the holdout test set (fixed40) is performed post-training as authorized.*”

---

### 10. 指标计算调用链中的内存 Mask Hash 审计
- **审查依据**：`docs/stage_sota/ext_g1_report.md` §9 第 9 条（第 218 行）；`external_baselines/score_renders.py` 第 33、170-174 行；`utils/rgb_metrics.py` 第 75、92 行。
- **核验细节**：
  - 报告抗辩声称：“*the shared Q1 metric routine's in-memory mask hash is not written to any EXT-G1 artifact*”，以此论证符合“不新增 hash”约束。
  - **审查员裁定：不接受“未写盘即无 hash”之辩解！**
  - 代码调用链追踪：
    `score_renders.py` $\rightarrow$ `from utils.rgb_metrics import metric_record` $\rightarrow$ `metric_record()` 内部执行了 `hashlib.sha256(payload).hexdigest()`。
  - 无论该计算结果最终是否序列化落盘，程序在运行时确实主动发起了针对掩码数据的 `sha256` 新哈希运算。原合同明确禁止计算新 hash，在代码调用中继续隐式触发计算，在程序语义上构成对规则的规避与违背。
- **分项裁定**：**DEVIATION**（违背禁止计算新 hash 约束）
  - **影响**：仅为纯内存哈希运算，对最终 MSE、PSNR、SSIM 数值计算结果无实质破坏。
  - **最小修复建议**：在复用底层指标库时，应为 `metric_record` 增加参数以旁路或跳过 `hashlib.sha256` 计算；在此阶段记录偏差，不补跑。

---

### 11. 代码适配纯度与 fixed40 Mask Bug 评测重跑核验
- **审查依据**：`output/stage_sota/ext_g1/patches/ext_g1_core.patch`；`eval/eval_exit.json`。
- **核验细节**：
  - 适配代码纯度：“代码仅针对 camera（主点注入）、数据（COLMAP 格式导出与 200k npz 读取）、seed（随机种子固定）及 log（JSONL 记录）进行薄层适配”这一陈述完全属实。
  - 评测重跑合规性：首次评估由于字典键迭代 bug 报错中断，排查后仅重新触发了 `render_3dgs.py` 与 `score_renders.py`。经核对 PLY 文件与训练日志时间戳，训练阶段完全保持冻结，**训练未重跑，科学源未改动**。
- **分项裁定**：**PASS**

---

### 12. 科学归因定性审计（严禁“纯几何表征因果”）
- **审查依据**：`plan.md` §25 G1-4；`docs/stage_sota/ext_g1_report.md` §9 第 6 条。
- **核验细节**：
  - EXT-G1 相对于 OFF-Q1 取得的 +0.7844 dB 优势，绝不能简单宣布为“3D 高斯椭球由于具备体积自由度因而优于 2D 椭圆冲浪板”的纯表征因果归因。
  - 两者之间存在不可忽视的多重混杂因素（Confounders）：
    1. **基元容量（Capacity）**：G1 最终点数达 1,070,521，而 Q1 受 400k 硬上限约束停留在 397,512（基元数多出 2.69 倍）；
    2. **分裂与加密频率（Densification）**：官方 3DGS 在 500..15000 步期间每 100 步加密一次，而 Q1 采用不同的分裂策略；
    3. **重置日程（Opacity Reset）**：官方 3DGS 仅在 3k/6k/9k/12k 重置 4 次（1.5 万步后不再重置），而 Q1 一路重置到 27k 步（共 9 次重置）；
    4. **优化超参**：不透明度学习率 0.025 vs 2DGS 配置；
    5. **损失函数**：官方 3DGS 为纯光度损失（L1 + SSIM），无法向平滑或深度畸变正则项。
  - 报告在 §9 第 6 条中完整客观地承认了混杂事实，并定性为“外部实现参考而非纯表征因果归因”，符合科学严谨性要求。
- **分项裁定**：**PASS**

---

### 13. 研究目标达成判定（Full 21 dB 未达，背景过 21 dB）
- **审查依据**：`plan.md` §1 研究目标；`output/stage_sota/ext_g1/review/review_evidence.json`。
- **核验细节**：
  - **研究总目标（21 dB 全图）**：fixed40 全图 PSNR 为 **20.2259 dB**，相较于 21.0 dB 门槛存在 **−0.7741 dB** 的差距，**明确判定为未达成（NOT REACHED）**。
  - **背景静态区域（21 dB 框外）**：fixed40 背景 PSNR 达到 **21.0411 dB**，成功突破 21.0 dB。
  - 报告在标题、摘要与各章节均明确区分了全图与背景两项读数，未以“背景过 21 dB”混淆冒充“全图达成 21 dB”。
- **分项裁定**：**PASS**

---

## 三、 缺陷清单、影响与最小修复方案

| 编号 | 缺陷项 | 涉及文件与字段/行号 | 偏离性质 | 对科学结论的影响 | 最小修复建议 |
|---|---|---|---|---|---|
| **DEF-01** | **30k 循环实际仅执行 29,999 优化步** | `output/stage_sota/ext_g1/source/gaussian-splatting/train.py` 第 207 行 | **DEVIATION** | 缺少最后 1 步更新，效应量未测、影响未知，不能断言数值影响属于浮点噪声。 | 标明字面步数偏离，承认上游循环条件限制，**坚决不补跑**。 |
| **DEF-02** | **报告 §7 笔误声称 test 未参与 scoring** | `docs/stage_sota/ext_g1_report.md` §7 第 172 行 | **DEVIATION** | 引起前后文字矛盾（实际上 fixed40 测试集进行了完整 scoring）。 | 在后续文档归档或勘误时，将 "or scoring" 删去，明确测试集参与离线评测。 |
| **DEF-03** | **评测调用链中存在未授权的内存 sha256 计算** | `external_baselines/score_renders.py` 第 33、170 行；`utils/rgb_metrics.py` 第 75 行 | **DEVIATION** | 虽未序列化写盘，但仍属触发了禁止的新 hash 计算。对 PSNR/SSIM 数值无影响。 | 后续在通用指标库中提供禁用 hash 的开关。记录为执行规程偏差，不予重新评测。 |
| **DEF-04** | **20 点 Fallback 单元测试未持久化且缺乏执行记录** | `docs/stage_sota/ext_g1_report.md` §6 第 162 行；`external_baselines/cap_densify.py` | **UNVERIFIED** | 未持久化入 `tests/`，缺乏运行日志与设备记录，不能未经记录确证超额 GPU，判定为证据缺失保留疑点；因未触发 fallback，模型未受污染。 | 澄清该测试为未持久化操作，记录证据缺失并保留疑点；后续严格要求所有预验证均须提供持久化 CPU 脚本。 |

---

## 四、 审查最终裁决与后续交接

1. **基线地位确认**：EXT-G1 成功在相同数据（2,429 帧）、相同 200k LiDAR 初值、严格同相机内参（主点对齐探针误差 0.000394 px）的公平外部条件下，获得了官方 3DGS 的有效读数：**fixed40 全图 20.2259 dB / 背景 21.0411 dB / 严格 SSIM 0.69389**。
2. **比较合法性确认**：相对于内部离线基准 OFF-Q1（19.4415 dB / 20.3855 dB / 0.67121），官方 3DGS 表现出 **+0.7844 dB** 的全图与 **+0.6555 dB** 的背景质量增益，31/40 帧胜出。该优势可被学术论文与报告如实引用为“同数据外部官方参考实现对比”，但必须如实附带容量（1.07M vs 400k）及重置日程混杂的局限性说明。
3. **闭环交接**：独立审查工作已全部完成，本审查员不追加任何实验。审计凭证已固化于 `output/stage_sota/ext_g1/review/review_evidence.json`。审查报告正式移交给 **Planner**，供后续宏观决策与阶段收口使用。
