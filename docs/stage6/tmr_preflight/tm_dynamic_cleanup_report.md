# SVC-D6 外部 confirmed cell 接入训练端清理报告

任务：`D6_CLEANUP_20261025`；唯一真实运行：`attempt_20261025T122606Z`。本轮未编辑 `plan.md`，未 commit/push/reset，未清理原有脏树；原运行文件未覆盖。独立 Reviewer 复核待办。

## 1. 范围、输入与实现

输入 bag `output/s6_iso/derived_w1.bag`（SHA256 `e2934eac…a7f1`），1×，`camera_init`，`config/pinhole_m3dgr.yaml`；预算 30 s，目标 bag progress `0.130743–30.130743 s`（publisher 实发 2408 条，与 N0 同起点段）。沿用 N0：`window_size=32`、`opacity_reset_value=0.1`、`AUX skip`、seed 0、`depth_ratio=0`。清理开启时在原有调用点关闭 `dynamic_order_live`、`publish_dynamic_voxels`、`prune_dynamic_gaussians`；D5 检测仍独立运行，拿锁只发生在训练端消费快照。

D6 只对 D5 现有 status 增加最小原子字段：`cleanup_schema=tmr-d6-cleanup-v1`、`cleanup_cells`、`cleanup_voxel_size`、原 `recv_unix/source` 与 state。训练端只订阅这一条 status，回调仅保留一个最新快照，不把两个 topic 的最新状态拼接。每步在既有 Gaussian 写锁内最多消费一个版本；candidate/unknown、原 cloud recv 年龄 >100 ms、旧版本均不删除；每条版本最多一次。

坐标规则与 D5 C++ 一致：Gaussian 中心先转 float64，再 `floor(x/0.1)`；用 D5 同样的 21-bit offset 编码做无碰撞匹配，并在编码范围外整条拒绝（不猜测）。这样 `-0.3` 这类负边界按 double 得 -4，而不是 float32 除法的 -3。删除复用 `GaussianModel.prune_points()` 硬剪枝，同步参数、Adam 状态和逐点统计，不压 opacity、不扩 surfel 半径。`prune_points` 推进 `map_epoch`；去重两条路径均从实时 `get_xyz` 重建，lock-free 路径按 epoch 重做，另加显式 prune hook，后续补图不会沿用已删点的旧占用。`max_dynamic_cleanup_fraction=0.01`：`M>floor(0.01N)` 整批丢弃并只记一条日志，不截断、不分批；该上限只控单次损失，不承诺排除同 cell 静态背景。已删点无回滚副本，暂静后停止删除，复动只按新 confirmed 再删。

CPU 定点检查首次交付时 16/16 通过；post-fix 追加“入口新鲜、匹配后时钟 +110 ms 不调用 prune”和“已消费版本不重试”两项后，当前 `checks/cpu.json` 与 `post_run_fix/cpu.json` 均为 18/18。

## 2. 执行说明

