# CROSS-C2 停机报告：Varying-illu01（用户范围修正后停止）

**状态：按用户新范围立即停止，未完成原 §27 的 GPU 验证。** 用户明确“实验场景不包含动态光照”，Varying-illu01 不适用；Planner 已撤回 C2 后续 ROS/GPU 授权。本报告只做停机收尾，不宣布独审通过，不改计划，不将本轮写成科学质量结果。

## 1. 实际完成到哪

| 项目 | 实际状态 |
|---|---|
| 分支 | `code-advice-priority-implementation` |
| CPU 原始 bag 核查 | 已完成：`Varying-illu01.bag` 154.092990 s，RGB 4619 帧（640×480 compressed）、MID-360 LiDAR 1541、MID-360 IMU 30817、`/odom` 3082、VRPN 45242 |
| 9 帧规则 | 已在任何 JPEG 解码前冻结：首相机 header 起 140 s，9 个 17.5 s 等间隔目标，最近且未使用的唯一源 RGB；9/9 唯一，最大目标偏差 15.47 ms |
| 9 张原图 | 已保存 9 张 640×480 PNG；另有 9 张 320×240 缩略图 |
| Contact sheet | 已保存带时间/源序号的 3×3 图 |
| 尺寸/通道/std/梯度/元数据 | 已保存；统计仅描述性，未用作场景门槛 |
| 视觉实看 | 已完成：第 0/2/5/7 帧清楚可见室内实验室（地板、箱子、柜子、椅子、泡棉垫、门）；暗帧仍属同一光照变化序列。**不是** C1 式近纯色平滑流 |
| 一次 FAST-LIVO2 因果回放 | 在收到停止消息前已启动并完成：私有 master `127.0.0.1:11591`，play/record/roslaunch/roscore 均 rc=0，wall 151.87 s；派生 bag 1,455,424,840 bytes 已保留，但**未做源映射或后续分析** |
| source map / 身份切分 / fixed40 | 未开始 |
| C2 源码副本 / 冻结 | 未开始 |
| CPU 输入门 / 真实入口排 test | 未开始 |
| publisher / ready handshake | 未启动 |
| 训练 / optimizer | **未启动；optimizer steps = 0** |
| 终点评测 / panels / 指标 | **未运行；无 GPU 指标** |
| scientific GPU attempt | **0** |

## 2. 进程与任务保护

- 停止后检查：无本 C2 的 `roslaunch`、`roscore`、`rosbag play/record`、`train_slam`、publisher 或 FAST-LIVO2 进程存活；回放进程已自行退出 rc=0。
- 未碰其他用户任务；未新启动任何 ROS、前端、publisher、训练或评测。
- 回放运行期间使用独立私有 master，未占用用户现有 ROS 运行。

## 3. 产物路径

| 产物 | 路径 |
|---|---|
| 9 帧取样规则（解码前冻结） | `output/stage_sota/cross_c2/contactsheet/selection_rule.json` |
| 9 张 640×480 原图 | `output/stage_sota/cross_c2/images/sample_*_src*_*.png` |
| Contact sheet | `output/stage_sota/cross_c2/contactsheet/varying_illu01_9_samples.png` |
| 解码尺寸/通道/std/梯度/元数据 | `output/stage_sota/cross_c2/contactsheet/decode_metadata.json` |
| 视觉决策 | `output/stage_sota/cross_c2/contactsheet/visual_decision.json` |
| 原始 bag CPU 探测（K、topic、时钟、位姿、磁盘） | `output/stage_sota/cross_c2/cpu/raw_input_probe.json` |
| 停机决策 | `output/stage_sota/cross_c2/cpu/scope_withdrawal.json` |
| 回放命令、日志、派生 bag | `output/stage_sota/cross_c2/replay/run/` |
| 可复算脚本 | `output/stage_sota/cross_c2/scripts/` |

## 4. 边界与偏离

1. **停机原因不是视觉门失败**：9 图有可辨场景；停机原因是用户新范围排除动态光照、Varying-illu01 不适用。
2. **回放已发生但未进入科学链**：该回放只生成派生 bag，未做 source map、身份、fixed40、CPU 门、publisher 或训练；不得把它当作 C2 GPU attempt。
3. 派生 bag 未分析、未评分、未用作任何质量结论；本轮无 full PSNR/full SSIM、N、VRAM、事件率或 panels。
4. 输入曾在本轮 CPU 检查后被外部移入本机回收站（本地时间 03:53:58）；已将同一文件恢复到原路径，内容与大小未变，随后回放成功。事件记录见 `cpu/input_recovery.json`。
5. 未写 `plan.md`、`plan_history_*`、`progress.md`、`docs/paper_evidence.md`、独审/历史报告；未计算新 hash，未运行 ATE 或 Gaussian-LIC。
6. 未对代码做 C2 科学适配之外的改动；仅对 `cross_sequence/run_livo_replay.py` 增加向后兼容的派生文件名/时长/标签参数，C1 默认语义保持不变。

**交接**：C2 已按新范围停机，保留上述 CPU 证据与一次未分析的派生 bag。后续处置由 Planner 依“实验场景不包含动态光照”重新裁定。
