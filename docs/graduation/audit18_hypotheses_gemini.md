# AUDIT-18 独立头脑风暴假说（Antigravity Gemini 3.8 Flash 顾问）

**顾问身份与独立性**：Antigravity Gemini 3.8 Flash 独立顾问，未参与本轮设计、代码实现与独审裁定；本文件独立生成，不替代或推翻 Codex 独立审查裁定，不给独审 PASS。
**信息来源**：严格基于项目 [plan.md](file:///home/zcyf/Project/2d-gaussian-splatting/plan.md#L1-L147)（背景与§7）、[audit18_review_codex.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/audit18_review_codex.md)、[audit18_report.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/audit18_report.md)、[external_online_readiness.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/external_online_readiness.md) 及 `output/graduation/audit18/` 汇总数据。

---

### 假说 1（定位可测性）：FAST-LIVO2 输出位姿原点处于 IMU/LiDAR 系，缺少 UGV Marker 刚体外参是阻断正式 ATE 的根本且唯一几何阻断；固定旋转与杠杆臂参数可在离线标定下闭环。
- **事实证据**：本轮 2800 状态通过物理旁路复现，窗口内 2798 状态匹配 2793 真实 GT，覆盖率 99.82%；无尺度 SVD 对齐诊断 RMSE 为 0.145757 m。Codex 与报告确认 `_state` 为 IMU 坐标系，但 UGV marker/body→IMU 的刚体变换未文档化，正式 ATE 只能记 NA。
- **可能机制**：M3DGR 数据集采集平台存在动捕反光点群（Marker Body）与 MID-360 IMU 之间的物理刚体位移 $T_{\text{marker\_imu}}$。当前无尺度 SE(3) 对齐仅优化全局固定变换，无法消除旋转运动时因杜绝不了的杠杆臂矢量旋转所引入的时变位置残差。
- **反证/失败边界**：若检索官方标定或手眼标定后带入固定 $T_{\text{marker\_imu}}$，ATE RMSE 仍 $>0.10\text{ m}$ 且残差在纯平移段无显著收敛，则说明定位误差主要源自 LIO 自身漂移、时间戳微小抖动或非刚体振荡，而非单纯缺少该静态外参。
- **最小区分验证（纯 CPU，0 GPU 预算）**：查验 M3DGR 官方发布文档/标定包获取 $T_{\text{marker\_imu}}$；若无现成参数，利用 D01 起始静态静止段与低速纯旋转段，编写 CPU 离线非线性优化脚本联合估计 $T_{\text{marker\_imu}}$ 并复算 ATE。
- **成功/停止判据**：若带入外参后 ATE RMSE 降至 $<0.05\text{ m}$ 且旋转段残差显著降低为成功；若无法获取有效外参或优化后 ATE 残差分布无改善，则停止将“缺少外参”作为 ATE NA 的主推托理由，如实记录前端定位精度本身有限。
- **论文价值**：厘清前端轨迹真实精度是论证建图一致性的前提；若正式 ATE 能科学闭环，可消除开题第 2 层“ATE NA”的硬伤缺陷；若不能，则需在论文中主动下调定位精度主张。

---

### 假说 2（渲染吞吐与瓶颈分离）：纯 render 测得的 ~266 FPS（CUDA）/ ~262 FPS（Host）仅反映前向光栅化吞吐上限，实际在线瓶颈在异步队列吞吐与高维梯度反传/致密化开销，导致端到端无法实现 30 FPS。
- **事实证据**：R0-F 测得 320×240、305k Gaussians、SH3 下 120 帧渲染耗时 ~3.34 ms（~266 FPS），PyTorch 内存仅 333 MiB；但 R0-P 证实 D01 实际仅约 20 Hz 输入，optimizer 有效事件率仅 ~27.3 events/s，且原开题“全流程≥30FPS”与 27.3 dB 来源均无法闭环（27.3 dB 标记 UNRESOLVED，原实验为 8GB 且环境缺失）。
- **可能机制**：2DGS 前向渲染在小分辨率下已是轻量级 CUDA 光栅化操作；但完整在线建图包含点云反投影、高斯椭球致密化剪枝、反向传播与 Adam 状态更新，其显存访问带宽与计算复杂度远超前向纯渲染，系统受制于单流串行同步或 Python 调度瓶颈。
- **反证/失败边界**：若在关闭梯度反传与建图更新仅保留 ROS 订阅、图像解包与纯渲染的极简流式回放中，端到端帧率仍跌破 30 FPS，则证明瓶颈在前端通信/调度，而非高斯优化本身。
- **最小区分验证（待审批 GPU 预算：1 次 GPU 会话，wall time ≤ 120 s，RTX 3060 6GB）**：在现有独立 benchmark 框架下，对比“纯 render”与“前向+反向 backward+模拟 optimizer.step”在 40 帧上的耗时差与显存跳变，CPU 先行 dry-run，GPU 一次执行。
- **成功/停止判据**：若测得 backward+step 耗时 $>25\text{ ms}$（单帧对应 $<40\text{ FPS}$），成功证实瓶颈在于优化回传；若耗时极低（$<5\text{ ms}$），则推翻假说，瓶颈归于 Python/ROS 数据搬运。
- **论文价值**：明确速度评价指标（将 render-only FPS、输入服务率、optimizer 事件率严格三分解），在论文中以确凿测量论证“渲染达标但全流程受优化更新制约”，合理解释开题目标偏差，防止评审质疑数据造假。

---

### 假说 3（外部在线基线替代性）：Gaussian-LIC 强依赖 TensorRT 深度补全且无 320×240 适配，在 6GB Laptop 上强行移植构建风险极高且收益极低；转向无 SPNet 依赖或纯几何/同口径在线基线是避免进度瘫痪的必要替代。
- **事实证据**：R0-B 盘点确认 `/home/zcyf/Gaussian-LIC` 缺少 CUDA 11.7/LibTorch/TensorRT/OpenCV-CUDA 等重型 C++ 依赖；`ckpt/` 缺失 `Large_300.pth` 与 engine；且 `depth_completer.cpp` 在构造期无条件反序列化 engine，源码无法通过布尔开关关闭；README 明确仅测 3090/4090，6GB 显存可行性完全未知。
- **可能机制**：Gaussian-LIC 架构紧耦合于特定尺寸（640 宽）的深度补全前置网络（SPNet）与 TensorRT 运行时加速，非模块化松耦合设计；其 C++ 编译环境与当前 Ubuntu/CUDA 11.8 环境严重冲突，在 6GB 显卡上面临构造崩溃与 OOM 双重高危。
- **反证/失败边界**：若经最小调研发现官方提供了完全剔除 SPNet 的纯激光/几何分支且公开了轻量构建镜像，且在 6GB 显存下实测峰值 $<4.5\text{ GB}$，则原假设“不可迁移”被证伪。
- **最小区分验证（纯 CPU/网络调研，0 GPU 预算）**：对 Gaussian-LIC 官方 issue/PR 开展只读调研，核查是否存在无 TensorRT/无深度补全的运行分支，以及在开源社区是否有 6GB 设备的运行成功记录；同步评估备选轻量在线基线（或同口径消融）。
- **成功/停止判据**：若调研证实无官方支持分支且需要重构 C++ 源码超 500 行，则立即触发停止条件，正式向导师/用户建议放弃 Gaussian-LIC，改选更轻量的外部在线基线或以严格消融实验作为公平对照；若存在简易方案，则列出明确 PR 依赖清单。
- **论文价值**：及时止损高风险无产出的工程泥潭；在论文审稿层面提供详实的基线适配可行性分析报告，论证外部对比选型的科学性与边界约束。
