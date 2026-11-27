# BibTeX (`references.bib`) 与 Ch.2 文献综述勘误清理日志（2026-11-26）

> **任务来源**：Swarm `#43`（依据 [baseline_comparability_20261125.md](baseline_comparability_20261125.md) §4 与 `G9` / Ch.2 文献准确性要求）  
> **修改范围（严格遵守文件所有权）**：仅修改 [`references.bib`](../../../dissertation/review/references.bib)、[`04_lidar_guided_gaussian_slam.md`](../../../dissertation/review/04_lidar_guided_gaussian_slam.md)、[`05_dynamic_slam_and_antighosting.md`](../../../dissertation/review/05_dynamic_slam_and_antighosting.md)，并新增本日志；未修改其他 `dissertation/review/*.md`、任何代码或全局账本。

---

## 1. `dissertation/review/references.bib` 逐条核查、修复、增补与删除清单

总计审计旧库全部 `51` 条记录（重点全量核查原 L180–L420 及经典场馆错误）：修复 **`16`** 条失实/错位条目、删除 **`2`** 条纯占位编造条目（其中 `dlslam2024` 替换为已核实原论文 `xu2026dlslam`）、新增 **`3`** 条核心重点基线条目，清理后共 **`52`** 条全核验条目，**0 条占位/伪造编号残留**。

### 1.1 修复的错误/失实条目（16 条）

