# 接口需求（给 Architect 接续）

本轮未重构平台；以下只是后续最小接口需求，不代表已批准实施。

## 1. P1 shadow 账本

现状：`output/graduation/ledger/shadow_ledger.py` 是独立可导入 CPU 模块，但**实现偏离原预注册合同，原工程/科学未验收**（独立帧数 2 非 3、无基线、单 voxel 合并、TTL 后支持+全段 finalize、w2c 反投影不互逆、射线反证方向写反、标签可见性未核、128 MiB 无门）。以下仅为接口需求，不代表现有实现可接生产。

后续若要接真实 trace，需要：

- `AcceptedTrainObservation` 最小字段：source frame identity、source clock、pose、K、像素坐标、点/法向、原始 cloud/observation provenance、split=train。
- 独立的 `label_join` 接口：标签只能离线消费，不能进入 `observe_frame`/`finalize`。
- 容量/TTL 指标出口：状态计数、独立帧票、反证射线、驱逐原因。
- 不要求改 Gaussian 模型、优化器或前端；`promotable` 只能作为建议事件。
- `label_join` 必须独立核验 mask 对应图像身份、时间、K、可见性与遮挡；仅 uid+像素索引不够。
- 内存门需同时约束条目数与实际 RSS；只有 `max_entries` 不够。

缺口：当前只有 0.7 Hz LiDAR keyframe depth 的重建准入，不是原运行实际准入事件；真实机制效果未测。**不得把“反证射线不足”当已证主因**；它只是未核猜测。若未来要修实现/提升可分性，需要单独预注册数据/观测接口与 CPU 实证，不在本轮实现。

## 2. P2 时基

需要一份可审计的 `source_time -> pose` 映射接口：

- 明确 header 是发布时钟还是传感器源时钟；
- 同一 source stamp 多 pose 时，必须给出 stream identity 或发布重复的证据；
- 不得用 first/last/平均/epsilon/拟合时延作为默认消解；
- 输出匹配分母、覆盖率、冲突计数。

当前无此接口；正式 APE NA。D02 launch 的 `/use_sim_time=true` 只作另一配置线索，不能证明 D01 历史实际配置或冲突成因。

## 3. P3 评测适配

`gs_b1_eval_render.py` 的 `terminal_eval.ROOT` 固定为源码副本根，导致在独立源码副本中找不到 `output/s6/.../frozen_test40.json`。本轮用工作树脚本完成评测，训练未受影响。

建议 Architect 定义最小测量适配：

- `--terminal-frozen-manifest` 显式参数，替代源码根相对路径；
- `--strict-eval-boxes` / `--strict-gt-dir` 显式参数，避免依赖 DYN-V1 目录；
- 输出 schema 保持 `image_md5 + source_time`，不引入 run-local uid 作为跨运行键；
- 评测尝试日志必须 append-only，保留失败/重试/是否 GPU 前向/耗时；本轮同路径覆盖导致部分 unknown；
- 不改变训练入口、默认参数或科学配置。

## 4. P0-G 几何导出

需要 renderer 辅助图导出接口：

- 指定 checkpoint + camera manifest，导出 predicted normal/depth（以及 alpha/distortion）；
- **渲染只产生预测图，不产生独立 GT**；独立表面/平面参考仍需另行采集/标定；
- 方向约定、无向角度口径、覆盖/遮挡分母；
- 不把 2D surfel 尺度当厚度；平面离散度需独立表面参考。

本轮未实现、未授权 GPU 渲染。
