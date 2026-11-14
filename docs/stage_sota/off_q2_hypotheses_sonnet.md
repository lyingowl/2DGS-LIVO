# OFF-Q2 之后：外部基线最小任务（Sonnet 独立猜想）

**推荐：官方 3DGS 同数据离线参照臂（单臂，单次条件审批）。**

不选 GS-LIVM：README 明示位姿由自带 LIVO/ESIKF 估计、未见注入接口，比较会把位姿源与算法混成一体；仓库只给 bag 回放与可视化，无指标协议（数字在论文）；GPLv3、C++/TorchLib/ROS Noetic，集成风险最大而公平性最差。
不选跨序列（Occlusion01/Varying-illu01）：提升的是鲁棒性覆盖，补不上"论文至今没有外部数字"这个硬缺口。

## 1 可检验科学问题
同一 2429 训练帧、同一 200k LiDAR 初值、30k 迭代、同一 fixed40 相机与指标下，官方 3DGS 的 fixed40 全图 PSNR 与 OFF-Q1（19.4415 dB）之差 Δ 是多少？
双向皆可交付：Δ≥+0.5 dB → 本协议下 surfel 离线上限仍有差距，论文须明列；|Δ|<0.5 dB → "本数据上 2DGS 与官方 3DGS 离线平价"是可引用的正向外部锚点。再接 TB-1（17.86 dB）即得"在线损失 vs 离线天花板"完整链条。不把离线批量优于在线当作系统胜绩。

## 2 接口与公平协议
- 导出 PINHOLE（完整 fx,fy,cx,cy）+ 2429 images（COLMAP w2c 约定）+ 200k points3D；CPU 回读核 2429/200k、相机中心与正深度、K 一致。
- 主点：Architect 已核官方 reader 仅取焦距构造 FoV、`Camera` 由 FoV 定投影，主点被钉在 (160,120)；本场景 (164.40, 122.77) 偏 (+4.40, +2.77) px，占宽 1.4%，不可忽略。必须做最小相机/投影适配并 CPU 重投影比对；rasterizer 偏主点支持性尚未实读源码，标"需调研"。
- 划分：不加 `--eval`（避开 llffhold every-8 重划分），只喂 2429 帧，fixed40 全程不进优化；fixed40 由独立渲染脚本按同一 camera 清单出图。
- 初值：200k LiDAR 子样不等于原论文 COLMAP SfM 初值；不筛不增，不塞 N1 四元数。
- 评测：复用 OFF-Q1 口径（clamp[0,1]、逐图 MSE→PSNR、集合均值；全图/框外/Person16/其余24/legacy/strict），一图一记录；双方各用自身默认 LR/日程。

## 3 一次条件审批（不堆前置）
- **CPU 门（5 项全过才进 GPU）**：导出回读、位姿中心/正深度、主点投影一致、split 不相交（40 未进训练）、假 RGB 评分与原函数等价。
- **GPU（同一审批，至多一次科学运行）**：先 60 s iter-0 冒烟——200k 初值在 3 个 fixed40 视角渲染并与本项目 0 迭代渲染比对；不吻合判接口缺陷并停（不占 attempt）。吻合则 30k 单臂，硬停 2 h。
- **6 GB ladder（预先批准、按序使用、逐项记录）**：① `--data_device cpu`；② `--test_iterations -1`；③ 仍 OOM 即停。不得改分辨率、不得降点数上限、不得重启。README FAQ 自述"~8 GB 可能"，故 6 GB 属未知而非必失败。

## 4 6 GB 风险（本机粗算）
2429×320×240×3×float32 ≈ 2.24 GB 仅图像张量，`--data_device cpu` 近乎必需。3DGS 每高斯约 0.9 KB（参数+梯度+Adam）：1M≈0.9 GB、2M≈1.9 GB，densification 峰值是主风险。官方无点数上限开关，ladder 只能降显存、不能降分辨率，故"6 GB 下的可行上限"本身作为结果记录。

## 5 停止与判据
主判据为 30k fixed40 全图 PSNR（另列框外/strict/分组）与 OFF-Q1 的配对差。OOM（ladder 用尽）、NaN、2 h 硬停、主点不支持 → 分别记 infeasible/失败，不重跑、不换种子、不按 test 选 best；单 seed 为探索。

**待调研（未知，不作断言）**：官方 LICENSE.md 具体条款（README 未复述）；rasterizer 偏主点；200k 初值下 scene_extent/percent_dense 是否合理触发。

**只引官方 primary 页**：3DGS（github.com/graphdeco-inria/gaussian-splatting）——24 GB 系论文质量建议、`--eval` 为 MipNeRF360 式划分、需 COLMAP SfM 输入、FAQ 称 ~8 GB 可能、提供降显存选项但提示影响质量；GS-LIVM（github.com/xieyuser/GS-LIVM）——自带 LIVO 位姿、GPLv3、ROS Noetic、C++/TorchLib、无指标协议。