唯一真实训练短跑只启动一次。此前三次 `run` 均在 publisher/training/CUDA 启动前被入口配置拒绝：`ctl_s0` 路径键缺失、arm 名不在冻结枚举、D5 calib 误用训练 YAML；marker、stdout、detector 日志分别保存在 `preflight_failure_keyerror/`、`preflight_failure_armname/`、`preflight_failure_calib/`，未产生实验数据，也未重跑已发生的训练。真实运行命令：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_dynamic_cleanup_d6_run.py check
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_dynamic_cleanup_d6_run.py run
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_dynamic_cleanup_d6_analyze.py
```

## 3. 验收①：区域数量

预跑固定 ROI 沿用 D5 labelme：本段覆盖 uid 31（9.62 s）与 uid 79（25.24 s）两个移动人物球，静态区为原固定 world box（首次清理前 469 个 Gaussian）。未读取清理结果反向定 ROI。

| 项目 | 结果 |
| --- | --- |
| 消费/清理 | snapshots 837，consumed 164，cleanup events 46，total deleted 130 |
| 人物 ROI 同一步最大下降 | iter 106 / version 1517 / bag 约 19.03 s：487 → 483，删除 4（0.82%）；共 15 个清理步有人物 ROI 删除，累计 21 |
| 人物 ROI 计数 | 首次清理 209，末次清理 574；净增来自普通点云 extend，验收看同一步 mask，不用净增量冒充下降 |
| 静态 ROI | 累计动态删除 5 / 首次 469 = **1.066% > 1%**，未达初始判据；4 个批次分别 1/1/1/2 |
| 保护/跳过 | 1% 整批拒绝 **0 次、0 点**；state skip 96、stale age 1、old version 0、no-match 21、invalid 0 |

结论：人物 ROI 确有同一步实际 Gaussian 下降，但幅度很小；静态 ROI 略超 1%（高 0.066 个百分点），是已知同 cell 静态背景误删，不能据此宣称“基本不变”通过。上限保护本轮未触发。人物 ROI 的 21 次删除来自 confirmed cell 与 Gaussian 同 cell 的硬剪枝，不是 opacity 衰减；人物球内大部分仍是静态背景和后续普通增图，故同一步只下降 1–4 个点。静态 4 个批次各删 1/1/1/2 个点，累计 5 个，说明当前 0.1 m cell 粒度下“人物 cell 含背景点”的边界确实存在；本轮不做更细区域切分或调大保护阈值。

## 4. 验收②：训练耗时与资源

同 iteration/点规模窗口比较（D6 到 iter 160、22239 点；N0 `dynamic_order_live_lock/attempt_20261025T092519Z` 前 16 行也到 iter 160、22293 点，各 16 个 `iter_total_sec` 样本）：

| 项目 | D6 | N0 同窗 | 变化 | 5% 目标 |
| --- | --- | --- | --- | --- |
| p50 | 121.34 ms | 119.13 ms | +1.86% | 通过 |
| p95 | 168.75 ms | 137.54 ms | +22.69% | **未通过** |

N0 全 60 s 为 p50 112.74 / p95 137.54 ms（36 样本）；D6 最大单步 261.86 ms。p50 达标、p95 明显超线，不能写成整体达标。p95 只有 16 个样本，尾部易受单次尖峰影响；同机检测进程与训练并发也可能是竞争来源，但本轮没有分离实验，不把推测写成结论。实际资源：train CPU 峰值 **219.74%**（多线程）、RSS 峰值 **1,399,016 KB（约 1.33 GiB）**。检测进程 CPU/RSS **未采集**：本轮执行的 runner 版本漏挂 detector pid，进程已退出，不能事后补造；这是真实缺项，未用 D5 旧离线探针的 455 MB/99.95% 代替。检测自身 stage 记录：total p50/p95 55.16/78.19 ms、core 32.64/68.09 ms，confirmed 非空 479，source_unknown 0、publish_errors 0。

## 5. 结论、限制与交付

两项验收未全部达标：①人物 ROI 同一步下降成立（最大 4/487，累计 21），静态 ROI 1.066% 略超 1%；②p50 +1.86% 通过，p95 +22.69% 未通过；检测进程资源缺测。未按失败配置重跑、未扫参、未扩展训练服务门或图像质量评测。ROI 只覆盖本 bag 两个有人时段，结论不外推；人物 ROI 删除集中发生在 7.9–21.5 s，25 s 人物段未观察到人物 ROI 删除。

限制：单 bag、单 seed、单 30 s；仅 2 个预跑固定人物球与 1 个静态盒；未验证真实暂停/复动后的自动恢复（本实现也没有回滚）；静态 1% 只是本轮初始判据；p95 仅 16 个样本，未做原因分离；检测与训练同机并发，资源只测到训练进程。D5 只做了 status 字段的最小接口适配与既有 schema/CPU 检查，未改其候选/核心算法，未重审 D5 历史归档问题，也未跑 D5 新 60 s 验证。独立 Reviewer 复核待办，本文不登记独立通过。

机器结果：`analysis/summary.json`、`resource.json`、`checks/cpu.json`、`self_check.json`、`run_result.json`、`attempts/attempt_20261025T122606Z/ctl_s0/model/dynamic_cleanup_log.csv`、`dynamic_cleanup_summary.json`、`detector/node_summary.json`。源码：`utils/dynamic_cleanup.py`、`scripts/tm_dynamic_cleanup_d6_run.py`、`scripts/tm_dynamic_cleanup_d6_analyze.py`、`scripts/test_dynamic_cleanup_d6.py`；改动 `train_slam.py`、`scene/__init__.py`、`scripts/tm_dynamic_cloud_d5/detector_node.py`。本轮独立 diff：`round_diff.patch`（SHA256 `3f0db90e…e2f1`，1463 行）与 `diff_summary.json`；HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，branch `code-advice-priority-implementation`。关键源码 hash 见 `source_sha256_after_run.txt` 与 `diff_summary.json`；ROI SHA256 `9376e07c…065f`。

## 6. D6_FINAL_FIX_20261025 附录（仅 CPU，原指标不变）

本轮只做两项代码修正，未再启动 ROS/GPU/bag/训练回放，未加对照、未改 1% 或 ROI/统计分母、未改 D5 历史、未改 `plan.md`、未 commit。修正 1：快照透传 D5 现有 `recv_mono_ns`，生产年龄优先用同机 monotonic；缺该字段时兼容 `recv_unix` 且不刷新。入口年龄检查保留，并在真正调用 `prune_points` 前按原 recv 再复查；越过 100 ms 则整批不删并记 `stale_before_prune`，已消费版本不重试。最小 CPU 例：入口新鲜、匹配后把 monotonic 时钟推进 110 ms，实际未调用 prune、版本未重试。修正 2：runner 在 `DETECTOR.start()` 后执行 `MONITOR.add('detector', DETECTOR.proc)`；只做了 syntax/最小实例检查，未为补数据启动进程或另跑 probe。当前源码 hash 和 patch 见 `post_run_fix/current_hashes.txt`、`post_run_fix/post_run_fix.patch`、`post_run_fix/monitor_instance.json`。

**勘误（不替换冻结判据）**：静态 5 点不能仅凭“同 cell”归因为已标注人物背景连带；实际是静态盒内/边界 confirmed cell 被消费，可能为 D5 静态误报或未标注运动，需逐 cell 证据才能定因。实际 ROI 计数为：人物 ROI 21 次删除、静态盒 5 次、两个 ROI 之外 104 次（总 130）；人物 ROI 的 21 也包含区域内背景 Gaussian，不等于 21 个经语义确认的人物点。静态 5/469=1.066% 仍超 1%，判据不变。耗时 p95 168.75 ms 含 iter100 单点 261.86 ms，该点 render 208.6 ms、cleanup 4.96 ms；剔除该单点后 15 点 p95=136.79 ms（−0.5%）仅作辅助说明，不替换冻结的 16 样本 p95 判据，p95 +22.69% 仍判未通过。检测进程 CPU/RSS 本轮仍缺测；代码已加挂载点，但本次没有重跑，未用旧探针或推算值补齐。原 `d6_pass=false` 负结论保留。