| 原键名 | 新键名 | 原条目问题（核实前） | 已核实正确信息（核实后） |
|---|---|---|---|
| `yu2024gof` | `yu2024gof` | 误标 `3DV 2024` 及旧标题 | *Gaussian Opacity Fields: Efficient Adaptive Surface Reconstruction in Unbounded Scenes*, **ACM TOG / SIGGRAPH Asia 2024**, vol. 43(4), 114:1–114:13 |
| `johari2024eslam` | `johari2023eslam` | 误标 `3DV 2024` | *ESLAM: Efficient Dense SLAM System Based on Hybrid Representation of Signed Distance Fields*, **CVPR 2023**, pp. 17408–17419 |
| `matsuki2024monogs` | `matsuki2024monogs` | 误标 `3DV 2024` | *Gaussian Splatting SLAM*, **CVPR 2024**, pp. 18039–18048 |
| `yugay2024gaussianslam` | `yugay2024gaussianslam` | 误标 `3DV 2024` | *Gaussian-SLAM: Photo-realistic Dense SLAM with Gaussian Splatting*, **CVPR 2024** (`arXiv:2312.10070`) |
| `semgauss2024` | `zhu2025semgauss` | 错误作者（`Zhu, Yijun...`）与年份（`IROS 2024`） | Siting Zhu, Renjie Qin, Guangming Wang, Jiuming Liu, Hesheng Wang, **IROS 2025** (`arXiv:2403.07494`) |
| `fgsslam2025` | `xu2025fgsslam` | 编造作者（`Zhang, Bo...`）与残缺标题 | Yansong Xu, Junlin Li, Wei Zhang, Siyu Chen, Shengyong Zhang, Yuquan Leng, Weijia Zhou, *FGS-SLAM: Fourier-based Gaussian Splatting for Real-time SLAM with Sparse and Dense Map Fusion*, `arXiv:2503.01109` (2025) |
| `monogsplus2025` | `li2025monogsplus` | 编造作者（`Smith, Arthur and Robinson, Clara...`）与错标题 | Ren-Wu Li, Wenjing Ke, Dong Li, Lu Tian, Emad Barsoum, *MonoGS++: Fast and Accurate Monocular RGB Gaussian SLAM*, `arXiv:2504.02437` (2025) |
| `zheng2024fastlivo2` | `zheng2025fastlivo2` | 残缺作者、错误卷页（`vol 40, 3120--3138, 2024`）与旧标题 | Chunran Zheng, Wei Xu, Zuhao Zou, Tong Hua, Chongjian Yuan, Dongjiao He, Bingyang Zhou, Zheng Liu, Jiarong Lin, Fangcheng Zhu, Yunfan Ren, Rong Wang, Fanle Meng, Fu Zhang, *FAST-LIVO2: Fast, Direct LiDAR-Inertial-Visual Odometry*, **IEEE T-RO**, vol. 41, pp. 326–346, 2025, DOI `10.1109/TRO.2024.3502198` |
| `rodynslam2023` | `jiang2024rodynslam` | 编造作者/卷页（`Liu, Jun... RAL 2023 vol 8`） | Haochen Jiang, Yueming Xu, Kejie Li, Jianfeng Feng, Li Zhang, *RoDyn-SLAM: Robust Dynamic Dense RGB-D SLAM with Neural Radiance Fields*, IEEE RA-L / `arXiv:2407.01303` (2024) |
| `dynamon2024` | `schischka2024dynamon` | 编造作者/CVPR 页码（`Cai, Zhipeng... CVPR 2024`） | Nicolas Schischka, Hannah Schieber, Mert Asim Karaoglu, Melih Görgülü, Florian Grötzner, Alexander Ladikos, Daniel Roth, Nassir Navab, Benjamin Busam, *DynaMoN: Motion-Aware Fast and Robust Camera Localization for Dynamic Neural Radiance Fields*, IEEE RA-L / `arXiv:2309.08927` (2024) |
| `wildgs2024` | `kulhanek2024wildgaussians` | 错误合作者（`Peng, Zhaopeng`）与错误会议（`ECCV 2024`） | Jonáš Kulhánek, Songyou Peng, Zuzana Kukelova, Marc Pollefeys, Torsten Sattler, *WildGaussians: 3D Gaussian Splatting in the Wild*, **NeurIPS 2024** (`arXiv:2407.08447`) |
| `slamx2025` | `li2025slamx` | 错误作者与错标题（`Li, Ming... Zero-shot Dynamic-mask Plug-in`） | Mingrui Li, Dong Li, Sijia Hu, Kangxu Wang, Zhenjun Zhao, Hongyu Wang, *SLAM-X: Generalizable Dynamic Removal for NeRF and Gaussian Splatting SLAM*, **ACM MM 2025**, pp. 1132–1140 |
| `gslivm2024` | `xie2025gslivm` | 编造作者与假 arXiv 号（`Zhou, Yikai... 2408.15678`） | Yusen Xie, Zhenmin Huang, Jin Wu, Jun Ma, *GS-LIVM: Real-Time Photo-Realistic LiDAR-Inertial-Visual Mapping with Gaussian Splatting*, **ICCV 2025** (`arXiv:2410.17084`) |
| `livgauss2024` | `hong2024livgaussmap` | 编造作者与假 arXiv 号（`Wu, Zhentao... 2409.08888`） | Sheng Hong, Junjie He, Xinhu Zheng, Chunran Zheng, Shaojie Shen, *LIV-GaussMap: LiDAR-Inertial-Visual Fusion for Real-time 3D Radiance Field Map Rendering*, **IEEE RA-L**, vol. 9(11), pp. 9765–9772, 2024, DOI `10.1109/LRA.2024.3400149` (`arXiv:2401.14857`) |
| `mmgaussian2024` | `wu2024mmgaussian` | 编造作者与假页码（`Wang, Peng... 8765--8772`） | Chenyang Wu, Yifan Duan, Xinran Zhang, Yu Sheng, Jianmin Ji, Yanyong Zhang, *MM-Gaussian: 3D Gaussian-based Multi-modal Fusion for Localization and Reconstruction in Unbounded Scenes*, `arXiv:2404.04026` (2024) |
| `gaussianlic2024` | `lang2025gaussianlic` | 编造作者与假 arXiv 号（`Xu, Chen... 2407.09876`） | Xiaolei Lang, Laijian Li, Chenming Wu, Chen Zhao, Lina Liu, Yong Liu, Jiajun Lv, Xingxing Zuo, *Gaussian-LIC: Real-Time Photo-Realistic SLAM with Gaussian Splatting and LiDAR-Inertial-Camera Fusion*, **ICRA 2025** (`arXiv:2404.06926`) |

