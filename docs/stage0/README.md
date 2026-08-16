# 阶段 0 证据索引

本文档汇总阶段 0 已验收产物的路径、证据等级和适用限制，供后续阶段引用。

## 1. S0.1：Dynamic01 运行时证据（已通过，2026-08-11）

| 产物 | 路径 | 证据等级 | 适用结论 |
|---|---|---|---|
| 稳定窗口采样 CSV | `docs/stage0/dynamic01_runtime_samples.csv` | 单次 dirty FAST-LIVO2 运行 | RGB 3466、pose 3467、cloud 6933；双 schema、空 RGB frame_id |
| 话题统计 JSON | `docs/stage0/dynamic01_runtime_topics.json` | 同上 | 约 20/20/40 Hz 派生频率；发布时间关系，不是传感器源同步 |
| TF 变换记录 | `docs/stage0/dynamic01_tf.yaml` | 同上 | 仅 camera_init→aft_mapped；无 world frame |
| 合约文档 | `docs/system_contract.md` §7 | 汇总 | S0.1 运行事实，含限制声明 |

**限制**：单次运行、未验证重启/重定位、FAST-LIVO2 commit b145cbdd581… dirty 版本。

## 2. S0.2-R1：标定闭环与 replay depth 交叉验证（已通过，2026-08-16）

| 产物 | 路径 | 证据等级 | 适用结论 |
|---|---|---|---|
| 闭环脚本 | `scripts/stage0_calibration_closure.py` | 可审查源码 | 内参、SO(3)、FAST-LIVO2 交叉核对；replay depth 独立重投影比较 |
| 闭环 JSON | `docs/stage0/calibration_closure.json` | 机器可读 | 526 帧内参检查、4 个 cross-comparison 通过样本（kf 45/155/232/342）、122 条时间排除 |
| 合约文档 | `docs/system_contract.md` §3, §8 | 文字裁决 | LiDAR→camera 方向修正；FAST-LIVO2 scale:0.5 来源说明 |

**限制**：软件闭环一致性，不独立证明真实传感器标定精度；7 个 overlap<50 候选已排除。

## 3. 数据片段登记（S0.3）

| 产物 | 路径 | 证据等级 | 适用结论 |
|---|---|---|---|
| 数据集登记 | `docs/dataset_registry.md` | 元数据汇总 | 候选片段 S-01（kf 50-149）、D-01（kf 150-299）；时间门控、lidar_depth 覆盖率 |

**限制**：片段选择仅基于时间门控和 depth 覆盖，未经视觉确认；"暂静后复动"标为未验证。

## 4. REV Baseline 勘误（S0.3）

| 产物 | 路径 | 证据等级 | 适用结论 |
|---|---|---|---|
| 勘误文档 | `docs/stage0/rev_baseline_errata.md` | 元数据修正 | REV_BL01_baseline 与 rerun_seed0_1000it 的 slam_cfg.json 内参错误；iteration-20 gate fail 与最终 PSNR 停滞分开陈述 |

**限制**：两份产物标记为历史参考，不作阶段 1 baseline；slam_cfg.json bug 修复列为 S1-preflight 强制步骤。

## 5. Reviewer 状态（S0.3 更新）

| 项 | 最终状态 | 关闭/绑定节点 |
|---|---|---|
| B-1 Dynamic01 运行证据缺失 | 已关闭 | S0.1 通过 |
| B-2 标定闭环脚本丢失 | 已关闭 | S0.2-R1 通过 |
| B-3 slam_cfg.json 内参错误 | 接受，待修复 | S1-preflight 强制步骤 |
| B-4 yaml 缺少 scale:0.5 说明 | 已关闭 | S0.3 合约文档补充 §8 |
| B-5 bgr8 未写入 JSON | 已关闭 | S0.1 JSON 已含 encoding 字段 |
| B-6 早期 gate 与最终质量混读 | 已关闭 | S0.3 勘误文档分开陈述 |

## 6. 话题与坐标合约

| 产物 | 路径 | 证据等级 | 适用结论 |
|---|---|---|---|
| 话题/TF 合约 JSON | `docs/stage0/ros_topic_tf_contract.json` | 冻结接口定义 | /rgb_img、/aft_mapped_to_init、/cloud_registered 语义与运行时验证 |
| 系统合约文档 | `docs/system_contract.md` | 文字合约 | 完整 §1-8，含运行证据、标定、时间、前端动作、缩放、命名说明 |

## 7. 阶段 0 结论

- S0.1、S0.2-R1、S0.3 均已通过。
- 接口、标定、数据片段、历史 baseline 勘误和 reviewer 状态均已冻结且互不矛盾。
- 下一步：S1-preflight（有效配置落盘修复），通过后激活阶段 1 baseline。