### 1.2 删除或替换的占位编造条目（3 条）

| 原键名 | 原假编号/内容 | 处置 | 核查说明 |
|---|---|---|---|
| `rgdslam2024` | `Chen, Tianxiang... arXiv:2407.12345` | **删除** | 编号 `12345` 与作者系编造。虽存在真实 RGB-D 论文 `00Haocheng/RGD-SLAM`（*Pattern Recognition* 2026），但未直接从出版商页面核实完整作者列表，严禁猜测回填；已同步从 `05_dynamic_slam_and_antighosting.md` 移除旧 `RGD-SLAM (2024)` 段落。 |
| `dlslam2024` | `Zhao, Rui... arXiv:2408.01234`（误写为“激光视觉”） | **替换为已核实条目 `xu2026dlslam`** | 原 `01234` 与作者系编造。核实真实论文为 Ziheng Xu, Qingfeng Li, Xuefeng Liu, Chen Chen, Jianwei Niu, *DL-SLAM: Enabling High-Fidelity Gaussian Splatting SLAM in Dynamic Environments based on Dual-Level Probability*, `arXiv:2607.01860` (2026)，属**单目/RGB-D 视觉双层概率**方法（非激光视觉融合）；已同步修正 `05_dynamic_slam_and_antighosting.md`。 |
| `lgsslam2024` | `Liu, Haoxiang... arXiv:2408.11223` | **删除** | 编号 `11223` 与作者系编造（近似缩写的真实论文为双目 `LSG-SLAM` `arXiv:2505.09915` 与 *Real-Time LiDAR Gaussian Splatting SLAM* `arXiv:2607.04127`）；已从 `04_lidar_guided_gaussian_slam.md` 移除旧 `LGS-SLAM` 段落，改由已核实的 `GS-LIVO` 与 `Gaussian-LIC / LIC2` 承接。 |

### 1.3 新增的已核验重点基线条目（3 条）

| 新键名 | 完整核验出处 |
|---|---|
| `hong2025gslivo` | Sheng Hong, Chunran Zheng, Yishu Shen, Changze Li, Fu Zhang, Tong Qin, Shaojie Shen, *GS-LIVO: Real-Time LiDAR, Inertial, and Visual Multi-sensor Fused Odometry with Gaussian Mapping*, `arXiv:2501.08672`, 2025 |
| `lang2025gaussianlic2` | Xiaolei Lang, Jiajun Lv, Kai Tang, Laijian Li, Jianxin Huang, Lina Liu, Yong Liu, Xingxing Zuo, *Gaussian-LIC2: LiDAR-Inertial-Camera Gaussian Splatting SLAM*, `arXiv:2507.04004`, 2025 |
| `zheng2025wildgsslam` | Jianhao Zheng, Zihan Zhu, Valentin Bieri, Marc Pollefeys, Songyou Peng, Iro Armeni, *WildGS-SLAM: Monocular Gaussian Splatting SLAM in Dynamic Environments*, **CVPR 2025** (`arXiv:2504.03886`) |

---

## 2. Ch.2 综述正文同步修改摘要

- [`04_lidar_guided_gaussian_slam.md`](../../../dissertation/review/04_lidar_guided_gaussian_slam.md)：
  - 修正 §2.1 `GS-LIVM` 为 ICCV 2025（Yusen Xie et al.，VGPR + 协方差初始化 + 自包含 ESIKF/光流前端，移除旧 `FAST-LIO2`/2024 误述）；
  - 修正 §2.2 `LIV-GaussMap`（IEEE RA-L 2024）并补入 `GS-LIVO`（`arXiv:2501.08672`，Jetson Orin NX 16 GB 统一内存滑窗），明确查新边界；
  - 更新 §2.3 `MM-Gaussian`（`arXiv:2404.04026`）与 §2.4 `Gaussian-LIC`（ICRA 2025）/ `Gaussian-LIC2`（`arXiv:2507.04004`，移除编造 `LGS-SLAM`），记录随机历史帧回放查新边界及本地 `BLOCKED / NOT READY` 源码阻断；
  - 重写 §3–§4，按 `claim_ledger.md` 与 `DEC-052` 严格区分 Category A（含 `SCHED-B2` Stage 1 真实结果与 `G14` 尚未毕业说明）与 Category B/C（`CRED-D2`/`DENS-G2` 仍 `planned / not_measured`）。
- [`05_dynamic_slam_and_antighosting.md`](../../../dissertation/review/05_dynamic_slam_and_antighosting.md)：
  - 彻底拆分 §2.2 **WildGaussians（NeurIPS 2024，离线外观嵌入）** 与 **WildGS-SLAM（CVPR 2025，单目 RGB、DINOv2+MLP 不确定性、Global BA + Final Global Refinement、~0.5–2 FPS）**；
  - 修正 §2.3（`RoDyn-SLAM` 2024、`DynaMoN` 2024、`DL-SLAM` 视觉双层概率，移除编造 2024 `RGD-SLAM` 与误写的“激光视觉 `DL-SLAM`”）与 §2.4（`SLAM-X` ACM MM 2025 准确作者与标题）；
  - 重写 §3–§4 衔接 2026-11-22 主线：明确中期语义框∩残差基线（15 帧行人 `F1=0.725`、`46%` 静止行人误报）向模块 D（零大模型自运动 $\chi^2$ + 稀疏 LiDAR 三态可信度，纯 CPU `P95=15.44–19.09 ms` PASS，未知类与 GPU 联调 `not_measured`）的演进，并移除早期草稿中未实证的“前端 `0.19 ms / 46.7%` 历史点清理闭环”表述（遵 `DEC-006` / `A-13` 记为扩展 E2 `not_measured`）。

---

## 3. 跨文件只读检查报告（未修改非所有权文件，供后续同步）

全量扫描 `dissertation/**/*.md` 确认：**没有任何 `.md` 文件直接引用原始 BibTeX 键名（0 处 `\cite{...}` 或原始 key 命中）**，因此清理/更名键名不会导致任何 Markdown/BibTeX 键断裂。

但以下**非本轮所有权**的既有综述文件在正文中仍保留旧的**纯文本论文简称或旧年份/旧标题**，建议论文定稿前统一按本日志同步：

| 未修改文件（非本任务所有权） | 残留旧纯文本表述（行号） | 建议后续修正 |
|---|---|---|
| `dissertation/review/README.md` | `L46, L59, L60`：含 `LGS-SLAM`、`RGD-SLAM`、`DL-SLAM`、`Liv-Gauss` 旧缩写 | 移除 `LGS-SLAM`/`RGD-SLAM`，补入 `GS-LIVO` 与 `WildGS-SLAM (CVPR 2025)` |
| `dissertation/review/00_lineage_and_evolution_map.md` | `L63, L65, L87, L88, L135, L137`：含 `RoDyn-SLAM 2023`、`GS-LIVM (2024)`、`WildGS-SLAM, RGD-SLAM (2024–2025)` 及中期行人框方案 | 同步更新年份（GS-LIVM 2025, RoDyn-SLAM 2024, WildGS-SLAM 2025）、移除 `RGD-SLAM` 并更新至 D/B/G 主线 |
| `dissertation/review/02_neural_and_gaussian_slam.md` | `L32, L139–142`：含 `FGS-SLAM` 与 `MonoGS++` 旧副标题 | 同步更新为已核实完整标题（`Fourier-based Gaussian Splatting...` 与 `Fast and Accurate Monocular RGB Gaussian SLAM`） |
| `dissertation/review/06_thesis_introduction_synthesis.md` | `L13, L55`：含 `RGD-SLAM` 旧并列引用与旧中期表述 | 移除 `RGD-SLAM` 并同步 A/B/C 口径 |
